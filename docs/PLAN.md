# Moonlight — moon-phase lamp (Raspberry Pi Zero W)

## Decisions
| Topic | Decision |
|---|---|
| LED count | Configurable (`led_count` in config) |
| Default color | 4000K white (≈ `#FFCEA6`) |
| Offline ≥ 5 h | Red breathing, smooth fade: 1 s up, 1 s down |
| Offline ≥ 2 days | Switch to setup mode; retry saved Wi-Fi every ~15 min |
| After portal submit | Mode switch (no reboot) |
| Connecting indicator | Green progress bar 0→100 % (fills left → right) |
| Setup mode indicator | Slow blue pulse |
| Reset | GPIO push button, hold 5 s → setup mode |
| Bad Wi-Fi credentials | Fall back to setup mode after ~2 min |
| Lit hours | Optional daily window `on_time`–`off_time` (local HH:MM, may cross midnight; equal = all day). Duration is derived, not stored. 3 s fade at the edges |
| Schedule scope | Applies to the moon display and the red offline alert; setup/connecting patterns always show |

## States
```
SETUP ──submit──► CONNECTING ──ok──► RUN ──offline 2 days──► SETUP
  ▲                    │
  └────timeout/fail────┘
RUN + offline ≥ 5 h → red breathing (stays in RUN)
```

## Connecting progress stages
| % | Stage |
|---|---|
| 0 | Portal submitted, AP stopping |
| 20 | Associating with Wi-Fi |
| 40 | Got IP address |
| 60 | Internet reachable + clock synced |
| 80 | Location geocoded |
| 100 | Moon phase fetched → RUN |

## Moon rendering
Pixels are grouped in symmetric pairs around the center (`G = ceil(N/2)` groups).
- Waxing: `round(f·G)` groups lit, from the center outward.
- Waning: `round((1−f)·G)` groups dark, from the center outward.

## Milestones
1. LED renderer + Mac simulator ✅
2. Moon service: geocode (Nominatim), USNO `rstt/oneday`, local fallback, daily scheduler, cache ✅
3. Settings web page (`http://moonlight.local`) ✅
4. Connectivity watchdog + state machine ✅ (with a fake Wi-Fi backend)
5. Captive portal / AP mode (NetworkManager), on hardware ✅ verified on the Pi with a real phone (submit → RUN in 39 s)
6. `setup.sh` installer + end-to-end tests ✅ installed on the Pi (hostname `moonlight`), starts on boot

## Notes
- Hardware is the original **Pi Zero W** (BCM2835, single-core ARMv6, 512 MB), Raspberry Pi OS 13 (Trixie),
  NetworkManager 1.52 + netplan, Python 3.13. Keep CPU low: static scenes idle at 1 fps (lamp ≈1% CPU);
  the reset button polls lgpio 10×/s (gpiozero edge detection cost ~11% CPU).
- `setup.sh` turns audio off (`dtparam=audio=off`, backup kept) because WS2812B on GPIO18 shares the audio PWM.
  If the LED driver fails anyway, the lamp keeps running without LEDs and logs an error.
- Install layout: app `/opt/moonlight` (venv with system site packages for lgpio), settings `/etc/moonlight`,
  state `/var/lib/moonlight`, service `moonlight.service` (root; ProtectSystem=full).
- Wi-Fi backend `moonlight/nm.py`: hotspot profile `moonlight-hotspot` (open, 10.42.0.1, autoconnect=no so a
  reboot always returns to home Wi-Fi); captive DNS via `/etc/NetworkManager/dnsmasq-shared.d/moonlight.conf`
  (`address=/#/10.42.0.1`, DHCP option 114). Networks are scanned before the hotspot starts (single radio).
  A successful setup saves `moonlight-home` and deletes other client Wi-Fi profiles.
- Web: stdlib `http.server` (no Flask) — `moonlight/web.py` JSON API + one self-contained page
  `moonlight/static/settings.html`. No auth: anyone on the home LAN can change settings.
- Run locally: `python -m moonlight --strip terminal --port 8080 --config dev/config.json --state-dir dev`.
- Location: Nominatim for zip/city → lat/lon; Open-Meteo (`timezone=auto`) for the IANA time zone.
  Zip codes are ambiguous across countries (60601 = Chicago and Quepos, CR) → optional `country` field
  in the portal; the resolved `location_name` is shown on the settings page for confirmation.
- USNO reports illumination for **local noon**; the offline fallback (Meeus low-precision, `moon_calc.py`)
  computes the same instant and matches USNO within ~0.5 %. No compiled dependencies.
- Moon service checks the local date every 10 min, hits the network only when the date changes;
  if USNO fails it shows the local calculation and retries USNO every 30 min.
- No RTC: until NTP syncs after boot, the schedule is ignored (display stays on) and the moon service waits.
- Watchdog (`watchdog.py`): probes plain-HTTP endpoints every 60 s (works before NTP; captive-portal
  redirects count as offline). Offline time accumulates on the monotonic clock and is saved to
  `connectivity.json`, so reboots don't reset it; powered-off time isn't counted. A 3 min grace after
  start stops a booting Pi from escalating before Wi-Fi is up.
- 2-day timeout keeps the saved network; setup mode retries it every 15 min unless the portal was used
  in the last 5 min. A manual reset (page button or GPIO17 held 5 s) forgets it.
- Dev: `python -m moonlight --strip terminal --port 8080 --config dev/config.json --state-dir dev
  --force-offline --time-scale 3600` → alert after 5 s, setup after 48 s.

- Power limit (`power_limit_amps`, `power.py`): estimate 20 mA per channel at full duty + 1 mA idle per LED;
  the animator lowers the brightness factor per frame to stay under it. Dev Pi: 300 LEDs, 12 A supply, limit 10 A.
- 300 LEDs on the Zero W: animations run at 20 fps; scaling is inline and pixels go through `ws2811_led_set`
  directly (setPixelColorRGB was ~17 ms/frame). Animated scenes ≈23% CPU, static ≈1%.

- Location sources (`location_source`): `search` (zip/city → Nominatim), `auto` (IP geolocation: ipinfo.io,
  fallback ipapi.co — used by "Use my current location" because browsers block GPS on plain-HTTP pages),
  `device` (browser coordinates, only possible in a secure context, e.g. localhost or future HTTPS).

## Hardware
WS2812B data on GPIO18 through a 74AHCT125 level shifter and 330 Ω resistor; 1000 µF across strip power;
separate 5 V supply sized at ~60 mA/LED, ground shared with the Pi; reset button on a GPIO.
