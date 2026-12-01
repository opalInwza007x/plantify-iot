"""Generates dashboards/plantify.json. Edit the panels here and run:  python make_dashboard.py
(Grafana re-reads the file within ~10 s; no restart needed.)"""
import json
from pathlib import Path

DS = {"type": "influxdb", "uid": "influxdb"}
_next_id = [0]


def q(query: str, alias: str = "", ref: str = "A", fmt: str = "time_series") -> dict:
    t = {"refId": ref, "datasource": DS, "query": query, "rawQuery": True, "resultFormat": fmt}
    if alias:
        t["alias"] = alias
    return t


def panel(ptype: str, title: str, x: int, y: int, w: int, h: int, targets=None, **extra) -> dict:
    _next_id[0] += 1
    p = {"id": _next_id[0], "type": ptype, "title": title, "datasource": DS,
         "gridPos": {"x": x, "y": y, "w": w, "h": h}, "targets": targets or []}
    p.update(extra)
    return p


def thresholds(*steps):
    """steps: (value or None, color) ..."""
    return {"mode": "absolute", "steps": [{"value": v, "color": c} for v, c in steps]}


def stat(title, x, targets, unit="none", decimals=1, steps=None, mappings=None, desc=""):
    return panel("stat", title, x, 0, 3, 4, targets, description=desc,
                 fieldConfig={"defaults": {"unit": unit, "decimals": decimals, "noValue": "–",
                                           "thresholds": steps or thresholds((None, "green")),
                                           "mappings": mappings or [], "color": {"mode": "thresholds"}},
                              "overrides": []},
                 options={"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                          "colorMode": "value", "graphMode": "area", "textMode": "auto",
                          "justifyMode": "center", "orientation": "auto", "wideLayout": True})


def ranges(*items):
    """items: (from, to, text, color)"""
    return [{"type": "range", "options": {"from": a, "to": b, "result": {"text": t, "color": c}}} for a, b, t, c in items]


def timeseries(title, x, y, w, h, targets, unit="none", overrides=None, steps=None, show_thresholds=False,
               draw="line", stack=False, desc="", span_ms=300000):
    custom = {"drawStyle": draw, "lineWidth": 2, "fillOpacity": 12 if draw == "line" else 80,
              "showPoints": "never", "spanNulls": span_ms, "gradientMode": "opacity",
              "thresholdsStyle": {"mode": "dashed" if show_thresholds else "off"}}
    if stack:
        custom["stacking"] = {"mode": "normal", "group": "A"}
    return panel("timeseries", title, x, y, w, h, targets, description=desc,
                 fieldConfig={"defaults": {"unit": unit, "custom": custom, "color": {"mode": "palette-classic"},
                                           "thresholds": steps or thresholds((None, "green"))},
                              "overrides": overrides or []},
                 options={"legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
                          "tooltip": {"mode": "multi", "sort": "none"}})


def override(name, *props):
    return {"matcher": {"id": "byName", "options": name}, "properties": [{"id": k, "value": v} for k, v in props]}


def table(title, x, y, w, h, targets, desc=""):
    return panel("table", title, x, y, w, h, targets, description=desc,
                 fieldConfig={"defaults": {"custom": {"align": "auto", "cellOptions": {"type": "auto"}}}, "overrides": []},
                 options={"showHeader": True, "cellHeight": "sm", "footer": {"show": False}})


