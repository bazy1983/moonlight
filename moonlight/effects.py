"""A library of light effects, played on demand from the settings page. Pure functions, no timing or hardware.

Each effect draws one frame for `n` LEDs at effect time `t` (seconds, already multiplied by the chosen
speed) in an optional `color`. Randomness comes from a hash of (LED, time slot), never from a random
generator, so the same moment always looks the same and the ESP32 can match it exactly.

The strip is mounted as a ring: LED 1 (index 0) at 9 o'clock, then counter-clockwise; clockwise motion
means a decreasing index (see clock.py).

Mirrored in moonlight-esp32/lib/moonlight_core/src/effects.cpp; keep the two in step (tests compare
their frames).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Dict, List, Tuple

from .clock import ring_position
from .color import RGB

Frame = List[RGB]
Float3 = Tuple[float, float, float]

TAU = 2.0 * math.pi
_M = 0xFFFFFFFF


# --- helpers (each has a twin in effects.cpp) ---------------------------------------------------

def rand(a: int, b: int) -> float:
    """Repeatable pseudo-random number in [0, 1) from two integers."""
    x = (((a & _M) * 0x9E3779B1) + ((b & _M) * 0x85EBCA77)) & _M
    x ^= x >> 15
    x = (x * 0x2C1B3C6D) & _M
    x ^= x >> 12
    x = (x * 0x297A2D39) & _M
    x ^= x >> 15
    return x / 4294967296.0


def noise(a: int, x: float) -> float:
    """Smooth repeatable noise in [0, 1): random values at whole x, eased in between."""
    k = math.floor(x)
    f = x - k
    f = f * f * (3.0 - 2.0 * f)
    lo, hi = rand(a, int(k)), rand(a, int(k) + 1)
    return lo + (hi - lo) * f


def _mod(a: float, m: float) -> float:
    r = math.fmod(a, m)
    return r + m if r < 0 else r


def _clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


def px(r: float, g: float, b: float) -> RGB:
    """Color channels in 0..1 to an LED color."""
    return (int(_clamp01(r) * 255.0 + 0.5), int(_clamp01(g) * 255.0 + 0.5), int(_clamp01(b) * 255.0 + 0.5))


def tint(color: RGB, level: float) -> RGB:
    return px(color[0] / 255.0 * level, color[1] / 255.0 * level, color[2] / 255.0 * level)


def hsv(h: float, s: float, v: float) -> Float3:
    h = _mod(h, 1.0) * 6.0
    k = int(h)
    f = h - k
    p, q, u = v * (1.0 - s), v * (1.0 - s * f), v * (1.0 - s * (1.0 - f))
    return [(v, u, p), (q, v, p), (p, v, u), (p, q, v), (u, p, v), (v, p, q)][k % 6]


def _ring_dist(i: float, pos: float, n: int) -> float:
    d = _mod(i - pos, n)
    return min(d, n - d)


def _from_bottom(i: int, n: int) -> float:
    """0 at 6 o'clock .. 1 at 12 o'clock, for LED i."""
    c = _mod(-0.25 - i / n, 1.0)  # clock fraction of the LED
    return abs(c - 0.5) * 2.0


# --- calm ---------------------------------------------------------------------------------------

def breathe(n: int, t: float, color: RGB) -> Frame:
    level = 0.08 + 0.92 * (1.0 - math.cos(TAU * t / 5.0)) / 2.0
    return [tint(color, level)] * n


def color_fade(n: int, t: float, color: RGB) -> Frame:
    return [px(*hsv(t / 30.0, 1.0, 1.0))] * n


def candle(n: int, t: float, color: RGB) -> Frame:
    whole = noise(0, t * 5.0)  # the flame as a whole
    out = []
    for i in range(n):
        level = 0.3 + 0.5 * whole + 0.2 * noise(i + 1, t * 9.0)
        warm = noise(i + 1000, t * 2.0)
        out.append(px(level, level * (0.3 + 0.25 * warm), level * (0.04 + 0.1 * warm)))
    return out


def aurora(n: int, t: float, color: RGB) -> Frame:
    out = []
    for i in range(n):
        x = i / n
        w1 = math.sin(TAU * (x * 2.0 + t * 0.05))
        w2 = math.sin(TAU * (x * 3.0 - t * 0.08) + 1.3)
        glow = (w2 + 1.0) / 2.0
        out.append(px(*hsv(0.42 + 0.17 * w1 + 0.1 * w2, 0.9, 0.12 + 0.88 * glow * glow)))
    return out


# --- motion -------------------------------------------------------------------------------------

def comet(n: int, t: float, color: RGB) -> Frame:
    head = _mod(ring_position(n, 0.0) - t * n / 3.0, n)  # one lap every 3 s, clockwise from 12
    tail = max(3.0, n / 5.0)
    out = []
    for i in range(n):
        d = _mod(i - head, n)  # how far behind the head (the tail trails toward higher indexes)
        if d <= tail:
            level = (1.0 - d / tail) * (1.0 - d / tail)
        elif d > n - 1:
            level = d - (n - 1)  # the LED the head is moving into
        else:
            level = 0.0
        out.append(tint(color, level))
    return out


def spinner(n: int, t: float, color: RGB) -> Frame:
    arm = n / 3.0
    out = []
    for i in range(n):
        a = _mod(i + t * n / 4.0, arm) / arm  # 0..1 across each third of the ring
        out.append(tint(color, max(0.0, 1.0 - abs(a - 0.5) * 4.0)))
    return out


def theater(n: int, t: float, color: RGB) -> Frame:
    step = int(math.floor(t * 6.0))
    return [color if (i + step) % 3 == 0 else (0, 0, 0) for i in range(n)]


def bounce(n: int, t: float, color: RGB) -> Frame:
    """Two balls drop from 12 o'clock down both sides and bounce off 6 o'clock."""
    height = abs(math.cos(math.pi * t / 1.4))
    left = ring_position(n, 0.5 + height * 0.5)
    right = ring_position(n, 0.5 - height * 0.5)
    out = []
    for i in range(n):
        d = min(_ring_dist(i, left, n), _ring_dist(i, right, n))
        out.append(tint(color, max(0.0, 1.0 - d / 1.5)))
    return out


# --- party --------------------------------------------------------------------------------------

def rainbow(n: int, t: float, color: RGB) -> Frame:
    return [px(*hsv(i / n + t * 0.2, 1.0, 1.0)) for i in range(n)]


def twinkle(n: int, t: float, color: RGB) -> Frame:
    out = []
    for i in range(n):
        period = 2.0 + 3.0 * rand(i, 0)
        c = _mod(t / period + rand(i, 1), 1.0)
        spark = math.sin(math.pi * c / 0.15) if c < 0.15 else 0.0
        out.append(tint(color, 0.04 + 0.96 * spark * spark))
    return out


def confetti(n: int, t: float, color: RGB) -> Frame:
    slot = 0.08
    now = int(math.floor(t / slot))
    out = []
    for i in range(n):
        pixel = (0, 0, 0)
        for k in range(12):  # newest spark from the last second wins
            s = now - k
            if rand(i, s) < 0.04:
                level = math.exp(-(t - s * slot) * 3.0)
                pixel = px(*hsv(rand(i + 7919, s), 0.9, level))
                break
        out.append(pixel)
    return out


def strobe(n: int, t: float, color: RGB) -> Frame:
    on = _mod(t, 1.0 / 3.0) < 0.05  # 3 flashes a second at normal speed
    return [color if on else (0, 0, 0)] * n


# --- nature -------------------------------------------------------------------------------------

def ocean(n: int, t: float, color: RGB) -> Frame:
    out = []
    for i in range(n):
        x = i / n
        w = 0.5 + 0.5 * math.sin(TAU * (x * 2.0 - t * 0.1))
        w2 = 0.5 + 0.5 * math.sin(TAU * (x * 5.0 + t * 0.17))
        foam = max(0.0, (w * w2 - 0.7) / 0.3)
        out.append(px(*hsv(0.53 + 0.07 * w2, 0.9 - 0.7 * foam, 0.2 + 0.8 * (0.6 * w + 0.4 * w2))))
    return out


def fire(n: int, t: float, color: RGB) -> Frame:
    """Flames rise from 6 o'clock up both sides of the ring."""
    out = []
    for i in range(n):
        low = 1.0 - _from_bottom(i, n)
        heat = low * (0.45 + 0.4 * noise(i, t * 6.0)) + 0.3 * low * noise(i + 500, t * 2.5)
        out.append(px(heat * 3.0, heat * 3.0 - 1.0, heat * 3.0 - 2.2))
    return out


