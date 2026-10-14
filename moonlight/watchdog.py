"""Tracks how long the internet has been unreachable and escalates.

Levels: ok → offline → alert (≥ 5 h, red breathing) → setup (≥ 2 days, back to setup mode).

Offline time is accumulated from the monotonic clock while the lamp is running and saved to
disk, so a reboot doesn't reset it. Time spent powered off is not counted (the Pi has no
battery-backed clock to measure it with).
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

log = logging.getLogger(__name__)

OK, OFFLINE, ALERT, SETUP = "ok", "offline", "alert", "setup"


@dataclass
class ConnStatus:
    online: Optional[bool]   # None until the first check
    offline_seconds: float
    last_online: Optional[str]
    level: str


class Watchdog:
    def __init__(
        self,
        probe: Callable[[], bool],
        state_path: Path,
        on_check: Callable[[ConnStatus], None],
        alert_after: float = 5 * 3600,
        setup_after: float = 48 * 3600,
        interval: float = 60,
        grace: float = 180,
        persist_every: float = 300,
        monotonic: Callable[[], float] = time.monotonic,
        wall: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ):
        self.probe = probe
        self.state_path = state_path
        self.on_check = on_check  # called after every check
        self.alert_after = alert_after
        self.setup_after = setup_after
        self.interval = interval
        # After (re)starting, Wi-Fi needs a moment to come up; don't escalate on stale saved
        # offline time until we've been checking for this long.
        self.grace = grace
        self.persist_every = persist_every
        self.monotonic = monotonic
        self.wall = wall

        saved = self._load()
        self.offline_seconds = float(saved.get("offline_seconds", 0.0))
        self.last_online: Optional[str] = saved.get("last_online")
        self.online: Optional[bool] = None
        self.level: Optional[str] = None
        self._session_start: Optional[float] = None
        self._last_check: Optional[float] = None
        self._last_persist = 0.0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    @property
    def status(self) -> ConnStatus:
        return ConnStatus(self.online, self.offline_seconds, self.last_online, self.level or OFFLINE)

    def reset(self) -> None:
        """Fresh start after a successful (re)connection."""
        with self._lock:
            self.offline_seconds = 0.0
            self.last_online = self.wall().isoformat(timespec="seconds")
            self._persist()

    def check(self) -> ConnStatus:
        ok = self.probe()
        with self._lock:
            now = self.monotonic()
            if self._session_start is None:
                self._session_start = now
            if ok:
                was_offline = self.offline_seconds > 0 or self.online is False
                self.offline_seconds = 0.0
                self.last_online = self.wall().isoformat(timespec="seconds")
                if was_offline or self.online is None:
                    self._persist()
            else:
                if self._last_check is not None:
                    self.offline_seconds += now - self._last_check
                if now - self._last_persist >= self.persist_every or self.online is not False:
                    self._persist()
            self._last_check = now
            self.online = ok
            level = self._level(ok, now)
            changed = level != self.level
            self.level = level
            status = self.status
        if changed:
            log.info("connectivity: %s (offline %.0f min)", level, status.offline_seconds / 60)
        self.on_check(status)
        return status

    def _level(self, ok: bool, now: float) -> str:
        if ok:
            return OK
        if now - self._session_start < self.grace:
            return OFFLINE
        if self.offline_seconds >= self.setup_after:
            return SETUP
        if self.offline_seconds >= self.alert_after:
            return ALERT
        return OFFLINE

    # --- persistence --------------------------------------------------------

    def _load(self) -> dict:
        try:
            return json.loads(self.state_path.read_text())
        except (OSError, ValueError):
            return {}

    def _persist(self) -> None:
        self._last_persist = self.monotonic()
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"offline_seconds": self.offline_seconds, "last_online": self.last_online}))
            os.replace(tmp, self.state_path)
        except OSError as e:
            log.warning("could not save connectivity state: %s", e)

    # --- thread -------------------------------------------------------------

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        with self._lock:
            self._session_start = None
            self._last_check = None
            self.level = None
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="watchdog", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread and thread is not threading.current_thread():
            thread.join()
        with self._lock:
            self._persist()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.check()
            except Exception:
                log.exception("watchdog check failed")
            self._stop.wait(self.interval)
