"""Take the screenshots the slides need, straight from the running system.

  python tools/screenshots.py                    # after connecting the real hardware
  python tools/screenshots.py --label "SIMULATED DATA"   # stamps every image (use while testing with the simulator)

Writes slides/assets/: dashboard.png, camera_page.png, mqtt_topics.png, docker_ps.png, influx_query.png
Needs Chrome or Edge installed (used headless).
"""
import argparse
import json
import shutil
import subprocess
import tempfile
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

import paho.mqtt.client as mqtt
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ap = argparse.ArgumentParser()
ap.add_argument("--label", default="", help="text stamped on every image, e.g. 'SIMULATED DATA'")
ap.add_argument("--grafana", default="http://localhost:3000")
ap.add_argument("--brain", default="http://localhost:8000")
ap.add_argument("--range", default="now-6h", help="dashboard time range start")
ap.add_argument("--mqtt-seconds", type=float, default=35, help="how long to listen to MQTT for the topic screenshot")
ap.add_argument("--out", default=str(ROOT / "slides" / "assets"))
ap.add_argument("--water", action="store_true", help="also run the pump once (shows the pump topics in the MQTT screenshot)")
args = ap.parse_args()
OUT = Path(args.out)
OUT.mkdir(parents=True, exist_ok=True)

BROWSERS = [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            shutil.which("chromium") or "", shutil.which("google-chrome") or ""]
BROWSER = next((b for b in BROWSERS if b and Path(b).exists()), None)


def font(size: int, bold=False):
    for name in (["consolab.ttf", "DejaVuSansMono-Bold.ttf"] if bold else ["consola.ttf", "DejaVuSansMono.ttf"]):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def stamp(path: Path):
    if not args.label:
        return
    im = Image.open(path).convert("RGB")
    d = ImageDraw.Draw(im)
    f = font(max(18, im.width // 45), bold=True)
    w = d.textlength(args.label, font=f)
    pad = 10
    d.rectangle([im.width - w - 3 * pad, pad, im.width - pad, pad + f.size + 2 * pad], fill=(200, 40, 40))
    d.text((im.width - w - 2 * pad, 2 * pad - 2), args.label, font=f, fill="white")
    im.save(path)


def browser_shot(url: str, path: Path, w: int, h: int, wait_ms: int = 15000):
    if not BROWSER:
        print("no Chrome/Edge found - skipping", path.name)
        return
    profile = Path(tempfile.gettempdir()) / "plantify-shot-profile"
    cmd = [BROWSER, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size={w},{h}",
           f"--virtual-time-budget={wait_ms}", "--force-device-scale-factor=1", f"--user-data-dir={profile}",
           f"--screenshot={path}", url]
    subprocess.run(cmd, capture_output=True, timeout=120)
    if path.exists():
        stamp(path)
        print("saved", path)
    else:
        print("screenshot failed:", url)


def terminal_png(title: str, lines: list[str], path: Path, width_chars: int = 110):
    f, fb = font(18), font(18, bold=True)
    lh = 26
    lines = [ln if len(ln) <= width_chars else ln[: width_chars - 1] + "…" for ln in lines]
    w = int(18 * 0.55 * width_chars) + 40
    h = 50 + lh * (len(lines) + 1)
    im = Image.new("RGB", (w, h), (24, 26, 31))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, w, 34], fill=(45, 48, 56))
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse([12 + i * 22, 10, 26 + i * 22, 24], fill=c)
    d.text((90, 7), title, font=fb, fill=(220, 220, 220))
    y = 46
    for ln in lines:
        color = (230, 230, 230)
        if ln.startswith("$") or ln.startswith(">"):
            color = (120, 200, 255)
        elif ln.startswith("plantify/"):
            topic, _, rest = ln.partition(" ")
            d.text((16, y), topic, font=fb, fill=(115, 191, 105))
            d.text((16 + d.textlength(topic + " ", font=fb), y), rest, font=f, fill=(230, 230, 230))
            y += lh
            continue
        d.text((16, y), ln, font=f, fill=color)
        y += lh
    im.save(path)
    stamp(path)
    print("saved", path)


# 1) MQTT: listen to every plantify topic and keep the last message of each
print(f"Listening to MQTT for {args.mqtt_seconds:.0f} s ...")
seen: dict[str, str] = {}
lock = threading.Lock()


