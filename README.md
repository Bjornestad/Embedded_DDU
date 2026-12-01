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

## Start-up procedure (every session)

The Pi runs the `ddu` service on its own at boot. This procedure checks the
CAN chain step by step and then shows the dash.

**On the Pi**, after it has booted, open a terminal and run (no `sudo`; it asks for the password itself):
```bash
bash /opt/ddu/tools/ddu_start.sh
```
It checks, in order, and prints OK / WARN / FAIL for each:
1. the `mcp2515` line in `/boot/firmware/config.txt` (16 MHz oscillator, no `spimaxfrequency`);
2. that `can0` exists;
3. a self-test inside the MCP2515 (proves SPI, INT wire and driver, with no bus involved), then brings `can0` up at 500 kbit/s;
4. traffic from the PC: it waits up to 60 s for the bridge and measures the frame rate (should be ~75 frames/s);
5. starts the dash: in a window when run from the desktop (Wayland), otherwise by restarting the `ddu` service on the screen.

`--check` runs steps 1–4 only. `--no-wait` skips waiting for the bridge.

**Stopping.** Hold the round ✕ button in the bottom-right corner of the dash for one second (a short tap does nothing, so it can't be hit by accident while driving), or press Esc / Q / Ctrl+C. Either stops everything and switches the LEDs off; when the dash runs as the `ddu` service, the service stays stopped until the next boot or `sudo systemctl start ddu`. The `ddu` service is separate: it starts at every boot and systemd restarts it if its process is killed. To stop all of it, service included:
```bash
bash /opt/ddu/tools/ddu_start.sh --stop
```
To keep the service from starting at boot: `sudo systemctl disable ddu` (`enable` turns it back on).

**On the PC**, when step 4 says "Start the bridge on the PC now":
1. Close any old bridge or `send_test_frame.py` windows. Only one program can use the RH02 at a time.
2. If the adapter was used in an earlier run that stalled, unplug and replug it.
3. From `pc_bridge`:
   ```
   python bridge_main.py --source synthetic --udp-target <pi-ip>
   ```
   Use `--source auto` (the default) once Assetto Corsa or iRacing is running. The script prints the Pi's IP.

If step 4 reports **"frames arrived, then stopped"**, replug the RH02, restart the bridge and run the script again.

To install the script after pulling changes: `sudo sh deploy/install.sh` (copies `ddu_core/` to `/opt/ddu`).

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
| 9 | `LED_BRIGHTNESS = 64` + "high-intensity" blue corners | One global brightness can't make 4 LEDs brighter than the rest | Hardware at 255, scaled in software: 64 normally, 160 for blue-flag corner LEDs |
| 10 | Step 2: run `cansend` on the PC | can-utils doesn't exist on Windows | `pc_bridge/tools/send_test_frame.py` |
| 11 | Step 4: measure vsync with `evtest` | evtest reads input devices, not display timing | Render FPS shown on the diagnostics screen |
| 12 | Fuel progress bar | Tank capacity isn't transmitted | Auto-scales to highest fuel seen, or set `FUEL_TANK_L` in config.py |
| 13 | `ExecStart=/usr/bin/python3` | rpi_ws281x isn't in apt; pip into system Python is blocked on Bookworm | venv with `--system-site-packages` (keeps apt's kmsdrm-enabled pygame) |
| 14 | 16× WS2812B, 74AHCT125 level shifter | Build uses an 8-LED Adafruit NeoPixel Stick (#1426, SK6812 RGB) and a TXS0108E | `LED_COUNT = 8`; colour bands scale with LED count (8 LEDs: 2 green, 2 amber, 2 red, 2 blue), blue flag uses the outer LED at each end. Set `LED_COUNT` / `LED_STRIP_TYPE` in config.py for other strips |

Other deliberate choices: Python + Pygame (not C++/LVGL) because it's testable off-target and fast
enough (text surfaces are cached; static background pre-rendered). The "lock-free buffer" is a
single-slot latest-value buffer published by atomic reference swap (see telemetry_model.py).
Lap delta (mentioned in the spec's file tree) is not drawn because the protocol has no field for it.

## Sim-side limitations (not bugs)
* **AC** doesn't publish water temperature (shown as `--`) or shift-light RPMs (derived as 75/92/97 % of max RPM). AC gear is offset by one (0 = R), which is converted.
* **iRacing** only updates tyre temperatures while in the pit box, and exposes no TC-active channel.

## Wiring (as built)

All signals between the Pi and the 5 V parts go through a TXS0108E (VA = 3.3 V, VB = 5 V, OE tied to 3.3 V).

| Pi pin | Signal | TXS0108E | Destination |
|---|---|---|---|
| 17 (3.3 V) | 3.3 V | VA, OE | – |
| 4 (5 V) | 5 V | VB | – |
| 6 (GND) | GND | GND | – |
| 24 (GPIO 8) | SPI CE0 | A1 → B1 | MCP2515 CS |
| 21 (GPIO 9) | SPI MISO | A2 ← B2 | MCP2515 SO |
| 19 (GPIO 10) | SPI MOSI | A3 → B3 | MCP2515 SI |
| 23 (GPIO 11) | SPI SCLK | A4 → B4 | MCP2515 SCK |
| 22 (GPIO 25) | CAN interrupt | A5 ← B5 | MCP2515 INT |
| 12 (GPIO 18) | LED data (PWM0) | A6 → B6 | 330 Ω → NeoPixel DIN |
| 2 (5 V) | 5 V | – | MCP2515 VCC, NeoPixel +5V |
| 9 (GND) | GND | – | MCP2515 GND |
| 14 (GND) | GND | – | NeoPixel GND |

CAN: MCP2515 CAN_H / CAN_L to the CANable over a twisted pair, 120 Ω jumper on.

## ⚠ Hardware checks before powering up
1. **CAN needs a common ground.** Connect the CANable's GND terminal to Pi ground (a third wire in the Cat6 cable). The PC and the Pi are on separate supplies, and CAN transceivers need a shared reference to work reliably.
2. **Termination at both ends.** 120 Ω on the MCP2515 (J1 jumper) *and* on the CANable (its own switch or jumper).
3. **MCP2515 at 5 V is safe in this build** because SO and INT reach the Pi through the TXS0108E. Never wire those two lines straight to the Pi: at 5 V they would damage GPIO 9 / 25.
4. **The TXS0108E may not drive the LEDs reliably.** It's an auto-direction shifter with weak output drive, which suits SPI but is a known weak point for NeoPixel data. If the LEDs glitch or show wrong colours, move just the LED signal to a 74AHCT125 (or SN74HCT245) and keep SPI on the TXS0108E.
5. **Add a 1000 µF capacitor** across the NeoPixel stick's +5V and GND. Not critical at 8 LEDs, but it protects them from power-on spikes.
6. **LED power from the Pi's 5 V pins** is fine at the software-limited brightness (8 LEDs, ~0.15 A worst case). Don't raise `LED_BRIGHTNESS` towards 255 on the Pi rail.

## Verification plan (spec section 8) mapped to this repo
1. `ls /dev/spidev*` and `ip link show can0` — note that the mcp2515 overlay claims CE0, so expect `spidev0.1` only (not both).
2. Pi: `candump can0`; PC: `python tools/send_test_frame.py`, expect `100 [8] 17 70 09 C4 03 64 00 5A` (6000 rpm, 250.0 km/h, gear 3).
3. `sudo systemctl stop ddu && sudo /opt/ddu/venv/bin/python /opt/ddu/tools/led_test.py`
4. Run the bridge with `--source synthetic`; the diagnostics page shows render FPS, CAN frame rate, bus errors, lost frames and failover count. Unplug the CAN cable to watch the failover to UDP happen within 350 ms, and the switch back once CAN has been healthy for 500 ms.
