import pytest

from moonlight.animator import Animator
from moonlight.config import SettingsStore
from moonlight.device import CONNECTING, RUN, SETUP, Device
from moonlight.lamp import Lamp
from moonlight.moon import MoonPhase
from moonlight.network import FakeNetwork
from moonlight.scenes import BreathingScene, ProgressScene
from moonlight.strip import NullStrip
from moonlight.watchdog import ALERT, OK, SETUP as LEVEL_SETUP, ConnStatus


class FakeMoon:
    def __init__(self):
        self.calls = []

    def resolve_location(self):
        self.calls.append("resolve")

    def refresh_now(self):
        self.calls.append("refresh")
        return MoonPhase("2026-10-09", 0.5, True, "First Quarter", "usno")

    def invalidate(self):
        self.calls.append("invalidate")


class FakeWatchdog:
    def __init__(self):
        self.running = False
        self.resets = 0
        self.on_check = None

    def start(self):
        self.running = True

    def stop(self):
        self.running = False

    def reset(self):
        self.resets += 1


class Env:
    def __init__(self, tmp_path, saved=None):
        self.t = 0.0
        self.internet = True
        self.clock = True
        self.store = SettingsStore(tmp_path / "config.json")
        self.animator = Animator(NullStrip(10))
        self.lamp = Lamp(self.store, self.animator, lambda s: NullStrip(s.led_count),
                         clock_ok=lambda: self.clock)
        self.moon = FakeMoon()
        self.watchdog = FakeWatchdog()
        self.network = FakeNetwork(saved_ssid=saved)
        self.device = Device(
            self.store, self.lamp, self.moon, self.watchdog, self.network,
            internet_ok=lambda: self.internet, clock_ok=lambda: self.clock,
            spawn=lambda f, *a: None if f.__name__ == "_retry_saved_loop" else f(*a),
            sleep=self.advance, monotonic=lambda: self.t,
        )

    def advance(self, seconds):
        self.t += seconds

    @property
    def scene(self):
        return self.animator.scene


def test_first_boot_without_wifi_starts_setup(tmp_path):
    env = Env(tmp_path)
    env.device.start()
    assert env.device.mode == SETUP
    assert env.network.hotspot
    assert isinstance(env.scene, BreathingScene) and env.scene.color[2] > env.scene.color[0]  # blue
    assert not env.watchdog.running


def test_boot_with_saved_wifi_runs(tmp_path):
    env = Env(tmp_path, saved="Home WiFi")
    env.device.start()
    assert env.device.mode == RUN and env.watchdog.running and not env.network.hotspot


