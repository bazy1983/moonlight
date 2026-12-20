#!/usr/bin/env bash
# Turn Raspberry Pi OS (Bookworm or newer, with NetworkManager) into a Moonlight lamp.
#
#   sudo ./setup.sh [--hostname NAME] [--leds N] [--strip ws281x|none]
#
#   --hostname NAME   rename the Pi; the settings page becomes http://NAME.local
#   --leds N          number of LEDs on the strip (can also be changed on the settings page)
#   --strip none      run without driving LEDs (testing before the strip is wired)
#
# Safe to run again: it updates the app and keeps settings and Wi-Fi.
set -euo pipefail

APP_DIR=/opt/moonlight
CONF_DIR=/etc/moonlight
STATE_DIR=/var/lib/moonlight
UNIT=/etc/systemd/system/moonlight.service
SRC_DIR=$(cd "$(dirname "$0")" && pwd)

HOSTNAME_NEW=""
LEDS=""
STRIP=ws281x
REBOOT_NEEDED=0

step() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
die() { printf '\033[31mError:\033[0m %s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --hostname) HOSTNAME_NEW=${2:?--hostname needs a name}; shift 2 ;;
    --leds) LEDS=${2:?--leds needs a number}; shift 2 ;;
    --strip) STRIP=${2:?--strip needs ws281x or none}; shift 2 ;;
    -h|--help) sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown option: $1 (see --help)" ;;
  esac
done

[ "$(id -u)" -eq 0 ] || die "run with sudo: sudo $0 $*"
[ -f "$SRC_DIR/moonlight/__main__.py" ] || die "run this from the moonlight source folder"
case "$STRIP" in ws281x|none) ;; *) die "--strip must be ws281x or none" ;; esac
if [ -n "$LEDS" ] && ! [[ "$LEDS" =~ ^[0-9]+$ && "$LEDS" -ge 1 && "$LEDS" -le 1000 ]]; then
  die "--leds must be a number from 1 to 1000"
fi
if [ -n "$HOSTNAME_NEW" ] && ! [[ "$HOSTNAME_NEW" =~ ^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$ ]]; then
  die "--hostname may only use lowercase letters, digits and dashes"
fi
systemctl is-active --quiet NetworkManager || die "NetworkManager is not running (needs Raspberry Pi OS Bookworm or newer)"

BOOT_CONFIG=/boot/firmware/config.txt
[ -f "$BOOT_CONFIG" ] || BOOT_CONFIG=/boot/config.txt

step "Installing packages"
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3-venv python3-lgpio avahi-daemon >/dev/null

step "Installing the app to $APP_DIR"
install -d -m 755 "$APP_DIR" "$CONF_DIR" "$STATE_DIR"
rm -rf "$APP_DIR/moonlight"
cp -r "$SRC_DIR/moonlight" "$APP_DIR/"
find "$APP_DIR/moonlight" -name __pycache__ -prune -exec rm -rf {} +
[ -f "$SRC_DIR/VERSION" ] && cp "$SRC_DIR/VERSION" "$APP_DIR/moonlight/VERSION"  # shown under Software update
[ -x "$APP_DIR/venv/bin/python" ] || python3 -m venv --system-site-packages "$APP_DIR/venv"
"$APP_DIR/venv/bin/pip" install -q --disable-pip-version-check --upgrade rpi_ws281x
PY="env PYTHONPATH=$APP_DIR MOONLIGHT_CONFIG=$CONF_DIR/config.json $APP_DIR/venv/bin/python"

if [ -n "$LEDS" ]; then
  $PY -c "from moonlight.config import SettingsStore, DEFAULT_PATH; SettingsStore(DEFAULT_PATH).update({'led_count': $LEDS})"
  echo "LED count set to $LEDS"
fi

step "Captive portal DNS for the setup hotspot"
$PY - <<'EOF'
from moonlight.nm import DNSMASQ_CONF, DNSMASQ_DIR
DNSMASQ_DIR.mkdir(parents=True, exist_ok=True)
(DNSMASQ_DIR / "moonlight.conf").write_text(DNSMASQ_CONF)
print(f"wrote {DNSMASQ_DIR / 'moonlight.conf'}")
EOF

if [ "$STRIP" = ws281x ]; then
  step "Boot config: audio off (WS2812B on GPIO18 uses the audio PWM)"
  if grep -qE '^dtparam=audio=off' "$BOOT_CONFIG"; then
    echo "already off"
  else
    [ -f "$BOOT_CONFIG.moonlight-backup" ] || cp "$BOOT_CONFIG" "$BOOT_CONFIG.moonlight-backup"
    if grep -qE '^dtparam=audio=on' "$BOOT_CONFIG"; then
      sed -i 's/^dtparam=audio=on/dtparam=audio=off/' "$BOOT_CONFIG"
    else
      printf '\n[all]\ndtparam=audio=off\n' >> "$BOOT_CONFIG"
    fi
    echo "updated $BOOT_CONFIG (backup: $BOOT_CONFIG.moonlight-backup)"
    REBOOT_NEEDED=1
  fi
fi

if [ -n "$HOSTNAME_NEW" ] && [ "$HOSTNAME_NEW" != "$(hostname)" ]; then
  step "Renaming this Pi to $HOSTNAME_NEW"
  OLD=$(hostname)
  hostnamectl set-hostname "$HOSTNAME_NEW"
  if grep -qE '^127\.0\.1\.1' /etc/hosts; then
    sed -i "s/^127\.0\.1\.1.*/127.0.1.1\t$HOSTNAME_NEW/" /etc/hosts
  else
    printf '127.0.1.1\t%s\n' "$HOSTNAME_NEW" >> /etc/hosts
  fi
  systemctl restart avahi-daemon
  echo "renamed $OLD → $HOSTNAME_NEW"
fi

step "Installing the moonlight service"
cat > "$UNIT" <<EOF
[Unit]
Description=Moonlight moon-phase lamp
After=NetworkManager.service
Wants=NetworkManager.service

[Service]
# Root is needed for the LED driver (/dev/mem), port 80 and Wi-Fi control.
ExecStart=$APP_DIR/venv/bin/python -m moonlight --strip $STRIP
WorkingDirectory=$APP_DIR
Environment=PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
Restart=always
RestartSec=5
ProtectSystem=full
ProtectHome=yes
PrivateTmp=yes
ReadWritePaths=$CONF_DIR $STATE_DIR /etc/NetworkManager/dnsmasq-shared.d

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --quiet moonlight.service
systemctl restart moonlight.service

step "Checking the lamp"
for _ in $(seq 1 30); do
  if STATUS=$(curl -fsS -m 3 http://127.0.0.1/api/status 2>/dev/null); then
    MODE=$(printf '%s' "$STATUS" | $PY -c "import json,sys; print(json.load(sys.stdin)['mode'])")
    echo "running, mode: $MODE"
    break
  fi
  sleep 2
done
[ -n "${STATUS:-}" ] || die "the lamp did not start — see: journalctl -u moonlight -n 50"

NAME=$(hostname)
echo
if [ "${MODE:-}" = setup ]; then
  echo "No Wi-Fi saved: join the \"moonlight-wifi\" network from your phone to set the lamp up."
else
  echo "Settings page: http://$NAME.local"
fi
if [ "$REBOOT_NEEDED" -eq 1 ]; then
  echo
  echo "Reboot once to finish (boot config changed): sudo reboot"
fi
