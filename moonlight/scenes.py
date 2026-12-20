"""Time-based scenes. Each scene turns (led_count, seconds) into a frame."""
from __future__ import annotations

import math
from datetime import datetime, time
from typing import TYPE_CHECKING, Callable

from . import render, schedule
from .color import BLUE, GREEN, OFF, RED, RGB, scale
from .render import Frame

if TYPE_CHECKING:
    from .config import Settings


class Scene:
    # False = the frame only changes when the scene is replaced, so the animator can idle.
    animated = True

    def frame(self, n: int, t: float) -> Frame:
        raise NotImplementedError


class MoonScene(Scene):
    animated = False

    def __init__(self, illumination: float, waxing: bool, color: RGB):
        self.illumination = illumination
        self.waxing = waxing
        self.color = color

    def frame(self, n: int, t: float) -> Frame:
        return render.moon_frame(n, self.illumination, self.waxing, self.color)


class BreathingScene(Scene):
    """Smooth fade up and down; default is the offline alert (red, 1 s up + 1 s down)."""

    def __init__(self, color: RGB = RED, period: float = 2.0):
        self.color = color
        self.period = period

    def frame(self, n: int, t: float) -> Frame:
        return render.solid_frame(n, self.color, render.breathing_level(t, self.period))


def setup_scene() -> BreathingScene:
    """Setup mode (captive portal running): slow blue pulse."""
    return BreathingScene(BLUE, period=4.0)


class ProgressScene(Scene):
    """Green progress bar for the connecting stages. The bar glides toward `target`."""

    def __init__(self, color: RGB = GREEN, speed: float = 0.5):
        self.color = color
        self.speed = speed  # fraction of the strip per second
        self.target = 0.0
        self._shown = 0.0
        self._last_t = None

    def set_progress(self, value: float) -> None:
        self.target = max(0.0, min(1.0, value))

    def frame(self, n: int, t: float) -> Frame:
        dt = 0.0 if self._last_t is None else max(0.0, t - self._last_t)
        self._last_t = t
        step = self.speed * dt
        if self._shown < self.target:
            self._shown = min(self.target, self._shown + step)
        else:
            self._shown = self.target
        return render.progress_frame(n, self._shown, self.color)


class ScheduledScene(Scene):
    """Shows `inner` only during the daily window, fading in/out at the edges."""

    def __init__(
        self,
        inner: Scene,
        start: time,
        stop: time,
        fade_seconds: float = 3.0,
        clock: Callable[[], datetime] = datetime.now,
    ):
        self.inner = inner
        self.start = start
        self.stop = stop
        self.fade_seconds = fade_seconds
        self.clock = clock
        self._level = None  # None = first frame, jump straight to the right state
        self._target = None
        self._last_t = 0.0

    @property
    def animated(self) -> bool:
        if self._level is None or self._level != self._target:
            return True  # fading
        return self._level > 0 and self.inner.animated

    def frame(self, n: int, t: float) -> Frame:
        target = 1.0 if schedule.is_on(self.clock().time(), self.start, self.stop) else 0.0
        self._target = target
        if self._level is None or self.fade_seconds <= 0:
            self._level = target
        else:
            step = max(0.0, t - self._last_t) / self.fade_seconds
            if self._level < target:
                self._level = min(target, self._level + step)
            else:
                self._level = max(target, self._level - step)
        self._last_t = t
        if self._level <= 0.0:
            return [OFF] * n
        frame = self.inner.frame(n, t)
        if self._level >= 1.0:
            return frame
        return [scale(px, self._level) for px in frame]


class CycleScene(Scene):
    """Preview a whole lunar month in `duration` seconds."""

    def __init__(self, color: RGB, duration: float = 10.0):
        self.color = color
        self.duration = duration

    def frame(self, n: int, t: float) -> Frame:
        p = (t % self.duration) / self.duration           # 0 = new, 0.5 = full
        illumination = (1.0 - math.cos(2.0 * math.pi * p)) / 2.0
        return render.moon_frame(n, illumination, p < 0.5, self.color)


class ClockScene(Scene):
    """Clock hands over a dimmed moon (see clock.py). `now` returns local time; `test_flash` returns
    seconds since "Try it" was pressed on the settings page, or None."""

    def __init__(self, inner: Scene, style, now: Callable[[], datetime] = datetime.now,
                 test_flash: Callable[[], "float | None"] = lambda: None):
        self.inner = inner
        self.style = style
        self.now = now
        self.test_flash = test_flash
        self._flashing = False

    @property
    def animated(self) -> bool:
        # The second hand (or a sweeping minute hand / flash) needs smooth frames; otherwise once a
        # second (the animator's idle rate) is enough for a minute hand.
        return self.style.show_seconds or self._flashing or self.inner.animated

    def frame(self, n: int, t: float) -> Frame:
        from .clock import clock_frame, flash_elapsed

        now = self.now()
        second = now.second + now.microsecond / 1e6
        flash = self.test_flash()
        if flash is None:
            flash = flash_elapsed(now.minute, second)
        self._flashing = flash is not None and self.style.flash != "off"
        return clock_frame(self.inner.frame(n, t), self.style, now.hour, now.minute, second, flash)


class EffectScene(Scene):
    """One effect from the library (see effects.py), played from the settings page."""

    animated = True

    def __init__(self, effect_id: str, color: RGB, speed: float = 1.0):
        self.effect_id = effect_id
        self.color = color
        self.speed = speed

    def frame(self, n: int, t: float) -> Frame:
        from .effects import effect_frame

        return effect_frame(self.effect_id, n, t, self.color, self.speed)


def apply_schedule(scene: Scene, settings: "Settings") -> Scene:
    """Wrap a scene in the user's on/off window if the schedule is enabled."""
    if not settings.schedule_enabled:
        return scene
    return ScheduledScene(
        scene, schedule.parse_hhmm(settings.on_time), schedule.parse_hhmm(settings.off_time)
    )
