"""Is the internet reachable? Is the system clock trustworthy?"""
from __future__ import annotations

import logging
import subprocess
import sys
import urllib.request
from typing import Callable, Iterable, Tuple

from .http import USER_AGENT

log = logging.getLogger(__name__)

# Plain HTTP on purpose: it works before NTP has fixed the clock (TLS would reject certificates),
# and a hotel/captive portal answers with a redirect or login page, which correctly counts as offline.
ENDPOINTS: Tuple[Tuple[str, int, bytes], ...] = (
    ("http://connectivitycheck.gstatic.com/generate_204", 204, b""),
    ("http://captive.apple.com/hotspot-detect.html", 200, b"Success"),
    ("http://www.msftconnecttest.com/connecttest.txt", 200, b"Microsoft Connect Test"),
)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # a redirect means a captive portal, not the internet


_opener = urllib.request.build_opener(_NoRedirect)


def internet_ok(endpoints: Iterable = ENDPOINTS, timeout: float = 8.0) -> bool:
    """True if any endpoint answers exactly as expected."""
    for url, status, marker in endpoints:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with _opener.open(req, timeout=timeout) as resp:
                if resp.status == status and marker in resp.read(512):
                    return True
        except Exception as e:
            log.debug("probe %s failed: %s", url, e)
    return False


class ClockWatcher:
    """True once NTP has synchronized the clock (the Pi has no battery-backed clock).

    Latches: once synced it stays True, so callers can poll it cheaply.
    """

    def __init__(self, query: Callable[[], bool] = None):
        self._query = query or _ntp_synchronized
        self._synced = False

    def __call__(self) -> bool:
        if not self._synced:
            self._synced = self._query()
        return self._synced


def _ntp_synchronized() -> bool:
    if sys.platform != "linux":
        return True  # development machines keep real time
    try:
        out = subprocess.run(
            ["timedatectl", "show", "-p", "NTPSynchronized", "--value"],
            capture_output=True, text=True, timeout=5,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return True  # no timedatectl: nothing better to go on
    return out == "yes"
