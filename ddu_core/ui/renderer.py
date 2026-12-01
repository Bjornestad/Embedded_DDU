"""Pygame renderer on DRM/KMS (no X11/Wayland).

On the Pi the service sets SDL_VIDEODRIVER=kmsdrm; with --windowed the dash
opens in a normal desktop window for development, and --fullscreen fills the
screen on top of the desktop. Tap the screen (or press D / Space) to toggle
race <-> diagnostics. To quit: hold the round button in the bottom-right corner
for a second (touchscreen), or press Esc / Q on a keyboard.
"""
from __future__ import annotations

import logging
import math
import os
import time

import config

log = logging.getLogger("ddu.ui")
PREVIEW_H = 36

# Exit button: hold-to-quit, so a stray tap while driving can't close the dash.
EXIT_HOLD_S = 1.0
EXIT_R = 20                                   # drawn radius (px)
EXIT_HIT_R = 44                               # touch radius: fingers are bigger than the icon
EXIT_CENTER = (config.DISPLAY_W - 14 - EXIT_R, config.DISPLAY_H - 14 - EXIT_R)


class Renderer:
    def __init__(self, arbiter, led_engine, strip, windowed=False, led_preview=False,
                 fullscreen=False):
        if fullscreen:
            windowed = True       # desktop video driver, but no window frame
        if not windowed:
            os.environ.setdefault("SDL_VIDEODRIVER", "kmsdrm")
        import pygame   # after SDL env vars are set
        from ui.drawing import Text
        from ui.screens.diag_screen import DiagScreen
        from ui.screens.race_screen import RaceScreen
        self.pg = pygame
        pygame.display.init()
        pygame.font.init()
        self.preview = led_preview
        size = (config.DISPLAY_W, config.DISPLAY_H + (PREVIEW_H if led_preview else 0))
        flags = pygame.FULLSCREEN if (fullscreen or not windowed) else 0
        self.display = pygame.display.set_mode(size, flags)
        pygame.display.set_caption("DDU")
        pygame.mouse.set_visible(windowed and not fullscreen)
        y0 = PREVIEW_H if led_preview else 0
        self._y0 = y0
        self.dash = self.display.subsurface((0, y0, config.DISPLAY_W, config.DISPLAY_H))
        log.info("Display %dx%d via %s", *size, pygame.display.get_driver())

        self.arbiter, self.strip = arbiter, strip
        self.clock = pygame.time.Clock()
        text = Text()
        self.text = text
        self.screens = [RaceScreen(text), DiagScreen(text, arbiter, led_engine, self.clock.get_fps)]
        self.idx = 0
        self._last_tap = 0.0
        self._hold_start = None                # when the exit button was pressed

    def _toggle(self):
        now = time.monotonic()
        if now - self._last_tap > 0.35:   # touch can arrive as FINGER + synthetic MOUSE
            self.idx = (self.idx + 1) % len(self.screens)
            self._last_tap = now

    # ------------------------------------------------------------ input
    def _event_pos(self, ev):
        """Event position in dash coordinates (touch events come normalised 0..1)."""
        pg = self.pg
        if ev.type in (pg.FINGERDOWN, pg.FINGERUP):
            w, h = self.display.get_size()
            return ev.x * w, ev.y * h - self._y0
        return ev.pos[0], ev.pos[1] - self._y0

    @staticmethod
    def on_exit_button(pos) -> bool:
        cx, cy = EXIT_CENTER
        return (pos[0] - cx) ** 2 + (pos[1] - cy) ** 2 <= EXIT_HIT_R ** 2

    def handle_event(self, ev, now: float) -> bool:
        """Process one event. Returns True when the app should quit."""
        pg = self.pg
        if ev.type == pg.QUIT:
            return True
        if ev.type == pg.KEYDOWN:
            if ev.key in (pg.K_ESCAPE, pg.K_q):
                return True
            if ev.key in (pg.K_d, pg.K_SPACE):
                self._toggle()
        elif ev.type in (pg.MOUSEBUTTONDOWN, pg.FINGERDOWN):
            if self.on_exit_button(self._event_pos(ev)):
                if self._hold_start is None:   # touch sends FINGER + MOUSE: keep the first
                    self._hold_start = now
            elif self._hold_start is None:
                self._toggle()
        elif ev.type in (pg.MOUSEBUTTONUP, pg.FINGERUP):
            self._hold_start = None            # released early: cancel
        return False

    def exit_progress(self, now: float) -> float:
        if self._hold_start is None:
            return 0.0
        return min(1.0, (now - self._hold_start) / EXIT_HOLD_S)

    def _draw_exit_button(self, now: float) -> None:
        from ui.drawing import DIM, FAINT, PANEL, RED, WHITE
        pg, s = self.pg, self.dash
        cx, cy = EXIT_CENTER
        p = self.exit_progress(now)
        pg.draw.circle(s, PANEL, (cx, cy), EXIT_R)
        pg.draw.circle(s, RED if p else FAINT, (cx, cy), EXIT_R, 2)
        d, col = 7, (WHITE if p else DIM)
        pg.draw.line(s, col, (cx - d, cy - d), (cx + d, cy + d), 3)
        pg.draw.line(s, col, (cx - d, cy + d), (cx + d, cy - d), 3)
        if p:
            ring = pg.Rect(0, 0, 2 * EXIT_R + 12, 2 * EXIT_R + 12)
            ring.center = (cx, cy)
            pg.draw.arc(s, RED, ring, math.pi / 2, math.pi / 2 + 2 * math.pi * p, 5)
            label = self.text.render("Hold to exit", 18, WHITE)
            r = label.get_rect(midright=(cx - EXIT_R - 18, cy))
            pg.draw.rect(s, (0, 0, 0), r.inflate(18, 10), border_radius=8)
            s.blit(label, r)

    # ------------------------------------------------------------ drawing
    def _draw_led_preview(self):
        pg = self.pg
        bar = pg.Rect(0, 0, config.DISPLAY_W, PREVIEW_H)
        pg.draw.rect(self.display, (0, 0, 0), bar)
        n = len(self.strip.frame)
        step = config.DISPLAY_W / n
        for i, (r, g, b) in enumerate(self.strip.frame):
            # undo the software dimming so the preview is readable on a monitor
            k = 255 / max(config.LED_BRIGHTNESS, 1)
            c = (min(255, int(r * k)), min(255, int(g * k)), min(255, int(b * k)))
            pg.draw.circle(self.display, c if any(c) else (30, 30, 34),
                           (int(step * (i + 0.5)), PREVIEW_H // 2), 12)

    def render_once(self, now=None):
        now = time.monotonic() if now is None else now
        snap = self.arbiter.snapshot(now)
        self.screens[self.idx].draw(self.dash, snap, now)
        self._draw_exit_button(now)
        if self.preview:
            self._draw_led_preview()

    def run(self, stop) -> None:
        pg = self.pg
        while not stop.is_set():
            now = time.monotonic()
            for ev in pg.event.get():
                if self.handle_event(ev, now):
                    stop.set()
            if self.exit_progress(now) >= 1.0:
                log.info("Exit button held - stopping")
                stop.set()
            self.render_once(now)
            pg.display.flip()
            self.clock.tick(config.TARGET_FPS)
        pg.quit()
