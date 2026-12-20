import json
import threading
import urllib.error
import urllib.request

import pytest

from moonlight.animator import Animator
from moonlight.config import SettingsStore
from moonlight.lamp import Lamp
from moonlight.moon import MoonPhase
from moonlight.strip import NullStrip
from moonlight.web import make_server


class FakeMoon:
    def __init__(self):
        self.invalidated = 0

    def invalidate(self):
        self.invalidated += 1


@pytest.fixture
def app(tmp_path):
    store = SettingsStore(tmp_path / "config.json")
    strips = []

    def factory(s):
        strips.append(NullStrip(s.led_count))
        return strips[-1]

    animator = Animator(factory(store.get()))
    resets = []
    lamp = Lamp(store, animator, factory, on_reset_wifi=lambda: resets.append(1))
    lamp.moon = FakeMoon()
    lamp.on_moon_update(MoonPhase("2026-10-09", 0.5, True, "First Quarter", "usno"))
    server = make_server(lamp, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def call(path, body=None):
        return call_raw(path, None if body is None else json.dumps(body).encode())

    def call_raw(path, data):
        req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    yield type("App", (), dict(call=staticmethod(call), call_raw=staticmethod(call_raw), lamp=lamp, store=store, animator=animator,
                               strips=strips, resets=resets))
    server.shutdown()
    lamp._cancel_preview()


def jcall(app, path, body=None):
    code, raw = app.call(path, body)
    return code, json.loads(raw)


def test_page_is_served(app):
    code, raw = app.call("/")
    assert code == 200 and b"<title>Moonlight</title>" in raw


def test_status_reports_phase_and_schedule(app):
    code, st = jcall(app, "/api/status")
    assert code == 200
    assert st["phase"]["name"] == "First Quarter"
    assert st["color"] == "#FFCEA6"
    assert st["lit_now"] is True
    assert st["schedule_minutes"] == 12 * 60


def test_update_brightness_and_color(app):
    code, s = jcall(app, "/api/settings", {"brightness": 0.3, "color_hex": "#00ff00"})
    assert code == 200 and s["brightness"] == 0.3
    assert app.animator.brightness == 0.3
    app.animator.render_once()
    assert (0, 255, 0) in app.animator.last_raw_frame
    assert app.store.get().color_hex == "#00ff00"


def test_empty_color_means_back_to_white(app):
    jcall(app, "/api/settings", {"color_hex": "#123456"})
    code, s = jcall(app, "/api/settings", {"color_hex": ""})
    assert s["color_hex"] is None


def test_led_count_change_swaps_strip(app):
    code, _ = jcall(app, "/api/settings", {"led_count": 12})
    assert code == 200
    assert app.animator.strip.count == 12 and len(app.strips) == 2
    app.animator.render_once()
    code, frame = jcall(app, "/api/frame")
    assert len(frame["pixels"]) == 12


def test_location_change_clears_coords_and_refetches(app):
    app.store.update({"location_query": "60601", "country": "us"})
    resolved = app.store.get()
    resolved.latitude, resolved.longitude, resolved.timezone = 41.8, -87.8, "America/Chicago"
    app.store.apply_geocode(resolved)
    assert app.store.get().latitude == 41.8
    before = app.lamp.moon.invalidated

    code, s = jcall(app, "/api/settings", {"location_query": "London", "country": "gb"})
    assert code == 200
    assert s["latitude"] is None and s["timezone"] is None
    assert app.lamp.moon.invalidated == before + 1


def test_stale_geocode_result_is_ignored(app):
    app.store.update({"location_query": "60601"})
    stale = app.store.get()
    app.store.update({"location_query": "London"})
    stale.latitude = 1.0
    app.store.apply_geocode(stale)
    assert app.store.get().latitude is None


@pytest.mark.parametrize("body", [
    {"led_count": 0}, {"led_count": "30"}, {"led_count": True}, {"brightness": 2},
    {"on_time": "7pm"}, {"latitude": 100}, {"location_source": "gps"}, {"timezone": "UTC"}, {"color_hex": "#zz0000"}, [], {},
])
def test_rejects_bad_input_and_keeps_settings(app, body):
    before = app.store.get()
    code, err = jcall(app, "/api/settings", body)
    assert code == 400 and "error" in err
    assert app.store.get() == before


def test_malformed_json_is_400(app):
    code, raw = app.call_raw("/api/settings", b"{not json")
    assert code == 400 and b"error" in raw


def test_preview_then_reset_wifi(app):
    code, _ = jcall(app, "/api/preview", {})
    assert code == 202
    assert jcall(app, "/api/status")[1]["previewing"] is True
    code, _ = jcall(app, "/api/reset-wifi", {})
    assert code == 202 and app.resets == [1]


def test_offline_alert_scene(app):
    app.lamp.offline_alert = True
    app.lamp.refresh()
    app.animator.render_once()
    assert all(px[1] == 0 and px[2] == 0 for px in app.animator.last_raw_frame)  # red only


def test_unknown_route(app):
    assert app.call("/nope")[0] == 404
    assert app.call("/api/nope", {})[0] == 404


class PortalDevice:
    def __init__(self):
        self.mode = "setup"
        self.networks = [{"ssid": "Home", "signal": 80, "secure": True}]
        self.setup_error = "Couldn't join “Home”: the password is wrong."
        self.joining = None
        self.submitted = []
        self.activity = 0

    def note_portal_activity(self):
        self.activity += 1

    def submit_setup(self, ssid, password, location, country, auto_location=False):
        if not ssid:
            raise ValueError("Choose a Wi-Fi network.")
        self.submitted.append((ssid, password, location, country, auto_location))
        self.mode = "connecting"

    def rescan(self):
        pass


@pytest.fixture
def portal(app, tmp_path):
    device = PortalDevice()
    server = make_server(app.lamp, "127.0.0.1", 0, device=device)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    port = server.server_address[1]

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    opener = urllib.request.build_opener(NoRedirect)

    def call(path, body=None, host="10.42.0.1"):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data,
                                     headers={"Host": host, "Content-Type": "application/json"})
        try:
            with opener.open(req) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    yield device, call
    server.shutdown()


