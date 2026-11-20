"""UDP fallback listener (port 5005)."""
from __future__ import annotations

import logging
import socket
import threading
import time

from comms.protocol import decode_udp
from comms.telemetry_model import TelemetryChannel

log = logging.getLogger("ddu.udp")


class UdpReceiver(threading.Thread):
    def __init__(self, bind: str, port: int, channel: TelemetryChannel, stop: threading.Event):
        super().__init__(name="udp-rx", daemon=True)
        self.addr, self.ch, self.stop = (bind, port), channel, stop
        self.sock = None
        self.ready = threading.Event()

    def run(self) -> None:
        while not self.stop.is_set():
            try:
                self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                self.sock.bind(self.addr)
                self.sock.settimeout(0.1)
            except OSError as e:
                log.warning("UDP bind %s:%d failed (%s) - retrying", *self.addr, e)
                self.stop.wait(1.0)
                continue
            log.info("Listening on udp %s:%d", *self.addr)
            self.ch.connected = True
            self.ready.set()
            try:
                self._loop()
            except OSError as e:
                log.warning("UDP error (%s) - rebinding", e)
            finally:
                self.sock.close()
                self.ch.connected = False

    def _loop(self) -> None:
        ch = self.ch
        while not self.stop.is_set():
            try:
                payload, _ = self.sock.recvfrom(64)
            except socket.timeout:
                continue
            t = decode_udp(payload)
            if t is None:
                ch.rejected += 1
                continue
            if t.counter != ch.work.counter:   # counter advances at 10 Hz, packets at 60 Hz
                ch.note_counter(t.counter)
            ch.work = t
            ch.publish(time.monotonic())
