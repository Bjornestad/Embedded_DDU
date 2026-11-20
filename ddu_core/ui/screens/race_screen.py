"""Main race dash, 800x480.

  +--------------------------- curved RPM bar (40 px) ---------------------------+
  | CAN                              6250 RPM                                     |
  | +-- left block --+                                         +-- right block --+|
  | |  245           |                  ####                   | WATER  88 C     ||
  | |  KM/H          |                  #  #                   | +----+ +----+   ||
  | |  FUEL 45.5 L   |                    ##  (gear @ 400,260) | | FL | | FR |   ||
  | |  [=======   ]  |                   ##                    | | RL | | RR |   ||
  | +----------------+             [ABS] [TC]                  +-----------------+|
  |=================== alert banner (bottom 100 px, when active) ================|
"""
from __future__ import annotations

import pygame

import config
from comms.protocol import (FLAG_ABS, FLAG_BLUE, FLAG_ENGINE_WARN, FLAG_PIT_LIMITER,
                            FLAG_TC, FLAG_YELLOW, TelemetryData)
from ui.drawing import (AMBER, BG, BLACK, BLUE, CYAN, DIM, FAINT, FG, GREEN, PANEL,
                        PANEL_EDGE, RED, WHITE, dim, flash_on)

W, H = config.DISPLAY_W, config.DISPLAY_H
EMPTY = TelemetryData()

N_SEG = 40
BAR_H = 40
BAR_SAG = 18          # px the bar ends drop relative to the centre (the "curve")
LEFT = pygame.Rect(14, 92, 238, 278)
RIGHT = pygame.Rect(W - 14 - 238, 92, 238, 278)
BANNER = pygame.Rect(0, H - 100, W, 100)
GEAR_CENTER = (400, 260)
GEAR_SIZE = 210       # px font size; DejaVu Bold cap height ~ 150 px (> 140 pt spec)


def _bar_top(x: float) -> float:
    u = (x - W / 2) / (W / 2)
    return 6 + BAR_SAG * u * u


def tyre_colour(c: int):
    if c <= 0:
        return FAINT
    if c < config.TYRE_COLD_C:
        return BLUE
    if c <= config.TYRE_OPT_HI_C:
        return GREEN
    if c <= config.TYRE_HOT_C:
        return AMBER          # 95-100 C: gap in spec, shown as transition colour
    return RED


def gear_label(g: int) -> str:
    return "R" if g < 0 else "N" if g == 0 else str(g)


