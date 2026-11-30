#!/bin/sh
# Diagnose "kmsdrm not available" / missing can0 on the Pi.
#   sudo sh /opt/ddu/tools/display_check.sh
PY=/opt/ddu/venv/bin/python
[ -x "$PY" ] || PY=python3

echo "== 1. Overlays the firmware actually applied (from config.txt) =="
CFG=/boot/firmware/config.txt
grep -nE '^\s*(\[|dtoverlay|dtparam|disable_overscan)' "$CFG"
echo "   ^ the DDU lines must sit under an [all] section (not [cm4]/[cm5]/[pi5])"
echo
echo "== 2. Kernel DRM devices and connector status =="
ls -l /dev/dri/ 2>&1
for c in /sys/class/drm/card*-*; do
  [ -e "$c/status" ] && printf '   %-28s %s\n' "$(basename "$c")" "$(cat "$c/status")"
done
echo "   ^ need a DSI-1 connector reporting 'connected'. None = panel/overlay not detected"
echo
echo "== 3. Display / CAN driver messages =="
dmesg 2>/dev/null | grep -iE 'dsi|panel|waveshare|vc4|mcp251|can0|spi' | tail -20
echo
echo "== 4. Which pygame/SDL the service uses =="
$PY - << 'PYEOF'
import os
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
import pygame
print("   pygame", pygame.version.ver, "SDL", pygame.get_sdl_version(), "from", pygame.__file__)
if not pygame.__file__.startswith("/usr/lib/python3/dist-packages"):
    print("   !! not the Debian python3-pygame - a pip wheel may lack kmsdrm support")
os.environ["SDL_VIDEODRIVER"] = "kmsdrm"
try:
    pygame.display.init()
    print("   kmsdrm OK, driver =", pygame.display.get_driver(),
          "desktop sizes =", pygame.display.get_desktop_sizes())
except pygame.error as e:
    print("   kmsdrm FAILED:", e)
PYEOF
echo
echo "== 5. Anything else holding the display? =="
fuser -v /dev/dri/card* 2>&1 | grep -v '^$' || echo "   nothing"
systemctl is-active lightdm gdm3 2>/dev/null | sed 's/^/   display manager: /'
echo
echo "== 6. CAN =="
ip -details link show can0 2>&1 | head -3
