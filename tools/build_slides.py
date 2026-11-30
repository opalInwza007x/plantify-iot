"""Fill the course template with the Plantify content, screenshots and evaluation results.

  python tools/build_slides.py

Input : 2110575_IoT_Term_Project_Presentation_Outline-*.pptx (the course template)
        slides/assets/*.png              (tools/screenshots.py)
        evaluation/results/*             (tools/evaluate.py)
Output: slides/Plantify_IoT_Term_Project.pptx

Re-run it after connecting the real hardware (screenshots + evaluation), THEN do the manual edits
in PowerPoint (team names, hardware photos, video link) - re-running overwrites the output file.
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from lxml import etree
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "system" / "brain"))
import config  # noqa: E402
import vision  # noqa: E402

TEMPLATE = next(ROOT.glob("2110575_IoT_Term_Project_Presentation_Outline*.pptx"))
ASSETS = ROOT / "slides" / "assets"
RESULTS = ROOT / "evaluation" / "results"
OUT = ROOT / "slides" / "Plantify_IoT_Term_Project.pptx"

# ------------------------------------------------------------------ palette (plant green + water blue)
GREEN = RGBColor(0x2E, 0x7D, 0x32)
GREEN_DARK = RGBColor(0x1B, 0x4D, 0x20)
GREEN_TINT = RGBColor(0xEC, 0xF5, 0xEC)
BLUE = RGBColor(0x1F, 0x6F, 0xB2)
BLUE_TINT = RGBColor(0xE8, 0xF1, 0xFA)
ORANGE = RGBColor(0xC2, 0x5E, 0x10)
ORANGE_TINT = RGBColor(0xFD, 0xF1, 0xE6)
INK = RGBColor(0x1F, 0x29, 0x33)
MUTED = RGBColor(0x5F, 0x6B, 0x7A)
LINE = RGBColor(0xC9, 0xD1, 0xD9)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
CODE_BG = RGBColor(0x1E, 0x22, 0x28)
GREY_TINT = RGBColor(0xF3, 0xF5, 0xF7)


# ------------------------------------------------------------------ data
def load_json(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


METRICS = load_json(RESULTS / "metrics.json", {})
CV = METRICS.get("opencv", {})
AI = METRICS.get("gemini", {})
DS = METRICS.get("dataset", {"total": 0, "healthy": 0, "unhealthy": 0})
CACHE = load_json(RESULTS / "gemini_cache.json", {})


def pct(v, default="–"):
    return f"{v * 100:.1f}%" if isinstance(v, (int, float)) else default


# ------------------------------------------------------------------ low-level helpers
def remove_shape(shape):
    el = shape._element
    el.getparent().remove(el)


def clear_slide(slide, keep_ids=()):
    """Remove every shape except the title placeholder and the shapes in keep_ids."""
    for sh in list(slide.shapes):
        if sh.is_placeholder and sh.placeholder_format.idx == 0:
            continue
        if sh.shape_id in keep_ids:
            continue
        remove_shape(sh)


def _set_bullet(p, level=0, char="•", color=None):
    pPr = p._p.get_or_add_pPr()
    indent = 228600  # 0.25"
    pPr.set("marL", str(indent * (level + 1)))
    pPr.set("indent", str(-indent))
    for tag in ("a:buNone", "a:buChar", "a:buAutoNum", "a:buFont", "a:buClr"):
        for el in pPr.findall(qn(tag)):
            pPr.remove(el)
    if color is not None:
        clr = etree.SubElement(pPr, qn("a:buClr"))
        srgb = etree.SubElement(clr, qn("a:srgbClr"))
        srgb.set("val", str(color))
    font = etree.SubElement(pPr, qn("a:buFont"))
    font.set("typeface", "Arial")
    bu = etree.SubElement(pPr, qn("a:buChar"))
    bu.set("char", char)


def _no_bullet(p):
    pPr = p._p.get_or_add_pPr()
    for el in pPr.findall(qn("a:buChar")) + pPr.findall(qn("a:buAutoNum")):
        pPr.remove(el)
    if pPr.find(qn("a:buNone")) is None:
        etree.SubElement(pPr, qn("a:buNone"))


def _add_runs(p, text, size, color, bold=False, font=None, italic=False):
    """Supports **bold** markup inside text."""
    parts = text.split("**")
    for i, part in enumerate(parts):
        if not part:
            continue
        r = p.add_run()
        r.text = part
        f = r.font
        f.size = Pt(size)
        f.bold = bold or (i % 2 == 1)
        f.italic = italic
        f.color.rgb = color
        if font:
            f.name = font


def text_box(slide, x, y, w, h, paras, size=14, color=INK, anchor=MSO_ANCHOR.TOP, font=None,
             align=PP_ALIGN.LEFT, margin=0.05, name=None):
    """paras: list of str or dict(text, size, bold, color, bullet, level, after, align, italic)."""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(tf, side, Inches(margin))
    first = True
    for item in paras:
        if isinstance(item, str):
            item = {"text": item}
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.alignment = item.get("align", align)
        p.space_after = Pt(item.get("after", 4))
        if item.get("before"):
            p.space_before = Pt(item["before"])
        if item.get("bullet"):
            _set_bullet(p, item.get("level", 0), color=item.get("bullet_color", GREEN))
        _add_runs(p, item.get("text", ""), item.get("size", size), item.get("color", color),
                  item.get("bold", False), item.get("font", font), item.get("italic", False))
    return tb


def bullets(items, size=14, after=5, level=0):
    return [{"text": t, "bullet": True, "size": size, "after": after, "level": level} for t in items]


def rect(slide, x, y, w, h, fill=None, line=None, radius=False, dash=False, line_w=1.0, shadow=False, name=None):
    shp = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE,
                                 Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        shp.name = name
    if radius:
        shp.adjustments[0] = 0.08
    if fill is None:
        shp.fill.background()
    else:
        shp.fill.solid()
        shp.fill.fore_color.rgb = fill
    if line is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = line
        shp.line.width = Pt(line_w)
        if dash:
            shp.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    if not shadow:
        sppr = shp._element.spPr
        if sppr.find(qn("a:effectLst")) is None:
            etree.SubElement(sppr, qn("a:effectLst"))
    shp.text_frame.text = ""
    return shp


def card(slide, x, y, w, h, title, body, fill=GREEN_TINT, title_color=GREEN_DARK, size=13, title_size=15, name=None):
    rect(slide, x, y, w, h, fill=fill, radius=True, name=name)
    paras = [{"text": title, "bold": True, "size": title_size, "color": title_color, "after": 6}]
    paras += body if isinstance(body, list) else [{"text": body, "size": size}]
    text_box(slide, x + 0.15, y + 0.1, w - 0.3, h - 0.2, paras, size=size)


def photo_box(slide, x, y, w, h, label):
    """Dashed frame where the hardware team pastes a real photo (right-click > Change Picture is easier
    if you first insert any picture; or just paste and delete this frame)."""
    rect(slide, x, y, w, h, fill=GREY_TINT, line=LINE, dash=True, line_w=1.25, name=f"PHOTO: {label}")
    text_box(slide, x + 0.1, y, w - 0.2, h, [{"text": "📷", "size": 26, "align": PP_ALIGN.CENTER, "after": 2},
                                              {"text": label, "size": 12, "color": MUTED, "align": PP_ALIGN.CENTER}],
             anchor=MSO_ANCHOR.MIDDLE)


def picture(slide, path: Path, x, y, w, h, align="center", border=False):
    """Insert an image scaled to fit inside the box (keeps aspect ratio)."""
    if not path.exists():
        photo_box(slide, x, y, w, h, f"missing {path.name} - run the tools first")
        return None
    with Image.open(path) as im:
        iw, ih = im.size
    scale = min(w / iw, h / ih)
    pw, ph = iw * scale, ih * scale
    px = x + (w - pw) / 2 if align == "center" else x
    py = y + (h - ph) / 2 if align == "center" else y
    pic = slide.shapes.add_picture(str(path), Inches(px), Inches(py), Inches(pw), Inches(ph))
    if border:
        pic.line.color.rgb = LINE
        pic.line.width = Pt(0.75)
    return pic


def code_box(slide, x, y, w, h, code, size=11, title=None):
    rect(slide, x, y, w, h, fill=CODE_BG, radius=True)
    paras = []
    if title:
        paras.append({"text": title, "size": size, "color": RGBColor(0x8F, 0xBC, 0x8F), "font": "Consolas", "after": 6})
    for ln in code.strip("\n").splitlines():
        paras.append({"text": ln if ln else " ", "size": size, "color": RGBColor(0xE6, 0xE6, 0xE6), "font": "Consolas",
                      "after": 0})
    tb = text_box(slide, x + 0.15, y + 0.1, w - 0.3, h - 0.2, paras, margin=0.02)
    # keep leading spaces (indentation) in code
    for r in tb._element.iter(qn("a:t")):
        r.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    return tb


def table(slide, x, y, w, rows, col_w, size=11, header_fill=GREEN, row_h=0.32, first_col_bold=False, zebra=True):
    nrows, ncols = len(rows), len(rows[0])
    gf = slide.shapes.add_table(nrows, ncols, Inches(x), Inches(y), Inches(w), Inches(row_h * nrows))
    tbl = gf.table
    tblPr = tbl._tbl.tblPr
    for el in tblPr.findall(qn("a:tableStyleId")):
        tblPr.remove(el)
    for i, cw in enumerate(col_w):
        tbl.columns[i].width = Inches(cw)
    for r, row in enumerate(rows):
        tbl.rows[r].height = Inches(row_h)
        for c, val in enumerate(row):
            cell = tbl.cell(r, c)
            cell.margin_left = cell.margin_right = Inches(0.06)
            cell.margin_top = cell.margin_bottom = Inches(0.03)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            if r == 0:
                cell.fill.fore_color.rgb = header_fill
            else:
                cell.fill.fore_color.rgb = GREY_TINT if (zebra and r % 2 == 0) else WHITE
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.text = ""
            _add_runs(p, str(val), size, WHITE if r == 0 else INK, bold=(r == 0) or (first_col_bold and c == 0))
    return gf


def arrow(slide, x1, y1, x2, y2, color=MUTED, width=1.75, both=False):
    con = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    con.line.color.rgb = color
    con.line.width = Pt(width)
    ln = con.line._get_or_add_ln()
    if both:
        head = etree.SubElement(ln, qn("a:headEnd"))
        head.set("type", "triangle")
    tail = etree.SubElement(ln, qn("a:tailEnd"))
    tail.set("type", "triangle")
    return con


def notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text.strip()


# ------------------------------------------------------------------ generated images
def make_cv_pipeline(out: Path) -> Path:
    """Original -> green mask -> plant region -> classified overlay (for slide 7.1)."""
    cands = sorted((ROOT / "evaluation" / "dataset" / "unhealthy").glob("pv_apple_black_rot_*.jpg")) + \
        sorted((ROOT / "evaluation" / "dataset" / "unhealthy").glob("*.jpg"))
    if not cands:
        return out
    img = cv2.imread(str(cands[0]))
    res, masks, small = vision.analyze_colors(img)
    plant = masks["green"] | masks["yellow"] | masks["brown"] | masks["spots"]
    green = np.zeros_like(small)
    green[masks["green"]] = (60, 200, 60)
    region = np.zeros_like(small)
    region[plant] = (230, 230, 230)
    overlay = vision.render_overlay(small, masks, res)[: small.shape[0]]
    panels = [(small, "1  Camera photo"), (green, "2  HSV green pixels"),
              (region, "3  Plant region (holes filled)"), (overlay, "4  Classified leaf colours")]
    tile = 340
    try:
        f = ImageFont.truetype("segoeuib.ttf", 18)
    except OSError:
        f = ImageFont.load_default()
    canvas = Image.new("RGB", (tile * 4 + 30 * 3, tile + 40), "white")
    d = ImageDraw.Draw(canvas)
    for i, (im, label) in enumerate(panels):
        rgb = Image.fromarray(cv2.cvtColor(cv2.resize(im, (tile, tile)), cv2.COLOR_BGR2RGB))
        x = i * (tile + 30)
        canvas.paste(rgb, (x, 40))
        d.text((x, 8), label, font=f, fill=(31, 41, 51))
        if i < 3:
            d.text((x + tile + 6, 40 + tile // 2 - 14), "›", font=ImageFont.truetype("segoeuib.ttf", 30) if f else f,
                   fill=(46, 125, 50))
    canvas.save(out)
    return out


def gemini_example():
    """A real Gemini answer for an unhealthy test image (for slide 7.2)."""
    model = config.GEMINI_MODEL
    for key in sorted(CACHE):
        m, _, rel = key.partition("|")
        v = CACHE[key]
        if m == model and rel.startswith("unhealthy/") and not v.get("ai_healthy", True) and "error" not in v:
            return ROOT / "evaluation" / "dataset" / rel, v
    for key in sorted(CACHE):
        v = CACHE[key]
        if "error" not in v:
            return ROOT / "evaluation" / "dataset" / key.partition("|")[2], v
    return None, None


# ------------------------------------------------------------------ slides
prs = Presentation(str(TEMPLATE))
S = prs.slides
ASSETS.mkdir(parents=True, exist_ok=True)
cv_pipeline = make_cv_pipeline(ASSETS / "cv_pipeline.png")
cv_ms = CV.get("mean_ms", 0)
cv_fps = CV.get("fps", 0)
gem_model = AI.get("model", config.GEMINI_MODEL)

# ---- 1 Title
s = S[0]
title = s.shapes.title.text_frame
runs = [r for p in title.paragraphs for r in p.runs]
if runs:
    runs[0].text = "Plantify: Smart Plant Care with IoT + AI"
    for r in runs[1:]:
        r.text = ""
    if len(runs) > 1:
        runs[1].text = "2110575 IoT Systems and Digital Solutions · IoT Term Project"
notes(s, "Hello, we are Group X. Our project is Plantify, a smart plant-care system: sensors and a camera watch the "
         "plant, a server decides when to water, and an AI checks plant health. (Fill in group number and names.)")

# ---- 2 Section: overall project (keep)
notes(S[1], "First the overall project: objectives, architecture, inputs/outputs, strengths and limitations, and a "
            "comparison with commercial products.")

# ---- 3 14.1 Objectives + SDGs
s = S[2]
clear_slide(s)
text_box(s, 0.92, 1.95, 6.0, 1.0, [
    {"text": "Problem", "bold": True, "size": 16, "color": GREEN_DARK, "after": 4},
    {"text": "People water plants by habit, so plants get too much or too little water, and leaf problems are "
             "noticed too late.", "size": 14},
])
obj = [("Monitor the plant in real time", "temperature, humidity, soil moisture, light, rain and pot tilt from two IoT platforms."),
       ("Water only when needed", "soil-moisture rule + AI decision; skip when it rains; cooldown against over-watering."),
       ("Detect plant health from the camera", "OpenCV leaf-colour check + Gemini AI, with alerts to the owner.")]
text_box(s, 0.92, 3.15, 6.0, 0.4, [{"text": "Objectives", "bold": True, "size": 16, "color": GREEN_DARK}])
for i, (head, body) in enumerate(obj):
    y = 3.6 + i * 1.05
    c = s.shapes.add_shape(MSO_SHAPE.OVAL, Inches(0.95), Inches(y + 0.05), Inches(0.42), Inches(0.42))
    c.fill.solid()
    c.fill.fore_color.rgb = GREEN
    c.line.fill.background()
    c.text_frame.text = str(i + 1)
    c.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
    c.text_frame.paragraphs[0].runs[0].font.size = Pt(14)
    c.text_frame.paragraphs[0].runs[0].font.bold = True
    c.text_frame.paragraphs[0].runs[0].font.color.rgb = WHITE
    text_box(s, 1.55, y, 5.4, 1.0, [{"text": head, "bold": True, "size": 14, "after": 2}, {"text": body, "size": 13, "color": MUTED}])
sdgs = [("2", "Zero Hunger", "Target 2.4 – sustainable food production: data-driven care keeps plants healthy and productive.", RGBColor(0xDD, 0xA6, 0x3A)),
        ("6", "Clean Water and Sanitation", "Target 6.4 – water-use efficiency: water only when the soil is dry and it is not raining.", RGBColor(0x26, 0xBD, 0xE2)),
        ("12", "Responsible Consumption", "Target 12.2 – efficient use of natural resources: less wasted water and energy, low-cost reusable parts.", RGBColor(0xBF, 0x8B, 0x2E))]
text_box(s, 7.3, 1.95, 5.3, 0.4, [{"text": "Sustainable Development Goals", "bold": True, "size": 16, "color": GREEN_DARK}])
for i, (num, name, why, col) in enumerate(sdgs):
    y = 2.45 + i * 1.55
    rect(s, 7.3, y, 5.3, 1.4, fill=GREY_TINT, radius=True)
    b = rect(s, 7.45, y + 0.2, 1.0, 1.0, fill=col, radius=True)
    b.text_frame.text = num
    p = b.text_frame.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    p.runs[0].font.size = Pt(30)
    p.runs[0].font.bold = True
    p.runs[0].font.color.rgb = WHITE
    b.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    text_box(s, 8.6, y + 0.1, 3.9, 1.25, [{"text": f"SDG {num} · {name}", "bold": True, "size": 14, "after": 3},
                                          {"text": why, "size": 12, "color": MUTED}])
notes(s, "Our three objectives: monitor the plant in real time, water only when needed, and detect plant health "
         "with the camera. They support SDG 2 (sustainable food production), SDG 6 (water-use efficiency) and SDG 12 "
         "(efficient use of resources).")

# ---- 4 14.2 Architecture
s = S[3]
clear_slide(s)
cols = [(0.65, 3.05, "SENSING · devices"), (4.2, 2.2, "MESSAGE QUEUE"), (6.95, 2.55, "PROCESSING · server"),
        (10.05, 2.65, "STORAGE & UI")]
for x, w, label in cols:
    text_box(s, x, 1.72, w, 0.3, [{"text": label, "size": 11, "bold": True, "color": MUTED, "align": PP_ALIGN.CENTER}])


def node(x, y, w, h, title_, sub, fill, color=INK):
    rect(s, x, y, w, h, fill=fill, radius=True, line=None)
    text_box(s, x + 0.08, y + 0.04, w - 0.16, h - 0.08,
             [{"text": title_, "bold": True, "size": 13, "color": color, "after": 2, "align": PP_ALIGN.CENTER},
              {"text": sub, "size": 11, "color": MUTED, "align": PP_ALIGN.CENTER}], anchor=MSO_ANCHOR.MIDDLE)


node(0.65, 2.05, 3.05, 1.15, "ESP32-S3 sensor node", "DHT11 · soil moisture · LDR\nrelay → water pump", GREEN_TINT)
node(0.65, 3.4, 3.05, 1.45, "Raspberry Pi 5 gateway", "MPU6050 (I2C) · rain · Pi Camera\nUSB bridge for the ESP32", GREEN_TINT)
node(4.2, 2.6, 2.2, 1.7, "Mosquitto", "MQTT broker\n9 topics · JSON + JPEG\nQoS 0/1 · last will", BLUE_TINT, BLUE)
node(6.95, 3.0, 2.55, 1.85, "brain.py", "clean data · watering rules\nOpenCV leaf check\nalerts", GREEN_TINT)
node(6.95, 2.05, 2.55, 0.7, "Gemini API (cloud)", "plant-health AI", ORANGE_TINT, ORANGE)
node(10.05, 2.05, 2.65, 0.85, "InfluxDB", "time-series database", GREY_TINT)
node(10.05, 3.05, 2.65, 0.85, "Grafana dashboard", "real-time + history", GREY_TINT)
node(10.05, 4.05, 2.65, 0.8, "Alerts", "LINE · Telegram · Discord", GREY_TINT)
arrow(s, 2.17, 3.21, 2.17, 3.39, both=True)
text_box(s, 2.27, 3.14, 0.8, 0.3, [{"text": "USB", "size": 9, "bold": True, "color": MUTED}])
arrow(s, 3.72, 4.1, 4.18, 3.75, both=True)
arrow(s, 6.42, 3.45, 6.93, 3.85, both=True)
arrow(s, 8.22, 2.98, 8.22, 2.77, both=True)
arrow(s, 9.52, 3.5, 10.03, 2.5)
arrow(s, 9.52, 3.75, 10.03, 3.5)
arrow(s, 9.52, 4.1, 10.03, 4.45)
text_box(s, 0.65, 5.05, 5.9, 2.2, [{"text": "Explanation", "bold": True, "size": 14, "color": GREEN_DARK, "after": 3}] + bullets([
    "The ESP32 sends its readings to the Pi over USB; the Pi publishes them, its own sensors and camera photos to MQTT over Wi-Fi.",
    "brain.py subscribes to everything, cleans it, stores it in InfluxDB, runs OpenCV + Gemini and decides watering.",
    "Pump commands go back through MQTT (plantify/cmd/pump) → Pi → USB → relay on the ESP32.",
], 12, 3))
text_box(s, 6.8, 5.05, 5.9, 2.2, [{"text": "Discussion", "bold": True, "size": 14, "color": GREEN_DARK, "after": 3}] + bullets([
    "Publish/subscribe decouples devices: a new sensor needs no server change.",
    f"Edge + cloud AI: OpenCV on every photo (~{cv_ms:.0f} ms), Gemini every 20 min or on demand (free quota, ~3–15 s).",
    "One laptop server is a single point of failure; MQTT has no TLS/password (private hotspot).",
], 12, 3))
notes(s, "Left to right: two device platforms publish to the Mosquitto broker. Our brain service subscribes, "
         "processes and stores the data in InfluxDB; Grafana shows it. Gemini is called from the server only when "
         "needed. Pump commands travel back through MQTT to the Pi, which passes them over USB to the relay on the ESP32.")

# ---- 5 14.3 Input / Output
s = S[4]
clear_slide(s)
text_box(s, 0.65, 1.8, 7.5, 0.35, [{"text": "Inputs", "bold": True, "size": 15, "color": GREEN_DARK}])
table(s, 0.65, 2.15, 7.55, [
    ["Source", "Data (unit)", "Interface", "Rate"],
    ["DHT11 (ESP32 node)", "temperature °C, humidity %", "digital 1-wire", "5 s"],
    ["Soil probe (ESP32 node)", "soil moisture raw → %", "analog ADC", "5 s"],
    ["LDR (ESP32 node)", "light level 0–4095", "analog ADC", "5 s"],
    ["MPU6050 (Pi gateway)", "pot tilt, degrees", "I2C (0x68)", "5 s"],
    ["Rain sensor (Pi gateway)", "rain 0 / 1", "digital GPIO27", "5 s"],
    ["Pi Camera", "JPEG photo 1280×720", "CSI → MQTT", "30 s / event"],
    ["User (dashboard)", "Water now · Ask AI · Take photo", "HTTP button", "on demand"],
], [2.15, 2.45, 1.65, 1.3], size=12, row_h=0.42, first_col_bold=True)
text_box(s, 8.5, 1.8, 4.2, 0.35, [{"text": "Outputs", "bold": True, "size": 15, "color": BLUE}])
table(s, 8.5, 2.15, 4.2, [
    ["Output", "When"],
    ["Water pump (relay)", "soil < 30 % & no rain · AI says needs water · button"],
    ["Alert message", "plant unhealthy · watering · temp > 38 °C · pot tilted"],
    ["Dashboard", "live tiles every 5 s + history charts"],
    ["Database rows", "every message (6 measurements)"],
    ["MQTT plantify/vision", "after every analysed photo"],
], [1.55, 2.65], size=12, header_fill=BLUE, row_h=0.63, first_col_bold=True)
rect(s, 0.65, 6.15, 12.05, 0.95, fill=GREEN_TINT, radius=True)
text_box(s, 0.85, 6.15, 11.7, 0.95, [{"text": "**Flow:** every input becomes an MQTT message → brain.py cleans and stores it in "
                                              "InfluxDB → watering rules + OpenCV / Gemini decide → outputs go back out over "
                                              "MQTT (pump, camera, alerts) and to the dashboard.", "size": 13}],
         anchor=MSO_ANCHOR.MIDDLE)
notes(s, "Inputs come from five sensor types on two platforms, the camera and the dashboard buttons. Outputs are the "
         "pump, alert messages, the dashboard, database records and the vision result on MQTT.")

# ---- 6 14.4 Strengths / limitations
s = S[5]
clear_slide(s)
card(s, 0.65, 1.85, 5.85, 3.95, "Strengths", bullets([
    "Low cost: course-kit parts + free open-source software (Mosquitto, InfluxDB, Grafana).",
    "Two views of plant health: sensors + camera (OpenCV every photo, Gemini to confirm).",
    "Saves water: waters only when dry, skips when raining, cooldown prevents over-watering.",
    "Hardware-independent server: any new sensor field is stored and charted automatically.",
    "Runs locally; only the Gemini check needs internet.",
], 13, 7), size=13)
card(s, 6.85, 1.85, 5.85, 3.95, "Limitations", bullets([
    f"OpenCV colour check is simple: {pct(CV.get('accuracy'))} accuracy on our test set; diseases that keep leaves green, "
    "shadows and brown pots fool it.",
    "Gemini free tier: ~20 requests/day per model and 3–15 s per answer: we rotate 6 models with a hard daily cap.",
    "Cheap sensors: DHT11 ±2 °C; resistive soil probe corrodes and needs calibration.",
    "One laptop server = single point of failure; MQTT without TLS/password.",
    "Tested on one indoor plant; not weather-proof.",
], 13, 7), fill=ORANGE_TINT, title_color=ORANGE, size=13)
card(s, 0.65, 6.0, 12.05, 1.15, "Next steps", "MQTT with TLS + passwords · a small model trained on photos of our own plant · "
     "battery / solar power for the sensor node · several plants and pumps on the same server.", fill=BLUE_TINT,
     title_color=BLUE, size=13, title_size=14)
notes(s, "Strengths: cheap, combines sensors and camera, saves water, easy to extend. Limitations: the simple colour "
         "method, the Gemini free quota, low-cost sensors and a single server.")

# ---- 7 14.5 Commercial comparison
s = S[6]
clear_slide(s)
Y, N = "✓", "✗"
table(s, 0.65, 1.9, 12.05, [
    ["", "Plantify (ours)", "Xiaomi Flower Care", "Gardena smart system", "Click & Grow Smart Garden"],
    ["Type", "DIY IoT system", "Bluetooth plant sensor", "Smart garden watering kit", "Indoor self-watering garden"],
    ["Soil moisture", Y, Y, Y, N],
    ["Temperature / light", Y + " (+ humidity)", Y + " (+ fertility)", Y, N],
    ["Automatic watering", Y + " rules + AI", N, Y + " schedule / sensor", "wick (passive)"],
    ["Camera + AI health check", Y, N, N, N],
    ["Rain-aware watering", Y + " rain sensor", N, "–", N],
    ["Open & customisable", Y + " any sensor", N, N, N],
    ["Data stays local", Y, N + " app / cloud", N + " app / cloud", "–"],
    ["Cost", "Low (kit parts)", "Low", "High", "Medium"],
], [2.45, 2.4, 2.4, 2.4, 2.4], size=12, row_h=0.4, first_col_bold=True)
text_box(s, 0.65, 6.1, 12.05, 0.9, [
    {"text": "**Our advantage:** camera + AI health check, rain-aware watering and full customisation at low cost.   "
             "**Their advantage:** finished, weather-proof products with polished apps and support.", "size": 13},
])
notes(s, "Compared with commercial products, Plantify is the only one with a camera-based AI health check and "
         "rain-aware watering, and it is fully open. Commercial products are more polished and robust. "
         "(Check the current prices of the products before presenting if you want to add numbers.)")

# ---- 8 15 Video
s = S[7]
crit = [sh for sh in s.shapes if sh.has_text_frame and "Criteria" in sh.text_frame.text]
clear_slide(s, keep_ids=[sh.shape_id for sh in crit])
rect(s, 0.92, 1.85, 7.2, 0.75, fill=GREEN_TINT, radius=True)
text_box(s, 1.05, 1.85, 7.0, 0.75, [{"text": "▶  Video link: (paste YouTube / Google Drive link here)", "size": 15,
                                     "bold": True, "color": GREEN_DARK}], anchor=MSO_ANCHOR.MIDDLE)
table(s, 0.92, 2.8, 7.2, [
    ["Time", "Scene"],
    ["0:00–0:20", "Problem + team"],
    ["0:20–1:00", "Hardware tour: label every sensor, the Pi, the pump"],
    ["1:00–2:15", "Live demo: dry soil → MQTT → dashboard → pump runs → alert"],
    ["2:15–3:00", "Camera: OpenCV mask + Gemini verdict (Ask AI button)"],
    ["3:00–3:30", "History charts in Grafana (24 h)"],
    ["3:30–4:15", "Evaluation: accuracy, fps, success / failure cases"],
    ["4:15–5:00", "Strengths, limitations, SDGs, wrap-up"],
], [1.4, 5.8], size=12, row_h=0.42)
notes(s, "Our 5-minute video shows the hardware, a live watering demo, the AI camera check, the dashboard and the "
         "evaluation. (Add the link.)")

# ---- 9 Section Part 1 (keep)
notes(S[8], "Part 1: IoT hardware - sensors and the actuator.")

# ---- 10 item 1: six sensor types
s = S[9]
clear_slide(s)
sensors = [
    ("DHT11", "ESP32 node · digital", "Air temperature (0–50 °C, ±2 °C) and humidity (20–90 %)."),
    ("Soil moisture probe", "ESP32 node · analog", "Water in the soil; raw ADC converted to % on the server."),
    ("LDR light module", "ESP32 node · analog", "Light level 0–4095 (bright / dark)."),
    ("MPU6050", "Raspberry Pi · I2C", "Accelerometer → pot tilt in degrees; alert if knocked over."),
    ("Rain sensor (MH-RD)", "Raspberry Pi · digital", "Rain detected 0 / 1 → skip watering."),
    ("Pi Camera Module 3", "Raspberry Pi · CSI", "Leaf photos → OpenCV + Gemini plant-health check."),
]
for i, (name, where, desc) in enumerate(sensors):
    x = 0.65 + (i % 3) * 4.1
    y = 1.85 + (i // 3) * 2.7
    rect(s, x, y, 3.95, 2.55, fill=GREY_TINT, radius=True)
    photo_box(s, x + 0.15, y + 0.15, 1.5, 2.25, "photo")
    text_box(s, x + 1.8, y + 0.15, 2.05, 2.3, [
        {"text": name, "bold": True, "size": 14, "after": 3},
        {"text": where, "size": 11, "color": GREEN, "bold": True, "after": 5},
        {"text": desc, "size": 12, "color": MUTED},
    ])
notes(s, "We use six different sensor types, more than the five required: DHT11, soil moisture and LDR on the ESP32 "
         "sensor node, and the MPU6050 (I2C), rain sensor and Pi Camera on the Raspberry Pi gateway. (Replace the photo "
         "frames with photos of our real sensors and update names if anything changed.)")

# ---- 11 item 2: I2C
s = S[10]
clear_slide(s)
photo_box(s, 0.92, 1.85, 4.3, 2.4, "Photo: MPU6050 wired to the Pi (SDA pin 3, SCL pin 5)")
text_box(s, 0.92, 4.4, 5.3, 2.8, [{"text": "Data read / write by I2C", "bold": True, "size": 14, "color": GREEN_DARK, "after": 4}] + bullets([
    "Bus I2C-1 on the Raspberry Pi (SDA GPIO2, SCL GPIO3), MPU6050 address **0x68**.",
    "**Write** register 0x6B = 0 → wake the sensor up.",
    "**Read** 6 bytes from register 0x3B → acceleration X, Y, Z.",
    "Tilt = angle to the start position → \"tilt\" on plantify/sensor/gateway every 5 s; > 30° = alert.",
], 13, 4))
code_box(s, 6.55, 1.85, 6.15, 3.95, '''
from smbus2 import SMBus

class MPU6050:
    def __init__(self, cfg):
        self.bus = SMBus(1)                   # I2C-1
        self.addr = cfg.get("address", 0x68)
        self.bus.write_byte_data(self.addr, 0x6B, 0)  # wake
        self.base = self.accel()              # start pos.

    def accel(self):                          # 6 bytes
        d = self.bus.read_i2c_block_data(self.addr, 0x3B, 6)
        v = [(d[i] << 8) | d[i + 1] for i in (0, 2, 4)]
        return [x - 65536 if x > 32767 else x for x in v]

    def read(self):
        return {"tilt": angle(self.accel(), self.base)}
''', size=12, title="devices/pi_gateway.py")
code_box(s, 6.55, 6.0, 6.15, 1.15, "$ python3 pi_gateway.py --scan\nI2C addresses: 0x68    <- MPU6050 found at 0x68", size=12)
notes(s, "Our I2C sensor is the MPU6050 accelerometer on the Raspberry Pi. We write one register to wake it up, "
         "then read six bytes of acceleration and turn them into a tilt angle compared with the start position.")

# ---- 12 item 3: sensor node
s = S[11]
clear_slide(s)
text_box(s, 0.92, 1.9, 6.0, 3.2, bullets([
    "Platform: **ESP32-S3** sensor node (Arduino, devices/esp32_node).",
    "Sensors: **DHT11** (temperature + humidity), **soil moisture** probe, **LDR** light; actuator: pump **relay**.",
    "Every 5 s it sends one JSON line over **USB serial** to the Pi, which publishes it to **plantify/sensor/node1**.",
    "Last will: the broker publishes \"offline\" on plantify/status/node1 if the node disappears.",
], 14, 8))
code_box(s, 0.92, 4.55, 6.0, 1.15, 'plantify/sensor/node1\n{"temp": 28.1, "humidity": 70.2,\n "soil_raw": 2100, "light": 1500}',
         size=12)
card(s, 0.92, 5.9, 6.0, 1.25, "Wiring", "DHT11 → GPIO4 · soil AO → GPIO5 · LDR S → GPIO7 · relay S → GPIO10 · USB-C (COM) → Pi",
     size=12, title_size=13)
photo_box(s, 7.2, 1.85, 5.42, 5.3, "Photo of the ESP32 sensor node with its sensors (hardware team)")
notes(s, "The ESP32 sensor node reads three sensors and sends them every five seconds over USB to the Pi, which "
         "publishes them to the node's own MQTT topic.")

# ---- 13 item 4: gateway
s = S[12]
clear_slide(s)
text_box(s, 0.92, 1.9, 6.0, 3.2, bullets([
    "Platform: **Raspberry Pi 5** gateway (devices/pi_gateway.py).",
    "Own sensors: **MPU6050** tilt (I2C), **rain** sensor (digital), plus the **Pi Camera**.",
    "Publishes **plantify/sensor/gateway** every 5 s, and at once when the rain changes.",
    "Gateway role: esp32_bridge.py forwards the ESP32 (USB) to MQTT and sends pump commands back to it.",
], 14, 8))
code_box(s, 0.92, 4.55, 6.0, 1.0, 'plantify/sensor/gateway\n{"rain": 0, "tilt": 1.3}', size=12)
card(s, 0.92, 5.75, 6.0, 1.4, "Wiring", "MPU6050 → pins 1 / 3 / 5 / 9 (3V3, SDA, SCL, GND) · rain DO → GPIO27 · "
     "Pi Camera → CAM port · ESP32 → USB", size=12, title_size=13)
photo_box(s, 7.2, 1.85, 5.42, 5.3, "Photo of the Raspberry Pi gateway with MPU6050, rain sensor and camera")
notes(s, "The Raspberry Pi is our gateway platform. It has its own sensors - the MPU6050 over I2C and the rain "
         "sensor - plus the camera, and it bridges the ESP32 to MQTT.")

# ---- 14 item 5: actuator
s = S[13]
clear_slide(s)
text_box(s, 0.92, 1.9, 7.8, 3.5, bullets([
    "**Water pump** switched by a 1-channel **relay** on the ESP32 (GPIO10), with its own battery.",
    "Controlled over MQTT: **plantify/cmd/pump** {\"on\": true, \"seconds\": 3, \"reason\": \"…\"}.",
    "Who turns it on: (1) soil < 30 % and not raining, (2) Gemini says \"needs water\" and soil < 60 %, "
    "(3) the **Water now** button on the dashboard.",
    "Safety: max 20 s per run (timer on the ESP32 itself), 5-minute cooldown, skipped when it rains.",
    "The ESP32 confirms ON / OFF → Pi → plantify/pump/state → shown and stored in the dashboard.",
], 14, 9))
photo_box(s, 9.0, 1.85, 3.7, 3.0, "Photo: pump + relay module")
chain = [("Decision", "brain.py rule / AI / button"), ("MQTT", "plantify/cmd/pump"),
         ("Pi → USB", "\"PUMP 3\" to the ESP32"), ("ESP32 relay", "pump ON for 3 s")]
for i, (t_, b_) in enumerate(chain):
    x = 0.92 + i * 2.0
    card(s, x, 5.55, 1.75, 1.45, t_, b_, size=11, title_size=13, fill=BLUE_TINT if i == 1 else GREEN_TINT,
         title_color=BLUE if i == 1 else GREEN_DARK)
    if i < 3:
        arrow(s, x + 1.76, 6.27, x + 1.99, 6.27)
rect(s, 9.0, 5.05, 3.7, 1.95, fill=GREEN_TINT, radius=True)
text_box(s, 9.15, 5.12, 3.45, 1.8, [{"text": "Why it counts", "bold": True, "size": 13, "color": GREEN_DARK, "after": 3},
                                     {"text": "A pump is an actuator: it changes the physical world (moves water), "
                                              "unlike a display or LED.", "size": 12, "color": MUTED}])
notes(s, "Our actuator is a water pump behind a relay. Three things can turn it on: the soil rule, the AI, or the "
         "button. It has safety limits, and the ESP32 confirms every on/off, which the Pi publishes over MQTT.")

# ---- 15 Section Part 2 (keep)
notes(S[14], "Part 2: the IoT application - camera, image processing and AI.")

# ---- 16 item 6: camera
s = S[15]
clear_slide(s)
picture(s, ASSETS / "camera_page.png", 0.65, 1.85, 6.6, 5.0, border=True)
text_box(s, 0.65, 6.9, 6.6, 0.35, [{"text": "Live camera panel: photo, OpenCV mask, Gemini verdict, buttons", "size": 11,
                                    "color": MUTED, "italic": True}])
text_box(s, 7.6, 1.9, 5.1, 5.2, [{"text": "How data is captured", "bold": True, "size": 15, "color": GREEN_DARK, "after": 6}] + bullets([
    "**Pi Camera Module 3** (Picamera2) on the Raspberry Pi, 1280 × 720 JPEG, ~60 KB.",
    "When: every 30 s, when the pot is **tilted**, or when someone presses **Take photo / Ask AI**.",
    "Sent as binary on MQTT topic **plantify/camera/image** (devices/camera_publisher.py).",
    "The server keeps the latest photo + every analysed frame with its verdict (used for evaluation).",
], 14, 8))
notes(s, "The Pi Camera takes a photo every 30 seconds and on events. Photos travel over MQTT to the server, which "
         "shows them on the dashboard next to the analysis.")

# ---- 17 item 7.1: OpenCV
s = S[16]
clear_slide(s)
picture(s, cv_pipeline, 0.65, 1.95, 12.05, 2.55)
steps = [
    ("1  Pre-process", "resize to 480 px, blur, BGR → HSV colour space"),
    ("2  Colour masks", "green H 35–90 · yellow H 20–34 · brown H 0–19 (V ≥ 80)"),
    ("3  Plant region", "close + fill small holes, keep blobs with green; ignore glare, shadow, soil"),
    ("4  Feature → verdict", f"green share of the plant ≥ {vision.HEALTHY_GREEN_SHARE * 100:.1f} % → healthy"),
]
for i, (h_, b_) in enumerate(steps):
    x = 0.65 + i * 3.05
    card(s, x, 4.65, 2.9, 1.4, h_, b_, size=12, title_size=13)
text_box(s, 0.65, 6.2, 12.05, 0.9, [{"text": f"Method: **image feature extraction with OpenCV** (no training). Output per photo: "
                                             f"green / yellow / brown / spots %, status, ~{cv_ms:.0f} ms per frame "
                                             f"(~{cv_fps:.0f} fps). Threshold chosen on a separate 48-image calibration set.",
                                     "size": 13}])
notes(s, "Our image method is colour feature extraction with OpenCV. We convert to HSV, find green, yellow and "
         "brown pixels, build the plant region, and use the share of healthy green as the feature.")

# ---- 18 item 7.2: Gemini
s = S[17]
clear_slide(s)
text_box(s, 0.65, 1.9, 6.4, 3.6, [{"text": "Google Gemini API (multimodal AI service)", "bold": True, "size": 15,
                                   "color": GREEN_DARK, "after": 6}] + bullets([
    f"Model **{gem_model}**, called from brain.py with the google-genai SDK.",
    "Input: the camera photo (640 px JPEG) + the latest sensor values as text.",
    "Output: JSON {healthy, needs_water, status, reason} (JSON response mode).",
    "When: every 20 min, when OpenCV sees a problem, or the **Ask AI** button; hard cap 18 calls/model/day over 6 free models.",
    "Its answer is shown on the dashboard, stored in InfluxDB and can start the pump.",
], 13, 6))
ex_img, ex = gemini_example()
if ex_img and ex_img.exists():
    picture(s, ex_img, 7.35, 1.9, 2.1, 2.1, border=True)
    text_box(s, 9.6, 1.95, 3.1, 2.0, [{"text": "Real example from our test set", "bold": True, "size": 12, "after": 3},
                                      {"text": ex_img.name, "size": 11, "color": MUTED}])
    reply = json.dumps({"healthy": ex.get("ai_healthy"), "needs_water": ex.get("ai_needs_water"),
                        "status": ex.get("ai_status"), "reason": ex.get("ai_reason")}, indent=1, ensure_ascii=False)
    code_box(s, 7.35, 4.2, 5.35, 2.0, "Gemini reply:\n" + reply.replace('", "', '",\n "'), size=11)
else:
    photo_box(s, 7.35, 1.9, 5.35, 5.2, "run tools/evaluate.py --gemini to add a real example")
code_box(s, 0.65, 5.55, 6.4, 1.6, "Prompt (excerpt):\nYou are a plant-care assistant looking at a photo ...\n"
         "Latest sensor readings: {soil: 31.6, temp: 28.1, ...}\nReply with JSON only:\n"
         '{"healthy": .., "needs_water": .., "status": "..", "reason": ".."}', size=11)
notes(s, "Our AI service is Google Gemini. We send the photo plus sensor values and get a JSON verdict. Because the "
         "free tier allows only about 20 requests per day, we call it on demand and use OpenCV for every photo.")

# ---- 19 item 8: behaviour
s = S[18]
clear_slide(s)
node_s = s


def box(x, y, w, h, t, sub, fill, color=INK):
    rect(node_s, x, y, w, h, fill=fill, radius=True)
    text_box(node_s, x + 0.1, y + 0.05, w - 0.2, h - 0.1, [{"text": t, "bold": True, "size": 14, "color": color, "after": 3},
                                                           {"text": sub, "size": 12, "color": MUTED}], anchor=MSO_ANCHOR.MIDDLE)


box(0.65, 3.05, 2.6, 1.6, "Photo", "Pi Camera → MQTT\nplantify/camera/image", GREY_TINT)
box(3.75, 3.05, 2.9, 1.6, "Image result", "OpenCV: healthy / yellowing / browning / spots\nGemini: healthy, needs_water", GREEN_TINT, GREEN_DARK)
arrow(s, 3.27, 3.85, 3.73, 3.85)
outs = [
    ("1  Trigger alert", "unhealthy → message on plantify/alert + LINE / Telegram / Discord", ORANGE_TINT, ORANGE),
    ("2  Log to database", "every verdict → InfluxDB 'vision' → dashboard chart + vision log", BLUE_TINT, BLUE),
    ("3  Activate pump", "needs_water & soil < 60 % & no rain → plantify/cmd/pump", GREEN_TINT, GREEN_DARK),
]
for i, (t, sub, fill, col) in enumerate(outs):
    y = 1.9 + i * 1.45
    box(7.25, y, 5.45, 1.3, t, sub, fill, col)
    arrow(s, 6.67, 3.85, 7.23, y + 0.65)
text_box(s, 0.65, 5.0, 6.0, 2.2, [{"text": "Example alert", "bold": True, "size": 13, "after": 4}])
code_box(s, 0.65, 5.4, 6.0, 1.3, "⚠️ Plant looks unhealthy\nleaf colour shows browning (green 89%)\n"
                                    "AI says 'leaf spots present'\nTemp: 29.1°C  Humidity: 71%  Soil: 34%", size=11)
notes(s, "The image result changes what the system does in three ways: it can send an alert, it is always logged to "
         "the database, and if the AI says the plant needs water and the soil is not wet, the pump starts.")

# ---- 20 item 9.1: quantitative
s = S[19]
clear_slide(s)
n_ai = AI.get("n", 0)
text_box(s, 0.65, 1.85, 6.0, 2.3, [{"text": "Test data", "bold": True, "size": 14, "color": GREEN_DARK, "after": 3}] + bullets([
    f"**{DS['total']} labelled images** ({DS['healthy']} healthy / {DS['unhealthy']} unhealthy, 16 plant + disease classes) "
    "from the public PlantVillage dataset.",
    "OpenCV threshold tuned on a **separate 48-image** calibration set (no overlap).",
    f"Gemini: {n_ai} of {DS['total']} images evaluated" + (" (free-tier daily quota)." if n_ai < DS["total"] else "."),
    "Metrics: accuracy, precision, recall, F1 (unhealthy = positive) and processing speed (fps).",
], 12, 3))
rows = [["Method", "Accuracy", "Precision", "Recall", "F1", "Time/img", "FPS"]]
if CV:
    rows.append(["OpenCV (local)", pct(CV["accuracy"]), pct(CV["precision"]), pct(CV["recall"]), pct(CV["f1"]),
                 f"{CV['mean_ms']:.0f} ms", f"{CV['fps']:.0f}"])
if AI:
    rows.append([f"Gemini (cloud)", pct(AI["accuracy"]), pct(AI["precision"]), pct(AI["recall"]), pct(AI["f1"]),
                 f"{AI['mean_ms'] / 1000:.1f} s", f"{AI['fps']:.2f}"])
table(s, 0.65, 4.35, 6.0, rows, [1.45, 0.8, 0.8, 0.7, 0.6, 0.85, 0.8], size=11, row_h=0.38, first_col_bold=True)
if CV:
    cd = CategoryChartData()
    cd.categories = ["Accuracy", "Precision", "Recall", "F1"]
    cd.add_series("OpenCV", [round(CV[k], 3) for k in ("accuracy", "precision", "recall", "f1")])
    if AI:
        cd.add_series("Gemini", [round(AI[k], 3) for k in ("accuracy", "precision", "recall", "f1")])
    gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(6.95), Inches(1.8), Inches(5.75), Inches(2.85), cd)
    ch = gf.chart
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.TOP
    ch.legend.include_in_layout = False
    ch.legend.font.size = Pt(11)
    va = ch.value_axis
    va.maximum_scale, va.minimum_scale = 1.0, 0.0
    va.tick_labels.number_format, va.tick_labels.number_format_is_linked = "0%", False
    va.tick_labels.font.size = Pt(10)
    va.major_gridlines.format.line.color.rgb = RGBColor(0xE3, 0xE7, 0xEB)
    va.format.line.fill.background()
    ch.category_axis.tick_labels.font.size = Pt(11)
    ch.category_axis.format.line.color.rgb = LINE
    plot = ch.plots[0]
    plot.gap_width = 60
    plot.has_data_labels = True
    dl = plot.data_labels
    dl.number_format, dl.number_format_is_linked = "0.0%", False
    dl.position = XL_LABEL_POSITION.OUTSIDE_END
    dl.font.size = Pt(10)
    for ser, col in zip(plot.series, (GREEN, BLUE)):
        ser.format.fill.solid()
        ser.format.fill.fore_color.rgb = col
if CV and AI:
    card(s, 0.65, 5.75, 6.0, 1.4, "Takeaway", f"OpenCV is ~{CV['fps'] / max(AI['fps'], 1e-9):,.0f}× faster; Gemini is "
         f"{(AI['accuracy'] - CV['accuracy']) * 100:.1f} points more accurate → OpenCV screens every photo, Gemini confirms.",
         size=12, title_size=13)
picture(s, RESULTS / "confusion_opencv.png", 6.95, 4.8, 2.8, 2.4)
if AI:
    picture(s, RESULTS / "confusion_gemini.png", 9.9, 4.8, 2.8, 2.4)
else:
    picture(s, RESULTS / "speed.png", 9.9, 4.8, 2.8, 2.4)
notes(s, f"We tested on {DS['total']} labelled images. OpenCV is very fast, about {cv_fps:.0f} frames per second, "
         f"but only {pct(CV.get('accuracy'))} accurate. Gemini is much more accurate"
         + (f" ({pct(AI.get('accuracy'))})" if AI else "") + " but takes seconds per image and has a daily quota - "
         "that is why we combine them.")

# ---- 21 item 9.2: qualitative
s = S[20]
clear_slide(s)
text_box(s, 0.65, 1.8, 5.9, 0.4, [{"text": "Successful cases", "bold": True, "size": 15, "color": GREEN_DARK}])
picture(s, RESULTS / "cases_success.jpg", 0.65, 2.25, 5.9, 3.7, border=True)
text_box(s, 6.8, 1.8, 5.9, 0.4, [{"text": "Unsuccessful cases", "bold": True, "size": 15, "color": ORANGE}])
picture(s, RESULTS / "cases_failure.jpg", 6.8, 2.25, 5.9, 3.7, border=True)
text_box(s, 0.65, 6.05, 5.9, 1.2, bullets([
    "Brown lesions and yellow spots are found by both methods; the OpenCV mask shows exactly where.",
    "Healthy green leaves on a plain background are classified correctly by both.",
], 12, 3))
text_box(s, 6.8, 6.05, 5.9, 1.2, bullets([
    "OpenCV: diseases that keep the leaf green (virus curl, mildew) look healthy; a beige background or dark "
    "shadow can leak into the plant region → false alarm.",
    "Gemini: sometimes reads normal leaf texture as \"pests\" or \"disease\" on healthy leaves (precision "
    f"{pct(AI.get('precision'))}).",
], 12, 3))
notes(s, "On the left, cases where the methods were right. On the right, failures: diseases that do not change "
         "the colour much, shadows, and very small spots. Each tile shows the photo and the OpenCV mask.")

# ---- 22 Section Part 3 (keep)
notes(S[21], "Part 3: the IoT system - message queue, server, database and dashboard.")

# ---- 23 item 10: MQTT
s = S[22]
clear_slide(s)
table(s, 0.65, 1.98, 12.05, [
    ["Topic", "Data source → receiver", "Purpose"],
    ["plantify/sensor/node1", "ESP32 node → (USB) Pi → server", "temperature, humidity, soil, light every 5 s"],
    ["plantify/sensor/gateway", "Raspberry Pi → server", "rain, tilt (MPU6050, I2C) every 5 s"],
    ["plantify/camera/image", "Pi Camera → server", "JPEG photo for OpenCV + Gemini"],
    ["plantify/vision", "server (AI) → dashboard / any", "plant-health verdict of each photo"],
    ["plantify/cmd/pump", "server / button → Pi → ESP32", "turn the pump on for N seconds"],
    ["plantify/pump/state", "ESP32 → Pi → server", "confirms pump ON / OFF"],
    ["plantify/cmd/camera", "server → camera", "take a photo now (tilt / button)"],
    ["plantify/alert", "server → any subscriber", "warnings and watering notices"],
    ["plantify/status/<device>", "each device (last will) → server", "online / offline"],
], [3.2, 3.6, 5.25], size=11, row_h=0.285, first_col_bold=True)
picture(s, ASSETS / "mqtt_topics.png", 0.65, 4.98, 8.0, 2.25, align="left", border=True)
card(s, 8.95, 4.98, 3.75, 2.25, "Do we use AI here?", "Yes. Photos on plantify/camera/image go to OpenCV + Gemini; the "
     "verdict is published on plantify/vision and can publish plantify/cmd/pump.", size=12, title_size=13)
notes(s, "We use nine topics. The three data sources - the ESP32 node, the Raspberry Pi and the camera - each have "
         "their own topic. The others carry the AI result, commands, acknowledgements, alerts and device status.")

# ---- 24 item 11: server
s = S[23]
clear_slide(s)
text_box(s, 0.65, 1.85, 5.9, 5.3, bullets([
    "**Where:** on-premise — a laptop on the same Wi-Fi hotspot as the devices (the same compose file runs on a "
    "cloud VM or the Pi).",
    "**How:** Docker Compose — `docker compose up -d` starts 4 containers: Mosquitto, InfluxDB, Grafana and our "
    "**brain** service.",
    "**brain.py** (Python, paho-mqtt) subscribes to plantify/# and processes every message: validate JSON, "
    "rename fields, soil ADC → %, store in InfluxDB, run watering rules, OpenCV + Gemini, alerts.",
    "Containers restart automatically; data lives in Docker volumes.",
], 14, 9))
picture(s, ASSETS / "docker_ps.png", 6.85, 1.85, 5.85, 1.5, align="left", border=True)
code_box(s, 6.85, 5.35, 5.85, 1.8, 'Processing example (soil sensor):\nIN  plantify/sensor/node1  {"soil_moisture": 2600}\n'
         'OUT InfluxDB sensors,device=node1  soil_raw=2600, soil=31.6\n    (calibrated: dry 3200 = 0 %, water 1300 = 100 %)', size=11)
code_box(s, 6.85, 3.55, 5.85, 1.6, '''on_message(topic, payload):
  sensor/<device> -> clean -> InfluxDB -> rules
  camera/image    -> OpenCV (+ Gemini) -> vision
  pump/state      -> InfluxDB
  status/<device> -> InfluxDB''', size=11, title="brain.py - what happens to each message")
notes(s, "Our server runs on-premise on a laptop using Docker Compose. Our own Python service, the brain, "
         "subscribes to all topics and processes each message before storing it.")

# ---- 25 item 12: time-series DB
s = S[24]
clear_slide(s)
table(s, 0.65, 1.95, 7.0, [
    ["Measurement", "Tags", "Fields", "Written when"],
    ["sensors", "device", "temp, humidity, soil, light, rain, tilt (+ any new)", "every sensor msg"],
    ["vision", "–", "green / yellow / brown / spots %, status, AI verdict, ms", "every photo"],
    ["watering", "source", "seconds, reason", "each watering"],
    ["pump", "–", "on (1 / 0)", "pump changes"],
    ["alerts", "level", "message", "each alert"],
    ["device_status", "device", "online (1 / 0)", "connect / lost"],
], [1.45, 0.9, 3.05, 1.6], size=11, row_h=0.47, first_col_bold=True)
text_box(s, 0.65, 5.5, 7.0, 1.7, [{"text": "How the dashboard queries history", "bold": True, "size": 13, "color": GREEN_DARK, "after": 3}] + bullets([
    "InfluxDB 1.8, InfluxQL: SELECT mean(\"soil\") FROM \"sensors\" WHERE $timeFilter GROUP BY time($__interval)",
    "Grafana fills in the time range from its time picker (1 h … 30 days) and averages per interval.",
], 12, 3))
picture(s, ASSETS / "influx_query.png", 7.9, 1.95, 4.8, 3.3, align="left", border=True)
card(s, 7.9, 5.5, 4.8, 1.65, "Why a time-series DB?", "Data is indexed by time, so range queries and averages "
     "over hours or days stay fast; retention policies can delete old data automatically.", size=12, title_size=13)
notes(s, "We store everything in InfluxDB, a time-series database, in six measurements. Grafana queries it with "
         "InfluxQL and the time picker, so we can see any time range.")

# ---- 26 item 13: dashboard
s = S[25]
clear_slide(s)
picture(s, ASSETS / "dashboard.png", 0.65, 1.8, 6.9, 5.45, align="left", border=True)
text_box(s, 7.8, 1.85, 4.9, 5.4, [{"text": "Components", "bold": True, "size": 14, "color": GREEN_DARK, "after": 3}] + bullets([
    "**Real-time row:** 8 tiles (temperature, humidity, soil, light, rain, pot tilt, pump, plant health), refresh 5 s.",
    "**Live camera panel:** photo + OpenCV mask + Gemini verdict, buttons Water now / Take photo / Ask AI.",
    "**History charts:** soil & watering, temperature & humidity, light, plant health, rain & pot tilt — any time range.",
    "**Logs:** alerts, vision log, watering log, device online / offline.",
], 12, 5) + [{"text": "Data shown", "bold": True, "size": 14, "color": GREEN_DARK, "after": 3, "before": 4}] + bullets([
    "All sensor values from both platforms, camera verdicts and every pump event.",
], 12, 3))
notes(s, "Our Grafana dashboard shows real-time values at the top, the live camera with the AI result, history charts "
         "with any time range, and logs.")

OUT.parent.mkdir(parents=True, exist_ok=True)
prs.save(str(OUT))
print(f"saved {OUT}")
