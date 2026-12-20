import pytest

from moonlight.effects import EFFECTS, effect_frame, noise, rand, strobe

WHITE = (255, 255, 255)


@pytest.mark.parametrize("effect", EFFECTS, ids=lambda e: e.id)
@pytest.mark.parametrize("n", [1, 7, 30, 93])
def test_every_effect_draws_valid_frames(effect, n):
    for t in (0.0, 0.37, 2.5, 17.9, 61.0, 3600.4):
        frame = effect_frame(effect.id, n, t, (200, 80, 10))
        assert len(frame) == n
        assert all(len(px) == 3 and all(isinstance(c, int) and 0 <= c <= 255 for c in px) for px in frame)


@pytest.mark.parametrize("effect", EFFECTS, ids=lambda e: e.id)
def test_effects_change_over_time(effect):
    frames = {tuple(effect_frame(effect.id, 30, t / 4, WHITE)) for t in range(40 * 4)}
    assert len(frames) > 1  # theater and strobe only have 3 and 2 looks


def test_effects_are_repeatable():
    for e in EFFECTS:
        assert effect_frame(e.id, 30, 12.34, WHITE) == effect_frame(e.id, 30, 12.34, WHITE)


def test_rand_and_noise():
    values = [rand(i, 7) for i in range(1000)]
    assert all(0 <= v < 1 for v in values) and 0.45 < sum(values) / 1000 < 0.55
    assert rand(-3, -9) == rand(-3, -9) and 0 <= rand(-3, -9) < 1
    assert noise(5, 2.0) == pytest.approx(rand(5, 2)) and 0 <= noise(5, 2.5) < 1


def test_color_effects_use_the_color():
    frame = effect_frame("theater", 9, 0.0, (10, 20, 30))
    assert frame.count((10, 20, 30)) == 3 and frame.count((0, 0, 0)) == 6


def test_strobe_never_flashes_more_than_3_times_a_second():
    def flashes(speed):
        lit = [effect_frame("strobe", 1, k / 100, WHITE, speed)[0] == WHITE for k in range(1000)]
        return sum(1 for a, b in zip(lit, lit[1:]) if b and not a) / 10.0
    assert flashes(1.0) <= 3 and flashes(3.0) <= 3 and flashes(0.5) <= 1.6


def test_sunrise_ends_bright_and_starts_dark():
    assert effect_frame("sunrise", 30, 0.0, WHITE) == [(0, 0, 0)] * 30
    assert all(px[0] == 255 and px[1] > 200 for px in effect_frame("sunrise", 30, 60.0, WHITE))
