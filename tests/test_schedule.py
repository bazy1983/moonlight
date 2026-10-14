from datetime import datetime, time, timedelta

import pytest

from moonlight import schedule
from moonlight.config import Settings
from moonlight.scenes import MoonScene, ScheduledScene, apply_schedule

W = (255, 255, 255)


def t(s):
    return schedule.parse_hhmm(s)


@pytest.mark.parametrize("now,expected", [
    ("17:59", False), ("18:00", True), ("23:59", True), ("00:00", True), ("05:59", True), ("06:00", False),
])
def test_overnight_window(now, expected):
    assert schedule.is_on(t(now), t("18:00"), t("06:00")) is expected


@pytest.mark.parametrize("now,expected", [("06:59", False), ("07:00", True), ("21:59", True), ("22:00", False)])
def test_same_day_window(now, expected):
    assert schedule.is_on(t(now), t("07:00"), t("22:00")) is expected


def test_equal_start_stop_is_always_on():
    assert schedule.is_on(t("03:00"), t("12:00"), t("12:00"))
    assert schedule.duration(t("12:00"), t("12:00")) == timedelta(hours=24)


def test_duration_and_stop_for_duration():
    assert schedule.duration(t("18:00"), t("06:00")) == timedelta(hours=12)
    assert schedule.duration(t("19:30"), t("23:00")) == timedelta(hours=3, minutes=30)
    assert schedule.stop_for_duration(t("21:00"), timedelta(hours=5)) == t("02:00")
    with pytest.raises(ValueError):
        schedule.stop_for_duration(t("21:00"), timedelta(hours=25))


@pytest.mark.parametrize("bad", ["25:00", "7pm", "", "12:60"])
def test_rejects_bad_times(bad):
    with pytest.raises(ValueError):
        schedule.parse_hhmm(bad)


def test_settings_validate_times():
    with pytest.raises(ValueError):
        Settings(on_time="nope").validate()


def test_apply_schedule_only_when_enabled():
    moon = MoonScene(1.0, True, W)
    assert apply_schedule(moon, Settings()) is moon
    assert isinstance(apply_schedule(moon, Settings(schedule_enabled=True)), ScheduledScene)


def test_scheduled_scene_off_outside_window_and_fades():
    now = [datetime(2026, 10, 9, 17, 59)]
    scene = ScheduledScene(MoonScene(1.0, True, W), t("18:00"), t("06:00"),
                           fade_seconds=2.0, clock=lambda: now[0])
    assert scene.frame(4, 0.0) == [(0, 0, 0)] * 4          # starts dark, no fade on first frame
    now[0] = datetime(2026, 10, 9, 18, 0)
    assert scene.frame(4, 1.0)[0] == (128, 128, 128)        # halfway through fade-in
    assert scene.frame(4, 2.0) == [W] * 4                   # fully on
    now[0] = datetime(2026, 10, 10, 6, 0)
    assert scene.frame(4, 3.0)[0] == (128, 128, 128)        # fading out
    assert scene.frame(4, 4.0) == [(0, 0, 0)] * 4


def test_scheduled_scene_is_animated_only_while_fading():
    now = [datetime(2026, 10, 9, 18, 0)]
    scene = ScheduledScene(MoonScene(1.0, True, W), t("18:00"), t("06:00"),
                           fade_seconds=2.0, clock=lambda: now[0])
    assert scene.animated                      # before the first frame
    scene.frame(4, 0.0)
    assert not scene.animated                  # on, static moon
    now[0] = datetime(2026, 10, 10, 6, 0)
    scene.frame(4, 1.0)
    assert scene.animated                      # fading out
    scene.frame(4, 5.0)
    assert not scene.animated                  # off
