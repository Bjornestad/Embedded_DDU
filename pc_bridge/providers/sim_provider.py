"""Synthetic telemetry for bench-testing without a simulator (runs on any OS).

Drives a 6-speed car up through the gears and back down in a loop and cycles
through every flag state, so all LED patterns and UI banners can be checked.
"""
from __future__ import annotations

import math
import time

from protocol import (FLAG_ABS, FLAG_BLUE, FLAG_ENGINE_WARN, FLAG_PIT_LIMITER,
                      FLAG_TC, FLAG_YELLOW, TelemetryData)
from .base import Provider

MAX_RPM, FIRST, SHIFT, BLINK = 8500, 6000, 8000, 8300
# (seconds, flags) - one full cycle is 48 s
FLAG_SCRIPT = [(16, 0), (6, FLAG_YELLOW), (6, FLAG_BLUE), (6, FLAG_PIT_LIMITER),
               (6, FLAG_ENGINE_WARN), (8, 0)]


class SyntheticProvider(Provider):
    name = "synthetic"

    def __init__(self):
        self.t0 = self.last = time.monotonic()
        self.rpm, self.gear, self.braking, self.fuel = 3500.0, 1, False, 62.0
        self.hold_limiter = 0.0

    def connect(self) -> bool:
        return True

    def _flags(self, el: float) -> int:
        total = sum(d for d, _ in FLAG_SCRIPT)
        el %= total
        for dur, flags in FLAG_SCRIPT:
            if el < dur:
                return flags
            el -= dur
        return 0

    def read(self) -> TelemetryData:
        now = time.monotonic()
        dt, self.last = now - self.last, now
        el = now - self.t0
        flags = self._flags(el)

        if flags & FLAG_PIT_LIMITER:
            self.gear, self.rpm, self.braking = 2, 4800 + 60 * math.sin(el * 9), False
        elif not self.braking:
            if self.hold_limiter > 0:          # sit on the limiter briefly in top gear
                self.hold_limiter -= dt
                self.rpm = BLINK + 80 + 40 * math.sin(el * 40)
                if self.hold_limiter <= 0:
                    self.braking = True
            else:
                self.rpm += (3200 / (0.6 + 0.35 * self.gear)) * dt
                if self.rpm >= SHIFT + 150:
                    if self.gear < 6:
                        self.gear += 1
                        self.rpm = SHIFT * 0.70
                    else:
                        self.hold_limiter = 1.2
        else:
            self.rpm -= 4500 * dt
            if self.rpm < 4500:
                if self.gear > 2:
                    self.gear -= 1
                    self.rpm = 7200
                else:
                    self.braking = False

        self.fuel = max(0.0, self.fuel - 0.03 * dt)
        if self.fuel <= 0.5:
            self.fuel = 62.0
        speed = self.rpm / MAX_RPM * (35 + 42 * self.gear)
        if flags & FLAG_PIT_LIMITER:
            speed = 59.8
        if self.braking:
            flags |= FLAG_ABS if (el % 1.0) < 0.6 else 0
        elif self.gear <= 2 and (el % 0.7) < 0.25:
            flags |= FLAG_TC
        wave = math.sin(el / 6)
        tyres = (int(80 + 28 * wave), int(84 + 26 * wave), int(70 + 22 * wave), int(73 + 34 * wave))
        return TelemetryData(rpm=int(self.rpm), speed_kmh=speed, gear=self.gear,
                             throttle=0 if self.braking else 100,
                             brake=85 if self.braking else 0,
                             water_temp=int(88 + 6 * math.sin(el / 15)), fuel_l=self.fuel,
                             max_rpm=MAX_RPM, shift_rpm=SHIFT, flags=flags,
                             tyre_temps=tyres, first_rpm=FIRST, blink_rpm=BLINK)
