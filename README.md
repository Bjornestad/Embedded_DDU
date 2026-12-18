# Sim-Racing DDU — implementation of spec rev 1.0

```
DDU_Bench_Wiring.html Interactive bench wiring guide with wire checklist (open in a browser)
pc_bridge/            Windows host bridge (Python 3.11+)
  bridge_main.py      60 Hz loop: provider -> CAN + UDP
  providers/          ac_provider.py, iracing_provider.py, sim_provider.py (synthetic)
  synthetic.py        the synthetic car, shared verbatim with ddu_core/comms (demo mode)
  transports.py       python-can (gs_usb/slcan/...) and UDP broadcast; drains gs_usb echoes
  usb_backend.py      loads the libusb DLL from libusb-package (fixes "No backend available")
  tools/send_test_frame.py   spec step 2 from Windows (replaces cansend)
ddu_core/             Raspberry Pi application (-> /opt/ddu)
  main.py, config.py
  comms/              protocol, telemetry_model, can_receiver (raw AF_CAN), udp_receiver, arbiter,
                      synthetic + demo_source (--demo: synthetic car on the Pi, no PC/CAN/UDP)
  actuation/          shift_lights.py (rpi_ws281x), led_profiles.py
  ui/                 renderer.py (Pygame on kmsdrm), screens/race_screen.py, screens/diag_screen.py
  tools/              ddu_start.sh (start-up check), display_check.sh, led_test.py (spec step 3), render_preview.py
deploy/               config.txt.snippet, can-up.sh, ddu.service, install.sh
tests/                pytest suite (protocol, shift logic, failover timing, adapter stall, exit button, demo mode, end-to-end UDP + render)
```

## Quick start

**Windows PC**
```
cd pc_bridge
pip install -r requirements.txt
python bridge_main.py --source synthetic        # bench test, no sim needed
python bridge_main.py --udp-target 192.168.1.50 # real use: auto-detects iRacing / AC
```
The RH02 USB-to-CAN adapter (candleLight firmware, CANable-compatible) enumerates as a WinUSB
device and is used through python-can's `gs_usb` interface. The libusb DLL that pyusb needs comes
from the `libusb-package` wheel in `requirements.txt`, so "No backend available" should not appear.
Only one program can open the adapter at a time ("Access denied" otherwise). An adapter flashed
with slcan firmware works too: `--can-interface slcan --can-channel COM5`.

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

`--check` runs steps 1–4 only. `--no-wait` skips waiting for the bridge. `--window` runs the dash in a normal window instead of full screen on the desktop.

**Demo mode (no PC needed).** `bash /opt/ddu/tools/ddu_start.sh --demo` skips the CAN checks and runs the dash with a synthetic car on the Pi itself: up and down through the gears, onto the limiter, and through every flag (yellow, blue, pit limiter, engine warning) in a 48 s loop. The dash shows `DEMO` as its source. It uses the same car as the bridge's `--source synthetic` (`synthetic.py` is shared verbatim). When you're done, `sudo systemctl start ddu` (or a reboot) returns to normal use.

