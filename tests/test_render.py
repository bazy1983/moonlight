import pytest

from moonlight import render
from moonlight.color import OFF, hex_to_rgb, kelvin_to_rgb, rgb_to_hex
from moonlight.scenes import CycleScene, ProgressScene

W = (255, 255, 255)


def lit(frame):
    return "".join("#" if px != OFF else "." for px in frame)


@pytest.mark.parametrize("n", [1, 2, 7, 10, 30, 31, 144])
def test_new_and_full_moon_any_length(n):
    for waxing in (True, False):
        assert lit(render.moon_frame(n, 0.0, waxing, W)) == "." * n
        assert lit(render.moon_frame(n, 1.0, waxing, W)) == "#" * n


def test_waxing_grows_from_center():
    assert lit(render.moon_frame(10, 0.4, True, W)) == "...####..."
    assert lit(render.moon_frame(9, 0.2, True, W)) == "....#...."


def test_waning_turns_off_from_center():
    assert lit(render.moon_frame(10, 0.6, False, W)) == "###....###"
    assert lit(render.moon_frame(9, 0.8, False, W)) == "####.####"


@pytest.mark.parametrize("n", [9, 10])
@pytest.mark.parametrize("waxing", [True, False])
def test_frames_are_symmetric(n, waxing):
    for step in range(101):
        frame = render.moon_frame(n, step / 100, waxing, W)
        assert frame == frame[::-1]


def test_waxing_is_monotonic():
    counts = [lit(render.moon_frame(31, s / 100, True, W)).count("#") for s in range(101)]
    assert counts == sorted(counts)


def test_cycle_scene_runs_new_full_new():
    scene = CycleScene(W, duration=10.0)
    assert lit(scene.frame(10, 0.0)) == ".........."
    assert lit(scene.frame(10, 5.0)) == "##########"
    assert lit(scene.frame(10, 9.99)) == ".........."
    # Waning half: dark gap is in the middle.
    assert lit(scene.frame(10, 7.0)) == "###....###"


def test_progress_frame_fills_left_to_right():
    assert lit(render.progress_frame(10, 0.0, W)) == ".........."
    assert lit(render.progress_frame(10, 0.5, W)) == "#####....."
    assert lit(render.progress_frame(10, 1.0, W)) == "##########"


def test_progress_scene_glides_to_target():
    scene = ProgressScene(color=W, speed=0.5)
    scene.set_progress(1.0)
    scene.frame(10, 0.0)
    assert lit(scene.frame(10, 1.0)) == "#####....."
    assert lit(scene.frame(10, 3.0)) == "##########"


def test_breathing_is_smooth_one_second_up_one_down():
    assert render.breathing_level(0.0, 2.0) == pytest.approx(0.0)
    assert render.breathing_level(1.0, 2.0) == pytest.approx(1.0)
    assert render.breathing_level(2.0, 2.0) == pytest.approx(0.0)
    ups = [render.breathing_level(t / 10, 2.0) for t in range(11)]
    assert ups == sorted(ups)


def test_4000k_is_warm_neutral_white():
    assert rgb_to_hex(kelvin_to_rgb(4000)) == "#FFCEA6"


def test_hex_roundtrip():
    assert hex_to_rgb("#ffcea6") == (255, 206, 166)
    assert hex_to_rgb("fff") == (255, 255, 255)
    with pytest.raises(ValueError):
        hex_to_rgb("#12")


def test_ws281x_falls_back_without_hardware():
    from moonlight.strip import NullStrip, make_strip
    strip = make_strip("ws281x", 12)  # no rpi_ws281x / GPIO on the dev machine
    assert isinstance(strip, NullStrip) and strip.count == 12
