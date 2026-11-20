"""Render dashboard states to PNG without any hardware (SDL dummy driver).

  python3 tools/render_preview.py out_dir/
"""
import os
import sys
import threading

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pygame  # noqa: E402

from actuation.shift_lights import NullStrip, compute_frame  # noqa: E402
from comms.arbiter import TelemetryArbiter  # noqa: E402
from comms import protocol as p  # noqa: E402
from comms.telemetry_model import TelemetryChannel  # noqa: E402
from ui.renderer import Renderer  # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else "."
os.makedirs(out, exist_ok=True)
clock_t = [1000.0]
clk = lambda: clock_t[0]  # noqa: E731
can, udp = TelemetryChannel("CAN", 0.1, clk), TelemetryChannel("UDP", 0.1, clk)
arb = TelemetryArbiter(can, udp, threading.Event(), clock=clk)
strip = NullStrip()


class _L:
    rate = 100.0


r = Renderer(arb, _L(), strip, windowed=True, led_preview=True)
base = dict(speed_kmh=187.4, gear=4, throttle=100, water_temp=91, fuel_l=38.6, max_rpm=8500,
            shift_rpm=8000, first_rpm=6000, blink_rpm=8300, tyre_temps=(72, 88, 97, 104))
states = {
    "1_racing": dict(rpm=7650),
    "2_yellow_flag": dict(rpm=7100, flags=p.FLAG_YELLOW),
    "3_pit_limiter": dict(rpm=4800, gear=2, speed_kmh=59.8, flags=p.FLAG_PIT_LIMITER),
    "4_limiter_abs": dict(rpm=8350, flags=p.FLAG_ABS | p.FLAG_BLUE),
}
for name, extra in states.items():
    can.work = p.TelemetryData(**{**base, **extra})
    can.publish()
    r.screens[0].fuel_capacity = 62.0
    snap = arb.snapshot()
    strip.show(compute_frame(snap.data, snap.stale, 0.4))
    r.render_once(clock_t[0])
    pygame.image.save(r.display, os.path.join(out, f"{name}.png"))
clock_t[0] += 5
arb.evaluate()
r.render_once(clock_t[0])
pygame.image.save(r.display, os.path.join(out, "5_no_telemetry.png"))
r.idx = 1
r.render_once(clock_t[0])
pygame.image.save(r.display, os.path.join(out, "6_diagnostics.png"))
print("written to", out)
