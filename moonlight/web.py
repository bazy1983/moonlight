"""Settings web page + JSON API (stdlib http.server; one small process on the Pi Zero).

  GET  /               settings page
  GET  /api/status     moon phase, location, connectivity, schedule state
  GET  /api/settings   current settings
  POST /api/settings   partial update, e.g. {"brightness": 0.4}
  GET  /api/frame      current LED colors, for the live preview on the page
  POST /api/preview    play a lunar month on the strip
  POST /api/reset-wifi go back to setup mode
  POST /api/clock/flash play the top-of-the-hour flash now ("Try it")
  GET  /api/effects    the effects library
  POST /api/effect     play one: {"id", "color": "#RRGGBB", "speed": 0.25..3, "minutes": 0 = until stopped}
  POST /api/effect/stop  back to the moon
  GET  /api/update     software version, latest release, update progress
  POST /api/update/check    ask GitHub for the latest release
  POST /api/update/install  download and install it (the lamp restarts)

In setup mode (hotspot running) the same server is the captive portal instead:
  GET  /               setup page
  GET  /api/portal     scanned networks, last error
  POST /api/setup      {"ssid", "password", "location", "country"}
  POST /api/rescan     rescan Wi-Fi (the hotspot blinks off for a few seconds)
  anything else, or any other host name → redirect to the portal, which makes phones pop it up
"""
from __future__ import annotations

import json
import logging
import socket
import threading
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from . import effects
from .color import RGB, hex_to_rgb
from .lamp import Lamp
from .nm import HOTSPOT_IP

log = logging.getLogger(__name__)

STATIC = Path(__file__).parent / "static"
MAX_BODY = 4096

# What the page may change, and the JSON types each field accepts.
EDITABLE = {
    "led_count": (int,),
    "brightness": (int, float),
    "power_limit_amps": (int, float, type(None)),
    "color_temp_k": (int,),
    "color_hex": (str, type(None)),
    "schedule_enabled": (bool,),
    "on_time": (str,),
    "off_time": (str,),
    "location_source": (str,),
    "location_query": (str,),
    "latitude": (int, float, type(None)),
    "longitude": (int, float, type(None)),
    "country": (str,),
    "clock_enabled": (bool,),
    "clock_seconds": (bool,),
    "clock_hour_color": (str,),
    "clock_minute_color": (str,),
    "clock_second_color": (str,),
    "clock_hour_width": (int,),
    "clock_minute_width": (int,),
    "clock_second_tail": (int,),
    "clock_smooth": (bool,),
    "clock_markers": (str,),
    "clock_marker_color": (str,),
    "clock_flash": (str,),
    "clock_flash_color": (str,),
    "clock_moon_level": (int, float),
}


def clean_changes(body: Any) -> Dict[str, Any]:
    if not isinstance(body, dict) or not body:
        raise ValueError("expected a JSON object of settings")
    changes: Dict[str, Any] = {}
    for key, value in body.items():
        if key not in EDITABLE:
            raise ValueError(f"unknown or read-only setting: {key}")
        types = EDITABLE[key]
        if not isinstance(value, types) or (isinstance(value, bool) and bool not in types):
            raise ValueError(f"wrong type for {key}")
        if isinstance(value, str):
            value = value.strip()
            if len(value) > 100:
                raise ValueError(f"{key} is too long")
        if key == "color_hex" and value == "":
            value = None
        if key in ("brightness", "power_limit_amps", "latitude", "longitude", "clock_moon_level") and value is not None:
            value = float(value)
        changes[key] = value
    return changes


def effect_request(body: Any) -> Tuple[str, RGB, float, int]:
    """Validate a POST /api/effect body; raises ValueError with a message for the page."""
    if not isinstance(body, dict):
        raise ValueError("expected a JSON object")
    effect_id = body.get("id")
    if effect_id not in effects.BY_ID:
        raise ValueError("unknown effect")
    color = body.get("color", "#FFFFFF")
    if not isinstance(color, str):
        raise ValueError("color must be a hex string")
    color = hex_to_rgb(color)
    speed, minutes = body.get("speed", 1.0), body.get("minutes", 0)
    if isinstance(speed, bool) or not isinstance(speed, (int, float)) or not effects.MIN_SPEED <= speed <= effects.MAX_SPEED:
        raise ValueError(f"speed must be between {effects.MIN_SPEED} and {effects.MAX_SPEED}")
    if isinstance(minutes, bool) or not isinstance(minutes, int) or not 0 <= minutes <= effects.MAX_MINUTES:
        raise ValueError(f"minutes must be a whole number from 0 to {effects.MAX_MINUTES}")
    return effect_id, color, float(speed), minutes