**Stopping.** Hold the round ✕ button in the bottom-right corner of the dash for one second (a short tap does nothing, so it can't be hit by accident while driving), or press Esc / Q / Ctrl+C. Either stops everything and switches the LEDs off; when the dash runs as the `ddu` service, the service stays stopped until the next boot or `sudo systemctl start ddu`. The `ddu` service is separate: it starts at every boot and systemd restarts it if its process is killed. To stop all of it, service included:
```bash
bash /opt/ddu/tools/ddu_start.sh --stop
```
To keep the service from starting at boot: `sudo systemctl disable ddu` (`enable` turns it back on).

**On the PC**, when step 4 says "Start the bridge on the PC now":
1. Close any old bridge or `send_test_frame.py` windows. Only one program can use the RH02 at a time.
3. From `pc_bridge`:
   ```
   python bridge_main.py --source synthetic --udp-target <pi-ip>
   ```
   Use `--source auto` (the default) once Assetto Corsa or iRacing is running. The script prints the Pi's IP.

The bridge's status line (every 5 s) shows `CAN sent` and `on-bus`. `on-bus` counts frames the adapter confirms it actually transmitted, so the two should rise together.

If step 4 reports **"frames arrived, then stopped"**, or `on-bus` stops rising while `CAN sent` keeps going, replug the RH02, restart the bridge and run the script again. (This used to happen after exactly 64 frames: the candleLight firmware stops transmitting when its echo buffers fill up. The bridge now reads the echoes after every send cycle, see `CanTransport.drain()` and `tests/test_can_transport.py`.)

To install the script after pulling changes: `sudo sh deploy/install.sh` (copies `ddu_core/` to `/opt/ddu`).

## Where this deviates from the spec, and why

| # | Spec says | Problem | Implemented |
|---|-----------|---------|-------------|
| 1 | UDP format `<H H b B B B H H H B B B B B`, 20 bytes, magic prepended | That string is 19 bytes, has no room for the magic, and is missing a tyre field | `<HHHbBBBHHHBB4BHH`, 26 bytes: magic + every CAN field in CAN order |
| 2 | Pi computes R from First Shift RPM | No frame carries First Shift RPM (or iRacing's Blink RPM) | 0x102 bytes 4..7 (reserved) now carry first-light RPM and blink RPM. Limiter flash triggers at blink RPM, falling back to max RPM |
| 3 | Pit limiter from iRacing `SessionFlags` | iRacing reports it in `EngineWarnings` (bit 0x10) | Read from `EngineWarnings`; engine-warning bit from its water/oil/fuel-pressure bits |
| 4 | `/etc/network/interfaces.d/can0` | Bookworm/Trixie don't use ifupdown by default, so this file is ignored | `deploy/can-up.sh`, idempotent, run as `ExecStartPre` |
| 5 | `ExecStartPre=/sbin/ip link set can0 up ...` | Fails ("Device or resource busy") if can0 is already up, so the dash never starts. A missing CAN module also kills the service | Script does down → configure → up; prefixed `-` so UDP-only still boots. `After=can0.service` removed (no such unit) |
| 6 | `dtoverlay=spi-bcm2835`, `dtoverlay=waveshare-43dsi` | First is redundant with `dtparam=spi=on`; second doesn't ship with Pi OS | Removed / replaced. **Check the Waveshare wiki for your panel revision** |
| 7 | (not mentioned) | rpi_ws281x on GPIO 18 shares the PWM block with audio, which causes flicker | `dtparam=audio=off` |
| 8 | Tyre colours: blue <75, green 75–95, red >100 | 95–100 °C undefined | Amber |
| 9 | `LED_BRIGHTNESS = 64` + "high-intensity" blue corners | One global brightness can't make 4 LEDs brighter than the rest | Hardware at 255, scaled in software: 20 normally (64 was blinding), 60 for blue-flag corner LEDs |
| 10 | Step 2: run `cansend` on the PC | can-utils doesn't exist on Windows | `pc_bridge/tools/send_test_frame.py` |
| 11 | Step 4: measure vsync with `evtest` | evtest reads input devices, not display timing | Render FPS shown on the diagnostics screen |
| 12 | Fuel progress bar | Tank capacity isn't transmitted | Auto-scales to highest fuel seen, or set `FUEL_TANK_L` in config.py |
| 13 | `ExecStart=/usr/bin/python3` | rpi_ws281x isn't in apt; pip into system Python is blocked on Bookworm | venv with `--system-site-packages` (keeps apt's kmsdrm-enabled pygame) |
| 14 | 16× WS2812B, 74AHCT125 level shifter | Build uses an 8-LED Adafruit NeoPixel Stick (#1426, SK6812 RGB), with the data shifted to 5 V by the TXS0108E freed from the CAN path | `LED_COUNT = 8`; colour bands scale with LED count (8 LEDs: 2 green, 2 amber, 2 red, 2 blue), blue flag uses the outer LED at each end. Set `LED_COUNT` / `LED_STRIP_TYPE` in config.py for other strips |
| 15 | MCP2515 + TJA1050 module at 5 V, behind a level shifter | 5 V SO/INT would damage the Pi's 3.3 V GPIOs, and the TXS0108E level shifter never got the MCP2515 to initialise (`error -110`) | Black MCP2515 + MCP2562 module with split supply: logic (`VCC`) at 3.3 V wired straight to the Pi, transceiver (`VCC1`) at 5 V. No level shifter on the CAN path |

Other deliberate choices: Python + Pygame (not C++/LVGL) because it's testable off-target and fast
enough (text surfaces are cached; static background pre-rendered). The "lock-free buffer" is a
single-slot latest-value buffer published by atomic reference swap (see telemetry_model.py).
Lap delta (mentioned in the spec's file tree) is not drawn because the protocol has no field for it.

## Sim-side limitations (not bugs)
* **AC** doesn't publish water temperature (shown as `--`) or shift-light RPMs (derived as 75/92/97 % of max RPM). AC gear is offset by one (0 = R), which is converted.
* **iRacing** only updates tyre temperatures while in the pit box, and exposes no TC-active channel.
* **AC ABS/TC lights** come from `absInAction` / `tcInAction` (whether the aid is active), not `abs` / `tc`, which are only the driver's aid settings.

## Known issues
* **Fuel offset:** the dash's fuel value is off by a constant amount in both AC and iRacing, but falls one-to-one with the sim. The bridge's status line logs its own fuel value: if that matches the sim, the bug is on the Pi; if it matches the dash, it's in the provider.

## Wiring (as built)

No level shifter on the CAN path: the MCP2515 module's logic runs at 3.3 V straight from the Pi, and its MCP2562 transceiver runs at 5 V. The LED data goes through a TXS0108E level shifter (3.3 V → 5 V), fed from two breadboard rails because each Pi pin takes only one DuPont socket. Open `DDU_Bench_Wiring.html` in a browser for diagrams and a wire-by-wire checklist.

| # | Pi pin | Connects to | Notes |
|---|---|---|---|
| 1 | 17 (3.3 V) | Module VCC | Logic supply: MCP2515 and MCP2562 VIO |
| 2 | 2 (5 V) | Module VCC1 | MCP2562 VDD (transceiver needs 4.5–5.5 V) |
| 3 | 9 (GND) | Module GND | |
| 4 | 24 (GPIO 8, CE0) | Module CS | |
| 5 | 23 (GPIO 11, SCLK) | Module SCK | |
| 6 | 19 (GPIO 10, MOSI) | Module SI | Pi out → chip in |
| 7 | 21 (GPIO 9, MISO) | Module SO | Chip out → Pi in |
| 8 | 22 (GPIO 25) | Module INT | |
| 9 | – | Module CANH → RH02 CANH | Twist 9 + 10 together |
| 10 | – | Module CANL → RH02 CANL | |
| 11 | 25 (GND) | RH02 GND (middle terminal) | Shared ground between PC and Pi |
| 12 | 12 (GPIO 18) | TXS0108E A1 | LED data in (3.3 V) |
| 13 | – | TXS0108E B1 → 330 Ω → NeoPixel DIN | LED data out (5 V); resistor close to the stick |
| 14 | 1 (3.3 V) | 3.3 V rail → TXS0108E VA and OE | OE must be high to enable the outputs |
| 15 | 4 (5 V) | 5 V rail → TXS0108E VB and NeoPixel +5V | 1000 µF across +5V / GND |
| 16 | 6 (GND) | TXS0108E GND | |
| 17 | 14 (GND) | NeoPixel GND | |

Boot config (`deploy/config.txt.snippet`): `oscillator=16000000` for this module's 16 MHz crystal (marked `16M`).

## Hardware checks before powering up
1. **Check the module's supply pins (board unpowered, continuity mode).** `VCC1` must beep to MCP2562 pin 3 (VDD), and `VCC` must beep to MCP2562 pin 5 (VIO) and to the MCP2515's supply. `VCC` and `VCC1` must *not* beep to each other. If VIO were on `VCC1`, the transceiver would push 5 V into the 3.3 V logic. Repeat this on any replacement module.
2. **Never put 5 V on `VCC`.** SO and INT would then swing to 5 V and damage GPIO 9 / 25.
3. **CAN needs a common ground.** Wire 11 connects the RH02's GND terminal to Pi ground. The PC and the Pi are on separate supplies, and CAN transceivers need a shared reference.
4. **Termination at both ends.** 120 Ω jumper on the module set to ON *and* the RH02's R120 switch on. With everything unpowered, CANH–CANL should measure about 60 Ω (about 120 Ω means one terminator is off).
5. **RH02 BOOT switch.** If Windows shows the adapter as *STM32 BOOTLOADER*, flip the switch and replug.
6. **LEDs:** the SK6812 nominally needs a 3.5 V logic high, so the data goes through the TXS0108E (A1 → B1). VA and OE on 3.3 V, VB on 5 V. If the LEDs glitch with a longer cable, a 74AHCT125 powered at 5 V is a sturdier buffer than the TXS0108E's weak output.
7. **LED power from the Pi's 5 V pins** is fine at the software-limited brightness. Don't raise `LED_BRIGHTNESS` towards 255 on the Pi rail.

## Verification plan (spec section 8) mapped to this repo
1. `ls /dev/spidev*` and `ip link show can0` — note that the mcp2515 overlay claims CE0, so expect `spidev0.1` only (not both).
2. Pi: `candump can0`; PC: `python tools/send_test_frame.py`, expect `100 [8] 17 70 09 C4 03 64 00 5A` (6000 rpm, 250.0 km/h, gear 3).
3. `sudo systemctl stop ddu && sudo /opt/ddu/venv/bin/python /opt/ddu/tools/led_test.py`
4. Run the bridge with `--source synthetic`; the diagnostics page shows render FPS, CAN frame rate, bus errors, lost frames and failover count. Unplug the CAN cable to watch the failover to UDP happen within 350 ms, and the switch back once CAN has been healthy for 500 ms.