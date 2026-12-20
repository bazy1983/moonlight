"""Decides what the strip shows in RUN mode and applies settings changes."""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime
from typing import Any, Callable, Dict, Optional

from . import schedule
from .animator import Animator
from .color import RGB, rgb_to_hex
from .config import LOCATION_KEYS, Settings, SettingsStore
from .moon import MoonPhase, zone
from .power import full_moon_amps
from .scenes import BreathingScene, ClockScene, CycleScene, EffectScene, MoonScene, Scene, apply_schedule
from .strip import Strip
from .watchdog import ALERT, ConnStatus
from .watchdog import SETUP as LEVEL_SETUP

log = logging.getLogger(__name__)

PREVIEW_SECONDS = 20.0


class Lamp:
    def __init__(
        self,
        store: SettingsStore,
        animator: Animator,
        strip_factory: Callable[[Settings], Strip],
        on_reset_wifi: Optional[Callable[[], None]] = None,
        clock_ok: Callable[[], bool] = lambda: True,
    ):
        self.store = store
        self.animator = animator
        self.strip_factory = strip_factory
        self.on_reset_wifi = on_reset_wifi
        self.clock_ok = clock_ok
        self.moon = None                    # MoonService, attached after construction
        self.mode: Optional[str] = None     # set by Device
        self.phase: Optional[MoonPhase] = None
        self.offline_alert = False          # set from the connectivity watchdog
        self._override: Optional[Scene] = None  # setup / connecting patterns
        self.online: Optional[bool] = None
        self.last_online: Optional[str] = None
        self._preview_timer: Optional[threading.Timer] = None
        self._flash_test_at: Optional[float] = None  # monotonic time "Try it" was pressed
        self._effect: Optional[Dict[str, Any]] = None  # the effect playing from the page, if any
        self._effect_timer: Optional[threading.Timer] = None
        self._lock = threading.RLock()

    # --- inputs -------------------------------------------------------------

    def on_moon_update(self, phase: MoonPhase) -> None:
        with self._lock:
            self.phase = phase
            self.refresh()

    def update_settings(self, changes: Dict[str, Any]) -> Settings:
        with self._lock:
            old = self.store.get()
            new = self.store.update(changes)
            if (new.led_count, new.gpio_pin) != (old.led_count, old.gpio_pin):
                self.animator.replace_strip(lambda: self.strip_factory(new))
            if any(getattr(new, k) != getattr(old, k) for k in LOCATION_KEYS) and self.moon:
                self.moon.invalidate()
            self.refresh()
            return new

    def preview(self, seconds: float = PREVIEW_SECONDS) -> None:
        """Play a whole lunar month on the strip, then go back to normal."""
        with self._lock:
            self._cancel_preview()
            self.animator.set_scene(CycleScene(self.store.get().moon_color(), duration=seconds / 2))
            self._preview_timer = threading.Timer(seconds, self._end_preview)
            self._preview_timer.daemon = True
            self._preview_timer.start()

    def play_effect(self, effect_id: str, color: RGB, speed: float = 1.0, minutes: int = 0) -> None:
        """Play an effect from the library instead of the moon, for `minutes` (0 = until stopped).
        It shows even outside the schedule's hours or during the offline alert: someone asked for it."""
        with self._lock:
            self._cancel_preview()
            self._cancel_effect_timer()
            self._effect = {"id": effect_id, "color": rgb_to_hex(color), "speed": speed, "minutes": minutes,
                            "until": time.time() + minutes * 60 if minutes else None}
            self._effect_scene = EffectScene(effect_id, color, speed)
            if minutes:
                self._effect_timer = threading.Timer(minutes * 60.0, self.stop_effect)
                self._effect_timer.daemon = True
                self._effect_timer.start()
            self.refresh()

    def stop_effect(self) -> None:
        with self._lock:
            self._cancel_effect_timer()
            if self._effect is not None:
                self._effect = None
                self.refresh()

    def _cancel_effect_timer(self) -> None:
        if self._effect_timer is not None:
            self._effect_timer.cancel()
            self._effect_timer = None

    def test_flash(self) -> None:
        """Play the clock's top-of-the-hour flash now, so it can be tried out on the settings page."""
        self._flash_test_at = time.monotonic()
        self.animator.set_scene(self.animator.scene)  # wake it to animate (scene time restarts; clock ignores it)

    def _flash_test_elapsed(self) -> Optional[float]:
        if self._flash_test_at is None:
            return None
        elapsed = time.monotonic() - self._flash_test_at
        return elapsed if elapsed < 3.0 else None

    def set_override(self, scene: Optional[Scene]) -> None:
        """Show a status pattern (setup pulse, connecting progress) instead of the moon."""
        with self._lock:
            self._cancel_preview()
            self._override = scene
            self.refresh()

    def update_connectivity(self, status: ConnStatus) -> None:
        with self._lock:
            self.online, self.last_online = status.online, status.last_online
            alert = status.level in (ALERT, LEVEL_SETUP)
            if alert != self.offline_alert:
                self.offline_alert = alert
                self.refresh()

    def reset_wifi(self) -> None:
        if self.on_reset_wifi:
            self.on_reset_wifi()
        else:
            log.warning("reset Wi-Fi requested, but setup mode is not wired up yet")

    # --- output -------------------------------------------------------------

    def refresh(self) -> None:
        with self._lock:
            s = self.store.get()
            self.animator.brightness = s.brightness
            self.animator.power_limit_amps = s.power_limit_amps
            if self._override is not None:
                self.animator.set_scene(self._override)
                return
            if self._preview_timer is not None:
                return  # the preview finishes on its own
            if self._effect is not None:
                if self.animator.scene is not self._effect_scene:
                    self.animator.set_scene(self._effect_scene)  # don't restart it on settings changes
                return
            if self.offline_alert:
                scene = BreathingScene()
            elif self.phase:
                scene = MoonScene(self.phase.illumination, self.phase.waxing, s.moon_color())
            else:
                scene = MoonScene(0.0, True, s.moon_color())  # dark until the first phase arrives
            if s.clock_enabled and not self.offline_alert and self.clock_ok():
                tz = zone(s)
                scene = ClockScene(scene, s.clock_style(), now=lambda: datetime.now(tz),
                                   test_flash=self._flash_test_elapsed)
            if self.clock_ok():  # without NTP the time is wrong: stay on rather than guess
                scene = apply_schedule(scene, s)
            self.animator.set_scene(scene)

    def status(self) -> Dict[str, Any]:
        s = self.store.get()
        start, stop = schedule.parse_hhmm(s.on_time), schedule.parse_hhmm(s.off_time)
        now = datetime.now(zone(s)).time()
        p = self.phase
        return {
            "mode": self.mode,
            "phase": None if p is None else {
                "date": p.date,
                "name": p.phase_name,
                "illumination": p.illumination,
                "waxing": p.waxing,
                "source": p.source,
            },
            "location_name": s.location_name,
            "timezone": s.timezone,
            "color": rgb_to_hex(s.moon_color()),
            "schedule_minutes": int(schedule.duration(start, stop).total_seconds() // 60),
            "lit_now": (not s.schedule_enabled) or schedule.is_on(now, start, stop),
            "previewing": self._preview_timer is not None,
            "effect": None if self._effect is None else dict(self._effect),
            "online": self.online,
            "last_online": self.last_online,
            "offline_alert": self.offline_alert,
            "full_moon_amps": round(full_moon_amps(s.led_count, s.moon_color(), s.brightness), 2),
            "power_limit_amps": s.power_limit_amps,
            "power_limited": self.animator.limited,
        }

    def frame_hex(self) -> list:
        return [rgb_to_hex(px) for px in self.animator.last_raw_frame]

    # --- internals ----------------------------------------------------------

    def _cancel_preview(self) -> None:
        if self._preview_timer is not None:
            self._preview_timer.cancel()
            self._preview_timer = None

    def _end_preview(self) -> None:
        with self._lock:
            self._preview_timer = None
            self.refresh()
