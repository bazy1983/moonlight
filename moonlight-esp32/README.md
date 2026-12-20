# Moonlight for ESP32 🌙

The same moon-phase lamp as the Raspberry Pi version in this repository, running on an ESP32 instead.
A WS2812B strip lights from the middle outward as the moon waxes and goes dark from the middle outward
as it wanes. The phase comes from the US Naval Observatory once a day, with an offline calculation as backup.

Behaviour, setup flow, settings page and JSON API are the same as on the Pi. The two web pages in `web/` are
unchanged copies of `../moonlight/static/`.

| The lamp shows | Meaning |
|---|---|
| Moon (default 4000K white) | Normal: lit from the middle out according to today's illumination |
| Slow blue pulse | Setup mode: join the `moonlight-wifi` network from your phone |
| Green bar filling up | Connecting to your Wi-Fi after setup |
| Red breathing | No internet for 5 hours (goes away when the internet is back) |

After 2 days without internet the lamp returns to setup mode, and retries your Wi-Fi every 15 minutes.

## Hardware

- ESP32 dev board (ESP32-WROOM-32 / DevKitC, 4 MB flash)
- WS2812B LED strip, any length up to 1000 LEDs
- 5 V supply for the strip: about **60 mA per LED at full white** (30 LEDs ≈ 2 A)
- 74AHCT125 level shifter (3.3 V → 5 V data), 330 Ω resistor, 1000 µF capacitor
- Reset button: the board's own **BOOT** button works (GPIO0), or wire one from GPIO0 to GND

```
5 V supply + ──────────────┬───────────────── strip 5V ── ESP32 5V/VIN (optional: power the board too)
                       1000 µF
5 V supply − ──────────────┴──────┬────────── strip GND
                                  └────────── ESP32 GND
ESP32 GPIO16 → 74AHCT125 → 330 Ω → strip DIN
ESP32 GPIO0  (BOOT button)                    hold 5 s = reset Wi-Fi
```

Power the strip from the supply, not from the ESP32's USB port. Pins are set in `platformio.ini`
(`MOONLIGHT_LED_PIN`, `MOONLIGHT_BUTTON_PIN`); avoid GPIO 6–11 (flash) and 34–39 (input only).

## Build and flash

Install [PlatformIO](https://platformio.org) (`pip3 install --user platformio`; the command is then
`~/Library/Python/3.9/bin/pio` on a Mac), connect the board by USB and run from this folder:

```sh
pio run -t upload        # build + flash; the web pages are built into the firmware
pio device monitor       # serial log (115200 baud), Ctrl+C to quit
```

Options are build flags in `platformio.ini`: `MOONLIGHT_HOSTNAME` (settings page becomes
`http://NAME.local`), `MOONLIGHT_LED_COUNT` (initial value; the settings page can change it),
`MOONLIGHT_LED_PIN`, `MOONLIGHT_BUTTON_PIN`. Reflashing keeps your settings and Wi-Fi.
To wipe everything: `pio run -t erase`, then flash again.

## First-time setup (from a phone)

1. Power on the lamp. With no Wi-Fi saved it pulses blue.
2. On your phone, join the **moonlight-wifi** network. The setup page opens by itself
   (if not, browse to `http://10.42.0.1`).
3. Choose your Wi-Fi, enter its password and your zip code or city (or tap **Use my current location**),
   and tap **Connect**.
4. Watch the green bar. When it's full the lamp shows the moon.

The ESP32 only has 2.4 GHz Wi-Fi, so pick a 2.4 GHz network (most routers broadcast both bands).

## Settings

Open **http://moonlight.local** on the same network: color temperature or custom color, brightness,
on/off hours, location, number of LEDs, power supply limit, a 20-second preview of a whole lunar month,
**Reset Wi-Fi**, **Software update**, the **Clock** (hands drawn over the moon, with colors and effects) and the
**Effects** library.
See the Pi README for details; everything works the same.

**Software update** checks this repository's GitHub releases and installs the attached `moonlight-esp32.bin`
over Wi-Fi: it's written to the second app slot while the lamp keeps running, checked, and then the lamp
restarts into it (about a minute). Settings and Wi-Fi are kept. GitHub's certificate is verified with the
root certificates in `src/github_ca.h`. To publish a release, see "Publishing a release" in the Pi README.

## Differences from the Pi version

| | Raspberry Pi | ESP32 |
|---|---|---|
| Language | Python 3 | C++ (Arduino framework, PlatformIO) |
| Wi-Fi + hotspot | NetworkManager | ESP32 soft-AP at 10.42.0.1 with a captive DNS server |
| LED driver | rpi_ws281x (PWM/DMA, GPIO18) | Adafruit NeoPixel (RMT, GPIO16) |
| Settings / state | `/etc/moonlight`, `/var/lib/moonlight` | JSON files in on-chip flash (LittleFS) |
| Time zones | system zoneinfo | built-in table in `src/tz_db.h` (regenerate with `python3 tools/gen_tz.py`) |
| HTTPS | certificates checked | certificates not checked (public, harmless data: moon phase and place names) |
| Install | `setup.sh`, systemd | `pio run -t upload` (USB) |
| Software update | downloads the release source, runs `setup.sh` | downloads `moonlight-esp32.bin`, flashes the other app slot |
| Logs | `journalctl -u moonlight` | `pio device monitor` |

## Troubleshooting

| Problem | Try |
|---|---|
| Upload fails with "serial noise" errors | Use a shorter or better USB cable; `upload_speed` is already set to the safe 115200 |
| Can't find `moonlight.local` | Some Android phones don't support `.local` names: use the lamp's IP address from your router |
| Your network isn't in the list | It may be 5 GHz only; the ESP32 needs 2.4 GHz |
| LEDs flicker or show wrong colors | Check the level shifter and the shared ground; lower the brightness |
| Moved to a new router | Hold BOOT for 5 s, or use **Reset Wi-Fi** on the settings page |
| Anything else | `pio device monitor` shows what the lamp is doing |

## Version

`MOONLIGHT_VERSION` comes from the repository's `VERSION` file at build time (`tools/version.py`).
`MOONLIGHT_VERSION_OVERRIDE=0.1.0 pio run -t upload` flashes a build that reports an older version, which is
handy for trying a software update from the newest release.

## Development

The pure logic (rendering, scenes, colors, schedule, power limit, moon calculation) lives in
`lib/moonlight_core` with no Arduino dependencies, and is tested on your computer against values from
the Python version (`tools/gen_clock_cases.py` and `tools/gen_effect_cases.py` regenerate the reference frames after a change
to `moonlight/clock.py` or `moonlight/effects.py`):

```sh
pio test -e native
```

Layout: `src/main.cpp` starts three tasks: the animator (LED frames, core 1), a worker (Wi-Fi state
machine, connectivity watchdog, moon service, core 0) and the Arduino loop (web server, captive DNS,
reset button). Each `src/*.cpp` file corresponds to the Python module of the same name in `../moonlight/`.
