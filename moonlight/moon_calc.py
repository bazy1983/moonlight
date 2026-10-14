"""Offline moon illumination (Meeus, *Astronomical Algorithms* ch. 48, low precision).

Accurate to well under 1% illumination — far finer than one LED step — and used whenever
the USNO API is unreachable.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone


def _julian_day(when: datetime) -> float:
    return when.astimezone(timezone.utc).timestamp() / 86400.0 + 2440587.5


def illumination(when: datetime) -> tuple:
    """Return (illuminated fraction 0..1, waxing) for an aware datetime."""
    t = (_julian_day(when) - 2451545.0) / 36525.0
    rad = math.radians

    d = (297.8501921 + 445267.1114034 * t - 0.0018819 * t * t) % 360   # mean elongation
    m = (357.5291092 + 35999.0502909 * t - 0.0001536 * t * t) % 360    # sun mean anomaly
    mp = (134.9633964 + 477198.8675055 * t + 0.0087414 * t * t) % 360  # moon mean anomaly

    phase_angle = (
        180.0 - d
        - 6.289 * math.sin(rad(mp))
        + 2.100 * math.sin(rad(m))
        - 1.274 * math.sin(rad(2 * d - mp))
        - 0.658 * math.sin(rad(2 * d))
        - 0.214 * math.sin(rad(2 * mp))
        - 0.110 * math.sin(rad(d))
    )
    fraction = (1.0 + math.cos(rad(phase_angle))) / 2.0
    return fraction, d < 180.0
