"""Demo mode: run the synthetic car on the Pi itself (main.py --demo).

Feeds the dash and shift lights at 60 Hz with no PC, CAN or UDP, so the DDU
can be shown on its own. It publishes into a TelemetryChannel exactly like
the CAN and UDP receivers, so the arbiter, LED engine and renderer run
unchanged.
"""
from __future__ import annotations

import threading
import time

from comms import protocol
from comms.synthetic import SyntheticCar
from comms.telemetry_model import TelemetryChannel

RATE_HZ = 60
ENGINE_DIV = 6    # rolling counter advances at 10 Hz, as it does from the bridge


class DemoSource(threading.Thread):
    def __init__(self, channel: TelemetryChannel, stop: threading.Event, rate_hz: float = RATE_HZ):
        super().__init__(name="demo", daemon=True)
        self.ch, self.stop = channel, stop
        self.period = 1.0 / rate_hz
        self.car = SyntheticCar(protocol)

    def run(self) -> None:
        self.ch.connected = True
        tick = counter = 0
        next_t = time.monotonic()
        while not self.stop.is_set():
            if tick % ENGINE_DIV == 0:
                counter = (counter + 1) & 0xFF
            t = self.car.read()
            t.counter = counter
            self.ch.work = t
            self.ch.publish(time.monotonic())
            tick += 1
            next_t += self.period
            delay = next_t - time.monotonic()
            if delay > 0:
                self.stop.wait(delay)
            else:
                next_t = time.monotonic()
        self.ch.connected = False