def on_message(c, u, msg):
    if msg.topic == "plantify/camera/image":
        text = f"<JPEG image, {len(msg.payload) // 1024} KB>"
    else:
        text = msg.payload.decode(errors="replace")
        try:
            text = json.dumps(json.loads(text), ensure_ascii=False)
        except ValueError:
            pass
    with lock:
        seen[msg.topic] = text


cl = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
cl.on_message = on_message
cl.on_connect = lambda c, u, f, rc, p=None: c.subscribe("plantify/#")
cl.connect("localhost", 1883, 30)
cl.loop_start()
# ask for a fresh photo so the image topic appears
time.sleep(1)
try:
    urllib.request.urlopen(urllib.request.Request(f"{args.brain}/api/capture", data=b"", method="POST"), timeout=5)
except OSError:
    pass
if args.water:
    time.sleep(3)
    try:
        urllib.request.urlopen(urllib.request.Request(f"{args.brain}/api/water", data=b"", method="POST"), timeout=5)
    except OSError:
        pass
time.sleep(args.mqtt_seconds)
cl.loop_stop()
order = ["plantify/sensor/", "plantify/camera/image", "plantify/vision", "plantify/cmd/pump", "plantify/pump/state",
         "plantify/cmd/camera", "plantify/alert", "plantify/status/"]
topics = sorted(seen, key=lambda t: (next((i for i, p in enumerate(order) if t.startswith(p)), 99), t))
terminal_png("mosquitto_sub -h localhost -t 'plantify/#' -v",
             ["$ mosquitto_sub -h localhost -t 'plantify/#' -v"] + [f"{t} {seen[t]}" for t in topics],
             OUT / "mqtt_topics.png", 130)

# 2) docker compose ps (deployment)
ps = subprocess.run(["docker", "compose", "ps", "--format", "table {{.Name}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}"],
                    cwd=ROOT / "system", capture_output=True, text=True).stdout.strip().splitlines()
ps = [ln.replace("0.0.0.0:", "").replace(", [::]:", ", ") for ln in ps]
terminal_png("docker compose ps", ["$ docker compose up -d --build", "$ docker compose ps"] + ps, OUT / "docker_ps.png", 120)

# 3) InfluxDB historical query (time-series database)
# same window as the dashboard (--range), split into about 12 rows: now-6h -> 30m rows, now-12m -> 1m rows
_n, _u = int(args.range[4:-1]), args.range[-1]
_secs = _n * {"m": 60, "h": 3600, "d": 86400}[_u]
win, group = f"{_n}{_u}", f"{max(1, _secs // 12 // 60)}m"
q = f'SELECT mean("soil") AS soil, mean("temp") AS temp, mean("humidity") AS hum FROM "sensors" WHERE time > now() - {win} GROUP BY time({group})'
try:
    data = json.loads(urllib.request.urlopen("http://localhost:8086/query?" + urllib.parse.urlencode(
        {"db": "plantify", "q": q, "epoch": "s"}), timeout=10).read())
    rows = data["results"][0]["series"][0]["values"]
    body = [f"{'time':<20}{'soil %':>10}{'temp °C':>10}{'hum %':>10}"]
    for t, s, te, hu in rows[-12:]:
        fmt = lambda v: f"{v:10.1f}" if v is not None else f"{'-':>10}"
        body.append(f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(t)):<20}{fmt(s)}{fmt(te)}{fmt(hu)}")
except Exception as e:
    body = [f"(query failed: {e})"]
terminal_png("InfluxDB - historical query (InfluxQL)",
             ["> SHOW MEASUREMENTS", "  sensors, vision, watering, pump, alerts, device_status",
              '> SELECT mean("soil"), mean("temp"), mean("humidity") FROM "sensors"',
              f"  WHERE time > now() - {win} GROUP BY time({group})", ""] + body,
             OUT / "influx_query.png", 72)

# 4) Grafana dashboard and the live camera page
browser_shot(f"{args.grafana}/d/plantify/plantify?orgId=1&kiosk&from={args.range}&to=now&refresh=",
             OUT / "dashboard.png", 1800, 1450, 25000)
browser_shot(f"{args.brain}/", OUT / "camera_page.png", 900, 640, 8000)
print("done")