_DAWN = [(0.0, (0.0, 0.0, 0.0)), (0.3, (0.45, 0.02, 0.0)), (0.6, (1.0, 0.33, 0.04)), (1.0, (1.0, 0.82, 0.55))]


def sunrise(n: int, t: float, color: RGB) -> Frame:
    """Dark to warm daylight over a minute, the bottom of the ring first; then it stays bright."""
    p = t / 60.0
    out = []
    for i in range(n):
        q = _clamp01(p * 1.3 - _from_bottom(i, n) * 0.3)
        for (a, ca), (b, cb) in zip(_DAWN, _DAWN[1:]):
            if q <= b:
                f = (q - a) / (b - a)
                out.append(px(*(x + (y - x) * f for x, y in zip(ca, cb))))
                break
    return out


def lightning(n: int, t: float, color: RGB) -> Frame:
    slot = 0.7
    now = int(math.floor(t / slot))
    out = []
    for i in range(n):
        flash = 0.0
        for k in range(3):
            s = now - k
            if rand(0, s) < 0.35:  # a strike in this slot
                age = t - (s * slot + rand(1, s) * 0.3)
                if age >= 0:
                    width = n * (0.15 + 0.25 * rand(3, s))
                    local = max(0.0, 1.0 - _ring_dist(i, rand(2, s) * n, n) / width)
                    flicker = 0.6 + 0.4 * rand(4, int(math.floor(age * 30.0)) + s * 97)
                    flash = max(flash, math.exp(-age * 6.0) * flicker * (0.15 + 0.85 * local))
        sky = 0.05 + 0.04 * noise(i, t * 0.5)
        out.append(px(sky * 0.4 + flash, sky * 0.55 + flash, sky * 1.4 + flash))
    return out


