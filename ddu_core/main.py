"""DDU entry point / thread coordinator.

Threads: can-rx, udp-rx, arbiter, shift-lights; the renderer owns the main
thread (SDL requires it).

  sudo python3 main.py                 # production (kmsdrm, LEDs, CAN + UDP)
  python3 main.py --windowed --no-leds --led-preview    # desktop development
  python3 main.py --fullscreen         # full screen on top of the desktop
  python3 main.py --headless           # no display, logs status (LED/comms bring-up)
  python3 main.py --demo               # synthetic car on the Pi: no PC, CAN or UDP needed
"""
from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import threading
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config  # noqa: E402
from actuation.shift_lights import ShiftLightEngine, make_strip  # noqa: E402
from comms.arbiter import DEMO, TelemetryArbiter  # noqa: E402
from comms.can_receiver import CanReceiver  # noqa: E402
from comms.telemetry_model import TelemetryChannel  # noqa: E402
from comms.udp_receiver import UdpReceiver  # noqa: E402

log = logging.getLogger("ddu")


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Sim racing DDU")
    ap.add_argument("--windowed", action="store_true", help="desktop window instead of kmsdrm")
    ap.add_argument("--fullscreen", action="store_true",
                    help="fill the screen on top of the desktop (Esc/Q quits)")
    ap.add_argument("--headless", action="store_true", help="no display at all")
    ap.add_argument("--no-leds", action="store_true")
    ap.add_argument("--led-preview", action="store_true", help="draw LED bar above the dash")
    ap.add_argument("--no-can", action="store_true", help="UDP only")
    ap.add_argument("--demo", action="store_true",
                    help="drive the dash with a synthetic car on the Pi (no PC, CAN or UDP)")
    ap.add_argument("--can-iface", default=config.CAN_INTERFACE)
    ap.add_argument("--udp-port", type=int, default=config.UDP_PORT)
    ap.add_argument("-v", "--verbose", action="store_true")
    return ap.parse_args(argv)


def _log_status(arbiter, can_ch, udp_ch, leds) -> None:
    s = arbiter.snapshot()
    d = s.data
    log.info("%s %s | rpm %s gear %s | CAN %.0f/s %s %.0f/s | LED %.0f Hz",
             s.source, "STALE" if s.stale else "live",
             d.rpm if d else "-", d.gear if d else "-",
             can_ch.rate(), udp_ch.name, udp_ch.rate(), leds.rate)


DISPLAY_RETRY_S = 10.0


def run_display(args, arbiter, leds, strip, stop, can_ch, udp_ch) -> None:
    """Run the renderer. If the display cannot be opened, keep the rest of the
    DDU (comms + shift lights) alive and retry, instead of crashing the whole
    service into a systemd restart loop."""
    from ui.renderer import Renderer
    warned = False
    while not stop.is_set():
        try:
            renderer = Renderer(arbiter, leds, strip, windowed=args.windowed,
                                fullscreen=args.fullscreen,
                                led_preview=args.led_preview)
        except Exception as e:  # noqa: BLE001 - pygame.error, OSError, ...
            if not warned:
                log.error("Display unavailable (%s). Shift lights and comms keep running; "
                          "retrying every %.0f s. Run tools/display_check.sh on the Pi "
                          "to find out why.", e, DISPLAY_RETRY_S)
                warned = True
            try:
                import pygame
                pygame.display.quit()
            except Exception:  # noqa: BLE001
                pass
            if not stop.wait(DISPLAY_RETRY_S):
                _log_status(arbiter, can_ch, udp_ch, leds)
            continue
        if warned:
            log.info("Display came up.")
        renderer.run(stop)
        return


def main(argv=None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())

    can_ch = TelemetryChannel("CAN", config.CAN_STREAK_GAP_S)
    threads = []
    if args.demo:
        from comms.demo_source import DemoSource
        udp_ch = TelemetryChannel("DEMO", config.CAN_STREAK_GAP_S)
        threads.append(DemoSource(udp_ch, stop))
        arbiter = TelemetryArbiter(can_ch, udp_ch, stop, can_enabled=False, fallback_name=DEMO)
    else:
        udp_ch = TelemetryChannel("UDP", config.CAN_STREAK_GAP_S)
        if not args.no_can:
            threads.append(CanReceiver(args.can_iface, can_ch, stop))
        threads.append(UdpReceiver(config.UDP_BIND, args.udp_port, udp_ch, stop))
        arbiter = TelemetryArbiter(can_ch, udp_ch, stop, can_enabled=not args.no_can)
    threads.append(arbiter)
    strip = make_strip(not args.no_leds)
    leds = ShiftLightEngine(arbiter, strip, stop)
    threads.append(leds)
    for th in threads:
        th.start()
    if args.demo:
        log.info("DDU running in DEMO mode (synthetic car, no CAN/UDP, LEDs=%s)",
                 type(strip).__name__)
    else:
        log.info("DDU running (CAN=%s, UDP port %d, LEDs=%s)",
                 "off" if args.no_can else args.can_iface, args.udp_port, type(strip).__name__)

    try:
        if args.headless:
            while not stop.wait(2.0):
                _log_status(arbiter, can_ch, udp_ch, leds)
        else:
            run_display(args, arbiter, leds, strip, stop, can_ch, udp_ch)
    finally:
        stop.set()
        for th in threads:
            th.join(timeout=1.0)
        try:
            strip.clear()
        except Exception:  # noqa: BLE001 - never let LED cleanup mask the real exit reason
            pass
        log.info("DDU stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
