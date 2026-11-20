"""Bridge (synthetic source) -> real UDP socket -> Pi receiver -> arbiter -> LEDs + UI."""
import socket
import threading
import time

import pygame

from actuation.shift_lights import NullStrip, ShiftLightEngine
from comms.arbiter import TelemetryArbiter
from comms.telemetry_model import TelemetryChannel
from comms.udp_receiver import UdpReceiver
from providers.sim_provider import SyntheticProvider
from transports import UdpTransport


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_udp_pipeline_and_render(tmp_path):
    port = free_port()
    stop = threading.Event()
    can_ch, udp_ch = TelemetryChannel("CAN", 0.1), TelemetryChannel("UDP", 0.1)
    rx = UdpReceiver("127.0.0.1", port, udp_ch, stop)
    arb = TelemetryArbiter(can_ch, udp_ch, stop)
    strip = NullStrip()
    leds = ShiftLightEngine(arb, strip, stop)
    for th in (rx, arb, leds):
        th.start()
    rx.ready.wait(2)

    tx, sim = UdpTransport("127.0.0.1", port), SyntheticProvider()
    for _ in range(60):                  # 1 s of telemetry at 60 Hz
        tx.send(sim.read())
        time.sleep(1 / 60)

    snap = arb.snapshot()
    assert snap.source == "UDP" and not snap.stale       # CAN absent -> failed over
    assert snap.data.max_rpm == 8500 and snap.data.rpm > 0
    assert udp_ch.frames >= 55 and udp_ch.rejected == 0
    assert leds.rate > 50

    from ui.renderer import Renderer
    r = Renderer(arb, leds, strip, windowed=True)
    r.render_once()
    pygame.image.save(r.dash, str(tmp_path / "dash.png"))
    stop.set()
    for th in (rx, arb, leds):
        th.join(1)
    pygame.quit()