# --- the library --------------------------------------------------------------------------------

@dataclass(frozen=True)
class Effect:
    id: str
    name: str
    group: str
    uses_color: bool
    draw: Callable[[int, float, RGB], Frame]


EFFECTS: List[Effect] = [
    Effect("breathe", "Breathe", "Calm", True, breathe),
    Effect("color_fade", "Color fade", "Calm", False, color_fade),
    Effect("candle", "Candle", "Calm", False, candle),
    Effect("aurora", "Aurora", "Calm", False, aurora),
    Effect("comet", "Comet", "Motion", True, comet),
    Effect("spinner", "Spinner", "Motion", True, spinner),
    Effect("theater", "Theater chase", "Motion", True, theater),
    Effect("bounce", "Bounce", "Motion", True, bounce),
    Effect("rainbow", "Rainbow", "Party", False, rainbow),
    Effect("twinkle", "Twinkle", "Party", True, twinkle),
    Effect("confetti", "Confetti", "Party", False, confetti),
    Effect("strobe", "Strobe", "Party", True, strobe),
    Effect("ocean", "Ocean", "Nature", False, ocean),
    Effect("fire", "Fire", "Nature", False, fire),
    Effect("sunrise", "Sunrise", "Nature", False, sunrise),
    Effect("lightning", "Lightning", "Nature", False, lightning),
]
BY_ID: Dict[str, Effect] = {e.id: e for e in EFFECTS}

MIN_SPEED, MAX_SPEED = 0.25, 3.0
MAX_MINUTES = 240


def catalog() -> list:
    return [{"id": e.id, "name": e.name, "group": e.group, "uses_color": e.uses_color} for e in EFFECTS]


def effect_frame(effect_id: str, n: int, t: float, color: RGB, speed: float = 1.0) -> Frame:
    if effect_id == "strobe":
        speed = min(speed, 1.0)  # no more than 3 flashes a second, the photosensitive-epilepsy guideline
    return BY_ID[effect_id].draw(n, t * speed, color)
