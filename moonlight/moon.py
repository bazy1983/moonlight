"""Today's moon phase: USNO API once a day, local calculation as fallback, cached on disk."""
from __future__ import annotations

import json
import logging
import os
import threading
import time as _time
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timezone, tzinfo
from pathlib import Path
from typing import Callable, Optional

from . import moon_calc
from .config import Settings
from .geocode import geocode, ip_locate, reverse
from .http import get_json

log = logging.getLogger(__name__)

USNO_URL = "https://aa.usno.navy.mil/api/rstt/oneday"
STATE_DIR = Path(os.environ.get("MOONLIGHT_STATE_DIR", "/var/lib/moonlight"))


@dataclass
class MoonPhase:
    date: str            # local date, ISO format
    illumination: float  # 0..1
    waxing: bool
    phase_name: str      # e.g. "Waxing Gibbous"
    source: str          # "usno" or "local"


def zone(settings: Settings) -> tzinfo:
    if settings.timezone:
        try:
            from zoneinfo import ZoneInfo
            return ZoneInfo(settings.timezone)
        except Exception:
            log.warning("unknown time zone %r, using system zone", settings.timezone)
    return datetime.now().astimezone().tzinfo


def _local_noon(day: date, tz: tzinfo) -> datetime:
    # USNO reports illumination for local noon; the fallback uses the same instant.
    return datetime.combine(day, time(12), tz)


def _name_for(fraction: float, waxing: bool) -> str:
    if fraction < 0.02:
        return "New Moon"
    if fraction > 0.98:
        return "Full Moon"
    if 0.45 <= fraction <= 0.55:
        return "First Quarter" if waxing else "Last Quarter"
    shape = "Crescent" if fraction < 0.5 else "Gibbous"
    return f"{'Waxing' if waxing else 'Waning'} {shape}"


def local_phase(day: date, tz: tzinfo) -> MoonPhase:
    fraction, waxing = moon_calc.illumination(_local_noon(day, tz))
    return MoonPhase(day.isoformat(), round(fraction, 4), waxing, _name_for(fraction, waxing), "local")


def fetch_usno(day: date, lat: float, lon: float, tz: tzinfo, fetch: Callable = get_json) -> MoonPhase:
    offset_hours = _local_noon(day, tz).utcoffset().total_seconds() / 3600
    data = fetch(USNO_URL, {
        "date": day.isoformat(),
        "coords": f"{lat},{lon}",
        "tz": f"{offset_hours:g}",
        "dst": "false",  # offset above already includes DST
    })["properties"]["data"]
    name = data["curphase"]
    fraction = float(str(data["fracillum"]).rstrip("%")) / 100.0
    lowered = name.lower()
    if "waxing" in lowered or "first" in lowered:
        waxing = True
    elif "waning" in lowered or "last" in lowered or "third" in lowered:
        waxing = False
    else:  # New/Full Moon day: direction doesn't change the display, but keep it accurate
        waxing = moon_calc.illumination(_local_noon(day, tz))[1]
    return MoonPhase(day.isoformat(), fraction, waxing, name, "usno")


class MoonService:
    """Keeps today's phase current.

    Checks every few minutes whether the local date changed; hits the network only when it did
    (or when the last USNO attempt failed, every RETRY_SECONDS). When the location setting
    changes, clear latitude/longitude and call `invalidate()`.
    """

    RETRY_SECONDS = 30 * 60
    CHECK_SECONDS = 10 * 60

    def __init__(
        self,
        get_settings: Callable[[], Settings],
        save_settings: Callable[[Settings], None],
        on_update: Callable[[MoonPhase], None],
        cache_path: Path = STATE_DIR / "moon.json",
        fetch: Callable = get_json,
        clock_ok: Callable[[], bool] = lambda: True,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        monotonic: Callable[[], float] = _time.monotonic,
    ):
        self.get_settings = get_settings
        self.save_settings = save_settings
        self.on_update = on_update
        self.cache_path = cache_path
        self.fetch = fetch
        self.clock_ok = clock_ok
        self.now = now
        self.monotonic = monotonic
        self._phase = self._load_cache()
        self._last_attempt: Optional[float] = None
        self._force = False
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._tick_lock = threading.Lock()

    @property
    def current(self) -> Optional[MoonPhase]:
        return self._phase

    def invalidate(self) -> None:
        self._force = True
        self._wake.set()

    def resolve_location(self) -> None:
        """Geocode now if needed (setup flow); raises on failure."""
        with self._tick_lock:
            self._ensure_location(self.get_settings())

    def refresh_now(self) -> MoonPhase:
        """Fetch today's phase now, regardless of the cache (setup flow)."""
        with self._tick_lock:
            self._force = False
            self._last_attempt = self.monotonic()
            phase = self._refresh(self.get_settings())
            self._set(phase)
            return phase

    def tick(self) -> None:
        with self._tick_lock:
            self._tick()

    def _tick(self) -> None:
        if not self.clock_ok():
            return  # wrong clock = wrong date; keep showing the cached phase
        settings = self.get_settings()
        today = self.now().astimezone(zone(settings)).date().isoformat()
        cur = self._phase
        if not self._force and cur and cur.date == today:
            if cur.source == "usno":
                return
            if self._last_attempt is not None and self.monotonic() - self._last_attempt < self.RETRY_SECONDS:
                return
        self._force = False
        self._last_attempt = self.monotonic()
        self._set(self._refresh(settings))

    def _refresh(self, settings: Settings) -> MoonPhase:
        try:
            settings = self._ensure_location(settings)
        except Exception as e:
            log.warning("geocoding %r failed: %s", settings.location_query, e)
        tz = zone(settings)
        day = self.now().astimezone(tz).date()
        if settings.latitude is not None and settings.longitude is not None:
            try:
                return fetch_usno(day, settings.latitude, settings.longitude, tz, self.fetch)
            except Exception as e:
                log.warning("USNO fetch failed, using local calculation: %s", e)
        return local_phase(day, tz)

    def _ensure_location(self, settings: Settings) -> Settings:
        if settings.latitude is not None and settings.timezone:
            return settings
        if settings.location_source == "device" and settings.latitude is not None:
            loc = reverse(settings.latitude, settings.longitude, self.fetch)
        elif settings.location_source == "auto":
            loc = ip_locate(self.fetch)
        elif settings.location_query:
            loc = geocode(settings.location_query, settings.country, self.fetch)
        else:
            return settings
        settings.latitude, settings.longitude = loc.latitude, loc.longitude
        settings.location_name, settings.timezone = loc.name, loc.timezone
        self.save_settings(settings)
        log.info("location (%s %r) resolved to %s (%s)", settings.location_source, settings.location_query,
                 loc.name, loc.timezone)
        return settings

    def _set(self, phase: MoonPhase) -> None:
        self._phase = phase
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.cache_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(asdict(phase)))
            os.replace(tmp, self.cache_path)
        except OSError as e:
            log.warning("could not write moon cache: %s", e)
        self.on_update(phase)

    def _load_cache(self) -> Optional[MoonPhase]:
        try:
            return MoonPhase(**json.loads(self.cache_path.read_text()))
        except (OSError, ValueError, TypeError):
            return None

    def run(self) -> None:
        if self._phase:
            self.on_update(self._phase)  # show yesterday's/cached phase right away
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:
                log.exception("moon service tick failed")
            self._wake.wait(self.CHECK_SECONDS)
            self._wake.clear()

    def start(self) -> threading.Thread:
        thread = threading.Thread(target=self.run, name="moon", daemon=True)
        thread.start()
        return thread

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
