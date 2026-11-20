"""Normalized telemetry model + per-source channel.

Concurrency model (no locks on the hot path):
  * Each receiver thread owns a private, mutable TelemetryData (`work`).
  * After applying a frame it publishes an immutable *copy* by rebinding
    `channel.latest`. Rebinding an attribute is atomic in CPython, so readers
    (arbiter, LED engine, renderer) always see a complete, consistent sample
    and never block the receiver - a single-slot "latest value" buffer, which
    is all a dashboard needs (old samples are worthless).
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Optional

from comms.protocol import TelemetryData  # re-exported

__all__ = ["TelemetryData", "TelemetryChannel", "Snapshot"]


class TelemetryChannel:
    def __init__(self, name: str, streak_gap: float, clock=time.monotonic):
        self.name = name
        self.clock = clock
        self.streak_gap = streak_gap
        self.work = TelemetryData()
        self.latest: Optional[TelemetryData] = None
        self.last_rx = 0.0
        self.streak_start = 0.0
        self.frames = 0
        self.bus_errors = 0
        self.dropped = 0
        self.rejected = 0
        self.connected = False
        self._last_counter = None
        self._rate = 0.0
        self._rate_n = 0
        self._rate_t0 = clock()

    def publish(self, now: Optional[float] = None) -> None:
        now = self.clock() if now is None else now
        if not self.last_rx or now - self.last_rx > self.streak_gap:
            self.streak_start = now
        self.last_rx = now
        self.frames += 1
        self._rate_n += 1
        if now - self._rate_t0 >= 1.0:
            self._rate = self._rate_n / (now - self._rate_t0)
            self._rate_n, self._rate_t0 = 0, now
        self.latest = self.work.copy()

    def note_counter(self, counter: int) -> None:
        """Track the rolling counter in 0x101 to count lost frames."""
        if self._last_counter is not None:
            missing = (counter - self._last_counter - 1) & 0xFF
            if 0 < missing < 128:        # ignore restarts of the bridge
                self.dropped += missing
        self._last_counter = counter

    def age(self, now: Optional[float] = None) -> float:
        now = self.clock() if now is None else now
        return now - self.last_rx if self.last_rx else math.inf

    def healthy_for(self, now: Optional[float] = None) -> float:
        """Seconds of uninterrupted reception (0 if currently silent)."""
        now = self.clock() if now is None else now
        if self.age(now) > self.streak_gap:
            return 0.0
        return now - self.streak_start

    def rate(self, now: Optional[float] = None) -> float:
        return self._rate if self.age(now) < 1.5 else 0.0


@dataclass(frozen=True)
class Snapshot:
    data: Optional[TelemetryData]
    source: str
    age: float
    stale: bool
