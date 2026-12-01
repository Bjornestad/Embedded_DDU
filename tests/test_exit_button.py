"""Hold-to-exit button: a short tap must never quit, a 1 s hold must."""
import threading

import pygame
import pytest

from comms.arbiter import TelemetryArbiter
from comms.telemetry_model import TelemetryChannel
from ui import renderer as R


class _Leds:
    rate = 100.0
    failed = None


@pytest.fixture
def rnd():
    stop = threading.Event()
    arb = TelemetryArbiter(TelemetryChannel("CAN", 0.1), TelemetryChannel("UDP", 0.1), stop)
    strip = type("S", (), {"frame": [(0, 0, 0)] * 8})()
    r = R.Renderer(arb, _Leds(), strip, windowed=True)
    yield r
    pygame.quit()


def down(pos):
    return pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=pos, button=1)


def up(pos):
    return pygame.event.Event(pygame.MOUSEBUTTONUP, pos=pos, button=1)


def finger(kind, pos):
    return pygame.event.Event(kind, x=pos[0] / 800, y=pos[1] / 480, finger_id=0, touch_id=0)


def test_short_tap_on_button_does_not_quit_or_toggle(rnd):
    assert not rnd.handle_event(down(R.EXIT_CENTER), 10.0)
    assert not rnd.handle_event(up(R.EXIT_CENTER), 10.3)
    assert rnd.exit_progress(11.5) == 0.0 and rnd.idx == 0


def test_hold_quits_after_one_second(rnd):
    rnd.handle_event(down(R.EXIT_CENTER), 10.0)
    assert rnd.exit_progress(10.5) == pytest.approx(0.5)
    assert rnd.exit_progress(11.0) == 1.0
    rnd.render_once(10.5)          # draws the progress ring without errors


def test_touch_events_hit_the_button(rnd):
    rnd.handle_event(finger(pygame.FINGERDOWN, R.EXIT_CENTER), 10.0)
    rnd.handle_event(down(R.EXIT_CENTER), 10.01)   # synthetic mouse copy of the same touch
    assert rnd.exit_progress(11.0) == 1.0
    rnd.handle_event(finger(pygame.FINGERUP, R.EXIT_CENTER), 11.1)
    assert rnd.exit_progress(12.0) == 0.0


def test_tap_elsewhere_still_toggles_screens(rnd):
    rnd.handle_event(down((400, 260)), 10.0)
    assert rnd.idx == 1 and rnd.exit_progress(11.0) == 0.0
