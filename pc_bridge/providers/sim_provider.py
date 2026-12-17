"""Synthetic telemetry for bench-testing without a simulator (runs on any OS).

The car itself lives in synthetic.py, which is shared verbatim with the Pi's
demo mode (main.py --demo), so both drive exactly the same car.
"""
from __future__ import annotations

import protocol
from synthetic import MAX_RPM, SyntheticCar  # noqa: F401 - MAX_RPM re-exported
from .base import Provider


class SyntheticProvider(Provider):
    name = "synthetic"

    def __init__(self):
        self.car = SyntheticCar(protocol)

    def connect(self) -> bool:
        return True

    def read(self):
        return self.car.read()