class RaceScreen:
    name = "race"

    def __init__(self, text):
        self.text = text
        self.segments = self._build_segments()
        self.bg = self._build_background()
        self.fuel_capacity = float(config.FUEL_TANK_L or 0.0)

    # ---------------------------------------------------------------- static
    def _build_segments(self):
        segs = []
        x0, x1 = 10, W - 10
        w = (x1 - x0) / N_SEG
        for i in range(N_SEG):
            xa, xb = x0 + i * w + 1.5, x0 + (i + 1) * w - 1.5
            ya, yb = _bar_top(xa), _bar_top(xb)
            segs.append([(xa, ya), (xb, yb), (xb, yb + BAR_H), (xa, ya + BAR_H)])
        return segs

    def _build_background(self) -> pygame.Surface:
        bg = pygame.Surface((W, H)).convert()
        bg.fill(BG)
        for r in (LEFT, RIGHT):
            pygame.draw.rect(bg, PANEL, r, border_radius=14)
            pygame.draw.rect(bg, PANEL_EDGE, r, width=2, border_radius=14)
        t = self.text
        t.blit(bg, "KM/H", 20, DIM, (LEFT.centerx, LEFT.top + 132))
        t.blit(bg, "FUEL", 18, DIM, (LEFT.left + 20, LEFT.top + 168), "topleft")
        t.blit(bg, "WATER", 18, DIM, (RIGHT.left + 18, RIGHT.top + 18), "topleft")
        t.blit(bg, "TYRES", 18, DIM, (RIGHT.left + 18, RIGHT.top + 92), "topleft")
        return bg

    # ---------------------------------------------------------------- draw
    def draw(self, surf: pygame.Surface, snap, now: float) -> None:
        t = snap.data or EMPTY
        live = not snap.stale
        surf.blit(self.bg, (0, 0))
        self._tacho(surf, t, live, now)
        self._header(surf, t, snap, live)
        self._gear(surf, t, live)
        self._left(surf, t, live)
        self._right(surf, t, live)
        self._aids(surf, t, live)
        self._banner(surf, t, live, now)

    def _tacho(self, surf, t, live, now):
        max_rpm = t.max_rpm or 8000
        first = t.first_rpm or int(max_rpm * config.DEFAULT_FIRST_FRAC)
        shift = t.shift_rpm or int(max_rpm * config.DEFAULT_SHIFT_FRAC)
        limit = t.blink_rpm or max_rpm
        limiter = live and t.rpm >= limit
        rpm = t.rpm if live else 0
        for i, poly in enumerate(self.segments):
            seg_rpm = max_rpm * (i + 0.5) / N_SEG
            zone = FG if seg_rpm < first else AMBER if seg_rpm < shift else RED
            if limiter:
                c = BLUE if flash_on(now, config.LIMITER_FLASH_HZ / 2) else WHITE
            elif rpm >= seg_rpm:
                c = zone
            else:
                c = dim(zone, 0.16)
            pygame.draw.polygon(surf, c, poly)

    def _header(self, surf, t, snap, live):
        src_col = GREEN if snap.source == "CAN" and live else AMBER if live else RED
        self.text.blit(surf, snap.source, 18, src_col, (16, 66), "topleft")
        if live:
            self.text.blit(surf, f"{t.rpm} RPM", 22, DIM, (W // 2, 76))

    def _gear(self, surf, t, live):
        if not live:
            col = FAINT
        elif t.shift_rpm and t.rpm >= t.shift_rpm:
            col = RED
        else:
            col = WHITE
        self.text.blit(surf, gear_label(t.gear) if live else "-", GEAR_SIZE, col, GEAR_CENTER)

    def _left(self, surf, t, live):
        cx = LEFT.centerx
        self.text.blit(surf, f"{int(round(t.speed_kmh))}" if live else "---", 92, FG,
                       (cx, LEFT.top + 70))
        if live and t.fuel_l > self.fuel_capacity and not config.FUEL_TANK_L:
            self.fuel_capacity = t.fuel_l
        self.text.blit(surf, f"{t.fuel_l:.1f} L" if live else "--.- L", 36, FG,
                       (LEFT.left + 20, LEFT.top + 190), "topleft")
        bar = pygame.Rect(LEFT.left + 20, LEFT.top + 238, LEFT.width - 40, 18)
        pygame.draw.rect(surf, FAINT, bar, border_radius=6)
        if live and self.fuel_capacity > 0:
            frac = max(0.0, min(1.0, t.fuel_l / self.fuel_capacity))
            fill = bar.copy()
            fill.width = max(1, int(bar.width * frac))
            pygame.draw.rect(surf, AMBER if frac < 0.15 else GREEN, fill, border_radius=6)

    def _right(self, surf, t, live):
        water = f"{t.water_temp}\u00b0C" if live and t.water_temp else "--"
        wcol = RED if live and t.has(FLAG_ENGINE_WARN) else FG
        self.text.blit(surf, water, 40, wcol, (RIGHT.right - 18, RIGHT.top + 12), "topright")
        cw, ch, gap = 98, 66, 10
        x0 = RIGHT.left + (RIGHT.width - 2 * cw - gap) // 2
        y0 = RIGHT.top + 122
        for i, (label, temp) in enumerate(zip(("FL", "FR", "RL", "RR"), t.tyre_temps)):
            temp = int(temp) if live else 0
            r = pygame.Rect(x0 + (i % 2) * (cw + gap), y0 + (i // 2) * (ch + gap), cw, ch)
            col = tyre_colour(temp)
            pygame.draw.rect(surf, col, r, border_radius=10)
            txt = BLACK if col in (GREEN, AMBER, CYAN) else WHITE
            self.text.blit(surf, label, 14, txt, (r.left + 8, r.top + 5), "topleft")
            self.text.blit(surf, f"{temp}" if temp else "--", 32, txt, (r.centerx, r.centery + 6))

    def _aids(self, surf, t, live):
        for label, flag, x in (("ABS", FLAG_ABS, 264), ("TC", FLAG_TC, 464)):
            r = pygame.Rect(x, 336, 72, 32)   # flank the gear, clear of the glyph
            on = live and t.has(flag)
            pygame.draw.rect(surf, AMBER if on else PANEL, r, border_radius=8)
            self.text.blit(surf, label, 20, BLACK if on else FAINT, r.center)

    def _banner(self, surf, t, live, now):
        if not live:
            spec = ((60, 64, 74), WHITE, "NO TELEMETRY")
        elif t.has(FLAG_PIT_LIMITER):
            spec = (CYAN, BLACK, "PIT LIMITER")
        elif t.has(FLAG_YELLOW):
            spec = (AMBER, BLACK, "YELLOW FLAG")
        elif t.has(FLAG_BLUE):
            spec = (BLUE, WHITE, "BLUE FLAG")
        elif t.has(FLAG_ENGINE_WARN):
            spec = (RED, WHITE, "ENGINE WARNING")
        else:
            return
        bg, fg, label = spec
        pygame.draw.rect(surf, bg, BANNER)
        self.text.blit(surf, label, 56, fg, BANNER.center)
