# Plantify – Smart Plant Care with IoT + AI

2110575 IoT Systems and Digital Solutions – term project.
Sensors + a camera watch a plant; a server stores everything, checks plant health with OpenCV and Gemini,
waters automatically and shows it all on a Grafana dashboard.

```
ESP32-S3 sensor node ──USB──┐                              ┌──► InfluxDB ──► Grafana dashboard (:3000)
 DHT11 · soil · LDR          │                              │
 relay → pump (own battery)  ▼                              │
Raspberry Pi 5 gateway ◄──Wi-Fi──► Mosquitto MQTT (:1883) ◄──► brain.py (:8000) ──► alerts (LINE / Telegram / Discord)
 MPU6050 (I2C) · rain                                       │
 Pi Camera · esp32_bridge.py                                └──► Gemini API (6 free models, hard daily cap)
```

## Folder map

| Folder | What |
|---|---|
| `system/` | **The server**: `docker-compose.yml` (Mosquitto, InfluxDB, Grafana, brain), `.env` settings |
| `system/brain/` | Python service: MQTT → clean → InfluxDB, watering rules, OpenCV + Gemini, alerts, camera web page |
| `system/grafana/` | Dashboard (`make_dashboard.py` generates `dashboards/plantify.json`) |
| `devices/` | Code for the hardware team: `pi_gateway.py`, `camera_publisher.py`, `esp32_node/esp32_node.ino` |
| `tools/` | `simulator.py`, `evaluate.py`, `calibrate_cv.py`, `screenshots.py`, `build_slides.py`, `reset_data.py` |
| `evaluation/` | Test images (`dataset/`), calibration images, results (metrics, confusion matrices, cases) |
| `slides/` | The filled presentation + `assets/` screenshots |
| `docs/` | Video script |

## Run the server (your laptop)

1. Start **Docker Desktop**.
2. `system/.env` holds the settings. The Gemini key is read from your Windows environment variable
   `GEMINI_API_KEY` (already set), or put it in `.env`.
3. In `system/`: `docker compose up -d --build`
4. Open **http://localhost:3000** (Grafana dashboard, no login) and **http://localhost:8000** (camera page).

Without hardware, fake devices: `.venv\Scripts\python tools\simulator.py` (add `--backfill-hours 24` for history).

Python for the tools: `.venv\Scripts\python` (already has everything installed).

## MQTT topics (give this to the hardware team)

Broker: `<laptop IP>:1883`, no username/password. All sensor payloads are JSON objects of numbers.

| Topic | From → To | Payload / purpose |
|---|---|---|
| `plantify/sensor/node1` | ESP32 node → (USB) Pi bridge → server | `{"temp":28.1,"humidity":70,"soil_raw":2100,"light":1500}` every 5 s |
| `plantify/sensor/gateway` | Raspberry Pi → server | `{"rain":0,"tilt":1.3}` every 5 s (MPU6050 tilt, rain DO) |
| `plantify/camera/image` | camera → server | JPEG bytes |
| `plantify/vision` | server → any | plant-health verdict (JSON, retained) |
| `plantify/cmd/pump` | server → Pi bridge → (USB `PUMP 1`) ESP32 relay | `{"on":true,"seconds":1,"reason":"..."}` |
| `plantify/pump/state` | ESP32 → Pi bridge → server | `{"on":true}` / `{"on":false}` |
| `plantify/cmd/camera` | server → camera | `{"capture":true}` = take a photo now |
| `plantify/alert` | server → any | `{"level":"warning","message":"..."}` |
| `plantify/status/<device>` | device → server | `online` / `offline` (retained, MQTT last will) |

The server stores **any** number it receives on `plantify/sensor/<anything>`, so the team can add or rename
sensors freely. Names the dashboard tiles already know: `temp, humidity, soil` (or `soil_raw`), `light,
rain, tilt` (tilt > `TILT_ALERT` = 30° → "pot knocked over" alert + photo). Common other names are mapped automatically (`temperature`, `soil_moisture`, `rain_detected`,
`motion_detected`, `light_level`, ...). A raw soil value above 100 is treated as ADC and converted to %.

## Connect day checklist (when the hardware is ready)

1. **Network:** laptop + Pi + ESP32 on the **same phone hotspot (2.4 GHz)**. Campus Wi-Fi blocks this.
   Find the laptop IP: `ipconfig` → "IPv4 Address" of the Wi-Fi adapter.
2. **Windows firewall:** allow port 1883 once (PowerShell as admin):
   `New-NetFirewallRule -DisplayName "MQTT 1883" -Direction Inbound -Protocol TCP -LocalPort 1883 -Action Allow`
3. **Stop the simulator** (Ctrl+C) and clear its data: `.venv\Scripts\python tools\reset_data.py`
4. **ESP32-S3** (wiring picture: `docs/wiring_esp32_pi.png`, redraw with `tools/draw_wiring.py`; beginner
   "real photo" guides: `docs/wiring_esp32_real.png` + `docs/wiring_pi_real.png` from `tools/draw_wiring_real.py`;
   Fritzing-style picture: `docs/wiring_breadboard.png` from `tools/draw_wiring_fritzing.py`): wire it per
   `Smart_Plant_GPIO_Handoff.pdf`, upload `devices/esp32_node/esp32_node.ino` (board "ESP32S3 Dev Module",
   libraries: DHT sensor library + Adafruit Unified Sensor). Serial monitor prints a JSON line every 5 s and the
   I2C scan at start (`# i2c devices: 0x68 ...`). Default = **USB mode**: plug the ESP32's COM port into the Pi
   with a USB *data* cable. (Wi-Fi mode instead: uncomment `USE_WIFI`, fill hotspot + laptop IP; 2.4 GHz only.)
