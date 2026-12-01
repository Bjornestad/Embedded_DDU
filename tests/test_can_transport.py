"""The gs_usb echo stall: a candleLight-style adapter stops transmitting when
the host never reads back the TX echoes. CanTransport.drain() must prevent it."""
import collections

import can

from protocol import CAN_ID_PHYSICS, TelemetryData
from transports import CanTransport

POOL = 64


class FakeCandleLight:
    """Mimics the firmware: each sent frame needs a pool buffer until its echo
    has been read by the host. With the pool empty, frames are dropped silently."""

    def __init__(self):
        self.echoes = collections.deque()
        self.on_bus = 0

    def send(self, msg, timeout=None):
        if len(self.echoes) >= POOL:
            return                      # silently dropped, like the real thing
        self.on_bus += 1
        self.echoes.append(can.Message(arbitration_id=msg.arbitration_id, data=msg.data,
                                       is_rx=False))

    def recv(self, timeout=None):
        return self.echoes.popleft() if self.echoes else None

    def shutdown(self):
        pass


def run(n, drain):
    tx = CanTransport()
    tx.bus = FakeCandleLight()
    for _ in range(n):
        tx.send(CAN_ID_PHYSICS, TelemetryData(rpm=5000))
        if drain:
            tx.drain()
    return tx


def test_without_drain_adapter_stalls_after_pool():
    tx = run(500, drain=False)
    assert tx.sent == 500 and tx.bus.on_bus == POOL     # the bug we saw on the bench


def test_drain_keeps_frames_flowing_and_counts_them():
    tx = run(500, drain=True)
    assert tx.bus.on_bus == 500
    assert tx.confirmed == 500


def test_drain_without_bus_is_harmless():
    CanTransport().drain()
