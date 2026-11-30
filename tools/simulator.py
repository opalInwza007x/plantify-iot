"""Fake devices, so the whole system can run before the hardware is ready.

It publishes exactly what the real devices will publish:
  ESP32 sensor node -> plantify/sensor/node1    {"temp", "humidity", "soil_raw", "light"}
  Raspberry Pi      -> plantify/sensor/gateway  {"rain", "motion", "lux"}   (lux = BH1750 on I2C)
  Pi camera         -> plantify/camera/image    JPEG bytes (photos from a folder)
  Pi relay + pump   <- plantify/cmd/pump  and answers on plantify/pump/state
When the real hardware is connected, just stop this script.

  python tools/simulator.py                         # live fake data every 5 s
  python tools/simulator.py --backfill-hours 24     # also write 24 h of history first (dashboard screenshots)
  python tools/simulator.py --no-camera             # sensors only
"""
import argparse
import json
import math
import random
import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np
import paho.mqtt.client as mqtt

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "system" / "brain"))
from influx import Influx, to_line  # noqa: E402

SOIL_RAW_DRY, SOIL_RAW_WET = 3200, 1300
IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}

ap = argparse.ArgumentParser()
ap.add_argument("--host", default="localhost")
ap.add_argument("--port", type=int, default=1883)
ap.add_argument("--interval", type=float, default=5, help="seconds between sensor messages")
ap.add_argument("--dry-rate", type=float, default=4, help="soil %% lost per minute (fast, for demos)")
ap.add_argument("--images", default=str(ROOT / "evaluation" / "dataset"), help="folder of plant photos for the fake camera")
ap.add_argument("--camera-interval", type=float, default=30)
ap.add_argument("--no-camera", action="store_true")
ap.add_argument("--backfill-hours", type=float, default=0, help="write this many hours of history into InfluxDB first")
ap.add_argument("--influx", default="http://localhost:8086")
args = ap.parse_args()


def soil_to_raw(pct: float) -> int:
    return int(SOIL_RAW_DRY - pct / 100 * (SOIL_RAW_DRY - SOIL_RAW_WET) + random.gauss(0, 15))


def environment(t: float) -> dict:
    """Temperature / humidity / light that follow the time of day."""
    lt = time.localtime(t)
    hour = lt.tm_hour + lt.tm_min / 60
    day = max(0.0, math.sin((hour - 6) / 12 * math.pi))  # 0 at night, 1 at noon
    temp = 27 + 5 * day + random.gauss(0, 0.2)
    hum = 78 - 14 * day + random.gauss(0, 0.8)
    lux = 15 + 650 * day * (0.8 + 0.2 * random.random())
    ldr = int(min(4095, 300 + lux * 4.5 + random.gauss(0, 20)))
    return {"temp": round(temp, 1), "humidity": round(hum, 1), "lux": round(lux, 1), "light": ldr}


def synthetic_plant() -> bytes:
    """Used only when the photo folder is empty: a drawn plant so the pipeline still runs."""
    img = np.full((480, 640, 3), (215, 225, 230), np.uint8)
    cv2.rectangle(img, (250, 340), (390, 470), (60, 90, 160), -1)  # pot
    rng = np.random.default_rng()
    for _ in range(14):
        cx, cy = int(rng.integers(200, 440)), int(rng.integers(120, 330))
        color = (40, int(rng.integers(120, 190)), 40) if rng.random() > 0.15 else (30, 200, 220)
        cv2.ellipse(img, (cx, cy), (int(rng.integers(30, 60)), int(rng.integers(15, 28))),
                    float(rng.integers(0, 180)), 0, 360, color, -1)
    return cv2.imencode(".jpg", img)[1].tobytes()


