"""Run the lamp.

On the Pi (as root, via systemd):   python -m moonlight
On a Mac for development:
  python -m moonlight --strip terminal --port 8080 --config dev/config.json --state-dir dev
Try the offline escalation in seconds instead of days:
  ... --network fake --force-offline --time-scale 3600     (alert after 5 s, setup after 48 s)
"""
from __future__ import annotations

import argparse
import logging
import signal
import sys
from pathlib import Path

from .animator import Animator
from .button import setup_reset_button
from .config import DEFAULT_PATH, SettingsStore
from .connectivity import ClockWatcher, internet_ok
from .device import Device
from .lamp import Lamp
from .moon import STATE_DIR, MoonService
from .network import FakeNetwork
from .nm import NMNetwork
from .strip import make_strip
from .update import Updater, current_version
from .watchdog import Watchdog
from .web import make_server

log = logging.getLogger("moonlight")


def main() -> None:
    p = argparse.ArgumentParser(description="Moon-phase lamp")
    p.add_argument("--strip", choices=["ws281x", "terminal", "none"], default="ws281x")
    p.add_argument("--network", choices=["nm", "fake"], default="nm" if sys.platform == "linux" else "fake",
                   help="Wi-Fi backend: NetworkManager on the Pi, fake for development")
    p.add_argument("--fake-saved-wifi", default="Home WiFi",
                   help="fake network: start with this network saved ('' = start in setup mode)")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=80)
    p.add_argument("--config", type=Path, default=DEFAULT_PATH)
    p.add_argument("--state-dir", type=Path, default=STATE_DIR)
    p.add_argument("--force-offline", action="store_true", help="dev: pretend the internet is down")
    p.add_argument("--time-scale", type=float, default=1.0, help="dev: divide watchdog thresholds by this")
    p.add_argument("--start-in-setup", action="store_true",
                   help="dev: start the setup hotspot without forgetting the saved Wi-Fi")
    p.add_argument("--log-level", default="INFO")
    args = p.parse_args()

    logging.basicConfig(level=args.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    probe = (lambda: False) if args.force_offline else internet_ok
    clock_ok = ClockWatcher()
    store = SettingsStore(args.config)
    strip_factory = lambda s: make_strip(args.strip, s.led_count, s.gpio_pin)  # noqa: E731
    animator = Animator(strip_factory(store.get()), brightness=store.get().brightness)
    lamp = Lamp(store, animator, strip_factory, clock_ok=clock_ok)
    moon = MoonService(store.get, store.apply_geocode, lamp.on_moon_update,
                       cache_path=args.state_dir / "moon.json", clock_ok=clock_ok)
    lamp.moon = moon
    scale = max(args.time_scale, 1e-6)
    watchdog = Watchdog(probe, args.state_dir / "connectivity.json", on_check=lambda s: None,
                        alert_after=5 * 3600 / scale, setup_after=48 * 3600 / scale,
                        interval=min(60.0, 60 / scale ** 0.5), grace=180 / scale)
    network = NMNetwork() if args.network == "nm" else FakeNetwork(saved_ssid=args.fake_saved_wifi or None)
    device = Device(store, lamp, moon, watchdog, network, probe, clock_ok)
    button = setup_reset_button(store.get().button_pin, device.reset_wifi)  # noqa: F841 (keep alive)
    updater = Updater(args.state_dir / "update", strip=args.strip)
    server = make_server(lamp, args.host, args.port, device=device, updater=updater)

    # systemd stops us with SIGTERM: turn the LEDs off on the way out.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    animator.start()
    moon.start()
    if args.start_in_setup:
        device.enter_setup()
    else:
        device.start()
    log.info("moonlight %s, settings page on http://%s:%d", current_version(), args.host, server.server_address[1])
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        watchdog.stop()
        moon.stop()
        server.server_close()
        animator.stop()


if __name__ == "__main__":
    main()
