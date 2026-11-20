#!/bin/sh
# Bring can0 up idempotently (safe to run when it is already up).
# Usage: can-up.sh [iface] [bitrate]
IF=${1:-can0}
BR=${2:-500000}
for i in 1 2 3 4 5; do                     # MCP2515 driver can appear a moment after boot
  ip link show "$IF" >/dev/null 2>&1 && break
  sleep 1
done
ip link show "$IF" >/dev/null 2>&1 || { echo "$IF not present - UDP only"; exit 1; }
ip link set "$IF" down 2>/dev/null
ip link set "$IF" type can bitrate "$BR" restart-ms 100
ip link set "$IF" txqueuelen 64
ip link set "$IF" up
echo "$IF up @ $BR bit/s"
