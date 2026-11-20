"""iRacing provider via pyirsdk (`pip install pyirsdk`, import name `irsdk`).

Notes:
  * Pit limiter lives in EngineWarnings, not SessionFlags.
  * iRacing only updates the tyre temperature channels (xxtempCM) while the
    car is in the pit box, so the tyre matrix will mostly show stale values
    on track - this is a sim limitation, not a bug.
  * TC activity is not exposed by iRacing; the TC bit stays 0.
"""
from __future__ import annotations

import time
from typing import Optional

from protocol import (FLAG_ABS, FLAG_BLUE, FLAG_ENGINE_WARN, FLAG_PIT_LIMITER,
                      FLAG_YELLOW, TelemetryData)
from .base import Provider, default_window

try:
    import irsdk
except ImportError:  # allows the bridge to run (other sources) without pyirsdk
    irsdk = None

# irsdk.Flags / irsdk.EngineWarnings values (hard-coded to avoid version drift)
SF_YELLOW, SF_BLUE, SF_YELLOW_WAVING = 0x0008, 0x0020, 0x0100
SF_CAUTION, SF_CAUTION_WAVING = 0x4000, 0x8000
EW_WATER, EW_FUEL_P, EW_OIL_P, EW_PIT_LIMITER, EW_OIL_T = 0x01, 0x02, 0x04, 0x10, 0x40


class IRacingProvider(Provider):
    name = "iracing"

    def __init__(self):
        self.ir = irsdk.IRSDK() if irsdk else None
        self._window = None
        self._window_t = 0.0

    def connect(self) -> bool:
        if self.ir is None:
            return False
        if self.ir.is_initialized and self.ir.is_connected:
            return True
        if self.ir.is_initialized:
            self.ir.shutdown()
        return bool(self.ir.startup()) and self.ir.is_initialized and self.ir.is_connected

    def _get(self, key, default=0):
        v = self.ir[key]
        return default if v is None else v

    def _shift_window(self):
        now = time.monotonic()
        if self._window is None or now - self._window_t > 2.0:   # YAML parse is slow
            info = self.ir["DriverInfo"] or {}
            red = int(info.get("DriverCarRedLine") or 8000)
            first = int(info.get("DriverCarSLFirstRPM") or 0)
            shift = int(info.get("DriverCarSLShiftRPM") or 0)
            blink = int(info.get("DriverCarSLBlinkRPM") or 0)
            if not (first and shift and blink and first < blink):
                first, shift, blink = default_window(red)
            self._window, self._window_t = (red, first, shift, blink), now
        return self._window

    def read(self) -> Optional[TelemetryData]:
        if not (self.ir and self.ir.is_initialized and self.ir.is_connected):
            return None
        self.ir.freeze_var_buffer_latest()
        try:
            red, first, shift, blink = self._shift_window()
            sf = int(self._get("SessionFlags"))
            ew = int(self._get("EngineWarnings"))
            flags = 0
            if sf & (SF_YELLOW | SF_YELLOW_WAVING | SF_CAUTION | SF_CAUTION_WAVING):
                flags |= FLAG_YELLOW
            if sf & SF_BLUE:
                flags |= FLAG_BLUE
            if ew & EW_PIT_LIMITER:
                flags |= FLAG_PIT_LIMITER
            if ew & (EW_WATER | EW_FUEL_P | EW_OIL_P | EW_OIL_T):
                flags |= FLAG_ENGINE_WARN
            if self._get("BrakeABSactive", False):
                flags |= FLAG_ABS
            tyres = tuple(self._get(k) for k in ("LFtempCM", "RFtempCM", "LRtempCM", "RRtempCM"))
            return TelemetryData(
                rpm=self._get("RPM"), speed_kmh=self._get("Speed") * 3.6,
                gear=int(self._get("Gear")), throttle=self._get("Throttle") * 100,
                brake=self._get("Brake") * 100, water_temp=self._get("WaterTemp"),
                fuel_l=self._get("FuelLevel"), max_rpm=red, shift_rpm=shift,
                flags=flags, tyre_temps=tyres, first_rpm=first, blink_rpm=blink)
        finally:
            self.ir.unfreeze_var_buffer_latest()

    def close(self) -> None:
        if self.ir and self.ir.is_initialized:
            self.ir.shutdown()