def test_successful_setup_runs_all_stages(tmp_path):
    env = Env(tmp_path)
    env.device.start()
    stages = []
    orig = ProgressScene.set_progress
    ProgressScene.set_progress = lambda self, v: (stages.append(v), orig(self, v))[1]
    try:
        env.device.submit_setup("Home WiFi", "password", " 60601 ", "US")
    finally:
        ProgressScene.set_progress = orig
    assert stages == [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
    assert env.device.mode == RUN
    assert env.network.saved_ssid == "Home WiFi" and not env.network.hotspot
    assert env.store.get().location_query == "60601" and env.store.get().country == "us"
    assert env.moon.calls == ["resolve", "refresh"]
    assert env.watchdog.resets == 1 and env.watchdog.running


def test_wrong_password_returns_to_setup_with_message(tmp_path):
    env = Env(tmp_path)
    env.device.start()
    env.device.submit_setup("Home WiFi", "wrong-password", "60601")
    assert env.device.mode == SETUP
    assert "password" in env.device.setup_error
    assert env.network.hotspot
    assert env.store.get().location_query == "60601"  # kept for the next attempt


def test_wifi_without_internet_returns_to_setup(tmp_path):
    env = Env(tmp_path)
    env.device.start()
    env.internet = False
    env.device.submit_setup("Cafe", "password", "60601")
    assert env.device.mode == SETUP and "no internet" in env.device.setup_error
    assert env.network.saved_ssid is None
    assert env.t >= Device.ONLINE_TIMEOUT


@pytest.mark.parametrize("ssid,loc", [("", "60601"), ("Home", "  ")])
def test_submit_validates(tmp_path, ssid, loc):
    env = Env(tmp_path)
    env.device.start()
    with pytest.raises(ValueError):
        env.device.submit_setup(ssid, "password", loc)
    assert env.device.mode == SETUP


def test_submit_only_in_setup(tmp_path):
    env = Env(tmp_path, saved="Home WiFi")
    env.device.start()
    with pytest.raises(ValueError):
        env.device.submit_setup("Home WiFi", "password", "60601")


def test_reset_wifi_forgets_and_starts_setup(tmp_path):
    env = Env(tmp_path, saved="Home WiFi")
    env.device.start()
    env.lamp.reset_wifi()  # settings page button goes through the lamp
    assert env.device.mode == SETUP and env.network.saved_ssid is None and env.network.hotspot


def test_offline_alert_then_two_days_to_setup_keeps_saved_wifi(tmp_path):
    env = Env(tmp_path, saved="Home WiFi")
    env.device.start()
    env.lamp.on_moon_update(MoonPhase("2026-10-09", 0.5, True, "First Quarter", "usno"))
    env.device.on_connectivity(ConnStatus(False, 5 * 3600, None, ALERT))
    assert env.lamp.offline_alert and isinstance(env.scene, BreathingScene)
    env.device.on_connectivity(ConnStatus(False, 48 * 3600, None, LEVEL_SETUP))
    assert env.device.mode == SETUP
    assert env.network.saved_ssid == "Home WiFi"  # kept so we can retry it


def test_alert_clears_when_back_online(tmp_path):
    env = Env(tmp_path, saved="Home WiFi")
    env.device.start()
    env.device.on_connectivity(ConnStatus(False, 6 * 3600, None, ALERT))
    env.device.on_connectivity(ConnStatus(True, 0, "x", OK))
    assert not env.lamp.offline_alert and not isinstance(env.scene, BreathingScene)


def test_retry_saved_wifi_returns_to_run(tmp_path):
    env = Env(tmp_path, saved="Home WiFi")
    env.device.start()
    env.device.on_connectivity(ConnStatus(False, 48 * 3600, None, LEVEL_SETUP))
    env.network.saved_reachable = False
    env.t += Device.PORTAL_IDLE
    assert env.device.retry_saved_once() is False
    assert env.device.mode == SETUP and env.network.hotspot     # hotspot restored
    env.network.saved_reachable = True
    assert env.device.retry_saved_once() is True
    assert env.device.mode == RUN and not env.network.hotspot


def test_retry_skipped_while_someone_uses_portal(tmp_path):
    env = Env(tmp_path, saved="Home WiFi")
    env.device.start()
    env.device.on_connectivity(ConnStatus(False, 48 * 3600, None, LEVEL_SETUP))
    env.t += 10_000
    env.device.note_portal_activity()
    env.t += 60
    log_before = list(env.network.log)
    assert env.device.retry_saved_once() is False
    assert env.network.log == log_before  # hotspot never dropped


def test_schedule_ignored_until_clock_synced(tmp_path):
    env = Env(tmp_path, saved="Home WiFi")
    env.store.update({"schedule_enabled": True, "on_time": "00:00", "off_time": "00:01"})
    env.clock = False
    env.device.start()
    env.lamp.on_moon_update(MoonPhase("2026-10-09", 1.0, True, "Full Moon", "usno"))
    assert type(env.scene).__name__ == "MoonScene"          # no schedule wrapper yet
    env.clock = True
    env.device.on_connectivity(ConnStatus(True, 0, "x", OK))
    assert type(env.scene).__name__ == "ScheduledScene"
    assert "invalidate" in env.moon.calls


def test_connecting_shows_progress(tmp_path):
    env = Env(tmp_path)
    env.device.start()
    seen = []
    env.device.spawn = lambda f, *a: seen.append(env.device.mode)
    env.device.submit_setup("Home WiFi", "password", "60601")
    assert seen == [CONNECTING] and isinstance(env.scene, ProgressScene)


def test_setup_with_auto_location(tmp_path):
    env = Env(tmp_path)
    env.device.start()
    env.device.submit_setup("Home WiFi", "password", "", auto_location=True)
    s = env.store.get()
    assert env.device.mode == RUN and s.location_source == "auto" and s.location_query == ""


def test_setup_needs_location_or_auto(tmp_path):
    env = Env(tmp_path)
    env.device.start()
    with pytest.raises(ValueError, match="current location"):
        env.device.submit_setup("Home WiFi", "password", "  ")
