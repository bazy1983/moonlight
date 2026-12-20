# Moonlight 🌙

A lamp that follows the moon. A Raspberry Pi drives a WS2812B LED strip: as the moon waxes, light grows
from the middle of the strip outward until the strip is full; as it wanes, darkness grows from the middle
outward until the strip is off. The phase comes from the US Naval Observatory once a day, for your location.

## What it does

| The lamp shows | Meaning |
|---|---|
| Moon (default 4000K white) | Normal — lit from the middle out according to today's illumination |
| Slow blue pulse | Setup mode — join the `moonlight-wifi` network from your phone |
| Green bar filling up | Connecting to your Wi-Fi after setup |
| Red breathing | No internet for 5 hours (goes away when the internet is back) |

After 2 days without internet the lamp returns to setup mode. It keeps trying your Wi-Fi every 15 minutes,
so it comes back by itself when your network does.

## Hardware

- Raspberry Pi Zero W / Zero 2 W (any Pi with Wi-Fi and Raspberry Pi OS Bookworm or newer)
- WS2812B LED strip, any length
- 5 V power supply for the strip — about **60 mA per LED at full white** (30 LEDs ≈ 2 A)
- 74AHCT125 level shifter (3.3 V → 5 V data), 330 Ω resistor, 1000 µF capacitor
- Optional: a push button for resetting Wi-Fi

```
5 V supply + ──────────────┬──────────── strip 5V
                       1000 µF
5 V supply − ──────────────┴──────┬───── strip GND
                                  └───── Pi GND (pin 6)
Pi GPIO18 (pin 12) → 74AHCT125 → 330 Ω → strip DIN
Pi GPIO17 (pin 11) ── button ── GND (pin 9)        hold 5 s = reset Wi-Fi
```

Power the strip from the supply, not from the Pi.

## Install

1. Flash **Raspberry Pi OS Lite** with Raspberry Pi Imager. In its settings, enable SSH and enter your Wi-Fi
   (or skip Wi-Fi and use the setup hotspot later).
2. From this folder on your computer:

   ```sh
   ./deploy.sh pi@raspberrypi.local --hostname moonlight --leds 30
   ```

   This copies the code to the Pi and runs `setup.sh` there. Or copy the folder over yourself and run
   `sudo ./setup.sh --hostname moonlight --leds 30` on the Pi.
3. Reboot once when asked (audio is switched off so GPIO18 can drive the LEDs).

`setup.sh` options: `--hostname NAME` (settings page becomes `http://NAME.local`), `--leds N`,
`--strip none` (run without LEDs). Running it again updates the app and keeps your settings and Wi-Fi.

## First-time setup (from a phone)

1. Power on the lamp. With no Wi-Fi saved it pulses blue.
2. On your phone, join the **moonlight-wifi** network. The setup page opens by itself
   (if not, browse to `http://10.42.0.1`).
3. Choose your Wi-Fi, enter its password and your zip code or city (or tap **Use my current location**),
   and tap **Connect**.
4. Watch the green bar. When it's full the lamp shows the moon.

## Settings

Open **http://moonlight.local** (or `http://<hostname>.local`) on the same network:
color temperature or custom color, brightness, on/off hours, location, number of LEDs, a 20-second
preview of a whole lunar month, and **Reset Wi-Fi**.

**Use my current location:** browsers only share GPS location with HTTPS pages, and the lamp's pages are
plain HTTP on your network, so the lamp looks up its approximate (city-level) location from your internet
connection instead. That's accurate enough: the moon looks the same everywhere; location mainly sets the time zone.

**Power supply limit:** enter your supply's rating minus some margin (e.g. 10 A for a 12 A supply). The page
shows what the full moon draws at your settings, and the lamp dims any frame that would exceed the limit.
Long strips need it: 300 LEDs in 4000K white draw about 15 A at full brightness.

**Clock:** turn on **Show a clock on the ring** to draw hour, minute and second hands over the moon, with
12 o'clock at the top of the ring (the strip is mounted with LED 1 at 9 o'clock, running counter-clockwise).
Each hand has its own color, the hour and minute hands can be 1–5 LEDs wide, and the second hand can trail a
fading tail. Options: smooth sweep (hands glide between LEDs), hour markers at 12·3·6·9 or every hour, a pulse
or ripple at the top of each hour (**Try it** plays it now), and how bright the moon stays behind the hands.
The clock follows the on/off schedule and steps aside for the red offline alert. **Circle view** above the
settings shows the ring as it looks on the wall.

**Effects:** the **Effects** card plays a light effect instead of the moon, until you tap **Stop** or for a
time you choose (1 minute to 2 hours). There are 16, in four groups: Calm (breathe, color fade, candle, aurora),
Motion (comet, spinner, theater chase, bounce), Party (rainbow, twinkle, confetti, strobe) and Nature (ocean,
fire, sunrise, lightning). Some take a color, and all have a speed. An effect plays even outside the schedule's
hours. The strobe never flashes more than 3 times a second, whatever the speed, following the photosensitive
epilepsy guideline.

**Software update:** tap **Check for updates** at the bottom of the settings page. If a newer release is
published on GitHub, **Update to …** downloads it and runs its `setup.sh` (settings and Wi-Fi are kept). The lamp
restarts when it's done, which takes a few minutes on a Pi Zero; the page reloads by itself. Lamps installed
before version 0.2.0 need one manual update (`./deploy.sh` or `setup.sh`) to get the button.

## Troubleshooting

| Problem | Try |
|---|---|
| Can't find `moonlight.local` | Some Android phones don't support `.local` names — use the Pi's IP address from your router |
| Wrong place shown under Location | Pick the country next to the zip code (zip codes repeat across countries) |
| LEDs flicker or show wrong colors | Check the level shifter and the shared ground; lower the brightness |
| Moved to a new router | Hold the button 5 s, or use **Reset Wi-Fi** on the settings page |
| Anything else | `journalctl -u moonlight -n 100` on the Pi |

Remove with `sudo ./uninstall.sh` (add `--purge` to delete settings too).

## Publishing a release

Both lamps (Pi and ESP32) update from this repository's GitHub releases. To publish one:

1. Put the new version in `VERSION` (e.g. `0.3.0`) and commit it to `main`.
2. Tag and push: `git tag v0.3.0 && git push origin v0.3.0`.

The [release workflow](.github/workflows/release.yml) runs the tests, builds the ESP32 firmware and
creates the release with `moonlight-esp32.bin` attached. If an update fails on the Pi:
`journalctl -u moonlight-update`.

## Development

Everything except Wi-Fi control and the LED driver runs on a Mac or Linux PC with Python 3.9+:

```sh
python3 -m venv .venv && .venv/bin/pip install pytest
.venv/bin/pytest
.venv/bin/python -m moonlight.simulate cycle --leds 30        # LED patterns in the terminal
.venv/bin/python -m moonlight --strip terminal --port 8080 --config dev/config.json --state-dir dev
```

The last command runs the whole lamp with a fake Wi-Fi backend; open http://localhost:8080. Add
`--force-offline --time-scale 3600` to watch the 5-hour alert and 2-day fallback happen in seconds.
Design notes and decisions are in [docs/PLAN.md](docs/PLAN.md).
