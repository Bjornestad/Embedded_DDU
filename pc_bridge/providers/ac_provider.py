"""Assetto Corsa shared-memory provider (Windows only).

Struct layouts follow the AC shared memory documentation (sim_info.py).
wchar_t strings are declared as c_uint16 arrays so the layout is identical on
every platform (Windows wchar_t is 2 bytes) - this also lets the unit tests
check struct sizes on Linux.

Notes:
  * AC encodes gear as 0 = R, 1 = N, 2 = 1st  ->  converted to -1/0/1.
  * Original AC does not publish water temperature -> sent as 0 ("n/a").
  * AC has no shift-light data -> window derived from maxRpm (see base.py).
  * ABS/TC lights use physics.absInAction / tcInAction (is it intervening now).
    physics.abs / physics.tc are only the aid settings and stay non-zero.
"""
from __future__ import annotations

import ctypes
import mmap
import sys
import time
from ctypes import c_float, c_int, c_uint16
from typing import Optional

from protocol import (FLAG_ABS, FLAG_BLUE, FLAG_PIT_LIMITER, FLAG_TC, FLAG_YELLOW,
                      TelemetryData)
from .base import Provider, default_window

AC_OFF = 0
AC_FLAG_BLUE, AC_FLAG_YELLOW = 1, 2


class SPageFilePhysics(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("packetId", c_int), ("gas", c_float), ("brake", c_float), ("fuel", c_float),
        ("gear", c_int), ("rpms", c_int), ("steerAngle", c_float), ("speedKmh", c_float),
        ("velocity", c_float * 3), ("accG", c_float * 3), ("wheelSlip", c_float * 4),
        ("wheelLoad", c_float * 4), ("wheelsPressure", c_float * 4),
        ("wheelAngularSpeed", c_float * 4), ("tyreWear", c_float * 4),
        ("tyreDirtyLevel", c_float * 4), ("tyreCoreTemperature", c_float * 4),
        ("camberRAD", c_float * 4), ("suspensionTravel", c_float * 4),
        ("drs", c_float), ("tc", c_float), ("heading", c_float), ("pitch", c_float),
        ("roll", c_float), ("cgHeight", c_float), ("carDamage", c_float * 5),
        ("numberOfTyresOut", c_int), ("pitLimiterOn", c_int), ("abs", c_float),
    ]


class SPageFilePhysicsExt(SPageFilePhysics):
    """Physics page up to tcInAction / absInAction (AC 1.x, later versions).

    `tc` and `abs` in the base struct are the driver's aid SETTINGS (0..1),
    not activity, so they are non-zero whenever the aid is switched on. The
    "is it intervening right now" flags only exist further into the page.
    """
    _pack_ = 4
    _fields_ = [
        ("kersCharge", c_float), ("kersInput", c_float), ("autoShifterOn", c_int),
        ("rideHeight", c_float * 2), ("turboBoost", c_float), ("ballast", c_float),
        ("airDensity", c_float), ("airTemp", c_float), ("roadTemp", c_float),
        ("localAngularVel", c_float * 3), ("finalFF", c_float), ("performanceMeter", c_float),
        ("engineBrake", c_int), ("ersRecoveryLevel", c_int), ("ersPowerLevel", c_int),
        ("ersHeatCharging", c_int), ("ersIsCharging", c_int), ("kersCurrentKJ", c_float),
        ("drsAvailable", c_int), ("drsEnabled", c_int), ("brakeTemp", c_float * 4),
        ("clutch", c_float), ("tyreTempI", c_float * 4), ("tyreTempM", c_float * 4),
        ("tyreTempO", c_float * 4), ("isAIControlled", c_int),
        ("tyreContactPoint", c_float * 12), ("tyreContactNormal", c_float * 12),
        ("tyreContactHeading", c_float * 12), ("brakeBias", c_float),
        ("localVelocity", c_float * 3), ("P2PActivations", c_int), ("P2PStatus", c_int),
        ("currentMaxRpm", c_int), ("mz", c_float * 4), ("fx", c_float * 4),
        ("fy", c_float * 4), ("slipRatio", c_float * 4), ("slipAngle", c_float * 4),
        ("tcInAction", c_int), ("absInAction", c_int),
    ]


