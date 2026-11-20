"""
Shared DDU wire protocol (CAN frames + UDP fallback packet).

THIS FILE IS DUPLICATED VERBATIM in pc_bridge/protocol.py and
ddu_core/comms/protocol.py, because the two halves run on different machines.
tests/test_protocol.py fails if the copies drift apart.

CAN (11-bit standard IDs, DLC 8, big-endian multi-byte fields)
  0x100  60 Hz  rpm u16 | speed*10 u16 | gear i8 | throttle u8 | brake u8 | water u8
  0x101  10 Hz  fuel*10 u16 | max_rpm u16 | shift_rpm u16 | flags u8 | counter u8
  0x102   5 Hz  FL u8 | FR u8 | RL u8 | RR u8 | first_light_rpm u16 | blink_rpm u16
                (bytes 4..7 were "reserved" in spec rev 1.0; they now carry the
                 shift-light window the Pi needs for its R calculation)

UDP (port 5005, little-endian, 26 bytes):
  magic 0x4444 u16, then every field above in the same order.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, replace
from typing import Optional

CAN_ID_PHYSICS = 0x100
CAN_ID_ENGINE = 0x101
CAN_ID_TYRES = 0x102
CAN_IDS = (CAN_ID_PHYSICS, CAN_ID_ENGINE, CAN_ID_TYRES)

UDP_PORT = 5005
UDP_MAGIC = 0x4444

FLAG_YELLOW = 1 << 0
FLAG_BLUE = 1 << 1
FLAG_PIT_LIMITER = 1 << 2
FLAG_ABS = 1 << 3
FLAG_TC = 1 << 4
FLAG_ENGINE_WARN = 1 << 5
FLAG_MASK = 0x3F

_PHYSICS = struct.Struct(">HHbBBB")
_ENGINE = struct.Struct(">HHHBB")
_TYRES = struct.Struct(">4BHH")
_UDP = struct.Struct("<HHHbBBBHHHBB4BHH")
UDP_SIZE = _UDP.size  # 26


@dataclass
class TelemetryData:
    rpm: int = 0
    speed_kmh: float = 0.0
    gear: int = 0                 # -1 = R, 0 = N, 1..n
    throttle: int = 0             # %
    brake: int = 0                # %
    water_temp: int = 0           # deg C, 0 = not available
    fuel_l: float = 0.0
    max_rpm: int = 0
    shift_rpm: int = 0
    flags: int = 0
    counter: int = 0
    tyre_temps: tuple = (0, 0, 0, 0)  # FL, FR, RL, RR deg C, 0 = not available
    first_rpm: int = 0            # first shift light on
    blink_rpm: int = 0            # full-bar flash threshold

    def has(self, flag: int) -> bool:
        return bool(self.flags & flag)

    def copy(self) -> "TelemetryData":
        return replace(self)


def _u8(v) -> int:
    return max(0, min(255, int(round(v))))


def _pct(v) -> int:
    return max(0, min(100, int(round(v))))


def _u16(v) -> int:
    return max(0, min(65535, int(round(v))))


def _i8(v) -> int:
    return max(-128, min(127, int(v)))


# ---------------------------------------------------------------- CAN
def encode_physics(t: TelemetryData) -> bytes:
    return _PHYSICS.pack(_u16(t.rpm), _u16(t.speed_kmh * 10), _i8(t.gear),
                         _pct(t.throttle), _pct(t.brake), _u8(t.water_temp))


def encode_engine(t: TelemetryData) -> bytes:
    return _ENGINE.pack(_u16(t.fuel_l * 10), _u16(t.max_rpm), _u16(t.shift_rpm),
                        t.flags & FLAG_MASK, t.counter & 0xFF)


def encode_tyres(t: TelemetryData) -> bytes:
    return _TYRES.pack(*(_u8(x) for x in t.tyre_temps),
                       _u16(t.first_rpm), _u16(t.blink_rpm))


ENCODERS = {CAN_ID_PHYSICS: encode_physics,
            CAN_ID_ENGINE: encode_engine,
            CAN_ID_TYRES: encode_tyres}


def decode_can(can_id: int, data: bytes, t: TelemetryData) -> bool:
    """Apply one frame to `t` in place. Returns False for unknown/malformed frames."""
    if len(data) != 8:
        return False
    if can_id == CAN_ID_PHYSICS:
        rpm, spd, gear, thr, brk, water = _PHYSICS.unpack(data)
        t.rpm, t.speed_kmh, t.gear = rpm, spd / 10.0, gear
        t.throttle, t.brake, t.water_temp = thr, brk, water
    elif can_id == CAN_ID_ENGINE:
        fuel, mx, sh, flags, ctr = _ENGINE.unpack(data)
        t.fuel_l, t.max_rpm, t.shift_rpm = fuel / 10.0, mx, sh
        t.flags, t.counter = flags & FLAG_MASK, ctr
    elif can_id == CAN_ID_TYRES:
        fl, fr, rl, rr, first, blink = _TYRES.unpack(data)
        t.tyre_temps, t.first_rpm, t.blink_rpm = (fl, fr, rl, rr), first, blink
    else:
        return False
    return True


# ---------------------------------------------------------------- UDP
def encode_udp(t: TelemetryData) -> bytes:
    return _UDP.pack(UDP_MAGIC, _u16(t.rpm), _u16(t.speed_kmh * 10), _i8(t.gear),
                     _pct(t.throttle), _pct(t.brake), _u8(t.water_temp),
                     _u16(t.fuel_l * 10), _u16(t.max_rpm), _u16(t.shift_rpm),
                     t.flags & FLAG_MASK, t.counter & 0xFF,
                     *(_u8(x) for x in t.tyre_temps),
                     _u16(t.first_rpm), _u16(t.blink_rpm))


def decode_udp(payload: bytes) -> Optional[TelemetryData]:
    if len(payload) != UDP_SIZE:
        return None
    f = _UDP.unpack(payload)
    if f[0] != UDP_MAGIC:
        return None
    return TelemetryData(rpm=f[1], speed_kmh=f[2] / 10.0, gear=f[3], throttle=f[4],
                         brake=f[5], water_temp=f[6], fuel_l=f[7] / 10.0, max_rpm=f[8],
                         shift_rpm=f[9], flags=f[10] & FLAG_MASK, counter=f[11],
                         tyre_temps=tuple(f[12:16]), first_rpm=f[16], blink_rpm=f[17])