@pytest.mark.parametrize("host,path", [
    ("captive.apple.com", "/hotspot-detect.html"),
    ("connectivitycheck.gstatic.com", "/generate_204"),
    ("www.msftconnecttest.com", "/connecttest.txt"),
    ("10.42.0.1", "/some/other/page"),
])
def test_portal_redirects_os_probes(portal, host, path):
    device, call = portal
    code, headers, _ = call(path, host=host)
    assert code == 302 and headers["Location"] == "http://10.42.0.1/"
    assert device.activity == 1


def test_portal_page_and_state(portal):
    device, call = portal
    code, _, body = call("/")
    assert code == 200 and b"This service needs your current location" in body
    code, _, body = call("/api/portal")
    st = json.loads(body)
    assert st["networks"][0]["ssid"] == "Home" and "password is wrong" in st["error"]


def test_portal_submit(portal):
    device, call = portal
    code, _, body = call("/api/setup", {"ssid": "Home", "password": "secret123", "location": "60601", "country": "us"})
    assert code == 202 and "hostname" in json.loads(body)
    assert device.submitted == [("Home", "secret123", "60601", "us", False)]
    device.mode = "setup"
    call("/api/setup", {"ssid": "Home", "password": "secret123", "location": "", "location_source": "auto"})
    assert device.submitted[-1] == ("Home", "secret123", "", "", True)


@pytest.mark.parametrize("body", [{"ssid": ""}, {"ssid": 5}, {"ssid": "x" * 65}, {"ssid": "Home", "country": "usa"}])
def test_portal_submit_rejects_bad_input(portal, body):
    device, call = portal
    code, _, _ = call("/api/setup", body)
    assert code == 400 and device.submitted == []


def test_settings_api_hidden_during_setup(portal):
    device, call = portal
    code, _, _ = call("/api/settings")
    assert code == 302


def test_power_limit_setting_and_status(app):
    code, s = jcall(app, "/api/settings", {"power_limit_amps": 10})
    assert code == 200 and s["power_limit_amps"] == 10.0
    assert app.animator.power_limit_amps == 10.0
    st = jcall(app, "/api/status")[1]
    assert st["power_limit_amps"] == 10.0 and st["full_moon_amps"] > 0
    code, s = jcall(app, "/api/settings", {"power_limit_amps": None})
    assert s["power_limit_amps"] is None
    assert jcall(app, "/api/settings", {"power_limit_amps": 0})[0] == 400


def test_use_current_location_auto(app):
    app.store.update({"location_query": "60601", "country": "us"})
    before = app.lamp.moon.invalidated
    code, s = jcall(app, "/api/settings", {"location_source": "auto", "location_query": "", "country": ""})
    assert code == 200 and s["location_source"] == "auto" and s["latitude"] is None
    assert app.lamp.moon.invalidated == before + 1


def test_use_current_location_device_keeps_coordinates(app):
    code, s = jcall(app, "/api/settings", {"location_source": "device", "latitude": 41.88, "longitude": -87.63,
                                           "location_query": "", "country": ""})
    assert code == 200 and (s["latitude"], s["longitude"]) == (41.88, -87.63)
    assert s["timezone"] is None  # resolved later by the moon service
    resolved = app.store.get()
    resolved.timezone, resolved.location_name = "America/Chicago", "Chicago"
    app.store.apply_geocode(resolved)
    assert app.store.get().timezone == "America/Chicago"


def test_device_location_requires_coordinates(app):
    assert jcall(app, "/api/settings", {"location_source": "device"})[0] == 400


def test_effects_play_and_stop(app):
    code, data = jcall(app, "/api/effects")
    assert code == 200 and len(data["effects"]) == 16
    code, _ = jcall(app, "/api/effect", {"id": "rainbow", "speed": 2, "minutes": 5})
    assert code == 202
    effect = jcall(app, "/api/status")[1]["effect"]
    assert effect["id"] == "rainbow" and effect["minutes"] == 5 and effect["until"]
    app.animator.render_once()
    assert len(set(app.animator.last_raw_frame)) > 10  # a rainbow, not the moon
    jcall(app, "/api/settings", {"brightness": 0.3})
    assert jcall(app, "/api/status")[1]["effect"]["id"] == "rainbow"  # settings changes keep it playing
    app.lamp.offline_alert = True
    app.lamp.refresh()
    assert app.animator.scene.__class__.__name__ == "EffectScene"  # asked for, so it beats the alert
    app.lamp.offline_alert = False
    assert jcall(app, "/api/effect/stop", {})[0] == 202
    assert jcall(app, "/api/status")[1]["effect"] is None
    assert app.animator.scene.__class__.__name__ != "EffectScene"


@pytest.mark.parametrize("body", [
    {"id": "nope"}, {"id": "fire", "speed": 5}, {"id": "fire", "speed": True}, {"id": "fire", "minutes": 241},
    {"id": "fire", "minutes": 1.5}, {"id": "fire", "color": "#12"}, {"id": "fire", "color": 7}, [],
])
def test_effect_rejects_bad_input(app, body):
    code, data = jcall(app, "/api/effect", body)
    assert code == 400 and data["error"]
    assert jcall(app, "/api/status")[1]["effect"] is None
