"""Output paths: physical CAN (python-can) and UDP fallback."""
from __future__ import annotations

import logging
import socket
import time

from protocol import ENCODERS, encode_udp, TelemetryData

log = logging.getLogger("bridge.tx")


class CanTransport:
    """python-can bus. Default: CANable 2.0 with candleLight firmware (gs_usb).

    The bus is (re)opened lazily, so unplugging the adapter or powering off the
    Pi never crashes the bridge - frames are simply dropped until it recovers.
    """

    def __init__(self, interface="gs_usb", channel="0", bitrate=500_000):
        self.interface, self.channel, self.bitrate = interface, channel, bitrate
        self.bus = None
        self.sent = self.errors = 0
        self.confirmed = 0      # TX echoes: frames the adapter really put on the bus
        self._retry_at = 0.0

    def _open(self):
        import can  # imported lazily so UDP-only use needs no python-can
        kw = dict(interface=self.interface, channel=self.channel, bitrate=self.bitrate)
        if self.interface == "gs_usb":
            from usb_backend import ensure_libusb
            ensure_libusb()                   # Windows: load libusb-package's DLL for pyusb
            kw["index"] = int(self.channel)   # gs_usb selects the device by index
        self.bus = can.Bus(**kw)
        log.info("CAN bus open: %s ch=%s @ %d bit/s", self.interface, self.channel, self.bitrate)

    def send(self, can_id: int, t: TelemetryData) -> None:
        if self.bus is None:
            if time.monotonic() < self._retry_at:
                return
            try:
                self._open()
            except Exception as e:  # noqa: BLE001 - driver errors vary per backend
                log.warning("CAN open failed (%s); retrying in 2 s", e)
                self._retry_at = time.monotonic() + 2.0
                return
        import can
        msg = can.Message(arbitration_id=can_id, data=ENCODERS[can_id](t), is_extended_id=False)
        try:
            self.bus.send(msg, timeout=0.002)
            self.sent += 1
        except can.CanError:
            # Typical cause: nobody ACKs (Pi off / bus unterminated) -> TX queue full.
            self.errors += 1
        except Exception as e:  # noqa: BLE001 - USB unplugged etc.
            log.warning("CAN bus lost (%s); reopening", e)
            self.close()
            self._retry_at = time.monotonic() + 2.0

    def drain(self) -> None:
        """Read back whatever the adapter has queued for the PC. Call once per tick.

        gs_usb / candleLight adapters (the RH02, CANable) echo every frame back
        to the PC once it has actually been sent and ACKed on the bus. The
        firmware keeps those echoes in a small buffer pool (about 64 frames);
        if the PC never reads them, the pool fills and the adapter silently
        stops transmitting - the "about one second of data, then nothing"
        stall. Reading them keeps the pool free, and counting them tells us
        how many frames really reached the bus.
        """
        if self.bus is None:
            return
        try:
            for _ in range(64):
                msg = self.bus.recv(timeout=0.001)   # 1 ms: never block the 60 Hz loop
                if msg is None:
                    break
                if not getattr(msg, "is_rx", True):
                    self.confirmed += 1
        except Exception as e:  # noqa: BLE001 - USB unplugged etc.
            log.warning("CAN bus lost while reading (%s); reopening", e)
            self.close()
            self._retry_at = time.monotonic() + 2.0

    def close(self) -> None:
        if self.bus is not None:
            try:
                self.bus.shutdown()
            except Exception:  # noqa: BLE001
                pass
        self.bus = None


class UdpTransport:
    def __init__(self, target="<broadcast>", port=5005):
        self.addr = (target, port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.sock.setblocking(False)
        self.sent = self.errors = 0

    def send(self, t: TelemetryData) -> None:
        try:
            self.sock.sendto(encode_udp(t), self.addr)
            self.sent += 1
        except OSError:
            self.errors += 1   # network down, buffer full: drop, never block

    def close(self) -> None:
        self.sock.close()
