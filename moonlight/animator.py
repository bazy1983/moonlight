"""Background thread that renders the active scene to the strip."""
from __future__ import annotations

import threading
import time
from typing import Callable, Optional

from .power import limit_factor
from .render import Frame
from .scenes import Scene
from .strip import Strip


class Animator:
    IDLE_INTERVAL = 1.0  # static scenes: re-check once a second (catches schedule edges)

    def __init__(self, strip: Strip, brightness: float = 1.0, fps: float = 20.0):
        self.strip = strip
        self.brightness = brightness
        self.power_limit_amps: Optional[float] = None
        self.limited = False  # True while the power limit is dimming the output
        self.fps = fps
        self._scene: Optional[Scene] = None
        self._scene_start = 0.0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_frame: Optional[Frame] = None
        self.last_raw_frame: Frame = []  # before brightness, for the web preview

    def set_scene(self, scene: Scene) -> None:
        """Switch scenes; time `t` passed to the new scene restarts at 0."""
        with self._lock:
            self._scene = scene
            self._scene_start = time.monotonic()
        self._wake.set()

    @property
    def scene(self) -> Optional[Scene]:
        return self._scene

    def replace_strip(self, factory: Callable[[], Strip]) -> None:
        """Swap the output (e.g. after the LED count changed). The old strip is released
        before the new one is created, since both would claim the same DMA channel."""
        with self._lock:
            self.strip.close()
            self.strip = factory()
            self._last_frame = None

    def render_once(self) -> None:
        with self._lock:
            scene, start, strip = self._scene, self._scene_start, self.strip
            if scene is None:
                return
            frame = scene.frame(strip.count, time.monotonic() - start)
            self.last_raw_frame = frame
            factor = limit_factor(frame, self.brightness, self.power_limit_amps)
            self.limited = factor < self.brightness
            if factor < 1.0:  # inline math: 4x faster than scale() per pixel on a Pi Zero
                f = factor
                frame = [(int(r * f + 0.5), int(g * f + 0.5), int(b * f + 0.5)) for r, g, b in frame]
            if frame != self._last_frame:  # static scenes cost almost nothing
                strip.show(frame)
                self._last_frame = frame

    def _run(self) -> None:
        while not self._stop.is_set():
            started = time.monotonic()
            self.render_once()
            scene = self._scene
            interval = 1.0 / self.fps if scene is not None and scene.animated else self.IDLE_INTERVAL
            self._wake.wait(max(0.0, interval - (time.monotonic() - started)))
            self._wake.clear()

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="animator", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join()
        self.strip.close()
