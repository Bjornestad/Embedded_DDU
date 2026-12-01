"""Spec section 8, step 2 - send the reference test frame from Windows.

`cansend` does not exist on Windows, so this does the same with python-can:
  0x100 # 17 70 09 C4 03 64 00 5A  ->  6000 rpm, 250.0 km/h, gear 3, 100 % throttle, 90 C
On the Pi, `candump can0` should print:  can0  100   [8]  17 70 09 C4 03 64 00 5A
"""
import argparse
import os
import sys

import can

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from usb_backend import ensure_libusb  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--interface", default="gs_usb")
ap.add_argument("--channel", default="0")
ap.add_argument("--bitrate", type=int, default=500_000)
a = ap.parse_args()
kw = dict(interface=a.interface, channel=a.channel, bitrate=a.bitrate)
if a.interface == "gs_usb":
    if not ensure_libusb():
        sys.exit("No libusb found. Run: pip install libusb-package")
    kw["index"] = int(a.channel)
with can.Bus(**kw) as bus:
    bus.send(can.Message(arbitration_id=0x100, is_extended_id=False,
                         data=bytes.fromhex("177009C40364005A")))
    print("sent 100#177009C40364005A")
