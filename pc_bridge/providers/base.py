from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

from protocol import TelemetryData


class Provider(ABC):
    """A telemetry source on the host PC."""

    name = "base"

    @abstractmethod
    def connect(self) -> bool:
        """Try to attach to the simulator. Cheap; called ~1x/s while waiting."""

    @abstractmethod
    def read(self) -> Optional[TelemetryData]:
        """Latest sample, or None if the sim is not (or no longer) live."""

    def close(self) -> None:
        pass


def default_window(max_rpm: int, first_frac=0.75, shift_frac=0.92, blink_frac=0.97):
    """Shift-light window for sims/cars that do not publish one."""
    return (int(max_rpm * first_frac), int(max_rpm * shift_frac), int(max_rpm * blink_frac))
