# Sim-Racing DDU — implementation of spec rev 1.0

```
pc_bridge/            Windows host bridge (Python 3.11+)
  bridge_main.py      60 Hz loop: provider -> CAN + UDP
  providers/          ac_provider.py, iracing_provider.py, sim_provider.py (synthetic)
  transports.py       python-can (gs_usb/slcan/...) and UDP broadcast
  tools/send_test_frame.py   spec step 2 from Windows (replaces cansend)
ddu_core/             Raspberry Pi application (-> /opt/ddu)
  main.py, config.py
  comms/              protocol, telemetry_model, can_receiver (raw AF_CAN), udp_receiver, arbiter
  actuation/          shift_lights.py (rpi_ws281x), led_profiles.py
  ui/                 renderer.py (Pygame on kmsdrm), screens/race_screen.py, screens/diag_screen.py
  tools/              led_test.py (spec step 3), render_preview.py
deploy/               config.txt.snippet, can-up.sh, ddu.service, install.sh
tests/                pytest suite (protocol, shift logic, failover timing, end-to-end UDP + render)
```

## Quick start

**Windows PC**
```
cd pc_bridge
pip install -r requirements.txt
python bridge_main.py --source synthetic        # bench test, no sim needed
python bridge_main.py --udp-target 192.168.1.50 # real use: auto-detects iRacing / AC
```
CANable + candleLight enumerates as a WinUSB device, used through python-can's `gs_usb`
interface. If pyusb reports "No backend available", alternatives are `--can-interface candle`
(`pip install python-can-candle`) or flashing the CANable with slcan firmware and using
`--can-interface slcan --can-channel COM5`.

**Raspberry Pi**
```
sudo sh deploy/install.sh                       # apt deps, /opt/ddu, venv, systemd unit
sudo nano /boot/firmware/config.txt             # append deploy/config.txt.snippet, reboot
journalctl -u ddu -f
```

**Desktop development (no Pi)**
```
cd ddu_core && python3 main.py --windowed --no-leds --led-preview --no-can
```
Tap the screen (or press D) to switch to the diagnostics page.

**Tests:** `pip install pytest pygame && pytest tests`

## Where this deviates from the spec, and why

| # | Spec says | Problem | Implemented |
|---|-----------|---------|-------------|
| 1 | UDP format `<H H b B B B H H H B B B B B`, 20 bytes, magic prepended | That string is 19 bytes, has no room for the magic, and is missing a tyre field | `<HHHbBBBHHHBB4BHH`, 26 bytes: magic + every CAN field in CAN order |
| 2 | Pi computes R from First Shift RPM | No frame carries First Shift RPM (or iRacing's Blink RPM) | 0x102 bytes 4..7 (reserved) now carry first-light RPM and blink RPM. Limiter flash triggers at blink RPM, falling back to max RPM |
| 3 | Pit limiter from iRacing `SessionFlags` | iRacing reports it in `EngineWarnings` (bit 0x10) | Read from `EngineWarnings`; engine-warning bit from its water/oil/fuel-pressure bits |
| 4 | `/etc/network/interfaces.d/can0` | Bookworm doesn't use ifupdown by default, so this file is ignored | `deploy/can-up.sh`, idempotent, run as `ExecStartPre` |
| 5 | `ExecStartPre=/sbin/ip link set can0 up ...` | Fails ("Device or resource busy") if can0 is already up, so the dash never starts. A missing CAN module also kills the service | Script does down → configure → up; prefixed `-` so UDP-only still boots. `After=can0.service` removed (no such unit) |
| 6 | `dtoverlay=spi-bcm2835`, `dtoverlay=waveshare-43dsi` | First is redundant with `dtparam=spi=on`; second doesn't ship with Pi OS | Removed / replaced. **Check the Waveshare wiki for your panel revision** |
| 7 | (not mentioned) | rpi_ws281x on GPIO 18 shares the PWM block with audio, which causes flicker | `dtparam=audio=off` |
| 8 | Tyre colours: blue <75, green 75–95, red >100 | 95–100 °C undefined | Amber |
| 9 | `LED_BRIGHTNESS = 64` + "high-intensity" blue corners | One global brightness can't make 4 LEDs brighter than the rest | Hardware at 255, scaled in software: 64 normally, 160 for blue-flag corners |
| 10 | Step 2: run `cansend` on the PC | can-utils doesn't exist on Windows | `pc_bridge/tools/send_test_frame.py` |
| 11 | Step 4: measure vsync with `evtest` | evtest reads input devices, not display timing | Render FPS shown on the diagnostics screen |
| 12 | Fuel progress bar | Tank capacity isn't transmitted | Auto-scales to highest fuel seen, or set `FUEL_TANK_L` in config.py |
| 13 | `ExecStart=/usr/bin/python3` | rpi_ws281x isn't in apt; pip into system Python is blocked on Bookworm | venv with `--system-site-packages` (keeps apt's kmsdrm-enabled pygame) |

Other deliberate choices: Python + Pygame (not C++/LVGL) because it's testable off-target and fast
enough (text surfaces are cached; static background pre-rendered). The "lock-free buffer" is a
single-slot latest-value buffer published by atomic reference swap (see telemetry_model.py).
Lap delta (mentioned in the spec's file tree) is not drawn because the protocol has no field for it.

## Sim-side limitations (not bugs)
* **AC** doesn't publish water temperature (shown as `--`) or shift-light RPMs (derived as 75/92/97 % of max RPM). AC gear is offset by one (0 = R), which is converted.
* **iRacing** only updates tyre temperatures while in the pit box, and exposes no TC-active channel.

## ⚠ Hardware checks before powering up
1. **MCP2515 at 5 V can damage the Pi.** Most blue MCP2515 + TJA1050 boards run the MCP2515 at VCC. At 5 V its SO (MISO) and INT pins drive 5 V into the Pi's 3.3 V-only GPIO 9 / 25. Either power the MCP2515 from 3.3 V with the TJA1050 kept on 5 V (requires a trace mod on most boards), or level-shift SO and INT, or use a 3.3 V-native module (MCP2515 + SN65HVD230). The 74AHCT125 in the design only shifts *up*, so it can't help here.
2. Termination: 120 Ω at **both** ends of the bus. The CANable has its own switch/jumper, and the Pi-side J1 jumper isn't enough alone.
3. LEDs from the Pi's 5 V pins: fine at the software-limited brightness (~0.25 A worst case). Don't raise `LED_BRIGHTNESS` to 255 on the Pi rail (~1 A full white).

## Verification plan (spec section 8) mapped to this repo
1. `ls /dev/spidev*` and `ip link show can0` — note that the mcp2515 overlay claims CE0, so expect `spidev0.1` only (not both).
2. Pi: `candump can0`; PC: `python tools/send_test_frame.py`, expect `100 [8] 17 70 09 C4 03 64 00 5A` (6000 rpm, 250.0 km/h, gear 3).
3. `sudo systemctl stop ddu && sudo /opt/ddu/venv/bin/python /opt/ddu/tools/led_test.py`
4. Run the bridge with `--source synthetic`; the diagnostics page shows render FPS, CAN frame rate, bus errors, lost frames and failover count. Unplug the CAN cable to watch the failover to UDP happen within 350 ms, and the switch back once CAN has been healthy for 500 ms.
