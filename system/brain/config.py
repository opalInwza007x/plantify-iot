"""Settings for the brain service, read from environment variables.

Inside Docker they come from system/.env (docker-compose `env_file`).
When you run brain.py directly on your laptop, system/.env is loaded here too.
"""
import os
from pathlib import Path


def _load_dotenv() -> None:
    env_file = Path(__file__).resolve().parent.parent / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        # Values already set in the real environment win over the file
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


def _num(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return default


# --- Connections ---
MQTT_HOST = os.environ.get("MQTT_HOST", "localhost")
MQTT_PORT = int(_num("MQTT_PORT", 1883))
INFLUX_URL = os.environ.get("INFLUX_URL", "http://localhost:8086")
INFLUX_DB = os.environ.get("INFLUX_DB", "plantify")
HTTP_PORT = int(_num("HTTP_PORT", 8000))
DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parent / "data"))

# --- MQTT topics (see README for the purpose of each one) ---
T_SENSOR = "plantify/sensor/+"        # device -> server : JSON numbers, last level = device id
T_CAMERA_IMAGE = "plantify/camera/image"  # camera -> server : JPEG bytes
T_VISION = "plantify/vision"          # server -> all    : plant health verdict (JSON)
T_CMD_PUMP = "plantify/cmd/pump"      # server -> Pi     : {"on": true, "seconds": 1, "reason": "..."}
T_CMD_CAMERA = "plantify/cmd/camera"  # server -> camera : {"capture": true}
T_PUMP_STATE = "plantify/pump/state"  # Pi -> server     : {"on": true/false}
T_STATUS = "plantify/status/+"        # device -> server : "online" / "offline" (retained, LWT)
T_ALERT = "plantify/alert"            # server -> all    : {"level": "...", "message": "..."}

# --- AI service ---
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
# Free-tier quotas are counted PER MODEL. When the current model runs out (HTTP 429) or is not available,
# the brain moves on to the next model of this list, so a day has several times more AI checks.
GEMINI_FALLBACK_MODELS = os.environ.get(
    "GEMINI_FALLBACK_MODELS",
    "gemini-3.1-flash-lite,gemini-2.5-flash-lite,gemini-3.5-flash,gemini-2.5-flash,gemini-3-flash-preview")
GEMINI_MODELS = list(dict.fromkeys(
    [GEMINI_MODEL] + [m.strip() for m in GEMINI_FALLBACK_MODELS.split(",") if m.strip()]))
# Gemini is still not called for every photo:
#  - a routine check at most every GEMINI_MIN_INTERVAL seconds
#  - an extra check when OpenCV thinks the plant is unhealthy (at most every GEMINI_CONFIRM_INTERVAL s)
#  - when someone presses "Ask AI" on the dashboard
#  - never more than GEMINI_DAILY_LIMIT calls per model per day
GEMINI_MIN_INTERVAL = _num("GEMINI_MIN_INTERVAL", 1200)
GEMINI_CONFIRM_INTERVAL = _num("GEMINI_CONFIRM_INTERVAL", 600)
GEMINI_DAILY_LIMIT = int(_num("GEMINI_DAILY_LIMIT", 18))       # per model, below the free quota of ~20
GEMINI_BUTTON_RESERVE = int(_num("GEMINI_BUTTON_RESERVE", 10))  # calls per day kept for the "Ask AI" button

# --- Rules ---
SOIL_LOW = _num("SOIL_LOW", 30)
SOIL_WET = _num("SOIL_WET", 60)
PUMP_SECONDS = _num("PUMP_SECONDS", 1)
PUMP_COOLDOWN = _num("PUMP_COOLDOWN", 300)
TEMP_HIGH = _num("TEMP_HIGH", 38)
TILT_ALERT = _num("TILT_ALERT", 30)  # MPU6050: alert when the pot moved more than this (degrees)
SOIL_RAW_DRY = _num("SOIL_RAW_DRY", 3200)
SOIL_RAW_WET = _num("SOIL_RAW_WET", 1300)
WATER_RAW_EMPTY = _num("WATER_RAW_EMPTY", 100)   # water level sensor (ESP32 "water_raw") out of the water
WATER_RAW_FULL = _num("WATER_RAW_FULL", 2000)    # ... and in water up to its top line
WATER_LOW = _num("WATER_LOW", 20)                # tank % : below this -> "refill" alert, no automatic watering
MOTION_CAPTURE_COOLDOWN = _num("MOTION_CAPTURE_COOLDOWN", 20)
MAX_SAVED_CAPTURES = int(_num("MAX_SAVED_CAPTURES", 500))

# --- Notifications ---
DISCORD_WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL", "")
DISCORD_BOT_TOKEN = os.environ.get("DISCORD_BOT_TOKEN", "")  # optional bot: /check /photo /ai /water
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
LINE_CHANNEL_ACCESS_TOKEN = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "")
LINE_TO_USER_ID = os.environ.get("LINE_TO_USER_ID", "")
ALERT_COOLDOWN = _num("ALERT_COOLDOWN", 600)
