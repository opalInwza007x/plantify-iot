# Video script (~5 min)

Rubric 15: content (hardware, application, systems) + quality. Record screen with **OBS** (1080p),
hardware with a phone on a tripod, voice separately in a quiet room. Add subtitles (CapCut auto-captions)
and quiet background music. Keep each shot short; show, don't read slides.

| Time | Shot | Say (short) |
|---|---|---|
| 0:00–0:20 | Team on camera or title card, then the plant | "People water plants by habit. Plantify watches the plant with sensors and a camera and waters only when needed." |
| 0:20–1:00 | Phone camera: close-ups of each part, labels on screen: **ESP32-S3** + DHT11 + soil + LDR + relay/pump (sensor node, USB to the Pi), **Raspberry Pi 5** + rain sensor + Pi Camera (gateway). Show `docs/wiring_breadboard.png` for 3 s | "Five sensor types on two platforms. The ESP32 is the sensor node with temperature, humidity, soil and light. The Raspberry Pi is the gateway with its own rain sensor and camera. The pump is our actuator." *(If the I2C sensor is added: show it here and add "The ___ uses I2C.")* |
| 1:00–2:00 | **Live demo** split screen: pull the soil probe out (or dry soil) → MQTT Explorer messages → Grafana soil tile drops below 30 % → pump runs (phone video) → "💦 THE PLANT IS WATERED" arrives in Discord on the phone | "Every 5 seconds the devices publish to MQTT. When soil is below 30 % and it is not raining, the server turns the pump on and sends an alert to our phones." |
| 2:00–2:30 | **Discord bot** (phone screen recording): type `/check` → live values card; type `/water` → pump runs, bot confirms "ESP32 confirmed: pump ON" | "We can also ask the plant from anywhere: /check shows the sensors right now, /water runs the pump." |
| 2:30–3:15 | Camera page (or `/ai` in Discord): **Ask AI** → OpenCV mask + Gemini answer. Then hold a yellow/brown leaf in front of the camera → "unhealthy" + Discord alert | "OpenCV checks every photo in a few milliseconds; Gemini gives a second opinion every 20 minutes or when we ask. A sick leaf triggers an alert." |
| 3:15–3:40 | Grafana: change time range 1 h → 24 h, hover the charts | "Everything is stored in InfluxDB, a time-series database, so we can look back at any time range." |
| 3:40–4:20 | Slides 9.1 / 9.2: metrics table, confusion matrices, success/failure tiles | "On 80 test images OpenCV reaches 70 % accuracy at about 340 frames per second. Gemini reaches 92.5 % but takes about 7 seconds per photo. So OpenCV screens every photo and Gemini confirms." |
| 4:20–5:00 | Strengths / limitations / SDGs, end card with team names (Group 45) | "Plantify supports SDG 2, 6 and 12. Next steps: more plants, TLS on MQTT, a vision model trained on our own plant." |

Checklist before recording:
- simulator stopped, `tools/reset_data.py` done, real data for a few hours
- `system/.env`: `SOIL_LOW=30` and `SOIL_WET=60` again (auto-watering was paused while wiring), then
  `docker compose up -d` in `system/`
- Discord app on the phone, logged in, notifications **on** for the server; `/check` answers with real values
- the pump waits 5 min between automatic waterings (`PUMP_COOLDOWN`): rehearse once, then wait 5 min before the real take
- dashboard time range set, browser zoom 100 %, laptop notifications off
