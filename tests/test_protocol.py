import ctypes
import filecmp
import os

import protocol as bridge_proto
from comms import protocol as p
from conftest import ROOT


def test_protocol_copies_identical():
    assert filecmp.cmp(os.path.join(ROOT, "pc_bridge/protocol.py"),
                       os.path.join(ROOT, "ddu_core/comms/protocol.py"), shallow=False)


def test_synthetic_copies_identical():
    assert filecmp.cmp(os.path.join(ROOT, "pc_bridge/synthetic.py"),
                       os.path.join(ROOT, "ddu_core/comms/synthetic.py"), shallow=False)


def sample():
    return p.TelemetryData(rpm=7234, speed_kmh=251.3, gear=-1, throttle=87, brake=12,
                           water_temp=94, fuel_l=45.5, max_rpm=8500, shift_rpm=8000,
                           flags=p.FLAG_YELLOW | p.FLAG_ABS, counter=200,
                           tyre_temps=(81, 82, 77, 102), first_rpm=6000, blink_rpm=8300)


def test_can_roundtrip():
    src, dst = sample(), p.TelemetryData()
    for cid, enc in p.ENCODERS.items():
        data = enc(src)
        assert len(data) == 8
        assert p.decode_can(cid, data, dst)
    assert dst == src


def test_spec_reference_frame():
    t = p.TelemetryData()
    assert p.decode_can(0x100, bytes.fromhex("177009C40364005A"), t)
    assert (t.rpm, t.speed_kmh, t.gear, t.throttle, t.brake, t.water_temp) == (6000, 250.0, 3, 100, 0, 90)


def test_udp_roundtrip_and_validation():
    pkt = p.encode_udp(sample())
    assert len(pkt) == p.UDP_SIZE == 26
    assert pkt[:2] == b"DD"
    assert p.decode_udp(pkt) == sample()
    assert p.decode_udp(b"\x00" * 26) is None       # bad magic
    assert p.decode_udp(pkt[:-1]) is None            # bad length


def test_clamping():
    t = p.TelemetryData(rpm=99999, speed_kmh=-5, throttle=140, water_temp=300, fuel_l=1e9)
    d = p.TelemetryData()
    p.decode_can(0x100, p.encode_physics(t), d)
    p.decode_can(0x101, p.encode_engine(t), d)
    assert (d.rpm, d.speed_kmh, d.throttle, d.water_temp, d.fuel_l) == (65535, 0, 100, 255, 6553.5)


def test_unknown_frame_rejected():
    assert not p.decode_can(0x200, bytes(8), p.TelemetryData())
    assert not p.decode_can(0x100, bytes(7), p.TelemetryData())


def test_ac_struct_layouts():
    from providers.ac_provider import SPageFileGraphic, SPageFilePhysics, SPageFileStatic
    # offsets from the AC shared-memory documentation
    assert SPageFilePhysics.gear.offset == 16 and SPageFilePhysics.speedKmh.offset == 28
    assert SPageFilePhysics.pitLimiterOn.offset == 248
    assert SPageFileGraphic.flag.offset == 268
    assert SPageFileStatic.maxRpm.offset == 412
    assert ctypes.sizeof(SPageFileStatic) == 420


def test_ac_in_action_flag_offsets():
    from providers.ac_provider import SPageFilePhysics, SPageFilePhysicsExt
    assert ctypes.sizeof(SPageFilePhysics) == 256          # ends right after `abs`
    assert SPageFilePhysicsExt.isAIControlled.offset == 416
    assert SPageFilePhysicsExt.brakeBias.offset == 564
    assert SPageFilePhysicsExt.tcInAction.offset == 672
    assert SPageFilePhysicsExt.absInAction.offset == 676


def test_ac_flags_use_activity_not_settings():
    from protocol import FLAG_ABS, FLAG_TC
    from providers import ac_provider as ac

    class Page(bytearray):
        def close(self):
            pass

    def page(cls, **fields):
        obj = cls()
        for k, v in fields.items():
            setattr(obj, k, v)
        return Page(bytes(obj))

    prov = ac.AssettoCorsaProvider()
    graphics = page(ac.SPageFileGraphic, status=2)
    static = page(ac.SPageFileStatic, maxRpm=9000)
    # aids switched on (settings > 0) but not intervening
    prov._maps = {"physics": page(ac.SPageFilePhysicsExt, abs=0.6, tc=0.4, rpms=900, gear=1),
                  "graphics": graphics, "static": static}
    assert prov.read().flags & (FLAG_ABS | FLAG_TC) == 0
    # now actually intervening
    prov._maps["physics"] = page(ac.SPageFilePhysicsExt, abs=0.6, tc=0.4, absInAction=1, tcInAction=1)
    assert prov.read().flags & (FLAG_ABS | FLAG_TC) == FLAG_ABS | FLAG_TC
