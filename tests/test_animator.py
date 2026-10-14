import time

from moonlight.animator import Animator
from moonlight.scenes import BreathingScene, MoonScene
from moonlight.strip import NullStrip


class CountingScene(MoonScene):
    def __init__(self, animated):
        super().__init__(1.0, True, (255, 255, 255))
        self.animated = animated
        self.frames = 0

    def frame(self, n, t):
        self.frames += 1
        return super().frame(n, t)


def run_for(scene, seconds=0.5):
    animator = Animator(NullStrip(5), fps=30)
    animator.set_scene(scene)
    animator.start()
    time.sleep(seconds)
    animator.stop()
    return scene.frames


def test_static_scene_idles():
    assert run_for(CountingScene(animated=False)) <= 2


def test_animated_scene_runs_at_fps():
    assert run_for(CountingScene(animated=True)) >= 8


def test_set_scene_wakes_idle_animator():
    strip = NullStrip(3)
    animator = Animator(strip)
    animator.set_scene(MoonScene(0.0, True, (255, 255, 255)))
    animator.start()
    time.sleep(0.1)
    animator.set_scene(MoonScene(1.0, True, (9, 9, 9)))
    time.sleep(0.1)
    assert strip.last == [(9, 9, 9)] * 3  # did not wait for the 1 s idle tick
    animator.stop()


def test_breathing_is_animated():
    assert BreathingScene().animated and not MoonScene(1, True, (1, 1, 1)).animated
