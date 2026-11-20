"""Colour palette and progressive band layout for the 16-LED shift bar."""

OFF = (0, 0, 0)
GREEN = (0, 255, 0)
AMBER = (255, 150, 0)
YELLOW = (255, 220, 0)
RED = (255, 0, 0)
BLUE = (0, 0, 255)
CYAN = (0, 255, 255)
WHITE = (255, 255, 255)

# (R_low, R_high, first_led_index, end_led_index_exclusive, colour)
# Spec: LEDs 1-4 green, 5-8 amber, 9-13 red, 14-16 blue.
BANDS = (
    (0.00, 0.25, 0, 4, GREEN),
    (0.25, 0.55, 4, 8, AMBER),
    (0.55, 0.85, 8, 13, RED),
    (0.85, 1.00, 13, 16, BLUE),
)


def led_thresholds():
    """R value at which each LED switches on (LEDs fill evenly inside a band)."""
    th = []
    for lo, hi, a, b, colour in BANDS:
        n = b - a
        th.extend((lo + (hi - lo) * j / n, colour) for j in range(n))
    return th


THRESHOLDS = led_thresholds()
BLUE_FLAG_CORNERS = (0, 1, 14, 15)