S = 'FROM "sensors" WHERE $timeFilter'
panels = [
    # ---- Row 1: live values (real-time) ----
    stat("Temperature", 0, [q(f'SELECT last("temp") {S}', "Temp")], "celsius",
         steps=thresholds((None, "blue"), (18, "green"), (32, "orange"), (38, "red"))),
    stat("Humidity", 3, [q(f'SELECT last("humidity") {S}', "Humidity")], "percent",
         steps=thresholds((None, "orange"), (40, "green"), (85, "blue"))),
    stat("Soil moisture", 6, [q(f'SELECT last("soil") {S}', "Soil")], "percent",
         steps=thresholds((None, "red"), (30, "green"), (80, "blue")), desc="Below 30% the pump turns on (unless it rains)"),
    stat("Light (LDR)", 9, [q(f'SELECT last("light") {S}', "LDR", "A")],
         "none", 0, steps=thresholds((None, "yellow"))),
    stat("Rain", 12, [q(f'SELECT last("rain") {S}', "Rain")], decimals=0,
         mappings=ranges((0, 0.49, "Dry", "green"), (0.5, 1, "Raining", "blue"))),
    stat("Water tank", 15, [q(f'SELECT last("water_level") {S}', "Tank")], "percent", 0,
         mappings=ranges((0, 19.99, "Empty", "red"), (20, 100, "Has water", "green")),
         desc="Water level sensor in the pump's tank, read by the Pi (GPIO17) as yes/no. "
              "Empty = refill alert and no automatic watering"),
    stat("Pump", 18, [q('SELECT last("on") FROM "pump" WHERE $timeFilter', "Pump")], decimals=0,
         mappings=ranges((0, 0.49, "OFF", "text"), (0.5, 1, "ON", "blue"))),
    stat("Plant health", 21, [q('SELECT last("cv_healthy") FROM "vision" WHERE $timeFilter', "OpenCV", "A"),
                              q('SELECT last("ai_healthy") FROM "vision" WHERE $timeFilter', "Gemini", "B")],
         decimals=0, mappings=ranges((0, 0.49, "Unhealthy", "orange"), (0.5, 1, "Healthy", "green"))),

    # ---- Row 2: camera + main history charts ----
    panel("text", "Camera · OpenCV · Gemini (live)", 0, 4, 10, 14, [],
          options={"mode": "html", "content":
                   '<iframe src="${brain_url}/" style="width:100%;height:470px;border:0;display:block"></iframe>'},
          transparent=False),
    timeseries("Soil moisture & watering", 10, 4, 14, 7, [
        q(f'SELECT mean("soil") {S} GROUP BY time($__interval) fill(null)', "Soil %", "A"),
        q('SELECT sum("count") FROM "watering" WHERE $timeFilter GROUP BY time($__interval) fill(0)', "Watering", "B"),
    ], "percent", steps=thresholds((None, "red"), (30, "green")), show_thresholds=True,
        overrides=[override("Watering", ("custom.drawStyle", "bars"), ("custom.axisPlacement", "right"),
                            ("unit", "none"), ("color", {"mode": "fixed", "fixedColor": "blue"}),
                            ("custom.fillOpacity", 100), ("custom.axisLabel", "waterings"), ("custom.lineWidth", 3),
                            ("custom.axisSoftMax", 2),
                            ("custom.thresholdsStyle", {"mode": "off"}))],
        desc="Dashed line = 30% watering threshold. Blue bars = pump runs."),
    timeseries("Temperature & humidity", 10, 11, 14, 7, [
        q(f'SELECT mean("temp") {S} GROUP BY time($__interval) fill(null)', "Temperature", "A"),
        q(f'SELECT mean("humidity") {S} GROUP BY time($__interval) fill(null)', "Humidity", "B"),
    ], "celsius", overrides=[override("Humidity", ("unit", "percent"), ("custom.axisPlacement", "right"))]),

    # ---- Row 3: more history ----
    timeseries("Light (LDR)", 0, 18, 8, 7, [
        q(f'SELECT mean("light") {S} GROUP BY time($__interval) fill(null)', "LDR", "A"),
    ]),
    timeseries("Plant health from camera (OpenCV leaf colours)", 8, 18, 8, 7, [
        q('SELECT mean("green_pct") FROM "vision" WHERE $timeFilter GROUP BY time($__interval) fill(null)', "green %", "A"),
        q('SELECT mean("yellow_pct") FROM "vision" WHERE $timeFilter GROUP BY time($__interval) fill(null)', "yellow %", "B"),
        q('SELECT mean("brown_pct") FROM "vision" WHERE $timeFilter GROUP BY time($__interval) fill(null)', "brown %", "C"),
        q('SELECT mean("spots_pct") FROM "vision" WHERE $timeFilter GROUP BY time($__interval) fill(null)', "spots %", "D"),
    ], "percent", span_ms=1800000, overrides=[override("spots %", ("color", {"mode": "fixed", "fixedColor": "purple"})),override("green %", ("color", {"mode": "fixed", "fixedColor": "green"})),
                             override("yellow %", ("color", {"mode": "fixed", "fixedColor": "yellow"})),
                             override("brown %", ("color", {"mode": "fixed", "fixedColor": "#8a5a2b"}))]),
    timeseries("Rain & water tank", 16, 18, 8, 7, [
        q(f'SELECT max("rain") {S} GROUP BY time($__interval) fill(null)', "Rain", "A"),
        q(f'SELECT last("water_level") {S} GROUP BY time($__interval) fill(null)', "Tank %", "B"),
    ], draw="line", overrides=[override("Rain", ("color", {"mode": "fixed", "fixedColor": "blue"})),
                               override("Tank %", ("color", {"mode": "fixed", "fixedColor": "orange"}),
                                        ("unit", "percent"), ("custom.axisPlacement", "right"))]),

    # ---- Row 4: everything else ----
    timeseries("All sensor fields (any new sensor shows up here automatically)", 0, 25, 12, 8, [
        q(f'SELECT mean(*) {S} GROUP BY time($__interval), "device" fill(null)', "$tag_device · $col"),
    ]),
    panel("table", "Devices (MQTT last will)", 12, 25, 4, 8, [
        q('SELECT last("online") AS "status" FROM "device_status" WHERE time > now() - 30d GROUP BY "device"', fmt="table"),
    ], fieldConfig={"defaults": {"mappings": ranges((0, 0.49, "offline", "red"), (0.5, 1, "online", "green")),
                                 "custom": {"cellOptions": {"type": "color-text"}}},
                    "overrides": [override("Time", ("custom.hidden", True)), override("device", ("custom.width", 110))]},
        options={"showHeader": True, "cellHeight": "sm", "footer": {"show": False}}),
    table("Alerts", 16, 25, 8, 8, [
        q('SELECT "level", "message" FROM "alerts" WHERE $timeFilter ORDER BY time DESC LIMIT 50', fmt="table"),
    ]),
    table("Vision log (OpenCV + Gemini)", 0, 33, 16, 8, [
        q('SELECT "cv_status", "green_pct", "spots_pct", "cv_ms", "ai_status", "ai_needs_water", "ai_reason", "ai_ms" '
          'FROM "vision" WHERE $timeFilter ORDER BY time DESC LIMIT 30', fmt="table"),
    ]),
    table("Watering log", 16, 33, 8, 8, [
        q('SELECT "source", "reason", "seconds" FROM "watering" WHERE $timeFilter ORDER BY time DESC LIMIT 30', fmt="table"),
    ]),
]

dashboard = {
    "uid": "plantify",
    "title": "Plantify - Smart Plant Monitor",
    "tags": ["iot", "plantify"],
    "timezone": "browser",
    "schemaVersion": 39,
    "version": 1,
    "editable": True,
    "graphTooltip": 1,
    "refresh": "5s",
    "time": {"from": "now-1h", "to": "now"},
    "timepicker": {"refresh_intervals": ["5s", "10s", "30s", "1m", "5m"]},
    "templating": {"list": [{
        "name": "brain_url", "label": "Brain URL", "type": "textbox",
        "query": "http://localhost:8000", "current": {"text": "http://localhost:8000", "value": "http://localhost:8000"},
        "hide": 2,
    }]},
    "annotations": {"list": []},
    "panels": panels,
}

out = Path(__file__).resolve().parent / "dashboards" / "plantify.json"
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps(dashboard, indent=2), encoding="utf-8")
print(f"wrote {out} ({len(panels)} panels)")
