"""Pygame renderer on DRM/KMS (no X11/Wayland).

On the Pi the service sets SDL_VIDEODRIVER=kmsdrm; with --windowed the dash
opens in a normal desktop window for development, and --fullscreen fills the
screen on top of the desktop. Tap the screen (or press
D / Space) to toggle race <-> diagnostics, Esc/Q quits (windowed only).
"""
from __future__ import annotations

import logging
import os
import time

import config

log = logging.getLogger("ddu.ui")
PREVIEW_H = 36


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
        self.dash = self.display.subsurface((0, y0, config.DISPLAY_W, config.DISPLAY_H))
        log.info("Display %dx%d via %s", *size, pygame.display.get_driver())

        self.arbiter, self.strip = arbiter, strip
        self.clock = pygame.time.Clock()
        text = Text()
        self.screens = [RaceScreen(text), DiagScreen(text, arbiter, led_engine, self.clock.get_fps)]
        self.idx = 0
        self._last_tap = 0.0

    def _toggle(self):
        now = time.monotonic()
        if now - self._last_tap > 0.35:   # touch can arrive as FINGER + synthetic MOUSE
            self.idx = (self.idx + 1) % len(self.screens)
            self._last_tap = now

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
        if self.preview:
            self._draw_led_preview()

    def run(self, stop) -> None:
        pg = self.pg
        while not stop.is_set():
            for ev in pg.event.get():
                if ev.type == pg.QUIT:
                    stop.set()
                elif ev.type == pg.KEYDOWN:
                    if ev.key in (pg.K_ESCAPE, pg.K_q):
                        stop.set()
                    elif ev.key in (pg.K_d, pg.K_SPACE):
                        self._toggle()
                elif ev.type in (pg.MOUSEBUTTONDOWN, pg.FINGERDOWN):
                    self._toggle()
            self.render_once()
            pg.display.flip()
            self.clock.tick(config.TARGET_FPS)
        pg.quit()
