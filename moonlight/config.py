"""Persistent user settings, stored as JSON."""
from __future__ import annotations

import json
import os
import threading
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Any, Mapping, Optional

from .color import RGB, hex_to_rgb, kelvin_to_rgb
from .schedule import parse_hhmm

LOCATION_SOURCES = ("search", "auto", "device")

DEFAULT_PATH = Path(os.environ.get("MOONLIGHT_CONFIG", "/etc/moonlight/config.json"))


@dataclass
class Settings:
    led_count: int = 30
    gpio_pin: int = 18
    button_pin: Optional[int] = 17  # reset button to GND; None = no button
    brightness: float = 0.6        # global brightness, 0..1
    power_limit_amps: Optional[float] = None  # dim automatically to stay under this; None = no limit
    color_temp_k: int = 4000       # used when `color_hex` is not set
    color_hex: Optional[str] = None
    location_source: str = "search"  # "search" (zip/city), "auto" (internet connection), "device" (browser GPS)
    location_query: str = ""       # what the user typed: zip code or city
    country: str = ""              # optional ISO code ("us") to disambiguate zip codes
    location_name: Optional[str] = None  # resolved place, shown for confirmation
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    timezone: Optional[str] = None
    schedule_enabled: bool = False  # off = moon display is lit around the clock
    on_time: str = "18:00"          # HH:MM local time; may wrap past midnight
    off_time: str = "06:00"         # equal to on_time = on all day
    # Clock drawn over the moon (see clock.py)
    clock_enabled: bool = False
    clock_seconds: bool = True
    clock_hour_color: str = "#FF8C1A"
    clock_minute_color: str = "#3D7BFF"
    clock_second_color: str = "#FF2A2A"
    clock_hour_width: int = 2       # LEDs, 1..5
    clock_minute_width: int = 1
    clock_second_tail: int = 3      # fading LEDs behind the second hand, 0..10
    clock_smooth: bool = True
    clock_markers: str = "quarters"  # off, quarters, hours
    clock_marker_color: str = "#5A5A5A"
    clock_flash: str = "ripple"     # off, pulse, ripple (top of the hour)
    clock_flash_color: str = "#FFFFFF"
    clock_moon_level: float = 0.5   # moon brightness behind the hands, 0..1

    def moon_color(self) -> RGB:
        if self.color_hex:
            return hex_to_rgb(self.color_hex)
        return kelvin_to_rgb(self.color_temp_k)

    def clock_style(self):
        from .clock import ClockStyle

        return ClockStyle(
            hour_color=hex_to_rgb(self.clock_hour_color), minute_color=hex_to_rgb(self.clock_minute_color),
            second_color=hex_to_rgb(self.clock_second_color), marker_color=hex_to_rgb(self.clock_marker_color),
            flash_color=hex_to_rgb(self.clock_flash_color), show_seconds=self.clock_seconds,
            hour_width=self.clock_hour_width, minute_width=self.clock_minute_width,
            second_tail=self.clock_second_tail, smooth=self.clock_smooth, markers=self.clock_markers,
            flash=self.clock_flash, moon_level=self.clock_moon_level,
        )

    def validate(self) -> None:
        if not 1 <= self.led_count <= 1000:
            raise ValueError("led_count must be between 1 and 1000")
        if not 0.0 <= self.brightness <= 1.0:
            raise ValueError("brightness must be between 0 and 1")
        if self.power_limit_amps is not None and not 0.5 <= self.power_limit_amps <= 200:
            raise ValueError("power limit must be between 0.5 and 200 A")
        if not 1000 <= self.color_temp_k <= 40000:
            raise ValueError("color_temp_k must be between 1000 and 40000")
        if self.color_hex:
            hex_to_rgb(self.color_hex)
        parse_hhmm(self.on_time)
        parse_hhmm(self.off_time)
        if self.location_source not in LOCATION_SOURCES:
            raise ValueError("location_source must be search, auto or device")
        if self.latitude is not None and not -90 <= self.latitude <= 90:
            raise ValueError("latitude out of range")
        if self.longitude is not None and not -180 <= self.longitude <= 180:
            raise ValueError("longitude out of range")
        if self.location_source == "device" and (self.latitude is None or self.longitude is None):
            raise ValueError("device location needs latitude and longitude")
        for key in ("clock_hour_color", "clock_minute_color", "clock_second_color", "clock_marker_color",
                    "clock_flash_color"):
            hex_to_rgb(getattr(self, key))
        if not (1 <= self.clock_hour_width <= 5 and 1 <= self.clock_minute_width <= 5):
            raise ValueError("clock hand width must be between 1 and 5")
        if not 0 <= self.clock_second_tail <= 10:
            raise ValueError("second hand tail must be between 0 and 10")
        if self.clock_markers not in ("off", "quarters", "hours"):
            raise ValueError("clock_markers must be off, quarters or hours")
        if self.clock_flash not in ("off", "pulse", "ripple"):
            raise ValueError("clock_flash must be off, pulse or ripple")
        if not 0.0 <= self.clock_moon_level <= 1.0:
            raise ValueError("clock_moon_level must be between 0 and 1")


def load(path: Path = DEFAULT_PATH) -> Settings:
    try:
        raw = json.loads(path.read_text())
    except FileNotFoundError:
        return Settings()
    known = {f.name for f in fields(Settings)}
    settings = Settings(**{k: v for k, v in raw.items() if k in known})
    settings.validate()
    return settings


def save(settings: Settings, path: Path = DEFAULT_PATH) -> None:
    """Write atomically so a power cut never leaves a half-written file."""
    settings.validate()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(settings), indent=2))
    os.replace(tmp, path)


LOCATION_KEYS = ("location_source", "location_query", "country", "latitude", "longitude")
RESOLVED_KEYS = ("latitude", "longitude", "location_name", "timezone")


def _same_location_request(a: Settings, b: Settings) -> bool:
    """Did the user ask for the same location? (Coordinates count only when the device supplied them.)"""
    keys = ["location_source", "location_query", "country"]
    if a.location_source == "device":
        keys += ["latitude", "longitude"]
    return all(getattr(a, k) == getattr(b, k) for k in keys)


class SettingsStore:
    """Thread-safe settings shared by the web server, moon service and LED controller.

    `get()` returns a copy, so callers can never mutate shared state by accident.
    """

    def __init__(self, path: Path = DEFAULT_PATH):
        self.path = path
        self._lock = threading.Lock()
        self._settings = load(path)

    def get(self) -> Settings:
        with self._lock:
            return replace(self._settings)

    def update(self, changes: Mapping[str, Any]) -> Settings:
        """Apply, validate and persist changes. Raises ValueError and keeps the old settings if invalid."""
        with self._lock:
            old = self._settings
            new = replace(old, **changes)
            if any(getattr(new, k) != getattr(old, k) for k in LOCATION_KEYS):
                for k in RESOLVED_KEYS:  # re-resolve the new location (keep coordinates given with it)
                    if k not in changes:
                        setattr(new, k, None)
            new.validate()
            save(new, self.path)
            self._settings = new
            return replace(new)

    def apply_geocode(self, resolved: Settings) -> None:
        """Store geocoding results, unless the user changed the location in the meantime."""
        with self._lock:
            cur = self._settings
            if not _same_location_request(resolved, cur):
                return
            new = replace(cur, **{k: getattr(resolved, k) for k in RESOLVED_KEYS})
            save(new, self.path)
            self._settings = new
