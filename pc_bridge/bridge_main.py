"""
Host Telemetry Bridge - reads AC / iRacing and transmits to the DDU at 60 Hz.

Examples
  python bridge_main.py                         # auto-detect sim, CAN + UDP broadcast
  python bridge_main.py --udp-target 192.168.1.50
  python bridge_main.py --source synthetic      # bench test, no sim needed
  python bridge_main.py --no-can                # UDP only
  python bridge_main.py --can-interface slcan --can-channel COM5   # slcan firmware
"""
from __future__ import annotations

import argparse
import logging
import signal
import sys
import time

from protocol import CAN_ID_ENGINE, CAN_ID_PHYSICS, CAN_ID_TYRES, UDP_PORT
from providers.ac_provider import AssettoCorsaProvider
from providers.iracing_provider import IRacingProvider
from providers.sim_provider import SyntheticProvider
from transports import CanTransport, UdpTransport

log = logging.getLogger("bridge")

ENGINE_DIV = 6    # 60 Hz / 6  = 10 Hz
TYRES_DIV = 12    # 60 Hz / 12 = 5 Hz


def make_providers(source: str):
    if source == "synthetic":
        return [SyntheticProvider()]
    if source == "ac":
        return [AssettoCorsaProvider()]
    if source == "iracing":
        return [IRacingProvider()]
    return [IRacingProvider(), AssettoCorsaProvider()]   # auto


def high_res_timer(enable: bool) -> None:
    """Windows' default 15.6 ms timer tick makes a 60 Hz loop jittery."""
    if sys.platform == "win32":
        import ctypes
        winmm = ctypes.WinDLL("winmm")
        (winmm.timeBeginPeriod if enable else winmm.timeEndPeriod)(1)


def run(args) -> None:
    providers = make_providers(args.source)
    can_tx = None if args.no_can else CanTransport(args.can_interface, args.can_channel, args.bitrate)
    udp_tx = None if args.no_udp else UdpTransport(args.udp_target, args.udp_port)
    stop = False

    def _stop(*_):
        nonlocal stop
        stop = True
    signal.signal(signal.SIGINT, _stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _stop)

    active = None
    next_probe = 0.0
    period = 1.0 / args.rate
    tick = counter = 0
    next_t = time.perf_counter()
    stat_t, stat_ticks = time.monotonic(), 0
    high_res_timer(True)
    log.info("Bridge started (source=%s, CAN=%s, UDP=%s)", args.source,
             "off" if can_tx is None else f"{args.can_interface}:{args.can_channel}",
             "off" if udp_tx is None else f"{args.udp_target}:{args.udp_port}")
    try:
        while not stop:
            now = time.monotonic()
            if active is None and now >= next_probe:
                next_probe = now + 1.0
                active = next((p for p in providers if p.connect()), None)
                if active:
                    log.info("Connected to %s", active.name)

            t = active.read() if active else None
            if active and t is None:
                log.info("%s went offline - waiting for a simulator", active.name)
                active = None

            if t is not None:
                if tick % ENGINE_DIV == 0:
                    counter = (counter + 1) & 0xFF
                t.counter = counter
                if can_tx:
                    # 0x101 and 0x102 go out on different ticks, so at most two
                    # frames arrive back to back: the MCP2515 only buffers two.
                    can_tx.send(CAN_ID_PHYSICS, t)
                    if tick % ENGINE_DIV == ENGINE_DIV // 2:
                        can_tx.send(CAN_ID_ENGINE, t)
                    if tick % TYRES_DIV == 1:
                        can_tx.send(CAN_ID_TYRES, t)
                    can_tx.drain()
                if udp_tx:
                    udp_tx.send(t)
                tick += 1
                stat_ticks += 1

            if now - stat_t >= args.status_every:
                hz = stat_ticks / (now - stat_t)
                log.info("%-13s %5.1f Hz | CAN sent %d on-bus %s err %d | UDP sent %d err %d%s",
                         active.name if active else "waiting", hz,
                         can_tx.sent if can_tx else 0,
                         can_tx.confirmed if can_tx and args.can_interface == "gs_usb" else "-",
                         can_tx.errors if can_tx else 0,
                         udp_tx.sent if udp_tx else 0, udp_tx.errors if udp_tx else 0,
                         f" | rpm {t.rpm} gear {t.gear}" if t else "")
                stat_t, stat_ticks = now, 0

            next_t += period
            delay = next_t - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            elif delay < -0.1:          # fell far behind (e.g. laptop sleep): resync
                next_t = time.perf_counter()
    finally:
        high_res_timer(False)
        for p in providers:
            p.close()
        if can_tx:
            can_tx.close()
        if udp_tx:
            udp_tx.close()
        log.info("Bridge stopped")


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Sim racing DDU telemetry bridge")
    ap.add_argument("--source", choices=["auto", "ac", "iracing", "synthetic"], default="auto")
    ap.add_argument("--rate", type=float, default=60.0, help="physics frame rate (Hz)")
    ap.add_argument("--can-interface", default="gs_usb",
                    help="python-can interface: gs_usb, candle, slcan, socketcan, ...")
    ap.add_argument("--can-channel", default="0", help="device index / COM port / can0")
    ap.add_argument("--bitrate", type=int, default=500_000)
    ap.add_argument("--no-can", action="store_true")
    ap.add_argument("--udp-target", default="<broadcast>", help="Pi IP or <broadcast>")
    ap.add_argument("--udp-port", type=int, default=UDP_PORT)
    ap.add_argument("--no-udp", action="store_true")
    ap.add_argument("--status-every", type=float, default=5.0, help="status log period (s)")
    ap.add_argument("-v", "--verbose", action="store_true")
    return ap.parse_args(argv)


if __name__ == "__main__":
    a = parse_args()
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    run(a)
