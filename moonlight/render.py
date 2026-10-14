"""Pure frame builders: (inputs) -> list of RGB, one entry per LED. No timing, no hardware."""
from __future__ import annotations

import math
from typing import List

from .color import OFF, RGB, scale

Frame = List[RGB]


def _group_of(index: int, n: int) -> int:
    """Distance of an LED from the center, in symmetric groups (0 = center).

    Odd n: the center LED is group 0 alone, then pairs.
    Even n: the two center LEDs form group 0, then pairs.
    """
    return int(abs(index - (n - 1) / 2))


def group_count(n: int) -> int:
    return math.ceil(n / 2)


def moon_frame(n: int, illumination: float, waxing: bool, color: RGB) -> Frame:
    """Moon phase as a symmetric bar.

    Waxing: lit region grows from the center outward until the strip is full.
    Waning: dark region grows from the center outward until the strip is empty.
    """
    f = max(0.0, min(1.0, illumination))
    groups = group_count(n)
    if waxing:
        lit = round(f * groups)
        return [color if _group_of(i, n) < lit else OFF for i in range(n)]
    dark = round((1.0 - f) * groups)
    return [OFF if _group_of(i, n) < dark else color for i in range(n)]


def progress_frame(n: int, progress: float, color: RGB) -> Frame:
    """Progress bar filling left to right. The leading LED fades in for smooth motion."""
    p = max(0.0, min(1.0, progress)) * n
    full = int(p)
    frame: Frame = []
    for i in range(n):
        if i < full:
            frame.append(color)
        elif i == full:
            frame.append(scale(color, p - full))
        else:
            frame.append(OFF)
    return frame


def breathing_level(t: float, period: float, gamma: float = 2.2) -> float:
    """Smooth 0→1→0 envelope over `period` seconds, gamma-corrected so the fade looks even."""
    linear = (1.0 - math.cos(2.0 * math.pi * (t % period) / period)) / 2.0
    return linear ** gamma


def solid_frame(n: int, color: RGB, level: float = 1.0) -> Frame:
    return [scale(color, level)] * n
