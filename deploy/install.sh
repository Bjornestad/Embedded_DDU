#!/bin/sh
# Install the DDU on Raspberry Pi OS (Bookworm or Trixie, 64-bit). Run from the repo root:
#   sudo sh deploy/install.sh
set -e
[ "$(id -u)" -eq 0 ] || { echo "run with sudo"; exit 1; }
REPO=$(cd "$(dirname "$0")/.." && pwd)

apt-get update
apt-get install -y python3-pygame python3-venv python3-dev build-essential \
                   fonts-dejavu-core can-utils

mkdir -p /opt/ddu
cp -r "$REPO"/ddu_core/* /opt/ddu/
cp -r "$REPO"/deploy /opt/ddu/
chmod +x /opt/ddu/deploy/can-up.sh

# venv sees the apt pygame (built with kmsdrm); rpi_ws281x comes from PyPI
python3 -m venv --system-site-packages /opt/ddu/venv
/opt/ddu/venv/bin/pip install --upgrade rpi_ws281x

cp /opt/ddu/deploy/ddu.service /etc/systemd/system/ddu.service
systemctl daemon-reload
systemctl enable ddu.service

CFG=/boot/firmware/config.txt
if ! grep -q "mcp2515-can0" "$CFG"; then
  echo
  echo ">>> Add the lines from deploy/config.txt.snippet to $CFG, then reboot."
fi
echo "Installed. Start now with: sudo systemctl start ddu ; logs: journalctl -u ddu -f"
