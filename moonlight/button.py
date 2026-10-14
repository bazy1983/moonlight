"""Physical reset button: hold for 5 s to forget Wi-Fi and start setup mode.

Wire a momentary push button between the GPIO pin and GND (the internal pull-up is used).

Polls the pin 10×/s in a plain thread. gpiozero's edge detection (via lgpio alerts) costs
~11% CPU on a single-core Pi Zero W just to watch one pin; polling is effectively free.
"""
from __future__ import annotations

import logging
import threading
from typing import Callable, Optional

log = logging.getLogger(__name__)


class HoldDetector:
    """Calls `on_hold` once each time the button stays pressed for `hold_seconds`."""

    def __init__(self, is_pressed: Callable[[], bool], on_hold: Callable[[], None],
                 hold_seconds: float = 5.0, poll: float = 0.1):
        self.is_pressed = is_pressed
        self.on_hold = on_hold
        self.hold_seconds = hold_seconds
        self.poll = poll
        self._held_for = 0.0
        self._fired = False
        self._stop = threading.Event()

    def step(self) -> None:
        if not self.is_pressed():
            self._held_for, self._fired = 0.0, False
            return
        self._held_for += self.poll
        if not self._fired and self._held_for >= self.hold_seconds - 1e-9:
            self._fired = True
            log.info("reset button held for %.0f s", self.hold_seconds)
            threading.Thread(target=self.on_hold, daemon=True).start()

    def run(self) -> None:
        while not self._stop.wait(self.poll):
            try:
                self.step()
            except Exception:
                log.exception("reading reset button failed")
                return

    def start(self) -> "HoldDetector":
        threading.Thread(target=self.run, name="button", daemon=True).start()
        return self

    def stop(self) -> None:
        self._stop.set()


def setup_reset_button(pin: Optional[int], on_hold: Callable[[], None],
                       hold_seconds: float = 5.0) -> Optional[HoldDetector]:
    """Returns the running detector, or None if there's no GPIO here."""
    if pin is None:
        return None
    try:
        import lgpio
    except ImportError:
        log.info("lgpio not available; reset button disabled")
        return None
    try:
        chip = lgpio.gpiochip_open(0)
        lgpio.gpio_claim_input(chip, pin, lgpio.SET_PULL_UP)
    except Exception as e:  # pin busy, no permission, ...
        log.warning("reset button on GPIO%s unavailable: %s", pin, e)
        return None
    log.info("reset button on GPIO%s (hold %.0f s)", pin, hold_seconds)
    return HoldDetector(lambda: lgpio.gpio_read(chip, pin) == 0, on_hold, hold_seconds).start()
