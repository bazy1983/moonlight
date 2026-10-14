"""Current estimates for WS2812B strips, used to stay under the power supply's limit."""
from __future__ import annotations

from .color import RGB
from .render import Frame

MA_PER_CHANNEL = 20.0   # each of R, G, B at full duty
IDLE_MA_PER_LED = 1.0   # quiescent draw, even when dark


def frame_amps(frame: Frame) -> float:
    """Current for the LEDs' light output (excluding idle draw)."""
    return sum(r + g + b for r, g, b in frame) / 255.0 * MA_PER_CHANNEL / 1000.0


def idle_amps(n: int) -> float:
    return n * IDLE_MA_PER_LED / 1000.0


def full_moon_amps(n: int, color: RGB, brightness: float) -> float:
    """Total draw with every LED showing `color` at `brightness`."""
    return frame_amps([color]) * n * brightness + idle_amps(n)


def limit_factor(frame: Frame, brightness: float, limit_amps) -> float:
    """Brightness factor to use so the frame stays under `limit_amps` (None = no limit)."""
    if not limit_amps:
        return brightness
    light = frame_amps(frame) * brightness
    budget = limit_amps - idle_amps(len(frame))
    if light <= budget:
        return brightness
    if budget <= 0:
        return 0.0
    return brightness * budget / light
