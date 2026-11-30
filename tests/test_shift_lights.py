import config
from actuation import led_profiles as lp
from actuation import shift_lights as sl
from actuation.shift_lights import compute_frame, pit_sweep, rpm_fraction
from comms.protocol import FLAG_BLUE, FLAG_PIT_LIMITER, FLAG_YELLOW, TelemetryData

OFF = lp.OFF
N = config.LED_COUNT


def car(rpm, flags=0):
    return TelemetryData(rpm=rpm, max_rpm=8500, shift_rpm=8000, first_rpm=6000,
                         blink_rpm=8000, flags=flags)


def frame(rpm, flags=0, now=0.0):
    return compute_frame(car(rpm, flags), False, now, brightness=255, boost=255)


def lit(f):
    return sum(c != OFF for c in f)


def colours(n):
    return [c for _, c in lp.led_thresholds(n)]


# ---------------------------------------------------------------- layout
def test_spec_16_led_layout_unchanged():
    G, A, R, B = lp.GREEN, lp.AMBER, lp.RED, lp.BLUE
    assert colours(16) == [G] * 4 + [A] * 4 + [R] * 5 + [B] * 3
    assert lp.corner_leds(16) == (0, 1, 14, 15)


def test_8_led_stick_layout():
    G, A, R, B = lp.GREEN, lp.AMBER, lp.RED, lp.BLUE
    assert colours(8) == [G] * 2 + [A] * 2 + [R] * 2 + [B] * 2
    assert lp.corner_leds(8) == (0, 7)


def test_every_size_fills_the_bar():
    for n in range(4, 33):
        th = lp.led_thresholds(n)
        assert len(th) == n
        assert th[0][0] == 0.0 and all(a[0] < b[0] < 1.0 for a, b in zip(th, th[1:]))


# ---------------------------------------------------------------- behaviour (configured strip)
def test_frame_length_matches_strip():
    for f in (frame(5000), frame(7000), frame(8100), frame(7000, FLAG_YELLOW),
              frame(7000, FLAG_PIT_LIMITER), frame(7000, FLAG_BLUE)):
        assert len(f) == N


def test_fraction():
    assert rpm_fraction(car(6000)) == 0
    assert rpm_fraction(car(8000)) == 1


def test_bar_fills_progressively():
    assert lit(frame(5900)) == 0
    assert frame(6000)[0] == lp.GREEN and lit(frame(6000)) == 1
    counts = [lit(frame(6000 + int(2000 * r / 100))) for r in range(0, 100)]
    assert counts == sorted(counts) and counts[-1] == N
    assert frame(7999)[-1] == lp.BLUE


def test_band_boundaries_follow_spec_fractions():
    for r, colour in ((0.10, lp.GREEN), (0.30, lp.AMBER), (0.60, lp.RED), (0.90, lp.BLUE)):
        f = frame(6000 + int(2000 * r) + 1)
        assert f[lit(f) - 1] == colour, r


def test_limiter_flash_20hz():
    assert set(frame(8100, now=0.0)) == {lp.BLUE}
    assert set(frame(8100, now=0.026)) == {lp.WHITE}


def test_yellow_overrides_rpm():
    assert set(frame(7000, FLAG_YELLOW, 0.0)) == {lp.YELLOW}
    assert set(frame(7000, FLAG_YELLOW, 0.13)) == {OFF}      # 4 Hz -> off at 125-250 ms


def test_pit_limiter_beats_yellow():
    f = frame(7000, FLAG_PIT_LIMITER | FLAG_YELLOW, 0.0)
    assert f == pit_sweep(0.0)
    assert f[0] == f[-1] == lp.CYAN and lit(f) == 2


def test_pit_sweep_symmetric_and_alternating():
    half = N // 2
    for k in range(4 * half):
        f = pit_sweep(k / config.PIT_SWEEP_STEPS_PER_S + 0.001)
        assert f == f[::-1]
    assert pit_sweep(0.001)[0] == lp.CYAN
    assert pit_sweep(half / config.PIT_SWEEP_STEPS_PER_S + 0.001)[0] == lp.BLUE


def test_blue_flag_corners_only():
    f = frame(6000, FLAG_BLUE, 0.0)
    assert [f[i] for i in sl.BLUE_FLAG_CORNERS] == [lp.BLUE] * len(sl.BLUE_FLAG_CORNERS)
    assert lit(f) == len(sl.BLUE_FLAG_CORNERS)   # rest of the bar is still below first light


def test_stale_is_dark():
    assert set(compute_frame(car(7000), True, 0.0)) == {OFF}
    assert set(compute_frame(None, False, 0.0)) == {OFF}


def test_brightness_scaling():
    assert compute_frame(car(6000), False, 0.0, brightness=64)[0] == (0, 64, 0)


def test_driver_failure_disables_leds_without_killing_thread():
    import threading
    import time as _t

    from comms.arbiter import TelemetryArbiter
    from comms.telemetry_model import TelemetryChannel

    class BrokenStrip(sl.NullStrip):
        def __init__(self):
            super().__init__()
            self.calls = 0

        def show(self, frame):
            self.calls += 1
            raise RuntimeError("ws2811_render failed with code -11")

    stop = threading.Event()
    can = TelemetryChannel("CAN", 0.1)
    can.work = car(7000)
    can.publish()
    arb = TelemetryArbiter(can, TelemetryChannel("UDP", 0.1), stop)
    strip = BrokenStrip()
    eng = sl.ShiftLightEngine(arb, strip, stop)
    eng.start()
    _t.sleep(1.2)
    assert eng.is_alive() and eng.failed and "ws2811_render" in eng.failed
    assert strip.calls == 1                 # stopped hammering the broken driver
    assert eng.rate > 50                    # loop still running
    stop.set()
    eng.join(1)
    assert not eng.is_alive()
