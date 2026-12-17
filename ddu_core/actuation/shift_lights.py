"""Shift-light engine: telemetry -> WS2812B / SK6812 LEDs via rpi_ws281x (PWM0 + DMA).

Brightness is applied in software (hardware brightness = 255) so that the
blue-flag corner LEDs can be genuinely brighter than the rest of the bar while
everything else stays at LED_BRIGHTNESS (config.py; 20/255 in this build).

Priority (highest first): no telemetry (off) > pit limiter sweep > yellow flash
> progressive bar (+ blue-flag corner overlay).

    R = (rpm - first) / (limit - first)
where `first` = first-light rpm and `limit` = full-bar flash (blink) rpm, both
supplied by the bridge in frame 0x102 (falls back to fractions of max rpm).
"""
from __future__ import annotations

import logging
import threading
import time
from typing import List, Optional, Tuple

import config
from actuation.led_profiles import (BLUE, CYAN, OFF, WHITE, YELLOW, corner_leds,
                                    led_thresholds)
from comms.protocol import FLAG_BLUE, FLAG_PIT_LIMITER, FLAG_YELLOW, TelemetryData

log = logging.getLogger("ddu.leds")
RGB = Tuple[int, int, int]
N = config.LED_COUNT
THRESHOLDS = led_thresholds(N)
BLUE_FLAG_CORNERS = corner_leds(N)


def flash_on(now: float, hz: float) -> bool:
    """True for the first half of each 1/hz period."""
    return int(now * hz * 2) % 2 == 0


def scale(c: RGB, level: int) -> RGB:
    return (c[0] * level // 255, c[1] * level // 255, c[2] * level // 255)


def rpm_window(t: TelemetryData) -> Tuple[int, int]:
    limit = t.blink_rpm or t.max_rpm
    first = t.first_rpm or int(limit * config.DEFAULT_FIRST_FRAC)
    return first, limit


def rpm_fraction(t: TelemetryData) -> Optional[float]:
    first, limit = rpm_window(t)
    if limit <= 0 or limit <= first:
        return None
    return (t.rpm - first) / (limit - first)


def progressive(r: Optional[float], now: float) -> List[RGB]:
    if r is None or r < 0:
        return [OFF] * N
    if r >= 1.0:
        return [BLUE if flash_on(now, config.LIMITER_FLASH_HZ) else WHITE] * N
    return [colour if r >= th else OFF for th, colour in THRESHOLDS]


def pit_sweep(now: float) -> List[RGB]:
    """Outer-to-inner sweep; colour alternates Cyan/Blue on every pass."""
    half = N // 2
    step = int(now * config.PIT_SWEEP_STEPS_PER_S)
    pos, sweep = step % half, step // half
    frame = [OFF] * N
    colour = CYAN if sweep % 2 == 0 else BLUE
    for d in range(pos + 1):
        frame[d] = frame[N - 1 - d] = colour
    return frame


def compute_frame(t: Optional[TelemetryData], stale: bool, now: float,
                  brightness: int = config.LED_BRIGHTNESS,
                  boost: int = config.LED_BOOST_BRIGHTNESS) -> List[RGB]:
    if t is None or stale:
        return [OFF] * N
    if t.flags & FLAG_PIT_LIMITER:
        return [scale(c, brightness) for c in pit_sweep(now)]
    if t.flags & FLAG_YELLOW:
        c = scale(YELLOW, brightness) if flash_on(now, config.YELLOW_FLASH_HZ) else OFF
        return [c] * N
    frame = [scale(c, brightness) for c in progressive(rpm_fraction(t), now)]
    if t.flags & FLAG_BLUE:
        c = scale(BLUE, boost) if flash_on(now, config.BLUE_FLASH_HZ) else OFF
        for i in BLUE_FLAG_CORNERS:
            frame[i] = c
    return frame


# ------------------------------------------------------------------ backends
class Ws281xStrip:
    def __init__(self):
        import rpi_ws281x as ws
        self._color = ws.Color
        strip_type = getattr(ws.ws, config.LED_STRIP_TYPE)
        self.strip = ws.PixelStrip(config.LED_COUNT, config.LED_PIN, config.LED_FREQ_HZ,
                                   config.LED_DMA, config.LED_INVERT, 255, config.LED_CHANNEL,
                                   strip_type)
        self.strip.begin()
        self.frame: List[RGB] = [OFF] * N

    def show(self, frame: List[RGB]) -> None:
        for i, (r, g, b) in enumerate(frame):
            self.strip.setPixelColor(i, self._color(r, g, b))
        self.strip.show()
        self.frame = frame

    def clear(self) -> None:
        self.show([OFF] * N)


class NullStrip:
    """Used off-Pi / with --no-leds. Keeps the last frame for the UI preview."""

    def __init__(self):
        self.frame: List[RGB] = [OFF] * N

    def show(self, frame: List[RGB]) -> None:
        self.frame = frame

    def clear(self) -> None:
        self.frame = [OFF] * N


def make_strip(enabled: bool):
    if not enabled:
        return NullStrip()
    try:
        return Ws281xStrip()
    except Exception as e:  # noqa: BLE001 - ImportError, RuntimeError (not root), ...
        log.error("LED strip unavailable (%s) - continuing without LEDs", e)
        return NullStrip()


class ShiftLightEngine(threading.Thread):
    def __init__(self, arbiter, strip, stop: threading.Event):
        super().__init__(name="shift-lights", daemon=True)
        self.arbiter, self.strip, self.stop = arbiter, strip, stop
        self.rate = 0.0
        self.failed = None          # error text once the LED driver has failed

    def _show(self, frame) -> None:
        """Push a frame; a driver error disables the LEDs instead of killing the thread."""
        if self.failed:
            return
        try:
            self.strip.show(frame)
        except Exception as e:  # noqa: BLE001 - RuntimeError from ws2811_render, ...
            self.failed = str(e) or type(e).__name__
            log.error("LED driver failed (%s) - LEDs disabled, dash keeps running", self.failed)
            try:
                self.strip.clear()   # best effort: don't leave a stale shift light lit
            except Exception:  # noqa: BLE001
                pass

    def run(self) -> None:
        period = 1.0 / config.LED_UPDATE_HZ
        last = None
        n, t0 = 0, time.monotonic()
        next_t = t0
        while not self.stop.is_set():
            now = time.monotonic()
            snap = self.arbiter.snapshot(now)
            frame = compute_frame(snap.data, snap.stale, now)
            if frame != last:            # only push the DMA buffer on change
                self._show(frame)
                last = frame
            n += 1
            if now - t0 >= 1.0:
                self.rate, n, t0 = n / (now - t0), 0, now
            next_t += period
            delay = next_t - time.monotonic()
            if delay > 0:
                self.stop.wait(delay)
            else:
                next_t = time.monotonic()
        self._show([OFF] * N)
