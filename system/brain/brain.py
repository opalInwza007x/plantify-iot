"""Plantify brain - the on-premise server that processes everything arriving on MQTT.

  plantify/sensor/<device>  -> clean the values (soil raw ADC -> %), store in InfluxDB, run watering rules
  plantify/camera/image     -> OpenCV leaf-colour check + Gemini -> plantify/vision, InfluxDB, alerts, pump
  plantify/pump/state       -> store pump on/off
  plantify/status/<device>  -> store device online/offline

Run in Docker (docker compose up) or directly:  python brain.py
"""
import json
import logging
import queue
import threading
import time
from collections import deque

import cv2
import numpy as np
import paho.mqtt.client as mqtt

import alerts
import config
import discord_bot
import vision
import web
from influx import Influx

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)-6s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("brain")
for noisy in ("httpx", "httpx2", "google_genai", "google_genai.models", "google_genai._api_client"):
    logging.getLogger(noisy).setLevel(logging.WARNING)

# Different teams name the same thing differently; map common names to one name
ALIASES = {
    "temperature": "temp", "t": "temp", "tempc": "temp",
    "hum": "humidity", "humid": "humidity", "h": "humidity", "rh": "humidity",
    "soil_moisture": "soil", "moisture": "soil", "soil_pct": "soil", "soil_percent": "soil",
    "light_level": "light", "ldr": "light", "light_raw": "light",
    "rain_detected": "rain", "raining": "rain", "is_raining": "rain",
    "motion_detected": "motion", "pir": "motion",
}


def soil_percent(raw: float) -> float:
    """Capacitive/resistive probes read HIGH when dry and LOW when wet."""
    span = config.SOIL_RAW_DRY - config.SOIL_RAW_WET
    if span == 0:
        return 0.0
    return round(max(0.0, min(100.0, (config.SOIL_RAW_DRY - raw) / span * 100)), 1)


def water_percent(raw: float) -> float:
    """Water level boards read LOW when dry and HIGHER the deeper they are in water."""
    span = config.WATER_RAW_FULL - config.WATER_RAW_EMPTY
    if span == 0:
        return 0.0
    return round(max(0.0, min(100.0, (raw - config.WATER_RAW_EMPTY) / span * 100)), 1)


def clean_values(data: dict) -> dict:
    """Keep every number (bools -> 0/1, nested dicts flattened), rename aliases, convert soil."""
    flat: dict = {}

    def add(key: str, v):
        key = key.strip().lower().replace(" ", "_")
        key = ALIASES.get(key, key)
        if isinstance(v, bool):
            flat[key] = float(v)
        elif isinstance(v, (int, float)):
            flat[key] = float(v)
        elif isinstance(v, str):
            low = v.strip().lower()
            if low in ("true", "on", "yes"):
                flat[key] = 1.0
            elif low in ("false", "off", "no"):
                flat[key] = 0.0
            else:
                try:
                    flat[key] = float(low)
                except ValueError:
                    pass  # text values are ignored (InfluxDB fields must keep one type)

    for k, v in data.items():
        if isinstance(v, dict):
            for k2, v2 in v.items():
                add(f"{k}_{k2}", v2)
        else:
            add(k, v)
    # Raw ADC sent as "soil" (e.g. 0-4095) -> keep it as soil_raw and convert
    if "soil" in flat and flat["soil"] > 100 and "soil_raw" not in flat:
        flat["soil_raw"] = flat.pop("soil")
    if "soil_raw" in flat and "soil" not in flat:
        flat["soil"] = soil_percent(flat["soil_raw"])
    if "water_raw" in flat and "water_level" not in flat:
        flat["water_level"] = water_percent(flat["water_raw"])
    if "tank_water" in flat and "water_level" not in flat:  # Pi reads the tank sensor as 0/1 (no ADC)
        flat["water_level"] = 100.0 if flat["tank_water"] >= 0.5 else 0.0
    return flat


