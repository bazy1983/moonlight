#!/usr/bin/env bash
# Remove the Moonlight lamp service and app.
#
#   sudo ./uninstall.sh [--purge]
#
# Keeps the saved Wi-Fi network, the hostname and the boot config (audio stays off;
# a backup of the original is at /boot/firmware/config.txt.moonlight-backup).
# --purge also deletes settings (/etc/moonlight) and state (/var/lib/moonlight).
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "run with sudo" >&2; exit 1; }
PURGE=0
[ "${1:-}" = "--purge" ] && PURGE=1

systemctl disable --now moonlight.service 2>/dev/null || true
rm -f /etc/systemd/system/moonlight.service
systemctl daemon-reload
nmcli con delete moonlight-hotspot >/dev/null 2>&1 || true
rm -f /etc/NetworkManager/dnsmasq-shared.d/moonlight.conf
rm -rf /opt/moonlight
if [ "$PURGE" -eq 1 ]; then
  rm -rf /etc/moonlight /var/lib/moonlight
  echo "Moonlight removed, including settings."
else
  echo "Moonlight removed. Settings kept in /etc/moonlight (use --purge to delete)."
fi
