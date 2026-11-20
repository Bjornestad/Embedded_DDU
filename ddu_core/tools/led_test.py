"""Spec section 8, step 3: cycle all 16 LEDs Red, Green, Blue, White.

Run as root on the Pi (stop the service first):  sudo systemctl stop ddu
                                                 sudo /opt/ddu/venv/bin/python tools/led_test.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config  # noqa: E402
from actuation.shift_lights import Ws281xStrip, scale  # noqa: E402

strip = Ws281xStrip()
try:
    for _ in range(3):
        for name, c in (("red", (255, 0, 0)), ("green", (0, 255, 0)),
                        ("blue", (0, 0, 255)), ("white", (255, 255, 255))):
            print(name)
            strip.show([scale(c, config.LED_BRIGHTNESS)] * config.LED_COUNT)
            time.sleep(1.0)
finally:
    strip.clear()
