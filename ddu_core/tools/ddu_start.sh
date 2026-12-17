#!/bin/bash
# DDU start-up: run once after the Pi has booted.
#
#   bash /opt/ddu/tools/ddu_start.sh            check everything, then start the dash
#   bash /opt/ddu/tools/ddu_start.sh --check    checks only, don't start the dash
#   bash /opt/ddu/tools/ddu_start.sh --no-wait  don't wait for the PC bridge
#   bash /opt/ddu/tools/ddu_start.sh --stop     stop everything and switch the LEDs off
#   bash /opt/ddu/tools/ddu_start.sh --window   desktop: normal window instead of full screen
#   bash /opt/ddu/tools/ddu_start.sh --demo     show the dash with a synthetic car (no PC/CAN)
#
# Run it WITHOUT sudo from a desktop terminal: it asks for your password itself
# and keeps the desktop settings, so the dash can open in a window.

IF=can0
BITRATE=500000
WAIT_S=${DDU_WAIT_S:-60}          # how long to wait for the PC bridge to start sending
MEASURE_S=${DDU_MEASURE_S:-5}        # how long to measure the CAN frame rate
EXPECT_RATE=75     # bridge sends 60 + 10 + 5 frames per second
CFG=${DDU_CFG:-/boot/firmware/config.txt}
SYSNET=${DDU_SYSNET:-/sys/class/net}
PY=/opt/ddu/venv/bin/python
MAIN=/opt/ddu/main.py

CHECK_ONLY=0; NO_WAIT=0; STOP=0; DEMO=0; VIEW=--fullscreen
for a in "$@"; do
  case "$a" in
    --check) CHECK_ONLY=1 ;;
    --no-wait) NO_WAIT=1 ;;
    --stop) STOP=1 ;;
    --window) VIEW=--windowed ;;
    --demo) DEMO=1 ;;
    -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
  esac
done

# Become root but keep the desktop session variables (needed for the window).
if [ "$(id -u)" -ne 0 ]; then
  exec sudo --preserve-env=WAYLAND_DISPLAY,XDG_RUNTIME_DIR,DISPLAY bash "$0" "$@"
fi

G=$'\e[32m'; Y=$'\e[33m'; R=$'\e[31m'; B=$'\e[1m'; N=$'\e[0m'
ok()   { echo "  ${G}OK${N}    $*"; }
warn() { echo "  ${Y}WARN${N}  $*"; }
fail() { echo "  ${R}FAIL${N}  $*"; }
step() { echo; echo "${B}$*${N}"; }
cnt() { cat "$SYSNET/$IF/statistics/$1" 2>/dev/null || echo 0; }

stop_all() {
  systemctl stop ddu 2>/dev/null
  pkill -f "$MAIN" 2>/dev/null && sleep 1
  pkill -9 -f "$MAIN" 2>/dev/null
  # Make sure the stick is dark: WS2812/SK6812 LEDs hold their last colour.
  "$PY" -c "import sys; sys.path.insert(0, '/opt/ddu'); from actuation.shift_lights import Ws281xStrip; Ws281xStrip().clear()" 2>/dev/null
  if pgrep -f "$MAIN" >/dev/null; then fail "a DDU process is still running: $(pgrep -af "$MAIN")"
  else ok "DDU stopped, LEDs off"; fi
}

if [ "$STOP" -eq 1 ]; then
  step "Stopping the DDU"
  stop_all
  echo "        It starts again at the next boot. To keep it off: sudo systemctl disable ddu"
  exit 0
fi

if [ "$DEMO" -eq 1 ]; then
  step "Demo mode: synthetic car on the Pi (no PC, CAN or UDP needed)"
  stop_all >/dev/null
  if [ -n "${WAYLAND_DISPLAY:-}" ]; then
    echo "        Desktop session found. Quit: hold the X button (bottom-right) for 1 s, Esc/Q, or Ctrl+C here."
    SDL_VIDEODRIVER=wayland "$PY" "$MAIN" "$VIEW" --demo
  else
    echo "        No desktop session: drawing straight to the screen. Quit: hold the X button for 1 s, or Ctrl+C here."
    SDL_VIDEODRIVER=kmsdrm "$PY" "$MAIN" --demo
  fi
  echo
  echo "        Demo closed. Everything is stopped and the LEDs are off."
  echo "        Back to normal use: sudo systemctl start ddu  (or reboot)"
  exit 0
fi

# ---------------------------------------------------------------- 1. config
step "1. Boot config ($CFG)"
line=$(grep -E '^[[:space:]]*dtoverlay=mcp2515' "$CFG" 2>/dev/null | head -1)
if [ -z "$line" ]; then
  fail "no dtoverlay=mcp2515 line. Add: dtoverlay=mcp2515-can0,oscillator=16000000,interrupt=25"
else
  echo "        $line"
  case "$line" in *oscillator=16000000*) ok "oscillator matches the 16 MHz crystal" ;;
                  *) fail "oscillator must be 16000000 for this board (crystal reads 16M)" ;; esac
  case "$line" in *spimaxfrequency*) warn "spimaxfrequency is set; remove it (slows the Pi down reading frames)" ;; esac
