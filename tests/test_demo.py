"""Demo mode (main.py --demo): the synthetic car on the Pi feeds the dash with no CAN or UDP."""
import threading
import time

import pygame

from actuation.shift_lights import NullStrip, ShiftLightEngine
from comms.arbiter import DEMO, TelemetryArbiter
from comms.demo_source import DemoSource
from comms.telemetry_model import TelemetryChannel
from main import parse_args


def test_demo_source_feeds_the_dash(tmp_path):
    assert parse_args(["--demo"]).demo
    stop = threading.Event()
    can_ch, demo_ch = TelemetryChannel("CAN", 0.1), TelemetryChannel("DEMO", 0.1)
    demo = DemoSource(demo_ch, stop)
    arb = TelemetryArbiter(can_ch, demo_ch, stop, can_enabled=False, fallback_name=DEMO)
    strip = NullStrip()
    leds = ShiftLightEngine(arb, strip, stop)
    for th in (demo, arb, leds):
        th.start()
    time.sleep(1.2)                       # > 1 s so the channel and LED rates are measured

    snap = arb.snapshot()
    assert snap.source == DEMO and not snap.stale
    assert snap.data.max_rpm == 8500 and snap.data.rpm > 0 and snap.data.gear >= 1
    assert demo_ch.frames >= 55 and demo_ch.rate() > 50   # ~60 Hz, like the bridge
    assert can_ch.frames == 0                               # nothing came from CAN
    assert arb.evaluate() == DEMO                           # never fails over to UDP
    assert leds.rate > 50

    from ui.renderer import Renderer
    r = Renderer(arb, leds, strip, windowed=True)
    r.render_once()
    pygame.image.save(r.dash, str(tmp_path / "demo.png"))
    stop.set()
    for th in (demo, arb, leds):
        th.join(1)
    pygame.quit()
