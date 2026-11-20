import threading

from comms.arbiter import CAN, UDP, TelemetryArbiter
from comms.telemetry_model import TelemetryChannel


class Clock:
    t = 100.0

    def __call__(self):
        return self.t


def setup():
    clk = Clock()
    can, udp = TelemetryChannel("CAN", 0.1, clk), TelemetryChannel("UDP", 0.1, clk)
    arb = TelemetryArbiter(can, udp, threading.Event(), clock=clk)
    return clk, can, udp, arb


def feed(clk, ch, seconds, hz=60):
    for _ in range(int(seconds * hz)):
        clk.t += 1 / hz
        ch.publish()


def test_boot_grace_then_failover():
    clk, can, udp, arb = setup()
    clk.t += 0.3
    assert arb.evaluate() == CAN          # within 350 ms of boot
    clk.t += 0.1
    assert arb.evaluate() == UDP


def test_failover_at_350ms_and_restore_after_500ms():
    clk, can, udp, arb = setup()
    feed(clk, can, 1.0)
    assert arb.evaluate() == CAN
    clk.t += 0.34
    assert arb.evaluate() == CAN
    clk.t += 0.02
    assert arb.evaluate() == UDP
    feed(clk, can, 0.45)
    assert arb.evaluate() == UDP          # not yet 500 ms continuous
    feed(clk, can, 0.10)
    assert arb.evaluate() == CAN
    assert arb.switches == 2


def test_flapping_can_does_not_restore():
    clk, can, udp, arb = setup()
    clk.t += 1.0
    arb.evaluate()
    for _ in range(10):                   # 200 ms bursts with 150 ms gaps
        feed(clk, can, 0.2)
        clk.t += 0.15
        assert arb.evaluate() == UDP


def test_snapshot_follows_active_source_and_staleness():
    clk, can, udp, arb = setup()
    can.work.rpm, udp.work.rpm = 1111, 2222
    feed(clk, can, 0.5)
    feed(clk, udp, 0.05)
    arb.evaluate()
    assert arb.snapshot().data.rpm == 1111 and arb.snapshot().source == CAN
    clk.t += 0.4
    arb.evaluate()
    s = arb.snapshot()
    assert s.source == UDP and s.data.rpm == 2222
    clk.t += 1.0
    assert arb.snapshot().stale


def test_counter_drop_detection():
    ch = TelemetryChannel("CAN", 0.1)
    for c in (254, 255, 0, 3):
        ch.note_counter(c)
    assert ch.dropped == 2
