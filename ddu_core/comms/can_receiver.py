"""SocketCAN reader thread (raw AF_CAN socket - no python-can needed on the Pi)."""
from __future__ import annotations

import logging
import socket
import struct
import threading
import time

from comms.protocol import CAN_IDS, CAN_ID_ENGINE, decode_can
from comms.telemetry_model import TelemetryChannel

log = logging.getLogger("ddu.can")

_FRAME = struct.Struct("=IB3x8s")      # struct can_frame
CAN_EFF_FLAG, CAN_RTR_FLAG, CAN_ERR_FLAG = 0x80000000, 0x40000000, 0x20000000
CAN_SFF_MASK, CAN_ERR_MASK = 0x7FF, 0x1FFFFFFF
SOL_CAN_RAW = getattr(socket, "SOL_CAN_RAW", 101)
CAN_RAW_FILTER = getattr(socket, "CAN_RAW_FILTER", 1)
CAN_RAW_ERR_FILTER = getattr(socket, "CAN_RAW_ERR_FILTER", 2)


class CanReceiver(threading.Thread):
    def __init__(self, iface: str, channel: TelemetryChannel, stop: threading.Event):
        super().__init__(name="can-rx", daemon=True)
        self.iface, self.ch, self.stop = iface, channel, stop

    def _open(self) -> socket.socket:
        s = socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
        # Kernel-side filter: only our three standard IDs wake this thread up.
        mask = CAN_SFF_MASK | CAN_EFF_FLAG | CAN_RTR_FLAG
        s.setsockopt(SOL_CAN_RAW, CAN_RAW_FILTER,
                     b"".join(struct.pack("=II", i, mask) for i in CAN_IDS))
        s.setsockopt(SOL_CAN_RAW, CAN_RAW_ERR_FILTER, struct.pack("=I", CAN_ERR_MASK))
        s.bind((self.iface,))
        s.settimeout(0.1)
        return s

    def run(self) -> None:
        if not hasattr(socket, "AF_CAN"):
            log.error("SocketCAN not supported on this OS - CAN path disabled")
            return
        warned = False
        while not self.stop.is_set():
            try:
                sock = self._open()
            except OSError as e:
                if not warned:
                    log.warning("Cannot open %s (%s) - retrying every second", self.iface, e)
                    warned = True
                self.ch.connected = False
                self.stop.wait(1.0)
                continue
            log.info("Listening on %s", self.iface)
            warned, self.ch.connected = False, True
            try:
                self._loop(sock)
            except OSError as e:          # interface went down (ENETDOWN) etc.
                log.warning("%s read error (%s) - reopening", self.iface, e)
                self.ch.connected = False
                self.stop.wait(0.5)
            finally:
                sock.close()

    def _loop(self, sock: socket.socket) -> None:
        ch = self.ch
        while not self.stop.is_set():
            try:
                raw = sock.recv(16)
            except socket.timeout:
                continue
            can_id, dlc, data = _FRAME.unpack(raw)
            if can_id & CAN_ERR_FLAG:
                ch.bus_errors += 1
                continue
            if can_id & (CAN_EFF_FLAG | CAN_RTR_FLAG) or dlc != 8:
                ch.rejected += 1
                continue
            sid = can_id & CAN_SFF_MASK
            if decode_can(sid, data, ch.work):
                if sid == CAN_ID_ENGINE:
                    ch.note_counter(ch.work.counter)
                ch.publish(time.monotonic())
            else:
                ch.rejected += 1
