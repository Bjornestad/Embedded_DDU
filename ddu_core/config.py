"""DDU configuration - pins, display, comms, timing. Edit here, not in modules."""

# --- Display -----------------------------------------------------------------
DISPLAY_W, DISPLAY_H = 800, 480
TARGET_FPS = 60
FONT_PATHS = [                      # first existing file wins; ui/assets/*.ttf checked first
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf",
]
FUEL_TANK_L = None                  # None = auto-scale bar to highest fuel seen
TYRE_COLD_C, TYRE_OPT_HI_C, TYRE_HOT_C = 75, 95, 100   # <75 blue, 75-95 green, 95-100 amber, >100 red

# --- Comms -------------------------------------------------------------------
CAN_INTERFACE = "can0"
CAN_BITRATE = 500_000               # informational; set by deploy/can-up.sh
UDP_BIND = "0.0.0.0"
UDP_PORT = 5005

CAN_TIMEOUT_S = 0.350               # CAN silent this long -> fail over to UDP
CAN_RESTORE_S = 0.500               # CAN continuously healthy this long -> switch back
CAN_STREAK_GAP_S = 0.100            # a gap longer than this breaks "continuous"
STALE_S = 1.0                       # active source silent this long -> NO TELEMETRY

# --- Shift lights (rpi_ws281x) -----------------------------------------------
LED_COUNT = 8                       # Adafruit NeoPixel Stick #1426 (8x SK6812 RGB)
LED_STRIP_TYPE = "WS2811_STRIP_GRB" # SK6812 RGB / WS2812B. RGBW stick: "SK6812_STRIP_GRBW"
LED_PIN = 18                        # GPIO 18 / PWM0  (requires dtparam=audio=off)
LED_FREQ_HZ = 800_000
LED_DMA = 10
LED_INVERT = False                  # TXS0108E / 74AHCT125 are non-inverting
LED_CHANNEL = 0
LED_BRIGHTNESS = 20                 # 0-255, applied in software. 64 was blinding up close
LED_BOOST_BRIGHTNESS = 60           # "high intensity" blue-flag corner LEDs
LED_UPDATE_HZ = 100                 # >= 2x the 20 Hz limiter flash

LIMITER_FLASH_HZ = 20
YELLOW_FLASH_HZ = 4
BLUE_FLASH_HZ = 4
PIT_SWEEP_STEPS_PER_S = 14

# Fallback shift-light window when the bridge sends none (fractions of max rpm)
DEFAULT_FIRST_FRAC = 0.75
DEFAULT_SHIFT_FRAC = 0.92
