"""
Synthetic car: telemetry for bench tests and demos, with no simulator needed.

THIS FILE IS DUPLICATED VERBATIM in pc_bridge/synthetic.py and
ddu_core/comms/synthetic.py, like protocol.py, so the PC bridge
(--source synthetic) and the Pi's demo mode (main.py --demo) drive exactly
the same car. tests/test_protocol.py fails if the copies drift apart.

The protocol module is passed in rather than imported, because it is
`protocol` on the PC but `comms.protocol` on the Pi.

The car runs up through six gears, sits on the limiter, brakes back down,
and cycles through every flag state in a 48 s loop, so every LED pattern and
dash indicator can be seen.
"""
from __future__ import annotations

import math
import time

MAX_RPM, FIRST, SHIFT, BLINK = 8500, 6000, 8000, 8300
CYCLE_S = 48


class SyntheticCar:
    def __init__(self, proto, clock=time.monotonic):
        self.p = proto
        self.clock = clock
        # (seconds, flags) - one full cycle is CYCLE_S
        self.script = [(16, 0), (6, proto.FLAG_YELLOW), (6, proto.FLAG_BLUE),
                       (6, proto.FLAG_PIT_LIMITER), (6, proto.FLAG_ENGINE_WARN), (8, 0)]
        assert sum(d for d, _ in self.script) == CYCLE_S
        self.t0 = self.last = clock()
        self.rpm, self.gear, self.braking, self.fuel = 3500.0, 1, False, 62.0
        self.hold_limiter = 0.0

    def _flags(self, el: float) -> int:
        el %= CYCLE_S
        for dur, flags in self.script:
            if el < dur:
                return flags
            el -= dur
        return 0

    def read(self):
        """Advance the car to the current time and return a TelemetryData sample."""
        p = self.p
        now = self.clock()
        dt, self.last = now - self.last, now
        el = now - self.t0
        flags = self._flags(el)

        if flags & p.FLAG_PIT_LIMITER:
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
        if flags & p.FLAG_PIT_LIMITER:
            speed = 59.8
        if self.braking:
            flags |= p.FLAG_ABS if (el % 1.0) < 0.6 else 0
        elif self.gear <= 2 and (el % 0.7) < 0.25:
            flags |= p.FLAG_TC
        wave = math.sin(el / 6)
        tyres = (int(80 + 28 * wave), int(84 + 26 * wave), int(70 + 22 * wave), int(73 + 34 * wave))
        return p.TelemetryData(rpm=int(self.rpm), speed_kmh=speed, gear=self.gear,
                               throttle=0 if self.braking else 100,
                               brake=85 if self.braking else 0,
                               water_temp=int(88 + 6 * math.sin(el / 15)), fuel_l=self.fuel,
                               max_rpm=MAX_RPM, shift_rpm=SHIFT, flags=flags,
                               tyre_temps=tyres, first_rpm=FIRST, blink_rpm=BLINK)