5. **Raspberry Pi** (`ssh <user>@<pi-ip>`; copy `devices/` to `~/plantify`):
   `python3 esp32_bridge.py --broker <laptop IP>` forwards the ESP32 to MQTT and pump commands back
   (`--monitor` = only print what the ESP32 sends). Camera: `python3 camera_publisher.py --broker <laptop IP>`
   (needs OpenCV: `sudo apt install python3-opencv`). `python3 pi_gateway.py --broker <laptop IP>` reads the
   sensors wired to the Pi itself (rubric item 4: MPU6050 + purple I2C module on pins 1/3/5/9, rain DO on GPIO27;
   `--scan` lists I2C addresses). The pump relay is on the ESP32, so `RELAY_PIN = None` there.
   Flash the ESP32 from the Pi without Arduino IDE: `sudo bash ~/plantify/flash_esp32.sh`.
   On the team Pi all three run as **systemd services** (start at boot, restart on crash):
   `plantify-bridge`, `plantify-gateway`, `plantify-camera`. Laptop IP: `~/plantify/plantify.env`.
   Logs: `journalctl -u plantify-camera -f`. Install on another Pi: `sudo bash ~/plantify/systemd/install_services.sh`.
   The camera script needs no OpenCV on the Pi (Picamera2 encodes the JPEG); OpenCV runs in the server's brain.
   A camera plugged in while the Pi is on is only detected after a reboot.
6. **Check:** http://localhost:8000 shows the plant photo, the dashboard tiles show real values,
   "Water now" runs the pump.
7. **Calibrate soil:** note `soil_raw` with the probe in dry soil and in water →
   `SOIL_RAW_DRY` / `SOIL_RAW_WET` in `system/.env` → `docker compose up -d` (in `system/`).
8. **Calibrate the camera check:** point the camera at the leaves. Take ~10 healthy + ~10 unhealthy photos
   (yellow/brown leaves) into `evaluation/my_plant/healthy|unhealthy`, run
   `.venv\Scripts\python tools\calibrate_cv.py --folder evaluation\my_plant` and put the threshold in `.env`.
   Optional: `CV_ROI` crops out the pot/table.
9. **Let it run** a few hours (overnight is best) so the history charts have real data.
10. **Evaluation:** add your own plant photos to `evaluation/dataset/healthy|unhealthy` (optional) and run
    `.venv\Scripts\python tools\evaluate.py --gemini` (free tier ≈ 20 Gemini calls/day per model — answers are
    cached, run again the next day to continue).
11. **Screenshots:** `.venv\Scripts\python tools\screenshots.py --water` (no "SIMULATED" stamp now).
12. **Slides:** `.venv\Scripts\python tools\build_slides.py` → `slides/Plantify_IoT_Term_Project.pptx`.
    Then in PowerPoint: team names, hardware photos (dashed 📷 frames), video link. Re-running the build
    overwrites the file, so do manual edits last.

## Settings (`system/.env`)

| Setting | Default | Meaning |
|---|---|---|
| `GEMINI_MODEL` | gemini-3.5-flash-lite | model used by the brain and the evaluation |
| `GEMINI_MIN_INTERVAL` / `GEMINI_CONFIRM_INTERVAL` / `GEMINI_DAILY_LIMIT` | 1800 / 600 / 18 | routine AI check every 30 min, extra check when OpenCV sees a problem, max 18/day |
| `CV_HEALTHY_GREEN_SHARE` | 0.955 | OpenCV: healthy if this share of the plant is green |
| `CV_ROI` | empty | crop `x,y,w,h` (fractions) before the colour check |
| `SOIL_LOW` / `SOIL_WET` | 30 / 60 | water below 30 %; the AI may only water below 60 % |
| `PUMP_SECONDS` / `PUMP_COOLDOWN` | 1 / 300 | pump run time and minimum time between waterings |
| `SOIL_RAW_DRY` / `SOIL_RAW_WET` | 3200 / 1300 | soil probe calibration (raw ADC) |
| `DISCORD_WEBHOOK_URL`, `TELEGRAM_*`, `LINE_*` | empty | fill one to get alerts on your phone |

After changing `.env`: `docker compose up -d` in `system/`.

**Discord bot (`/check`, `/photo`, `/ai`, `/water`):** the webhook only sends alerts; the bot answers commands.
discord.com/developers/applications → New Application → **Bot** → Reset Token → copy into `DISCORD_BOT_TOKEN=`
in `.env`. Then **OAuth2** → URL Generator → scopes `bot` + `applications.commands`, permissions Send Messages,
Embed Links, Attach Files → open the generated link → add the bot to your server. `docker compose up -d --build`.
The commands appear in that server as soon as the brain log says `Discord bot online`.

**Alerts on your phone (easiest = Discord):** Discord server → channel settings → Integrations → Webhooks →
New Webhook → Copy URL → `DISCORD_WEBHOOK_URL=` in `.env`. (LINE Notify was shut down in 2025; LINE needs a
Messaging API channel: `LINE_CHANNEL_ACCESS_TOKEN` + `LINE_TO_USER_ID`.)

## Useful commands

```
docker compose logs -f brain          # what the brain is doing (in system/)
docker compose restart brain
docker compose down                   # stop everything (data is kept in Docker volumes)
```
Watch MQTT live: install MQTT Explorer, connect to `localhost:1883`, or
`docker exec -it plantify-mosquitto mosquitto_sub -t "plantify/#" -v`.

## Credits / notes

- Test images in `evaluation/dataset/` (`pv_*.jpg`) come from the public **PlantVillage** dataset
  (Hughes & Salathé, 2015) and are used only for evaluation; check its license before reusing them.
- `tools/build_slides.py` fills the course's presentation template, which is not included in this repo.
