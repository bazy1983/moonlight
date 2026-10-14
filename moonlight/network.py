"""Wi-Fi control. The real NetworkManager backend arrives in milestone 5; `FakeNetwork`
lets the rest of the device run on a development machine and in tests."""
from __future__ import annotations

import logging
from typing import List, Optional

log = logging.getLogger(__name__)

HOTSPOT_SSID = "moonlight-wifi"


class ConnectError(Exception):
    """Shown to the user on the setup page, so keep messages friendly."""


class Network:
    def has_saved_wifi(self) -> bool:
        raise NotImplementedError

    def start_hotspot(self) -> None:
        raise NotImplementedError

    def stop_hotspot(self) -> None:
        raise NotImplementedError

    def connect(self, ssid: str, password: str, timeout: float) -> None:
        """Join a network and wait for an IP address; replaces any saved network.
        Raises ConnectError (and leaves nothing saved) on failure."""
        raise NotImplementedError

    def try_saved(self, timeout: float) -> bool:
        """Bring up the saved network; True once it has an IP address."""
        raise NotImplementedError

    def forget(self) -> None:
        """Delete the saved network."""
        raise NotImplementedError

    def scan(self) -> List[dict]:
        raise NotImplementedError


class FakeNetwork(Network):
    def __init__(self, saved_ssid: Optional[str] = None, password: str = "password"):
        self.saved_ssid = saved_ssid
        self.password = password       # the only password the fake accepts
        self.hotspot = False
        self.saved_reachable = True    # what try_saved() reports
        self.log: List[str] = []

    def _note(self, msg: str) -> None:
        self.log.append(msg)
        log.info("[fake network] %s", msg)

    def has_saved_wifi(self) -> bool:
        return self.saved_ssid is not None

    def start_hotspot(self) -> None:
        self.hotspot = True
        self._note(f"hotspot {HOTSPOT_SSID} up")

    def stop_hotspot(self) -> None:
        self.hotspot = False
        self._note("hotspot down")

    def connect(self, ssid: str, password: str, timeout: float) -> None:
        if password != self.password:
            self._note(f"connect {ssid} failed")
            raise ConnectError(f"Couldn't join “{ssid}”. Check the password and try again.")
        self.saved_ssid = ssid
        self._note(f"connected {ssid}")

    def try_saved(self, timeout: float) -> bool:
        self._note(f"try saved {self.saved_ssid}: {'ok' if self.saved_reachable else 'fail'}")
        return self.saved_reachable

    def forget(self) -> None:
        self._note(f"forget {self.saved_ssid}")
        self.saved_ssid = None

    def scan(self) -> List[dict]:
        return [{"ssid": "Home WiFi", "signal": 80, "secure": True}, {"ssid": "Neighbor", "signal": 30, "secure": True}]
