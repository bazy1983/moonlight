"""Clock overlay: hands drawn on the ring over a dimmed moon. Pure functions, no timing or hardware.

The strip is mounted as a ring: LED 1 (index 0) at 9 o'clock, then counter-clockwise. So 12 o'clock
is index 3n/4, 3 o'clock is n/2, and clockwise motion (time) means *decreasing* index.

Mirrored in moonlight-esp32/lib/moonlight_core/src/clock.cpp; keep the two in step
(tests compare their frames).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional

from .color import RGB, scale

Frame = List[RGB]

FLASH_SECONDS = 3.0
MARKER_COUNTS = {"off": 0, "quarters": 4, "hours": 12}


@dataclass
class ClockStyle:
    hour_color: RGB = (255, 140, 26)
    minute_color: RGB = (61, 123, 255)
    second_color: RGB = (255, 42, 42)
    marker_color: RGB = (90, 90, 90)
    flash_color: RGB = (255, 255, 255)
    show_seconds: bool = True
    hour_width: int = 2
    minute_width: int = 1
    second_tail: int = 3        # LEDs of fading tail behind the second hand; 0 = none
    smooth: bool = True         # glide between LEDs instead of jumping
    markers: str = "quarters"   # off, quarters (12/3/6/9) or hours
    flash: str = "ripple"       # off, pulse or ripple, for 3 s at the top of each hour
    moon_level: float = 0.5     # moon brightness behind the hands


def _mod(a: float, m: float) -> float:
    r = math.fmod(a, m)
    return r + m if r < 0 else r


def ring_position(n: int, fraction: float) -> float:
    """LED position (float index) of a clock fraction: 0 = 12 o'clock, 0.25 = 3 o'clock, clockwise."""
    return _mod((-0.25 - fraction) * n, n)


def _blend(px: RGB, color: RGB, alpha: float) -> RGB:
    if alpha <= 0:
        return px
    if alpha >= 1:
        return color
    return tuple(int(a + (b - a) * alpha + 0.5) for a, b in zip(px, color))


def _brush(frame: Frame, pos: float, width: float, color: RGB, alpha: float = 1.0) -> None:
    """Paint a band `width` LEDs wide centered at `pos`; edge LEDs get partial coverage (anti-aliasing)."""
    n = len(frame)
    half = width / 2.0
    for j in range(math.floor(pos - half - 1), math.ceil(pos + half + 1) + 1):
        d = j - pos
        cover = min(d + 0.5, half) - max(d - 0.5, -half)
        if cover > 0:
            i = j % n
            frame[i] = _blend(frame[i], color, min(1.0, cover) * alpha)


def clock_frame(base: Frame, style: ClockStyle, hour: int, minute: int, second: float,
                flash_t: Optional[float] = None) -> Frame:
    """Draw the clock over `base` (the moon). `second` may have a fraction; `flash_t` = seconds into
    the hourly flash (None = no flash)."""
    n = len(base)
    frame = [scale(px, style.moon_level) for px in base]
    if not style.smooth:
        second = float(int(second))

    count = MARKER_COUNTS.get(style.markers, 0)
    for k in range(count):
        frame[int(round(ring_position(n, k / count))) % n] = style.marker_color

    def hand(fraction: float) -> float:
        pos = ring_position(n, fraction)
        return pos if style.smooth else float(round(pos) % n)

    h = hand(((hour % 12) + minute / 60.0 + second / 3600.0) / 12.0)
    m = hand((minute + second / 60.0) / 60.0)
    _brush(frame, h, style.hour_width, style.hour_color)
    _brush(frame, m, style.minute_width, style.minute_color)

    if style.show_seconds:
        s = hand(second / 60.0)
        for k in range(style.second_tail, 0, -1):  # time runs toward lower indexes: the tail trails above
            _brush(frame, s + k, 1, style.second_color, 1.0 - k / (style.second_tail + 1))
        _brush(frame, s, 1, style.second_color)

    if flash_t is not None and 0 <= flash_t < FLASH_SECONDS and style.flash != "off":
        _flash(frame, style, flash_t)
    return frame


def _flash(frame: Frame, style: ClockStyle, t: float) -> None:
    n = len(frame)
    if style.flash == "pulse":
        alpha = (1.0 - math.cos(2.0 * math.pi * t / FLASH_SECONDS)) / 2.0
        for i in range(n):
            frame[i] = _blend(frame[i], style.flash_color, alpha)
        return
    # ripple: two waves leave 12 o'clock, meet at 6 o'clock after 2 s, then fade out
    front = min(t / 2.0, 1.0) * 0.5
    fade = 1.0 if t < 2.0 else max(0.0, FLASH_SECONDS - t)
    top = ring_position(n, 0.0)
    for i in range(n):
        dist = abs(_mod(i - top + n / 2.0, n) - n / 2.0) / n  # 0 at 12 o'clock .. 0.5 at 6 o'clock
        alpha = max(0.0, 1.0 - abs(dist - front) * n / 2.0) * fade
        frame[i] = _blend(frame[i], style.flash_color, alpha)


def flash_elapsed(minute: int, second: float) -> Optional[float]:
    """Seconds into the top-of-the-hour flash, or None outside it."""
    return second if minute == 0 and second < FLASH_SECONDS else None
