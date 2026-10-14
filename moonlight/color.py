"""Color helpers. Colors are (r, g, b) tuples of ints in 0..255."""
from __future__ import annotations

import math
from typing import Tuple

RGB = Tuple[int, int, int]

OFF: RGB = (0, 0, 0)
RED: RGB = (255, 0, 0)
GREEN: RGB = (0, 255, 0)
BLUE: RGB = (0, 64, 255)


def _clamp(x: float) -> int:
    return max(0, min(255, int(round(x))))


def kelvin_to_rgb(kelvin: float) -> RGB:
    """Approximate a color temperature as RGB (Tanner Helland's fit, valid ~1000K–40000K)."""
    t = max(1000.0, min(40000.0, kelvin)) / 100.0

    if t <= 66:
        r = 255.0
        g = 99.4708025861 * math.log(t) - 161.1195681661
    else:
        r = 329.698727446 * (t - 60) ** -0.1332047592
        g = 288.1221695283 * (t - 60) ** -0.0755148492

    if t >= 66:
        b = 255.0
    elif t <= 19:
        b = 0.0
    else:
        b = 138.5177312231 * math.log(t - 10) - 305.0447927307

    return (_clamp(r), _clamp(g), _clamp(b))


def hex_to_rgb(value: str) -> RGB:
    s = value.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        raise ValueError(f"invalid hex color: {value!r}")
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def rgb_to_hex(rgb: RGB) -> str:
    return "#{:02X}{:02X}{:02X}".format(*rgb)


def scale(rgb: RGB, factor: float) -> RGB:
    """Multiply a color by a brightness factor in 0..1."""
    f = max(0.0, min(1.0, factor))
    return (_clamp(rgb[0] * f), _clamp(rgb[1] * f), _clamp(rgb[2] * f))