class Brain:
    def __init__(self):
        self.lock = threading.Lock()
        self.sensors: dict[str, dict] = {}   # device -> {"values": {...}, "ts": epoch}
        self.devices: dict[str, str] = {}    # device -> "online"/"offline"
        self.pump_on = False
        self.last_water = 0.0
        self.last_water_info: dict | None = None
        self.last_capture_request = 0.0
        self.last_gemini = 0.0
        self.gemini_day = ""
        self.gemini_calls = 0                       # all models, today
        self.model_calls: dict[str, int] = {}       # model -> calls today
        self.model_blocked: dict[str, float] = {}   # model -> epoch until which it is skipped (quota / not available)
        self.ai_requested = False
        self.last_ai: dict | None = None
        self.vision: dict | None = None
        self.events: deque = deque(maxlen=40)
        self.images: queue.Queue = queue.Queue(maxsize=1)
        self.influx = Influx(config.INFLUX_URL, config.INFLUX_DB)
        self.captures = config.DATA_DIR / "captures"
        self.captures.mkdir(parents=True, exist_ok=True)
        self.load_gemini_usage()  # survive restarts: never call Gemini more than the daily budget

        self.mqtt = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="plantify-brain")
        self.mqtt.will_set("plantify/status/brain", "offline", qos=1, retain=True)
        self.mqtt.on_connect = self.on_connect
        self.mqtt.on_message = self.on_message
        self.mqtt.reconnect_delay_set(1, 10)

    # ------------------------------------------------------------------ helpers
    def event(self, text: str) -> None:
        log.info(text)
        self.events.appendleft({"ts": int(time.time() * 1000), "text": text})

    def snapshot(self) -> dict:
        """Latest value of every field across all devices (newest device wins)."""
        with self.lock:
            items = sorted(self.sensors.values(), key=lambda s: s["ts"])
        merged: dict = {}
        for s in items:
            merged.update(s["values"])
        return merged

    def raining(self, snap: dict) -> bool:
        return snap.get("rain", 0) >= 0.5

    def alert(self, level: str, message: str, key: str, cooldown: float | None = None, text: str | None = None) -> bool:
        if not alerts.gate(key, cooldown):
            return False
        payload = {"level": level, "message": message, "ts": int(time.time() * 1000)}
        self.mqtt.publish(config.T_ALERT, json.dumps(payload), qos=1)
        self.influx.write("alerts", {"message": message}, {"level": level})
        self.event(f"ALERT [{level}] {message}")
        alerts.send(text or f"🌱 Plantify: {message}")
        return True

    def env_text(self) -> str:
        s = self.snapshot()
        parts = []
        for key, label, unit in (("temp", "Temp", "°C"), ("humidity", "Humidity", "%"), ("soil", "Soil", "%"),
                                 ("light", "Light", ""), ("lux", "Light", " lux")):
            if key in s:
                parts.append(f"{label}: {s[key]:.1f}{unit}")
        if "rain" in s:
            parts.append(f"Rain: {'yes' if self.raining(s) else 'no'}")
        if "water_level" in s:
            parts.append(f"Water tank: {'EMPTY' if s['water_level'] < config.WATER_LOW else 'has water'}")
        if "motion" in s:
            parts.append(f"Motion: {'yes' if s['motion'] >= 0.5 else 'no'}")
        return "\n".join(parts) or "(no sensor data yet)"

    # ------------------------------------------------------------------ actions
    def tank_low(self) -> bool:
        level = self.snapshot().get("water_level")
        return level is not None and level < config.WATER_LOW

    def water(self, reason: str, source: str, force: bool = False) -> bool:
        now = time.time()
        if not force and self.tank_low():  # automatic watering only: the pump must not run dry
            if alerts.gate("skip-tank", 600):
                self.event(f"Wanted to water ({reason}) but the water tank is empty - skipped")
            return False
        with self.lock:
            if not force and now - self.last_water < config.PUMP_COOLDOWN:
                return False
            self.last_water = now
            self.last_water_info = {"ts": int(now * 1000), "reason": reason, "source": source}
        cmd = {"on": True, "seconds": config.PUMP_SECONDS, "reason": reason, "source": source}
        self.mqtt.publish(config.T_CMD_PUMP, json.dumps(cmd), qos=1)
        self.influx.write("watering", {"seconds": config.PUMP_SECONDS, "count": 1.0, "reason": reason}, {"source": source})
        self.alert("info", f"Watering {config.PUMP_SECONDS:.0f}s - {reason}", key="watering", cooldown=0,
                   text=f"💦 THE PLANT IS WATERED\nReason: {reason}\n\n{self.env_text()}")
        return True

    def request_capture(self, reason: str, force: bool = False) -> bool:
        now = time.time()
        if not force and now - self.last_capture_request < config.MOTION_CAPTURE_COOLDOWN:
            return False
        self.last_capture_request = now
        self.mqtt.publish(config.T_CMD_CAMERA, json.dumps({"capture": True, "reason": reason}), qos=1)
        self.event(f"Camera capture requested ({reason})")
        return True

    # ------------------------------------------------------------------ MQTT
    def on_connect(self, client, userdata, flags, reason_code, properties=None):
        if reason_code.is_failure:
            log.warning("MQTT connect failed: %s", reason_code)
            return
        client.subscribe([(config.T_SENSOR, 0), (config.T_CAMERA_IMAGE, 0),
                          (config.T_PUMP_STATE, 1), (config.T_STATUS, 1)])
        client.publish("plantify/status/brain", "online", qos=1, retain=True)
        self.event(f"Connected to MQTT broker {config.MQTT_HOST}:{config.MQTT_PORT}")

    def on_message(self, client, userdata, msg):
        try:
            parts = msg.topic.split("/")
            if msg.topic == config.T_CAMERA_IMAGE:
                self.queue_image(msg.payload)
            elif len(parts) == 3 and parts[1] == "sensor":
                self.handle_sensor(parts[2], msg.payload)
            elif msg.topic == config.T_PUMP_STATE:
                self.handle_pump_state(msg.payload)
            elif len(parts) == 3 and parts[1] == "status":
                self.handle_status(parts[2], msg.payload)
        except Exception:
            log.exception("error handling %s", msg.topic)

    def handle_sensor(self, device: str, payload: bytes):
        try:
            data = json.loads(payload)
        except (ValueError, UnicodeDecodeError):
            log.warning("ignored non-JSON message from %s: %r", device, payload[:80])
            return
        if not isinstance(data, dict):
            return
        values = clean_values(data)
        if not values:
            return
        with self.lock:
            prev = self.sensors.get(device, {}).get("values", {})
            self.sensors[device] = {"values": values, "ts": time.time()}
        self.influx.write("sensors", values, {"device": device})
        self.check_rules(values, prev)

    def check_rules(self, values: dict, prev: dict):
        snap = self.snapshot()
        soil = snap.get("soil")
        if "soil" in values and soil is not None and soil < config.SOIL_LOW:
            if self.raining(snap):
                if alerts.gate("skip-rain", 600):
                    self.event(f"Soil {soil:.0f}% is low but it is raining - not watering")
            else:
                self.water(f"Soil {soil:.1f}% < {config.SOIL_LOW:.0f}%", "soil-rule")
        level = values.get("water_level")
        if level is not None and level < config.WATER_LOW:
            self.alert("warning", "Water tank is EMPTY - please refill it (automatic watering is paused)", key="tank-low")
        temp = values.get("temp")
        if temp is not None and temp > config.TEMP_HIGH:
            self.alert("warning", f"Temperature {temp:.1f}°C is above {config.TEMP_HIGH:.0f}°C", key="temp-high")
        if values.get("motion", 0) >= 0.5 and prev.get("motion", 0) < 0.5:
            self.request_capture("motion detected")
        tilt = values.get("tilt")  # MPU6050 on the Pi: degrees moved from the start position
        if tilt is not None and tilt > config.TILT_ALERT:
            self.alert("warning", f"Pot moved or knocked over (tilt {tilt:.0f}°)", key="tilt")
            if prev.get("tilt", 0) <= config.TILT_ALERT:
                self.request_capture("pot tilted")  # photo to see what happened

    def handle_pump_state(self, payload: bytes):
        try:
            data = json.loads(payload)
            on = bool(data.get("on")) if isinstance(data, dict) else bool(data)
        except ValueError:
            on = payload.strip().lower() in (b"on", b"1", b"true")
        self.pump_on = on
        self.influx.write("pump", {"on": 1.0 if on else 0.0})
        self.event(f"Pump is {'ON' if on else 'OFF'}")

    def handle_status(self, device: str, payload: bytes):
        if not payload:  # empty retained message = the status was cleared, not a disconnect
            self.devices.pop(device, None)
            return
        state = payload.decode(errors="ignore").strip().lower()
        if self.devices.get(device) != state:
            self.event(f"Device '{device}' is {state}")
        self.devices[device] = state
        self.influx.write("device_status", {"online": 1.0 if state == "online" else 0.0}, {"device": device})

    # ------------------------------------------------------------------ vision
    def queue_image(self, jpeg: bytes):
        try:
            self.images.put_nowait(jpeg)
        except queue.Full:  # still busy with the previous frame: keep only the newest
            try:
                self.images.get_nowait()
            except queue.Empty:
                pass
            self.images.put_nowait(jpeg)

    def vision_loop(self):
        while True:
            jpeg = self.images.get()
            try:
                self.process_image(jpeg)
            except Exception:
                log.exception("vision processing failed")

    def _save_atomic(self, name: str, data: bytes):
        tmp = config.DATA_DIR / f".{name}.tmp"
        tmp.write_bytes(data)
        tmp.replace(config.DATA_DIR / name)

    def process_image(self, jpeg: bytes):
        img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            log.warning("received an image that is not a valid JPEG/PNG (%d bytes)", len(jpeg))
            return
        now = time.time()
        cv_res, masks, small = vision.analyze_colors(img)
        overlay = vision.render_overlay(small, masks, cv_res)
        self._save_atomic("latest.jpg", jpeg)
        self._save_atomic("latest_mask.jpg", cv2.imencode(".jpg", overlay)[1].tobytes())

        ai = None
        why = self.should_ask_ai(now, cv_res)
        if why:
            self.last_gemini = now
            self.ai_requested = False
            ai = self.ask_ai(img, now, why)

        result = {"ts": int(now * 1000), **cv_res, "ai_fresh": ai is not None}
        if self.last_ai:
            result.update(self.last_ai)
        self.vision = result
        self.mqtt.publish(config.T_VISION, json.dumps(result), qos=1, retain=True)

        fields = {k: cv_res[k] for k in ("green_pct", "yellow_pct", "brown_pct", "spots_pct", "plant_pct", "cv_ms", "cv_status")}
        if cv_res["cv_healthy"] is not None:
            fields["cv_healthy"] = cv_res["cv_healthy"]
        if ai:
            fields.update({k: ai[k] for k in ("ai_healthy", "ai_needs_water", "ai_status", "ai_reason", "ai_ms")})
        self.influx.write("vision", fields)
        self.save_capture(jpeg, result)
        ai_txt = f" | Gemini: {ai['ai_status']} ({ai['ai_ms']:.0f} ms)" if ai else ""
        self.event(f"Vision: {cv_res['cv_status']} (green {cv_res['green_pct']:.0f}%, {cv_res['cv_ms']:.0f} ms){ai_txt}")
        self.act_on_vision(cv_res, ai)

    # ---------------- Gemini budget: never more than GEMINI_DAILY_LIMIT calls per model per quota day
    # Google resets free-tier quotas at midnight US Pacific time, so the counting day follows that clock
    # (UTC-8 = PST, valid Nov-Mar; = 15:00 in Bangkok). Counts are saved in DATA_DIR so a restart can't reset them.
    @staticmethod
    def quota_day(now: float) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime(now - 8 * 3600))

    @staticmethod
    def next_quota_reset(now: float) -> float:
        return ((now - 8 * 3600) // 86400 + 1) * 86400 + 8 * 3600

    def load_gemini_usage(self):
        try:
            d = json.loads((config.DATA_DIR / "gemini_usage.json").read_text())
            self.gemini_day = d.get("day", "")
            self.model_calls = {k: int(v) for k, v in d.get("model_calls", {}).items()}
            self.model_blocked = {k: float(v) for k, v in d.get("model_blocked", {}).items()}
            self.gemini_calls = sum(self.model_calls.values())
        except (OSError, ValueError):
            pass

    def save_gemini_usage(self):
        data = {"day": self.gemini_day, "model_calls": self.model_calls, "model_blocked": self.model_blocked}
        self._save_atomic("gemini_usage.json", json.dumps(data).encode())

    def gemini_left(self, now: float) -> int:
        """Calls still allowed today, summed over all models that are not blocked."""
        self.pick_model(now)  # rolls the day over if needed
        return sum(max(0, config.GEMINI_DAILY_LIMIT - self.model_calls.get(m, 0))
                   for m in config.GEMINI_MODELS if self.model_blocked.get(m, 0) <= now)

    def pick_model(self, now: float) -> str | None:
        """First model in GEMINI_MODELS that still has free quota today (None = all used up)."""
        day = self.quota_day(now)
        if day != self.gemini_day:
            self.gemini_day, self.gemini_calls, self.model_calls = day, 0, {}
        for model in config.GEMINI_MODELS:
            if self.model_blocked.get(model, 0) <= now and self.model_calls.get(model, 0) < config.GEMINI_DAILY_LIMIT:
                return model
        return None

    def ask_ai(self, img, now: float, why: str) -> dict | None:
        """Ask Gemini; a model that is out of quota (429) or not available is skipped and the next one is tried."""
        while True:
            model = self.pick_model(now)
            if model is None:
                return None
            self.model_calls[model] = self.model_calls.get(model, 0) + 1  # counted BEFORE the call
            self.gemini_calls += 1
            self.save_gemini_usage()
            try:
                ai = vision.ask_gemini(img, self.snapshot(), model)
                self.last_ai = {**ai, "ai_ts": int(now * 1000), "ai_trigger": why}
                return ai
            except Exception as e:
                if vision.is_quota_error(e):
                    self.model_blocked[model] = self.next_quota_reset(now)  # no retries until Google resets it
                    self.save_gemini_usage()
                    nxt = self.pick_model(now)
                    self.event(f"Gemini {model}: free quota reached - "
                               + (f"switching to {nxt}" if nxt else "all models used up, OpenCV only for now"))
                elif vision.is_model_error(e):
                    self.model_blocked[model] = now + 24 * 3600
                    self.save_gemini_usage()
                    self.event(f"Gemini {model} is not available for this key - skipped")
                else:
                    self.event(f"Gemini error: {str(e)[:120]}")
                    return None

    def should_ask_ai(self, now: float, cv_res: dict) -> str | None:
        """Gemini's free tier allows only a few calls per model per day, so decide when a call is worth it."""
        if not vision.gemini_available():
            return None
        left = self.gemini_left(now)
        if left <= 0:
            if alerts.gate("gemini-budget", 3600):
                self.event(f"Gemini: daily budget used ({self.gemini_calls} calls) - OpenCV only until "
                           f"{time.strftime('%H:%M', time.localtime(self.next_quota_reset(now)))}")
            return None
        since = now - self.last_gemini
        if self.ai_requested:
            return "button"
        if left <= config.GEMINI_BUTTON_RESERVE:  # automatic checks stop here, the rest is for "Ask AI"
            if alerts.gate("gemini-reserve", 3600):
                self.event(f"Gemini: {left} calls left today - kept for the 'Ask AI' button")
            return None
        if cv_res["cv_healthy"] is False and since >= config.GEMINI_CONFIRM_INTERVAL:
            return "confirm OpenCV"
        if since >= config.GEMINI_MIN_INTERVAL:
            return "routine"
        return None

    def act_on_vision(self, cv_res: dict, ai: dict | None):
        """Rubric 8: the image result changes what the system does (alert + log + pump)."""
        problems = []
        if cv_res["cv_healthy"] is False:
            problems.append(f"leaf colour shows {cv_res['cv_status']} (green {cv_res['green_pct']:.0f}%)")
        if ai and not ai["ai_healthy"]:
            problems.append(f"AI says '{ai['ai_status']}': {ai['ai_reason']}")
        if problems:
            self.alert("warning", "Plant looks unhealthy - " + "; ".join(problems), key="unhealthy",
                       text="⚠️ Plant looks unhealthy\n" + "\n".join(problems) + f"\n\n{self.env_text()}")
        if ai and ai["ai_needs_water"]:
            snap = self.snapshot()
            soil = snap.get("soil")
            if self.raining(snap):
                self.event("AI asked for water but it is raining - skipped")
            elif soil is None or soil < config.SOIL_WET:
                self.water(f"AI: {ai['ai_reason']}", "vision")
            else:
                self.event(f"AI asked for water but soil is already {soil:.0f}% - skipped")

    def save_capture(self, jpeg: bytes, result: dict):
        """Keep frames + verdicts for the qualitative evaluation (rubric 9.2)."""
        stem = time.strftime("%Y%m%d-%H%M%S", time.localtime(result["ts"] / 1000))
        (self.captures / f"{stem}.jpg").write_bytes(jpeg)
        (self.captures / f"{stem}.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
        files = sorted(self.captures.glob("*.jpg"))
        for old in files[: max(0, len(files) - config.MAX_SAVED_CAPTURES)]:
            old.unlink(missing_ok=True)
            old.with_suffix(".json").unlink(missing_ok=True)

    # ------------------------------------------------------------------ main
    def run(self):
        log.info("Waiting for InfluxDB at %s ...", config.INFLUX_URL)
        if not self.influx.wait_ready():
            log.warning("InfluxDB not reachable - continuing, writes will be retried per message")
        threading.Thread(target=self.vision_loop, daemon=True, name="vision").start()
        threading.Thread(target=web.serve, args=(self, config.HTTP_PORT), daemon=True, name="web").start()
        threading.Thread(target=discord_bot.run, args=(self,), daemon=True, name="discord").start()
        log.info("Gemini: %s | alerts: %s | Discord bot: %s | web: http://localhost:%d",
                 " -> ".join(config.GEMINI_MODELS) if vision.gemini_available() else "OFF (no GEMINI_API_KEY)",
                 ", ".join(alerts.channels()) or "none configured",
                 "on" if config.DISCORD_BOT_TOKEN else "off (no DISCORD_BOT_TOKEN)", config.HTTP_PORT)
        self.mqtt.connect_async(config.MQTT_HOST, config.MQTT_PORT, keepalive=30)
        self.mqtt.loop_forever(retry_first_connection=True)


if __name__ == "__main__":
    Brain().run()
