"""Small web page + API served by the brain on port 8000.

GET  /               live camera page (embedded in the Grafana dashboard)
GET  /latest.jpg     newest camera frame
GET  /latest_mask.jpg newest OpenCV leaf-colour mask
GET  /api/status     everything the brain knows, as JSON
POST /api/water      manual watering (the "Water now" button)
POST /api/capture    ask the camera for a new photo now
POST /api/analyze    take a photo now and send it to Gemini (the "Ask AI" button)
"""
import json
import logging
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import alerts
import config
import vision

log = logging.getLogger("web")

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Plantify camera</title>
<style>
  :root { color-scheme: dark; --bg:#181b1f; --card:#22252b; --muted:#9aa0a6; --ok:#73bf69; --bad:#ff9830; --blue:#5794f2; }
  * { box-sizing: border-box; }
  body { margin:0; font:14px/1.4 system-ui, "Segoe UI", sans-serif; background:var(--bg); color:#e6e6e6; }
  main { padding:10px; display:grid; gap:10px; }
  .imgs { display:grid; grid-template-columns:1fr 1fr; gap:8px; }
  figure { margin:0; background:#000; border-radius:6px; overflow:hidden; position:relative; aspect-ratio:4/3; }
  figure img { width:100%; height:100%; object-fit:contain; display:block; }
  figcaption { position:absolute; left:6px; top:6px; font-size:11px; background:#000a; padding:2px 6px; border-radius:4px; }
  .row { display:flex; flex-wrap:wrap; gap:8px; align-items:center; }
  .pill { padding:3px 10px; border-radius:999px; background:var(--card); font-weight:600; }
  .ok { color:var(--ok); } .bad { color:var(--bad); } .muted { color:var(--muted); }
  button { font:inherit; font-weight:600; border:0; border-radius:6px; padding:7px 14px; cursor:pointer; color:#fff; background:var(--blue); }
  button.water { background:#1f78c1; }
  button:disabled { opacity:.5; cursor:wait; }
  .reason { color:#cfd3d7; }
  ul { margin:0; padding-left:16px; max-height:120px; overflow:auto; font-size:12px; color:#cfd3d7; }
</style></head>
<body><main>
  <div class="imgs">
    <figure><img id="cam" alt="camera"><figcaption>Camera</figcaption></figure>
    <figure><img id="mask" alt="leaf colour mask"><figcaption>OpenCV leaf colours</figcaption></figure>
  </div>
  <div class="row">
    <span class="muted">OpenCV</span><span id="cv" class="pill">waiting for camera…</span>
    <span class="muted">Gemini</span><span id="ai" class="pill">–</span>
  </div>
  <div id="reason" class="reason muted"></div>
  <div class="row">
    <button class="water" id="btnWater">💧 Water now</button>
    <button id="btnCap">📷 Take photo</button>
    <button id="btnAi">🤖 Ask AI</button>
    <span id="msg" class="muted"></span>
    <span id="updated" class="muted" style="margin-left:auto"></span>
  </div>
  <ul id="events"></ul>
</main>
<script>
let lastTs = 0;
const $ = id => document.getElementById(id);
const fmt = ms => new Date(ms).toLocaleTimeString();
async function refresh() {
  try {
    const s = await (await fetch('api/status', {cache:'no-store'})).json();
    const v = s.vision;
    if (v) {
      if (v.ts !== lastTs) { lastTs = v.ts; $('cam').src = 'latest.jpg?t=' + v.ts; $('mask').src = 'latest_mask.jpg?t=' + v.ts; }
      const cvOk = v.cv_healthy;
      $('cv').textContent = `${v.cv_status} · green ${Math.round(v.green_pct)}% · ${v.cv_ms.toFixed(0)} ms`;
      $('cv').className = 'pill ' + (cvOk === true ? 'ok' : cvOk === false ? 'bad' : '');
      if (v.ai_status !== undefined) {
        $('ai').textContent = `${v.ai_status}${v.ai_needs_water ? ' · needs water' : ''}`;
        $('ai').className = 'pill ' + (v.ai_healthy ? 'ok' : 'bad');
        $('reason').textContent = v.ai_reason ? '“' + v.ai_reason + '”  (' + fmt(v.ai_ts) + ')' : '';
      } else {
        $('ai').textContent = s.gemini ? 'waiting…' : 'off (no API key)';
      }
      if (s.gemini) {
        $('ai').title = `Gemini calls today: ${s.gemini_calls_today}/${s.gemini_daily_limit} (now: ${s.gemini_model})`;
      }
      $('updated').textContent = 'photo ' + fmt(v.ts);
    }
    $('events').innerHTML = s.events.slice(0, 8).map(e => `<li>${fmt(e.ts)} — ${e.text.replace(/</g,'&lt;')}</li>`).join('');
  } catch (e) { $('updated').textContent = 'brain not reachable'; }
}
async function post(b, path, label) {
  b.disabled = true;
  try { const r = await (await fetch(path, {method:'POST'})).json(); $('msg').textContent = r.message || label; }
  catch (e) { $('msg').textContent = 'failed'; }
  b.disabled = false; setTimeout(() => $('msg').textContent = '', 4000); refresh();
}
$('btnWater').onclick = e => post(e.currentTarget, 'api/water', 'watering');
$('btnCap').onclick = e => post(e.currentTarget, 'api/capture', 'photo requested');
$('btnAi').onclick = e => post(e.currentTarget, 'api/analyze', 'asking Gemini');
refresh(); setInterval(refresh, 3000);
</script></body></html>
"""


def make_handler(brain):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # keep the console quiet
            pass

        def _send(self, code: int, body: bytes, ctype: str):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200):
            self._send(code, json.dumps(obj).encode(), "application/json")

        def do_GET(self):
            path = self.path.split("?")[0]
            if path in ("/", "/index.html"):
                self._send(200, PAGE.encode(), "text/html; charset=utf-8")
            elif path in ("/latest.jpg", "/latest_mask.jpg"):
                f = config.DATA_DIR / path.lstrip("/")
                if f.exists():
                    self._send(200, f.read_bytes(), "image/jpeg")
                else:
                    self._send(404, b"no image yet", "text/plain")
            elif path == "/api/status":
                with brain.lock:
                    sensors = {d: {"values": s["values"], "age_s": round(time.time() - s["ts"], 1)}
                               for d, s in brain.sensors.items()}
                self._json({
                    "sensors": sensors,
                    "devices": brain.devices,
                    "vision": brain.vision,
                    "pump_on": brain.pump_on,
                    "last_water": brain.last_water_info,
                    "events": list(brain.events),
                    "gemini": vision.gemini_available(),
                    "gemini_model": brain.pick_model(time.time()) or "all models used up",
                    "gemini_calls_today": brain.gemini_calls,
                    "gemini_daily_limit": config.GEMINI_DAILY_LIMIT * len(config.GEMINI_MODELS),
                    "alert_channels": alerts.channels(),
                    "rules": {"soil_low": config.SOIL_LOW, "soil_wet": config.SOIL_WET,
                              "pump_seconds": config.PUMP_SECONDS, "pump_cooldown": config.PUMP_COOLDOWN},
                })
            elif path == "/health":
                self._json({"ok": True})
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self):
            path = self.path.split("?")[0]
            if path == "/api/water":
                brain.water("Manual button on dashboard", "manual", force=True)
                self._json({"ok": True, "message": f"pump on for {config.PUMP_SECONDS:.0f}s"})
            elif path == "/api/analyze":
                brain.ai_requested = True
                brain.request_capture("Ask AI button", force=True)
                self._json({"ok": True, "message": "next photo goes to Gemini"})
            elif path == "/api/capture":
                brain.request_capture("dashboard button", force=True)
                self._json({"ok": True, "message": "photo requested"})
            else:
                self._send(404, b"not found", "text/plain")

    return Handler


def serve(brain, port: int):
    server = ThreadingHTTPServer(("0.0.0.0", port), make_handler(brain))
    log.info("web page on http://localhost:%d", port)
    server.serve_forever()