class Sim:
    def __init__(self):
        self.soil = 55.0
        self.rain_until = 0.0
        self.motion_until = 0.0
        self.pump_lock = threading.Lock()
        folder = Path(args.images)
        self.photos = sorted(p for p in folder.rglob("*") if p.suffix.lower() in IMG_EXT) if folder.exists() else []
        random.shuffle(self.photos)
        self.photo_i = 0
        self.capture_now = threading.Event()
        self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"plantify-sim-{random.randint(0, 9999)}")
        self.c.will_set("plantify/status/simulator", "offline", qos=1, retain=True)
        self.c.on_connect = self.on_connect
        self.c.on_message = self.on_message

    def on_connect(self, client, userdata, flags, rc, props=None):
        client.subscribe([("plantify/cmd/pump", 1), ("plantify/cmd/camera", 1)])
        for dev in ("simulator", "node1", "gateway", "camera"):
            client.publish(f"plantify/status/{dev}", "online", qos=1, retain=True)
        print(f"[sim] connected to {args.host}:{args.port}")

    def on_message(self, client, userdata, msg):
        try:
            data = json.loads(msg.payload or b"{}")
        except ValueError:
            data = {}
        if msg.topic == "plantify/cmd/pump" and data.get("on"):
            seconds = float(data.get("seconds", 3))
            threading.Thread(target=self.run_pump, args=(seconds, data.get("reason", "")), daemon=True).start()
        elif msg.topic == "plantify/cmd/camera":
            self.capture_now.set()

    def run_pump(self, seconds: float, reason: str):
        with self.pump_lock:
            print(f"[sim] PUMP ON {seconds:.0f}s ({reason})")
            self.c.publish("plantify/pump/state", json.dumps({"on": True}), qos=1)
            time.sleep(seconds)
            self.soil = min(92.0, self.soil + 12 * seconds)
            self.c.publish("plantify/pump/state", json.dumps({"on": False}), qos=1)
            print(f"[sim] pump off, soil now {self.soil:.0f}%")

    def sensors_loop(self):
        last = time.time()
        while True:
            now = time.time()
            self.soil = max(5.0, self.soil - args.dry_rate * (now - last) / 60)
            last = now
            env = environment(now)
            if now > self.rain_until and random.random() < 0.004:
                self.rain_until = now + random.uniform(40, 120)
            if now > self.motion_until and random.random() < 0.03:
                self.motion_until = now + random.uniform(5, 15)
            raining = now < self.rain_until
            if raining:
                self.soil = min(95.0, self.soil + 0.5)
            node = {"temp": env["temp"], "humidity": env["humidity"], "soil_raw": soil_to_raw(self.soil), "light": env["light"]}
            gateway = {"rain": int(raining), "motion": int(now < self.motion_until), "lux": env["lux"]}
            self.c.publish("plantify/sensor/node1", json.dumps(node))
            self.c.publish("plantify/sensor/gateway", json.dumps(gateway))
            print(f"[sim] soil {self.soil:4.1f}%  temp {env['temp']}  rain {int(raining)}  motion {gateway['motion']}")
            time.sleep(args.interval)

    def camera_loop(self):
        while True:
            if self.photos:
                p = self.photos[self.photo_i % len(self.photos)]
                self.photo_i += 1
                img = cv2.imread(str(p))
                jpeg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes() if img is not None else synthetic_plant()
                name = p.name
            else:
                jpeg, name = synthetic_plant(), "synthetic"
            self.c.publish("plantify/camera/image", jpeg)
            print(f"[sim] camera photo sent ({name}, {len(jpeg) // 1024} KB)")
            self.capture_now.wait(args.camera_interval)
            self.capture_now.clear()

    def run(self):
        self.c.connect(args.host, args.port, 30)
        self.c.loop_start()
        threading.Thread(target=self.sensors_loop, daemon=True).start()
        if not args.no_camera:
            if not self.photos:
                print(f"[sim] no photos in {args.images} - sending a drawn plant instead")
            threading.Thread(target=self.camera_loop, daemon=True).start()
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            for dev in ("simulator", "node1", "gateway", "camera"):
                self.c.publish(f"plantify/status/{dev}", "offline", qos=1, retain=True)
            time.sleep(0.5)


def backfill(hours: float):
    """Write `hours` of realistic history straight into InfluxDB (1 point per minute)."""
    db = Influx(args.influx, "plantify")
    if not db.wait_ready(10):
        print("[sim] InfluxDB not reachable, skipping backfill")
        return
    now = time.time()
    t = now - hours * 3600
    soil, lines, last_water = 70.0, [], 0.0
    rain_until = 0.0
    while t < now - 60:
        ms = int(t * 1000)
        env = environment(t)
        soil -= random.uniform(0.25, 0.45)  # ~realistic drying per minute in a small pot
        if t > rain_until and random.random() < 0.002:
            rain_until = t + random.uniform(600, 1800)
        raining = t < rain_until
        if raining:
            soil = min(90, soil + 0.3)
        if soil < 30 and not raining and t - last_water > 300:
            lines.append(to_line("watering", {"seconds": 3.0, "count": 1.0, "reason": f"Soil {soil:.0f}% < 30%"}, {"source": "soil-rule"}, ms))
            lines.append(to_line("pump", {"on": 1.0}, None, ms))
            lines.append(to_line("pump", {"on": 0.0}, None, ms + 3000))
            soil, last_water = soil + 36, t
        motion = random.random() < 0.03
        lines.append(to_line("sensors", {"temp": env["temp"], "humidity": env["humidity"], "soil": round(soil, 1),
                                         "soil_raw": float(soil_to_raw(soil)), "light": float(env["light"])}, {"device": "node1"}, ms))
        lines.append(to_line("sensors", {"rain": float(raining), "motion": float(motion), "lux": env["lux"]}, {"device": "gateway"}, ms))
        if int(t) % 600 < 60:  # a vision result every 10 minutes
            green = random.uniform(80, 93) if soil > 25 else random.uniform(65, 80)
            yellow = random.uniform(2, 100 - green)
            lines.append(to_line("vision", {"green_pct": round(green, 1), "yellow_pct": round(yellow, 1),
                                            "brown_pct": round(100 - green - yellow, 1), "plant_pct": 35.0,
                                            "cv_healthy": green >= 75, "cv_status": "healthy" if green >= 75 else "yellowing",
                                            "cv_ms": round(random.uniform(3, 6), 2)}, None, ms))
        t += 60
        if len(lines) > 4000:
            db.write_lines(lines)
            lines = []
    db.write_lines(lines)
    print(f"[sim] wrote {hours:g} h of history to InfluxDB")


if __name__ == "__main__":
    if args.backfill_hours > 0:
        backfill(args.backfill_hours)
    Sim().run()
