"""Preview LED scenes in the terminal (or on a real strip with --strip ws281x).

Examples:
  python -m moonlight.simulate cycle --leds 30
  python -m moonlight.simulate moon --illumination 0.4 --waning
  python -m moonlight.simulate offline
  python -m moonlight.simulate connecting
  python -m moonlight.simulate setup
  python -m moonlight.simulate cycle --on 18:00 --off 06:00
  python -m moonlight.simulate today --location 60601 --country us   (live USNO data)
"""
from __future__ import annotations

import argparse
import tempfile
import time
from pathlib import Path

from .animator import Animator
from .color import hex_to_rgb, kelvin_to_rgb
from .config import Settings
from .scenes import (
    BreathingScene, CycleScene, MoonScene, ProgressScene, apply_schedule, setup_scene,
)
from .strip import make_strip

# Same stages the connecting state will report (see docs/PLAN.md).
DEMO_STAGES = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("scene", choices=["moon", "today", "cycle", "offline", "connecting", "setup"])
    p.add_argument("--leds", type=int, default=30)
    p.add_argument("--strip", choices=["terminal", "ws281x"], default="terminal")
    p.add_argument("--brightness", type=float, default=1.0)
    p.add_argument("--kelvin", type=int, default=4000)
    p.add_argument("--color", help="hex color, overrides --kelvin")
    p.add_argument("--illumination", type=float, default=0.5, help="0..1, for the moon scene")
    p.add_argument("--waning", action="store_true", help="for the moon scene")
    p.add_argument("--duration", type=float, default=10.0, help="seconds per lunar month, for cycle")
    p.add_argument("--location", default="", help="zip code or city, for today")
    p.add_argument("--country", default="", help="ISO country code, for today")
    p.add_argument("--on", help="schedule start HH:MM (moon, cycle, offline)")
    p.add_argument("--off", help="schedule stop HH:MM (moon, cycle, offline)")
    args = p.parse_args()

    color = hex_to_rgb(args.color) if args.color else kelvin_to_rgb(args.kelvin)
    animator = Animator(make_strip(args.strip, args.leds), brightness=args.brightness)

    settings = Settings(schedule_enabled=bool(args.on and args.off),
                        on_time=args.on or "18:00", off_time=args.off or "06:00",
                        location_query=args.location, country=args.country)
    settings.validate()

    progress = None
    if args.scene == "moon":
        animator.set_scene(apply_schedule(MoonScene(args.illumination, not args.waning, color), settings))
    elif args.scene == "today":
        from .moon import MoonService

        phase = []
        svc = MoonService(lambda: settings, lambda s: None, phase.append,
                          cache_path=Path(tempfile.mkdtemp()) / "moon.json")
        svc.tick()
        ph = phase[-1]
        print(f"{settings.location_name or 'no location'} ({settings.timezone or 'system tz'})")
        print(f"{ph.date}: {ph.phase_name}, {ph.illumination:.0%} illuminated [{ph.source}]")
        animator.set_scene(apply_schedule(MoonScene(ph.illumination, ph.waxing, color), settings))
    elif args.scene == "cycle":
        animator.set_scene(apply_schedule(CycleScene(color, args.duration), settings))
    elif args.scene == "offline":
        animator.set_scene(apply_schedule(BreathingScene(), settings))
    elif args.scene == "setup":
        animator.set_scene(setup_scene())
    else:
        progress = ProgressScene()
        animator.set_scene(progress)

    animator.start()
    try:
        if progress is not None:
            for stage in DEMO_STAGES:
                progress.set_progress(stage)
                time.sleep(1.5)
            time.sleep(1.0)
        else:
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        animator.stop()


if __name__ == "__main__":
    main()
