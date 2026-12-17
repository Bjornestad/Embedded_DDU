"""System diagnostics: link state, bus errors, frame rates, CPU temperature."""
from __future__ import annotations

import time

import pygame

from ui.drawing import AMBER, BG, DIM, FG, GREEN, RED


def cpu_temp():
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            return int(f.read()) / 1000.0
    except OSError:
        return None


class DiagScreen:
    name = "diag"

    def __init__(self, text, arbiter, led_engine, fps_getter):
        self.text, self.arb, self.leds, self.fps = text, arbiter, led_engine, fps_getter
        self.t_start = time.monotonic()
        self._temp, self._temp_t = None, 0.0

    def _rows(self, snap, now):
        can, udp = self.arb.can, self.arb.udp
        if now - self._temp_t > 2.0:
            self._temp, self._temp_t = cpu_temp(), now
        up = int(now - self.t_start)

        def age(ch):
            a = ch.age(now)
            return "never" if a == float("inf") else f"{a * 1000:.0f} ms"
        return [
            ("Active source", snap.source, GREEN if not snap.stale else RED),
            ("Failovers", str(self.arb.switches), FG),
            ("CAN socket", "open" if can.connected else "down", GREEN if can.connected else RED),
            ("CAN frames/s", f"{can.rate(now):.0f}", FG),
            ("CAN last frame", age(can), FG),
            ("CAN bus errors", str(can.bus_errors), AMBER if can.bus_errors else FG),
            ("CAN lost 0x101", str(can.dropped), AMBER if can.dropped else FG),
            (f"{udp.name} packets/s", f"{udp.rate(now):.0f}", FG),
            (f"{udp.name} last packet", age(udp), FG),
            (f"{udp.name} lost / bad", f"{udp.dropped} / {udp.rejected}", FG),
            ("Render FPS", f"{self.fps():.1f}", FG),
            ("LED loop Hz", "FAILED" if self.leds and self.leds.failed
             else f"{self.leds.rate:.0f}" if self.leds else "off",
             RED if self.leds and self.leds.failed else FG),
            ("CPU temp", f"{self._temp:.1f} C" if self._temp else "n/a",
             RED if (self._temp or 0) > 75 else FG),
            ("Uptime", f"{up // 3600:d}:{up // 60 % 60:02d}:{up % 60:02d}", FG),
        ]

    def draw(self, surf: pygame.Surface, snap, now: float) -> None:
        surf.fill(BG)
        self.text.blit(surf, "DIAGNOSTICS", 28, FG, (24, 16), "topleft")
        self.text.blit(surf, "tap to return", 16, DIM, (surf.get_width() - 24, 24), "topright")
        rows = self._rows(snap, now)
        col_w, y0, lh = 390, 66, 29
        per_col = (len(rows) + 1) // 2
        for i, (k, v, c) in enumerate(rows):
            x = 24 + (i // per_col) * col_w
            y = y0 + (i % per_col) * lh
            self.text.blit(surf, k, 20, DIM, (x, y), "topleft")
            self.text.blit(surf, v, 20, c, (x + col_w - 40, y), "topright")
