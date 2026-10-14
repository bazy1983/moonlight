import pytest

from moonlight.animator import Animator
from moonlight.power import frame_amps, full_moon_amps, idle_amps, limit_factor
from moonlight.scenes import MoonScene
from moonlight.strip import NullStrip

WHITE_4000K = (255, 206, 166)


def test_estimates():
    assert frame_amps([(255, 255, 255)]) == pytest.approx(0.060)
    assert idle_amps(300) == pytest.approx(0.3)
    # the user's strip: 300 LEDs, 4000K, 50 %
    assert full_moon_amps(300, WHITE_4000K, 0.5) == pytest.approx(7.68, abs=0.05)


def test_limit_factor():
    frame = [WHITE_4000K] * 300
    assert limit_factor(frame, 0.5, None) == 0.5
    assert limit_factor(frame, 0.5, 12) == 0.5                     # fits
    f = limit_factor(frame, 1.0, 10)
    assert frame_amps(frame) * f + idle_amps(300) == pytest.approx(10.0)
    assert limit_factor(frame, 1.0, 0.1) == 0.0                    # idle alone exceeds it


def test_animator_applies_limit():
    strip = NullStrip(300)
    a = Animator(strip, brightness=1.0)
    a.power_limit_amps = 10
    a.set_scene(MoonScene(1.0, True, WHITE_4000K))
    a.render_once()
    assert a.limited
    assert frame_amps(strip.last) + idle_amps(300) <= 10.05
    a.power_limit_amps = None
    a.set_scene(MoonScene(1.0, True, WHITE_4000K))
    a.render_once()
    assert not a.limited and strip.last[150] == WHITE_4000K
