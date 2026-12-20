from datetime import datetime

import pytest

from moonlight.clock import ClockStyle, clock_frame, flash_elapsed, ring_position
from moonlight.config import Settings, SettingsStore
from moonlight.scenes import ClockScene, MoonScene

OFF = (0, 0, 0)
H, M, S, MK, FL = (200, 100, 0), (0, 0, 200), (200, 0, 0), (20, 20, 20), (255, 255, 255)


def style(**kw):
    base = dict(hour_color=H, minute_color=M, second_color=S, marker_color=MK, flash_color=FL, show_seconds=False,
                hour_width=1, minute_width=1, second_tail=0, smooth=False, markers="off", flash="off", moon_level=0.0)
    base.update(kw)
    return ClockStyle(**base)


def lit(frame):
    return {i: px for i, px in enumerate(frame) if px != OFF}


def test_ring_positions_follow_the_mounting():
    # LED 1 (index 0) at 9 o'clock, counter-clockwise: 6 o'clock = n/4, 3 o'clock = n/2, 12 o'clock = 3n/4
    assert ring_position(60, 0.0) == 45
    assert ring_position(60, 0.25) == 30
    assert ring_position(60, 0.5) == 15
    assert ring_position(60, 0.75) == 0


def test_hands_at_three_oclock():
    f = clock_frame([OFF] * 60, style(), 3, 0, 0)
    assert lit(f) == {30: H, 45: M}  # hour at 3, minute at 12


def test_second_hand_drawn_on_top():
    f = clock_frame([OFF] * 60, style(show_seconds=True), 3, 0, 15)
    assert f[30] == S  # 15 s points at 3 o'clock, over the hour hand


def test_hour_hand_moves_with_minutes():
    f = clock_frame([OFF] * 60, style(), 3, 30, 0)
    assert f[15] == M  # minute at 6
    assert f[int(round(ring_position(60, 3.5 / 12)))] == H  # halfway from 3 to 4


def test_smooth_hand_splits_between_leds():
    f = clock_frame([OFF] * 60, style(smooth=True, show_seconds=True), 0, 0, 30.5)
    # 30.5 s = index 14.5 -> half on 14 and 15
    assert f[14] == f[15] == (100, 0, 0)


def test_hand_width():
    f = clock_frame([OFF] * 60, style(hour_width=3), 3, 0, 0)
    assert f[29] == f[30] == f[31] == H


def test_second_tail_fades_behind_the_hand():
    f = clock_frame([OFF] * 60, style(show_seconds=True, second_tail=2), 0, 0, 15)
    assert f[30] == S
    assert f[31] == (133, 0, 0) and f[32] == (67, 0, 0)  # trails toward 12 o'clock (higher index)
    assert f[29] == OFF


def test_markers():
    f = clock_frame([OFF] * 60, style(markers="quarters"), 0, 0, 0)
    assert {i for i, px in lit(f).items() if px == MK} == {0, 15, 30}  # 45 is under the hands
    f = clock_frame([OFF] * 60, style(markers="hours"), 0, 0, 0)
    assert sum(px == MK for px in f) == 11


def test_moon_dimmed_behind():
    f = clock_frame([(200, 200, 200)] * 12, style(moon_level=0.5), 0, 0, 0)
    assert f[0] == (100, 100, 100)


def test_flash_pulse_and_ripple():
    f = clock_frame([OFF] * 60, style(flash="pulse"), 0, 0, 1.5, flash_t=1.5)
    assert all(px == FL for px in f)  # peak of the pulse
    f = clock_frame([OFF] * 60, style(flash="ripple"), 0, 0, 0.1, flash_t=0.0)
    assert f[45] == FL and f[15] == OFF  # starts at 12 o'clock
    f = clock_frame([OFF] * 60, style(flash="ripple"), 0, 0, 2.0, flash_t=2.0)
    assert f[15] == FL and f[40] == OFF  # reaches 6 o'clock after 2 s; the top has gone dark
    assert flash_elapsed(0, 1.0) == 1.0 and flash_elapsed(0, 3.5) is None and flash_elapsed(1, 0.0) is None


def test_clock_scene_uses_local_time():
    scene = ClockScene(MoonScene(0.0, True, (255, 255, 255)), style(),
                       now=lambda: datetime(2026, 12, 20, 15, 0, 0))
    assert lit(scene.frame(60, 0.0)) == {30: H, 45: M}
    assert scene.animated is False  # no second hand: idle refresh is enough


def test_settings_validation(tmp_path):
    store = SettingsStore(tmp_path / "c.json")
    assert store.update({"clock_enabled": True, "clock_hour_width": 5}).clock_enabled
    for bad in ({"clock_hour_width": 6}, {"clock_second_tail": 11}, {"clock_markers": "x"},
                {"clock_flash": "boom"}, {"clock_hour_color": "#12"}, {"clock_moon_level": 1.5}):
        with pytest.raises(ValueError):
            store.update(bad)
    assert Settings().clock_style().hour_color == (255, 140, 26)
