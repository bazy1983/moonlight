#!/usr/bin/env bash
# From your computer: copy this project to a Pi and run setup.sh there.
#
#   ./deploy.sh user@host [setup.sh options]
#   ./deploy.sh moe@moonlight.local
#   ./deploy.sh pi@raspberrypi.local --hostname moonlight --leds 30
#
# You'll be asked for the Pi's password (SSH, then sudo).
set -euo pipefail

HOST=${1:?usage: ./deploy.sh user@host [setup.sh options]}
shift
cd "$(dirname "$0")"

echo "Copying to $HOST:~/moonlight-src …"
COPYFILE_DISABLE=1 tar czf - --no-xattrs --exclude __pycache__ moonlight setup.sh uninstall.sh README.md VERSION \
  | ssh "$HOST" 'rm -rf ~/moonlight-src && mkdir -p ~/moonlight-src && tar xzf - -C ~/moonlight-src'

ssh -t "$HOST" "sudo ~/moonlight-src/setup.sh $*"
