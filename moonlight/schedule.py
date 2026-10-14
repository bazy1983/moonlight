"""Daily on/off window for the moon display, e.g. 18:00 → 06:00 (wraps past midnight)."""
from __future__ import annotations

from datetime import datetime, time, timedelta


def parse_hhmm(value: str) -> time:
    try:
        hh, mm = value.strip().split(":")
        return time(int(hh), int(mm))
    except (ValueError, AttributeError):
        raise ValueError(f"time must be HH:MM, got {value!r}") from None


def _minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def is_on(now: time, start: time, stop: time) -> bool:
    """True if `now` is inside [start, stop). start == stop means on all day."""
    s, e, n = _minutes(start), _minutes(stop), _minutes(now)
    if s == e:
        return True
    if s < e:
        return s <= n < e
    return n >= s or n < e  # window crosses midnight


def duration(start: time, stop: time) -> timedelta:
    """Length of the window; start == stop is a full day."""
    minutes = (_minutes(stop) - _minutes(start)) % (24 * 60)
    return timedelta(minutes=minutes or 24 * 60)


def stop_for_duration(start: time, length: timedelta) -> time:
    """Stop time that gives a window of `length` from `start` (for a 'how long' input)."""
    total = int(length.total_seconds() // 60)
    if not 0 < total <= 24 * 60:
        raise ValueError("duration must be between 1 minute and 24 hours")
    end = (datetime.combine(datetime.min, start) + timedelta(minutes=total)).time()
    return end
