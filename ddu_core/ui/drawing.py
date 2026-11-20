"""Fonts, cached text rendering and shared colours."""
from __future__ import annotations

import glob
import os

import pygame

import config

BG = (8, 9, 12)
PANEL = (22, 24, 30)
PANEL_EDGE = (44, 48, 58)
FG = (235, 237, 242)
DIM = (120, 126, 140)
FAINT = (60, 64, 74)
GREEN = (40, 200, 90)
AMBER = (255, 170, 0)
RED = (235, 40, 40)
BLUE = (40, 110, 255)
CYAN = (0, 200, 220)
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")


def find_font():
    for path in sorted(glob.glob(os.path.join(ASSETS, "*.ttf"))) + config.FONT_PATHS:
        if os.path.exists(path):
            return path
    return None   # pygame's built-in font


class Text:
    """Renders text with a surface cache - rendering glyphs every frame is the
    single most expensive thing a Pygame dash can do on a Pi."""

    def __init__(self, path=None):
        self.path = path if path is not None else find_font()
        self._fonts = {}
        self._cache = {}

    def font(self, size: int) -> pygame.font.Font:
        f = self._fonts.get(size)
        if f is None:
            f = self._fonts[size] = pygame.font.Font(self.path, size)
        return f

    def render(self, text: str, size: int, colour) -> pygame.Surface:
        key = (text, size, colour)
        s = self._cache.get(key)
        if s is None:
            if len(self._cache) > 2048:
                self._cache.clear()
            s = self._cache[key] = self.font(size).render(text, True, colour)
        return s

    def blit(self, surf, text, size, colour, pos, anchor="center") -> pygame.Rect:
        s = self.render(text, size, colour)
        r = s.get_rect(**{anchor: pos})
        surf.blit(s, r)
        return r


def dim(c, f=0.22):
    return (int(c[0] * f), int(c[1] * f), int(c[2] * f))


def flash_on(now: float, hz: float) -> bool:
    return int(now * hz * 2) % 2 == 0
