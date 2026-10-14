"""Tiny JSON-over-HTTPS helper (stdlib only, so nothing to compile on the Pi)."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any, Mapping, Optional

USER_AGENT = "moonlight-lamp/0.1 (Raspberry Pi moon-phase lamp)"


def get_json(url: str, params: Optional[Mapping[str, Any]] = None, timeout: float = 15.0) -> Any:
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)
