from actuation import led_profiles as lp
from actuation.shift_lights import compute_frame, pit_sweep, rpm_fraction
from comms.protocol import FLAG_BLUE, FLAG_PIT_LIMITER, FLAG_YELLOW, TelemetryData

OFF = lp.OFF


def car(rpm, flags=0):
    return TelemetryData(rpm=rpm, max_rpm=8500, shift_rpm=8000, first_rpm=6000,
                         blink_rpm=8000, flags=flags)


def frame(rpm, flags=0, now=0.0):
    return compute_frame(car(rpm, flags), False, now, brightness=255, boost=255)


def lit(f):
    return sum(c != OFF for c in f)


def test_fraction():
    assert rpm_fraction(car(6000)) == 0
    assert rpm_fraction(car(8000)) == 1


def test_bands():
    assert lit(frame(5900)) == 0                       # below first light
    assert frame(6000)[0] == lp.GREEN and lit(frame(6000)) == 1
    f = frame(6000 + int(2000 * 0.30))                 # R=0.30
    assert f[:4] == [lp.GREEN] * 4 and f[4] == lp.AMBER and lit(f) == 5
    f = frame(6000 + int(2000 * 0.84))                 # R=0.84 -> 13 LEDs, last red
    assert lit(f) == 13 and f[12] == lp.RED and f[13] == OFF
    f = frame(6000 + int(2000 * 0.999))
    assert lit(f) == 16 and f[13:] == [lp.BLUE] * 3


def test_limiter_flash_20hz():
    a, b = frame(8100, now=0.0), frame(8100, now=0.026)
    assert set(a) == {lp.BLUE} and set(b) == {lp.WHITE}


def test_yellow_overrides_rpm():
    assert set(frame(7000, FLAG_YELLOW, 0.0)) == {lp.YELLOW}
    assert set(frame(7000, FLAG_YELLOW, 0.13)) == {OFF}      # 4 Hz -> off at 125-250 ms


def test_pit_limiter_beats_yellow():
    f = frame(7000, FLAG_PIT_LIMITER | FLAG_YELLOW, 0.0)
    assert f == pit_sweep(0.0)
    assert f[0] == f[15] == lp.CYAN and lit(f) == 2


def test_pit_sweep_symmetric_and_alternating():
    for k in range(32):
        f = pit_sweep(k / 14 + 0.001)
        assert f == f[::-1]
    assert pit_sweep(0.001)[0] == lp.CYAN and pit_sweep(8 / 14 + 0.001)[0] == lp.BLUE


def test_blue_flag_corners_only():
    f = frame(6000, FLAG_BLUE, 0.0)
    assert [f[i] for i in lp.BLUE_FLAG_CORNERS] == [lp.BLUE] * 4
    assert f[5] == OFF


def test_stale_is_dark():
    assert set(compute_frame(car(7000), True, 0.0)) == {OFF}
    assert set(compute_frame(None, False, 0.0)) == {OFF}


def test_brightness_scaling():
    f = compute_frame(car(6000), False, 0.0, brightness=64)
    assert f[0] == (0, 64, 0)
