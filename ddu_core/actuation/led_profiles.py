"""Colour palette and progressive band layout for the shift bar.

The layout scales with the number of LEDs. The spec's 16-LED layout
(LEDs 1-4 green, 5-8 amber, 9-13 red, 14-16 blue) is kept as proportions,
so an 8-LED stick gets 2 green, 2 amber, 2 red, 2 blue.
"""

OFF = (0, 0, 0)
GREEN = (0, 255, 0)
AMBER = (255, 150, 0)
YELLOW = (255, 220, 0)
RED = (255, 0, 0)
BLUE = (0, 0, 255)
CYAN = (0, 255, 255)
WHITE = (255, 255, 255)

# (R_low, R_high, first_led, end_led_exclusive) on the spec's 16-LED bar, colour
SPEC_LEDS = 16
BANDS = (
    (0.00, 0.25, 0, 4, GREEN),
    (0.25, 0.55, 4, 8, AMBER),
    (0.55, 0.85, 8, 13, RED),
    (0.85, 1.00, 13, 16, BLUE),
)


def band_layout(n: int):
    """[(R_low, R_high, first_led, end_led, colour)] for an n-LED bar."""
    out = []
    for lo, hi, a, b, colour in BANDS:
        a_n, b_n = round(a * n / SPEC_LEDS), round(b * n / SPEC_LEDS)
        if b_n > a_n:
            out.append((lo, hi, a_n, b_n, colour))
    return out


def led_thresholds(n: int):
    """[(R at which LED i switches on, colour)] - LEDs fill evenly inside a band."""
    th = []
    for lo, hi, a, b, colour in band_layout(n):
        k = b - a
        th.extend((lo + (hi - lo) * j / k, colour) for j in range(k))
    assert len(th) == n, (n, len(th))
    return th


def corner_leds(n: int):
    """Outer LEDs used for the blue flag: 1 per end below 12 LEDs, 2 per end from 12 up."""
    k = 1 if n < 12 else 2
    return tuple(range(k)) + tuple(range(n - k, n))
