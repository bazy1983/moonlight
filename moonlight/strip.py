"""LED output drivers: real WS2812B strip on the Pi, or a terminal preview for development."""
from __future__ import annotations

import logging
import sys
from typing import TextIO

from .render import Frame

log = logging.getLogger(__name__)


class Strip:
    def show(self, frame: Frame) -> None:
        raise NotImplementedError

    def close(self) -> None:
        self.show([(0, 0, 0)] * self.count)

    count = 0


class TerminalStrip(Strip):
    """Draws the strip on one terminal line using 24-bit ANSI colors."""

    def __init__(self, count: int, out: TextIO = sys.stdout):
        self.count = count
        self.out = out

    def show(self, frame: Frame) -> None:
        dots = "".join(
            f"\x1b[38;2;{r};{g};{b}m●" if (r or g or b) else "\x1b[38;2;50;50;50m·"
            for r, g, b in frame
        )
        self.out.write(f"\r{dots}\x1b[0m")
        self.out.flush()

    def close(self) -> None:
        self.out.write("\n")
        self.out.flush()


class NullStrip(Strip):
    """No output (headless dev runs and tests)."""

    def __init__(self, count: int):
        self.count = count
        self.last: Frame = []

    def show(self, frame: Frame) -> None:
        self.last = frame

    def close(self) -> None:
        pass


class Ws281xStrip(Strip):
    """WS2812B via rpi_ws281x (PWM on GPIO18 by default; needs root)."""

    def __init__(self, count: int, gpio_pin: int = 18):
        import rpi_ws281x  # only available on the Pi

        self.count = count
        self._strip = rpi_ws281x.PixelStrip(count, gpio_pin, freq_hz=800_000, dma=10, brightness=255)
        self._strip.begin()
        # setPixelColorRGB costs ~56 µs per LED on a Pi Zero W; the raw setter is ~9x faster.
        channel = getattr(self._strip, "_channel", None)
        led_set = getattr(rpi_ws281x.ws, "ws2811_led_set", None) if hasattr(rpi_ws281x, "ws") else None
        self._fast = (led_set, channel) if led_set and channel is not None else None

    def show(self, frame: Frame) -> None:
        if self._fast:
            led_set, channel = self._fast
            for i, (r, g, b) in enumerate(frame):
                led_set(channel, i, (r << 16) | (g << 8) | b)
        else:
            for i, (r, g, b) in enumerate(frame):
                self._strip.setPixelColorRGB(i, r, g, b)
        self._strip.show()

    def close(self) -> None:
        super().close()
        cleanup = getattr(self._strip, "_cleanup", None)  # frees the DMA channel for a new strip
        if cleanup:
            cleanup()


def make_strip(kind: str, count: int, gpio_pin: int = 18) -> Strip:
    if kind == "ws281x":
        try:
            return Ws281xStrip(count, gpio_pin)
        except Exception as e:  # e.g. library missing, or audio still enabled on the PWM pin
            log.error("LED strip unavailable (%s); running without LEDs", e)
            return NullStrip(count)
    if kind == "terminal":
        return TerminalStrip(count)
    if kind == "none":
        return NullStrip(count)
    raise ValueError(f"unknown strip kind: {kind!r}")
