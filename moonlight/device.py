"""Top-level state machine: SETUP (hotspot + portal) → CONNECTING → RUN, and back.

See docs/PLAN.md for the diagram and progress stages.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable, List, Optional

from .config import SettingsStore
from .lamp import Lamp
from .moon import MoonService
from .network import ConnectError, Network
from .scenes import ProgressScene, setup_scene
from .watchdog import SETUP as LEVEL_SETUP
from .watchdog import ConnStatus, Watchdog

log = logging.getLogger(__name__)

SETUP, CONNECTING, RUN = "setup", "connecting", "run"


def _spawn(target: Callable, *args) -> None:
    threading.Thread(target=target, args=args, daemon=True).start()


class Device:
    WIFI_TIMEOUT = 60          # join + DHCP
    ONLINE_TIMEOUT = 90        # internet reachable + clock synced, after joining
    RETRY_SAVED_EVERY = 15 * 60
    PORTAL_IDLE = 5 * 60       # don't drop the hotspot while someone is using the portal
    DONE_PAUSE = 1.5           # let the user see 100 %
    HANDOFF_DELAY = 3          # let the portal page get its reply before the hotspot goes away

    def __init__(
        self,
        store: SettingsStore,
        lamp: Lamp,
        moon: MoonService,
        watchdog: Watchdog,
        network: Network,
        internet_ok: Callable[[], bool],
        clock_ok: Callable[[], bool],
        spawn: Callable = _spawn,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ):
        self.store = store
        self.lamp = lamp
        self.moon = moon
        self.watchdog = watchdog
        self.network = network
        self.internet_ok = internet_ok
        self.clock_ok = clock_ok
        self.spawn = spawn
        self.sleep = sleep
        self.monotonic = monotonic

        self.mode: Optional[str] = None
        self.setup_error: Optional[str] = None
        self.networks: List[dict] = []   # scanned before the hotspot starts
        self.joining: Optional[str] = None
        self.progress: Optional[ProgressScene] = None
        self._lock = threading.RLock()
        self._leave_setup = threading.Event()
        self._portal_seen = -1e18
        self._clock_was_ok = False

        lamp.on_reset_wifi = self.reset_wifi
        watchdog.on_check = self.on_connectivity

    # --- entering modes -----------------------------------------------------

    def start(self) -> None:
        if self.network.has_saved_wifi():
            self.enter_run()
        else:
            self.enter_setup()

    def enter_run(self) -> None:
        with self._lock:
            self._set_mode(RUN)
            self._leave_setup.set()
            self.setup_error = None
            self.progress = None
            self.lamp.set_override(None)
            self.watchdog.start()

    def enter_setup(self, error: Optional[str] = None) -> None:
        with self._lock:
            if self.mode == SETUP:
                self.setup_error = error or self.setup_error
                return
            self._set_mode(SETUP)
            self.setup_error = error
            self.watchdog.stop()
            self.lamp.set_override(setup_scene())
            self._scan()
            self.network.start_hotspot()
            self._leave_setup = threading.Event()
            if self.network.has_saved_wifi():
                self.spawn(self._retry_saved_loop, self._leave_setup)

    def _scan(self) -> None:
        try:
            self.networks = self.network.scan()
        except Exception as e:
            log.warning("Wi-Fi scan failed: %s", e)

    def rescan(self) -> None:
        """Portal "Rescan" button. The radio can't scan while hosting, so the hotspot blinks off."""
        with self._lock:
            if self.mode != SETUP:
                return
            self.sleep(self.HANDOFF_DELAY)
            self.network.stop_hotspot()
            self._scan()
            self.network.start_hotspot()

    def reset_wifi(self) -> None:
        """Settings page button / long press on the reset button: forget Wi-Fi, start setup."""
        log.info("Wi-Fi reset requested")
        with self._lock:
            if self.mode == SETUP:
                return
            self.network.forget()
        self.enter_setup()

    # --- setup → connecting → run ------------------------------------------

    def submit_setup(self, ssid: str, password: str, location: str, country: str = "",
                     auto_location: bool = False) -> None:
        """Called by the captive portal form. `auto_location`: detect it once online."""
        ssid, location = ssid.strip(), location.strip()
        if not ssid:
            raise ValueError("Choose a Wi-Fi network.")
        if not location and not auto_location:
            raise ValueError("Enter your zip code or city, or use your current location.")
        if password and not 8 <= len(password) <= 63:
            raise ValueError("Wi-Fi passwords are 8 to 63 characters.")
        with self._lock:
            if self.mode != SETUP:
                raise ValueError("The lamp is not in setup mode.")
            self._set_mode(CONNECTING)
            self._leave_setup.set()
            self.setup_error = None
            self.joining = ssid
            self.progress = ProgressScene()
            self.lamp.set_override(self.progress)
        # Save the location right away so it survives a failed attempt.
        if auto_location:
            self.store.update({"location_source": "auto", "location_query": "", "country": ""})
        else:
            self.store.update({"location_source": "search", "location_query": location,
                               "country": country.strip().lower()})
        self.spawn(self._connect, ssid, password)

    def _stage(self, value: float) -> None:
        if self.progress:
            self.progress.set_progress(value)

    def _connect(self, ssid: str, password: str) -> None:
        try:
            self._stage(0.0)
            self.sleep(self.HANDOFF_DELAY)
            self.network.stop_hotspot()
            self._stage(0.2)
            self.network.connect(ssid, password, self.WIFI_TIMEOUT)
            self._stage(0.4)
            if not self._wait_online(self.ONLINE_TIMEOUT):
                self.network.forget()
                raise ConnectError(f"Joined “{ssid}”, but it has no internet connection.")
            self._stage(0.6)
            try:
                self.moon.resolve_location()
            except Exception as e:
                log.warning("location lookup failed during setup: %s", e)
            self._stage(0.8)
            self.moon.refresh_now()
            self._stage(1.0)
            self.sleep(self.DONE_PAUSE)
            self.watchdog.reset()
            self.enter_run()
        except ConnectError as e:
            log.warning("setup failed: %s", e)
            with self._lock:
                self.mode = None  # allow enter_setup to run fully again
            self.enter_setup(error=str(e))
        except Exception:
            log.exception("setup failed unexpectedly")
            with self._lock:
                self.mode = None
            self.enter_setup(error="Something went wrong. Please try again.")

    def _wait_online(self, timeout: float) -> bool:
        deadline = self.monotonic() + timeout
        while True:
            if self.internet_ok() and self.clock_ok():
                return True
            if self.monotonic() >= deadline:
                return False
            self.sleep(3)

    # --- in setup mode: periodically try the old network again ---------------

    def note_portal_activity(self) -> None:
        self._portal_seen = self.monotonic()

    def _retry_saved_loop(self, leave: threading.Event) -> None:
        while not leave.wait(self.RETRY_SAVED_EVERY):
            self.retry_saved_once()

    def retry_saved_once(self) -> bool:
        with self._lock:
            if self.mode != SETUP or not self.network.has_saved_wifi():
                return False
            if self.monotonic() - self._portal_seen < self.PORTAL_IDLE:
                return False  # someone is setting the lamp up right now
            self.network.stop_hotspot()
            ok = self.network.try_saved(self.WIFI_TIMEOUT) and self._wait_online(self.ONLINE_TIMEOUT)
            if not ok:
                self.network.start_hotspot()
                return False
            log.info("saved Wi-Fi is back, leaving setup mode")
            self.mode = None
        self.watchdog.reset()
        self.enter_run()
        return True

    # --- watchdog ----------------------------------------------------------

    def on_connectivity(self, status: ConnStatus) -> None:
        self.lamp.update_connectivity(status)
        if not self._clock_was_ok and self.clock_ok():
            self._clock_was_ok = True
            self.lamp.refresh()      # schedule can be trusted now
            self.moon.invalidate()   # and the date is right
        if status.level == LEVEL_SETUP and self.mode == RUN:
            log.warning("offline for %.1f days, starting setup mode", status.offline_seconds / 86400)
            self.spawn(self.enter_setup)

    def _set_mode(self, mode: str) -> None:
        log.info("mode: %s → %s", self.mode, mode)
        self.mode = mode
        self.lamp.mode = mode
