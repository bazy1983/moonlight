import time

from moonlight.button import HoldDetector


def test_fires_once_after_hold_and_rearms():
    pressed = [False]
    fired = []
    d = HoldDetector(lambda: pressed[0], lambda: fired.append(1), hold_seconds=5.0, poll=0.1)
    pressed[0] = True
    for _ in range(49):
        d.step()
    time.sleep(0.05)
    assert fired == []
    for _ in range(30):  # keep holding: still only once
        d.step()
    time.sleep(0.05)
    assert fired == [1]
    pressed[0] = False
    d.step()
    pressed[0] = True
    for _ in range(50):
        d.step()
    time.sleep(0.05)
    assert fired == [1, 1]


def test_short_presses_do_nothing():
    pressed = [False]
    fired = []
    d = HoldDetector(lambda: pressed[0], lambda: fired.append(1), hold_seconds=5.0, poll=0.1)
    for _ in range(10):
        pressed[0] = True
        for _ in range(30):
            d.step()
        pressed[0] = False
        d.step()
    time.sleep(0.05)
    assert fired == []
