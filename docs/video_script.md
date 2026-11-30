# Video script (~5 min)

Rubric 15: content (hardware, application, systems) + quality. Record screen with **OBS** (1080p),
hardware with a phone on a tripod, voice separately in a quiet room. Add subtitles (CapCut auto-captions)
and quiet background music. Keep each shot short; show, don't read slides.

| Time | Shot | Say (short) |
|---|---|---|
| 0:00–0:20 | Team on camera or title card, then the plant | "People water plants by habit. Plantify watches the plant with sensors and a camera and waters only when needed." |
| 0:20–1:00 | Phone camera: close-ups of each part, labels on screen: ESP32-S3 + DHT11 + soil + LDR + relay/pump (sensor node, USB to the Pi), Raspberry Pi 5 + MPU6050 (I2C) + rain + Pi Camera (gateway). Show `docs/wiring_breadboard.png` for 3 s | "Six sensor types on two platforms. The ESP32 is the sensor node, the Pi is the gateway with its own sensors. The MPU6050 uses I2C. The pump is our actuator." |
| 1:00–2:15 | **Live demo** split screen: pull the soil probe out (or dry soil) → MQTT Explorer messages → Grafana soil tile drops below 30 % → pump runs (phone video) → alert arrives on phone. Bonus: tip the pot → "pot knocked over" alert | "Every 5 seconds the devices publish to MQTT. When soil is below 30 % and it is not raining, the server turns the pump on." |
| 2:15–3:00 | Camera page: press **Ask AI** → OpenCV mask + Gemini answer. Then hold a yellow/brown leaf in front of the camera → "unhealthy" + alert | "OpenCV checks every photo in milliseconds; Gemini gives a second opinion every 20 minutes or when we ask." |
| 3:00–3:30 | Grafana: change time range 1 h → 24 h, hover the charts | "Everything is stored in InfluxDB, so we can look back at any time range." |
| 3:30–4:15 | Slides 9.1 / 9.2: metrics table, confusion matrices, success/failure tiles | "On 80 test images OpenCV reaches X % at ~Y fps, Gemini Z % but takes seconds..." |
| 4:15–5:00 | Strengths / limitations / SDGs, end card with team names | "Plantify supports SDG 2, 6 and 12. Next steps: more plants, TLS on MQTT, a better vision model." |

Checklist before recording: simulator stopped, `reset_data.py` done, real data for a few hours,
dashboard time range set, phone alerts configured (Discord/Telegram/LINE), browser zoom 100 %, notifications off.