def _text(body: Any, key: str, limit: int = 100) -> str:
    value = body.get(key, "") if isinstance(body, dict) else ""
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f"invalid {key}")
    return value


def make_handler(lamp: Lamp, device=None, updater=None):
    portal_url = f"http://{HOTSPOT_IP}/"
    hostname = socket.gethostname().split(".")[0]

    def in_setup() -> bool:
        return device is not None and device.mode in ("setup", "connecting")

    class Handler(BaseHTTPRequestHandler):
        server_version = "moonlight"

        def log_message(self, fmt, *args):
            log.debug("%s - %s", self.address_string(), fmt % args)

        def _send(self, code: int, body: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, data: Any) -> None:
            self._send(code, json.dumps(data).encode(), "application/json")

        def _body(self) -> Any:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                raise ValueError("request too large")
            raw = self.rfile.read(length) if length else b""
            return json.loads(raw or b"{}")

        def _redirect_to_portal(self) -> None:
            self.send_response(302)
            self.send_header("Location", portal_url)
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

        def _for_portal(self) -> bool:
            host = (self.headers.get("Host") or "").split(":")[0]
            return host == HOTSPOT_IP

        def _portal_get(self, path: str) -> None:
            device.note_portal_activity()
            if not self._for_portal():
                self._redirect_to_portal()
            elif path in ("/", "/index.html"):
                self._send(200, (STATIC / "portal.html").read_bytes(), "text/html; charset=utf-8")
            elif path == "/api/portal":
                self._json(200, {"mode": device.mode, "networks": device.networks, "error": device.setup_error,
                                 "joining": device.joining, "hostname": hostname})
            else:
                self._redirect_to_portal()

        def _portal_post(self, path: str) -> None:
            device.note_portal_activity()
            try:
                if path == "/api/setup":
                    body = self._body()
                    device.submit_setup(_text(body, "ssid", 64), _text(body, "password", 64),
                                        _text(body, "location"), _text(body, "country", 2),
                                        auto_location=body.get("location_source") == "auto")
                    self._json(202, {"ok": True, "hostname": hostname})
                elif path == "/api/rescan":
                    self._json(202, {"ok": True})
                    threading.Thread(target=device.rescan, daemon=True).start()
                else:
                    self._json(404, {"error": "not found"})
            except ValueError as e:
                self._json(400, {"error": str(e)})
            except Exception:
                log.exception("portal request failed")
                self._json(500, {"error": "Something went wrong. Please try again."})

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if in_setup():
                return self._portal_get(path)
            if path in ("/", "/index.html"):
                self._send(200, (STATIC / "settings.html").read_bytes(), "text/html; charset=utf-8")
            elif path == "/api/status":
                self._json(200, lamp.status())
            elif path == "/api/settings":
                self._json(200, asdict(lamp.store.get()))
            elif path == "/api/effects":
                self._json(200, {"effects": effects.catalog(), "min_speed": effects.MIN_SPEED,
                                 "max_speed": effects.MAX_SPEED, "max_minutes": effects.MAX_MINUTES})
            elif path == "/api/frame":
                self._json(200, {"pixels": lamp.frame_hex()})
            elif path == "/api/update" and updater:
                self._json(200, updater.status())
            else:
                self._json(404, {"error": "not found"})

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            if in_setup():
                return self._portal_post(path)
            try:
                if path == "/api/settings":
                    settings = lamp.update_settings(clean_changes(self._body()))
                    self._json(200, asdict(settings))
                elif path == "/api/preview":
                    lamp.preview()
                    self._json(202, {"ok": True})
                elif path == "/api/effect":
                    lamp.play_effect(*effect_request(self._body()))
                    self._json(202, {"ok": True})
                elif path == "/api/effect/stop":
                    lamp.stop_effect()
                    self._json(202, {"ok": True})
                elif path == "/api/clock/flash":
                    lamp.test_flash()
                    self._json(202, {"ok": True})
                elif path == "/api/reset-wifi":
                    self._json(202, {"ok": True})  # reply first: the network is about to change
                    lamp.reset_wifi()
                elif path == "/api/update/check" and updater:
                    updater.start_check()
                    self._json(202, updater.status())
                elif path == "/api/update/install" and updater:
                    updater.start_install()
                    self._json(202, updater.status())
                else:
                    self._json(404, {"error": "not found"})
            except ValueError as e:  # includes bad JSON
                self._json(400, {"error": str(e)})
            except Exception:
                log.exception("request failed")
                self._json(500, {"error": "Something went wrong."})

    return Handler


def make_server(lamp: Lamp, host: str = "0.0.0.0", port: int = 80, device: Optional[Any] = None,
                updater: Optional[Any] = None) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), make_handler(lamp, device, updater))
    server.daemon_threads = True
    return server