fi

# ---------------------------------------------------------------- 2. interface
step "2. CAN interface"
if ! ip link show "$IF" >/dev/null 2>&1; then
  fail "$IF does not exist: the MCP2515 wasn't detected at boot"
  dmesg | grep -i mcp251 | tail -3 | sed 's/^/        /'
  echo "        Check the module's power (VCC 3.3 V, VCC1 5 V) and SPI wires, then reboot."
  exit 1
fi
ok "$IF exists"

can_reset() {   # $1 = on|off (loopback)
  ip link set "$IF" down 2>/dev/null
  ip link set "$IF" type can bitrate "$BITRATE" restart-ms 100 loopback "$1" || return 1
  ip link set "$IF" txqueuelen 64
  ip link set "$IF" up
}

# ---------------------------------------------------------------- 3. self-test
step "3. Pi-side self-test (MCP2515 internal loopback, no bus involved)"
if can_reset on; then
  tmp=$(mktemp)
  timeout 2 candump -n 1 "$IF" > "$tmp" 2>/dev/null &
  dump=$!
  sleep 0.3
  cansend "$IF" 7FF#DD
  wait "$dump"
  if grep -q '7FF' "$tmp"; then ok "SPI, INT wire and driver work"
  else fail "chip did not answer: check the SPI and INT (pin 22) wires"; fi
  rm -f "$tmp"
else
  fail "could not switch $IF to loopback"
fi

if can_reset off; then ok "$IF up: $BITRATE bit/s, loopback off"
else fail "could not bring $IF up"; exit 1; fi
state=$(ip -details link show "$IF" | grep -oE 'can state [A-Z-]+' | awk '{print $3}')
if [ "$state" = "ERROR-ACTIVE" ]; then ok "bus state $state"; else warn "bus state $state"; fi

# ---------------------------------------------------------------- 4. bridge traffic
step "4. Traffic from the PC bridge"
if [ "$NO_WAIT" -eq 1 ]; then
  echo "        skipped (--no-wait)"
else
  echo "        Start the bridge on the PC now, e.g.:"
  echo "          python bridge_main.py --source synthetic --udp-target $(hostname -I | awk '{print $1}')"
  rx0=$(cnt rx_packets); t=0
  while [ "$(cnt rx_packets)" -eq "$rx0" ] && [ "$t" -lt "$WAIT_S" ]; do
    printf "\r        waiting for CAN frames... %2ds " "$t"; sleep 1; t=$((t + 1))
  done
  echo
  if [ "$(cnt rx_packets)" -eq "$rx0" ]; then
    fail "no CAN frames in ${WAIT_S}s"
    echo "        - Is the bridge running, with 'CAN sent' climbing?"
    echo "        - Unplug and replug the RH02, close other Python windows, restart the bridge."
    echo "        - CANH/CANL/GND screws tight? Termination jumper ON + R120 on?"
  else
    a=$(cnt rx_packets); e0=$(cnt rx_errors); sleep "$MEASURE_S"
    b=$(cnt rx_packets); e1=$(cnt rx_errors)
    rate=$(( (b - a) / MEASURE_S ))
    if [ "$rate" -ge $((EXPECT_RATE * 8 / 10)) ]; then ok "receiving $rate frames/s (expected ~$EXPECT_RATE)"
    elif [ "$rate" -eq 0 ]; then fail "frames arrived, then stopped (the stall seen before). Replug the RH02 and rerun this script."
    else warn "only $rate frames/s (expected ~$EXPECT_RATE)"; fi
    if [ "$e1" -gt "$e0" ]; then warn "$((e1 - e0)) receive errors (overflows) during the measurement"; fi
    echo "        sample:"
    timeout 1 candump -n 4 "$IF" 2>/dev/null | sed 's/^/          /'
  fi
fi

# ---------------------------------------------------------------- 5. start the dash
step "5. Dash"
if [ "$CHECK_ONLY" -eq 1 ]; then
  echo "        --check given: not starting the dash"; exit 0
fi
if [ -n "${WAYLAND_DISPLAY:-}" ]; then
  if [ "$VIEW" = "--fullscreen" ]; then
    echo "        Desktop session found: running the dash full screen."
    echo "        Quit: hold the X button (bottom-right) for 1 s, press Esc/Q, or Ctrl+C here."
  else
    echo "        Desktop session found: running the dash in a window (Esc, Q or Ctrl+C quits)."
  fi
  stop_all >/dev/null
  SDL_VIDEODRIVER=wayland "$PY" "$MAIN" "$VIEW"
  echo
  echo "        Dash closed. Everything is stopped and the LEDs are off."
  echo "        Start again: bash /opt/ddu/tools/ddu_start.sh --no-wait"
else
  echo "        No desktop session: (re)starting the ddu service on the screen."
  systemctl restart ddu
  sleep 2
  systemctl --no-pager --lines=5 status ddu | sed 's/^/        /'
  echo "        Live log: journalctl -u ddu -f"
fi
