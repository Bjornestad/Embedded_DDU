"""Spec section 8, step 3: LED check + colour-order finder.

Run as root on the Pi (stop the service first):  sudo systemctl stop ddu
                                                 sudo /opt/ddu/venv/bin/python tools/led_test.py

Step 1 lights the whole stick red, then green, then blue. If the colours you
see don't match what's printed, the table at the end tells you which
LED_STRIP_TYPE to put in config.py. Step 2 cycles red/green/blue/white;
all LEDs should change together with no flicker.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config  # noqa: E402
from actuation.shift_lights import Ws281xStrip, scale  # noqa: E402

COLOURS = (("red", (255, 0, 0)), ("green", (0, 255, 0)), ("blue", (0, 0, 255)),
           ("white", (255, 255, 255)))

# What you see for "red, green, blue" with the current setting -> setting to use.
# Assumes the current setting is the default WS2811_STRIP_GRB.
FIX = {
    "red green blue": "WS2811_STRIP_GRB (already correct)",
    "green red blue": "WS2811_STRIP_RGB",
    "red blue green": "WS2811_STRIP_BRG",
    "blue green red": "WS2811_STRIP_GBR",
    "green blue red": "WS2811_STRIP_BGR",
    "blue red green": "WS2811_STRIP_RBG",
}

strip = Ws281xStrip()
print(f"LED_COUNT={config.LED_COUNT}  LED_STRIP_TYPE={config.LED_STRIP_TYPE}\n")
try:
    print("Step 1 - colour order. Note what colour each step ACTUALLY shows:")
    for name, c in COLOURS[:3]:
        print(f"  sending {name} ...")
        strip.show([scale(c, config.LED_BRIGHTNESS)] * config.LED_COUNT)
        time.sleep(2.5)
    strip.clear()
    print("\n  If you saw...            set LED_STRIP_TYPE to")
    for seen, fix in FIX.items():
        print(f"    {seen:<22}  {fix}")
    print("  Only some LEDs lit, or random colours: check the data wiring / level shifter.\n")

    print("Step 2 - flicker check (3 cycles)")
    for _ in range(3):
        for name, c in COLOURS:
            print(f"  {name}")
            strip.show([scale(c, config.LED_BRIGHTNESS)] * config.LED_COUNT)
            time.sleep(1.0)
finally:
    strip.clear()