class SPageFileGraphic(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("packetId", c_int), ("status", c_int), ("session", c_int),
        ("currentTime", c_uint16 * 15), ("lastTime", c_uint16 * 15),
        ("bestTime", c_uint16 * 15), ("split", c_uint16 * 15),
        ("completedLaps", c_int), ("position", c_int), ("iCurrentTime", c_int),
        ("iLastTime", c_int), ("iBestTime", c_int), ("sessionTimeLeft", c_float),
        ("distanceTraveled", c_float), ("isInPit", c_int), ("currentSectorIndex", c_int),
        ("lastSectorTime", c_int), ("numberOfLaps", c_int),
        ("tyreCompound", c_uint16 * 33), ("replayTimeMultiplier", c_float),
        ("normalizedCarPosition", c_float), ("carCoordinates", c_float * 3),
        ("penaltyTime", c_float), ("flag", c_int), ("idealLineOn", c_int),
    ]


class SPageFileStatic(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("smVersion", c_uint16 * 15), ("acVersion", c_uint16 * 15),
        ("numberOfSessions", c_int), ("numCars", c_int), ("carModel", c_uint16 * 33),
        ("track", c_uint16 * 33), ("playerName", c_uint16 * 33),
        ("playerSurname", c_uint16 * 33), ("playerNick", c_uint16 * 33),
        ("sectorCount", c_int), ("maxTorque", c_float), ("maxPower", c_float),
        ("maxRpm", c_int), ("maxFuel", c_float),
    ]


def _wstr(arr) -> str:
    return "".join(chr(c) for c in arr if c).strip()


class AssettoCorsaProvider(Provider):
    name = "assetto_corsa"

    def __init__(self):
        self._maps = None
        self._physics_cls = SPageFilePhysicsExt
        self._static: Optional[SPageFileStatic] = None
        self._static_t = 0.0

    def _open(self):
        # Opening by tag name attaches to AC's mapping (or creates an empty one
        # that AC will reuse when it starts) - liveness is judged by `status`.
        # Older AC versions publish a shorter physics page; mapping more than
        # exists fails, so fall back to the base struct (no ABS/TC activity).
        try:
            physics = mmap.mmap(-1, ctypes.sizeof(SPageFilePhysicsExt), "Local\\acpmf_physics")
            self._physics_cls = SPageFilePhysicsExt
        except OSError:
            physics = mmap.mmap(-1, ctypes.sizeof(SPageFilePhysics), "Local\\acpmf_physics")
            self._physics_cls = SPageFilePhysics
        return {
            "physics": physics,
            "graphics": mmap.mmap(-1, ctypes.sizeof(SPageFileGraphic), "Local\\acpmf_graphics"),
            "static": mmap.mmap(-1, ctypes.sizeof(SPageFileStatic), "Local\\acpmf_static"),
        }

    def connect(self) -> bool:
        if sys.platform != "win32":
            return False
        if self._maps is None:
            try:
                self._maps = self._open()
            except OSError:
                return False
        g = SPageFileGraphic.from_buffer_copy(self._maps["graphics"])
        s = SPageFileStatic.from_buffer_copy(self._maps["static"])
        return g.status != AC_OFF and s.maxRpm > 0

    def read(self) -> Optional[TelemetryData]:
        if self._maps is None:
            return None
        g = SPageFileGraphic.from_buffer_copy(self._maps["graphics"])
        if g.status == AC_OFF:
            return None
        p = self._physics_cls.from_buffer_copy(self._maps["physics"])
        now = time.monotonic()
        if self._static is None or now - self._static_t > 2.0:   # car can change
            self._static = SPageFileStatic.from_buffer_copy(self._maps["static"])
            self._static_t = now
        max_rpm = self._static.maxRpm or 8000
        first, shift, blink = default_window(max_rpm)

        flags = 0
        if g.flag == AC_FLAG_YELLOW:
            flags |= FLAG_YELLOW
        if g.flag == AC_FLAG_BLUE:
            flags |= FLAG_BLUE
        if p.pitLimiterOn:
            flags |= FLAG_PIT_LIMITER
        if getattr(p, "absInAction", 0):     # ABS intervening right now
            flags |= FLAG_ABS
        if getattr(p, "tcInAction", 0):      # TC cutting power right now
            flags |= FLAG_TC

        return TelemetryData(
            rpm=max(0, p.rpms), speed_kmh=max(0.0, p.speedKmh), gear=p.gear - 1,
            throttle=p.gas * 100, brake=p.brake * 100, water_temp=0,
            fuel_l=max(0.0, p.fuel), max_rpm=max_rpm, shift_rpm=shift, flags=flags,
            tyre_temps=tuple(p.tyreCoreTemperature), first_rpm=first, blink_rpm=blink)

    def close(self) -> None:
        if self._maps:
            for m in self._maps.values():
                m.close()
        self._maps = None
