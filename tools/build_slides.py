"""Fill the course template with the Plantify content, screenshots and evaluation results.

  python tools/build_slides.py

Input : 2110575_IoT_Term_Project_Presentation_Outline-*.pptx (the course template)
        slides/assets/*.png              (tools/screenshots.py)
        evaluation/results/*             (tools/evaluate.py)
Output: slides/Plantify_IoT_Term_Project.pptx

Hardware photos: put phone photos in slides/photos/ with these names (.jpg/.jpeg/.png), then re-run:
  dht11  soil  ldr  rain  water_level  camera     (slide 10, one per sensor)
  esp32_node  pi_gateway  pump                    (slides 12, 13, 14)
Video link: put the link in slides/video_link.txt, then re-run.
Re-running overwrites the output file, so keep photos and the link in those files, not in PowerPoint.
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from lxml import etree
import tempfile

from PIL import Image, ImageDraw, ImageFont, ImageOps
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


PHOTOS = ROOT / "slides" / "photos"
_PHOTO_TMP = Path(tempfile.mkdtemp(prefix="plantify_photos_"))


def hw_photo(slide, x, y, w, h, key, label):
    """Team photo slides/photos/<key>.jpg|.jpeg|.png, rotated upright and cropped to fill the box.
    Without the file: the dashed placeholder, naming the file to add."""
    src = next((f for f in sorted(PHOTOS.glob(f"{key}.*")) if f.suffix.lower() in (".jpg", ".jpeg", ".png")), None)
    if src is None:
        photo_box(slide, x, y, w, h, f"{label}\nslides/photos/{key}.jpg")
        return None
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")  # phone photos store their rotation in EXIF
        iw, ih = im.size
        if iw / ih > w / h:  # wider than the box: crop the sides
            nw = int(ih * w / h)
            im = im.crop(((iw - nw) // 2, 0, (iw - nw) // 2 + nw, ih))
        else:  # taller than the box: crop top and bottom
            nh = int(iw * h / w)
            im = im.crop((0, (ih - nh) // 2, iw, (ih - nh) // 2 + nh))
        im.thumbnail((int(w * 200), int(h * 200)))  # about 200 dpi keeps the deck small
        out = _PHOTO_TMP / f"{key}.jpg"
        im.save(out, quality=85)
    pic = slide.shapes.add_picture(str(out), Inches(x), Inches(y), Inches(w), Inches(h))
    pic.line.color.rgb = LINE
    pic.line.width = Pt(0.75)
    return pic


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
# Short version. Real hardware: no MPU6050 and no purple I2C module -> 5 sensor types, no I2C sensor.
GROUP = "Group 45"
MEMBERS = [
    ("6733008421", "Kristana Areerob"),
    ("6733012921", "Krittin Wankundee"),
    ("6733122221", "Narathip Hongthawee"),
    ("6733124521", "Navaphat Suphavaroj"),
    ("6733195021", "Pattarapon Noonun"),
    ("6733266021", "Somchai Saewang"),
]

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
sub = next(sh for sh in s.placeholders if sh.placeholder_format.idx == 1)
tf = sub.text_frame
tf.clear()
lines = [(GROUP, True)] + [(f"{sid}  {name}", False) for sid, name in MEMBERS]
for i, (txt, bold) in enumerate(lines):
    p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
    p.space_after = Pt(2)
    r = p.add_run()
    r.text = txt
    r.font.size = Pt(16)
    r.font.bold = bold
notes(s, "Hi, we are " + GROUP + ". Plantify: sensors and a camera watch a plant, a server waters it and an AI checks its health.")

# ---- 2 Section: overall project (keep)
notes(S[1], "Overall project.")

# ---- 3 14.1 Objectives + SDGs
s = S[2]
clear_slide(s)
text_box(s, 0.92, 1.95, 6.0, 1.0, [
    {"text": "Problem", "bold": True, "size": 18, "color": GREEN_DARK, "after": 4},
    {"text": "Plants get too much or too little water, and sick leaves are noticed too late.", "size": 16},
])
obj = [("Monitor the plant live", "temp, humidity, soil, light, rain, water tank"),
       ("Water only when needed", "soil rule + AI, skip when raining"),
       ("Spot sick leaves early", "camera + OpenCV + Gemini → alert")]
text_box(s, 0.92, 3.2, 6.0, 0.4, [{"text": "Objectives", "bold": True, "size": 18, "color": GREEN_DARK}])
for i, (head, body) in enumerate(obj):
    y = 3.75 + i * 1.0
    c = s.shapes.add_shape(MSO_SHAPE.OVAL, Inches(0.95), Inches(y + 0.05), Inches(0.45), Inches(0.45))
    c.fill.solid()
    c.fill.fore_color.rgb = GREEN
    c.line.fill.background()
    c.text_frame.text = str(i + 1)
    c.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
    c.text_frame.paragraphs[0].runs[0].font.size = Pt(15)
    c.text_frame.paragraphs[0].runs[0].font.bold = True
    c.text_frame.paragraphs[0].runs[0].font.color.rgb = WHITE
    text_box(s, 1.6, y, 5.3, 0.9, [{"text": head, "bold": True, "size": 16, "after": 1}, {"text": body, "size": 14, "color": MUTED}])
sdgs = [("2", "Zero Hunger", "healthier, more productive plants", RGBColor(0xDD, 0xA6, 0x3A)),
        ("6", "Clean Water", "water only when the soil is dry", RGBColor(0x26, 0xBD, 0xE2)),
        ("12", "Responsible Consumption", "less wasted water, cheap reusable parts", RGBColor(0xBF, 0x8B, 0x2E))]
text_box(s, 7.3, 1.95, 5.3, 0.4, [{"text": "SDGs", "bold": True, "size": 18, "color": GREEN_DARK}])
for i, (num, name, why, col) in enumerate(sdgs):
    y = 2.5 + i * 1.5
    rect(s, 7.3, y, 5.3, 1.3, fill=GREY_TINT, radius=True)
    b = rect(s, 7.45, y + 0.15, 1.0, 1.0, fill=col, radius=True)
    b.text_frame.text = num
    p = b.text_frame.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    p.runs[0].font.size = Pt(30)
    p.runs[0].font.bold = True
    p.runs[0].font.color.rgb = WHITE
    b.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    text_box(s, 8.6, y + 0.1, 3.9, 1.1, [{"text": f"SDG {num} · {name}", "bold": True, "size": 15, "after": 3},
                                         {"text": why, "size": 14, "color": MUTED}], anchor=MSO_ANCHOR.MIDDLE)
notes(s, "Three goals: monitor, water only when needed, spot sick leaves. Supports SDG 2, 6 and 12.")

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


node(0.65, 2.05, 3.05, 1.15, "ESP32-S3 sensor node", "DHT11 · soil · LDR\nrelay → water pump", GREEN_TINT)
node(0.65, 3.4, 3.05, 1.45, "Raspberry Pi 5 gateway", "rain · water level · Pi Camera\nUSB bridge for the ESP32", GREEN_TINT)
node(4.2, 2.6, 2.2, 1.7, "Mosquitto", "MQTT broker\n9 topics", BLUE_TINT, BLUE)
node(6.95, 3.0, 2.55, 1.85, "brain.py", "clean data\nwatering rules\nOpenCV · alerts", GREEN_TINT)
node(6.95, 2.05, 2.55, 0.7, "Gemini API (cloud)", "plant-health AI", ORANGE_TINT, ORANGE)
node(10.05, 2.05, 2.65, 0.85, "InfluxDB", "time-series DB", GREY_TINT)
node(10.05, 3.05, 2.65, 0.85, "Grafana", "live + history", GREY_TINT)
node(10.05, 4.05, 2.65, 0.8, "Alerts", "Discord · Telegram · LINE", GREY_TINT)
arrow(s, 2.17, 3.21, 2.17, 3.39, both=True)
text_box(s, 2.27, 3.14, 0.8, 0.3, [{"text": "USB", "size": 9, "bold": True, "color": MUTED}])
arrow(s, 3.72, 4.1, 4.18, 3.75, both=True)
arrow(s, 6.42, 3.45, 6.93, 3.85, both=True)
arrow(s, 8.22, 2.98, 8.22, 2.77, both=True)
arrow(s, 9.52, 3.5, 10.03, 2.5)
arrow(s, 9.52, 3.75, 10.03, 3.5)
arrow(s, 9.52, 4.1, 10.03, 4.45)
text_box(s, 0.65, 5.1, 5.9, 2.1, [{"text": "Explanation", "bold": True, "size": 15, "color": GREEN_DARK, "after": 3}] + bullets([
    "ESP32 → USB → Pi → MQTT (Wi-Fi).",
    "brain.py: clean → InfluxDB → rules + AI.",
    "Pump: MQTT → Pi → USB → ESP32 relay.",
], 14, 4))
text_box(s, 6.8, 5.1, 5.9, 2.1, [{"text": "Discussion", "bold": True, "size": 15, "color": GREEN_DARK, "after": 3}] + bullets([
    "Pub/sub: add a sensor, no server change.",
    f"OpenCV every photo (~{cv_ms:.0f} ms), Gemini on demand.",
    "Weak point: one laptop server, no MQTT TLS.",
], 14, 4))
notes(s, "Devices publish to MQTT, brain.py processes and stores in InfluxDB, Grafana shows it. Pump commands go back the same way.")

# ---- 5 14.3 Input / Output
s = S[4]
clear_slide(s)
text_box(s, 0.65, 1.8, 7.5, 0.35, [{"text": "Inputs", "bold": True, "size": 16, "color": GREEN_DARK}])
table(s, 0.65, 2.2, 7.55, [
    ["Source", "Data", "Interface", "Rate"],
    ["DHT11 (ESP32)", "temp °C, humidity %", "digital", "5 s"],
    ["Soil probe (ESP32)", "soil moisture %", "analog", "5 s"],
    ["LDR (ESP32)", "light 0–4095", "analog", "5 s"],
    ["Rain sensor (Pi)", "rain 0 / 1", "digital", "5 s"],
    ["Water level (Pi)", "tank has water 0 / 1", "digital", "5 s"],
    ["Pi Camera", "JPEG 1280×720", "CSI", "30 s"],
    ["Dashboard", "water / photo / ask AI", "button", "on demand"],
], [2.15, 2.45, 1.65, 1.3], size=13, row_h=0.44, first_col_bold=True)
text_box(s, 8.5, 1.8, 4.2, 0.35, [{"text": "Outputs", "bold": True, "size": 16, "color": BLUE}])
table(s, 8.5, 2.2, 4.2, [
    ["Output", "When"],
    ["Pump (relay)", "soil dry & no rain · AI · button"],
    ["Alert", "sick plant · empty tank · too hot"],
    ["Dashboard", "live + history"],
    ["Database", "every message"],
], [1.55, 2.65], size=13, header_fill=BLUE, row_h=0.62, first_col_bold=True)
rect(s, 0.65, 6.15, 12.05, 0.8, fill=GREEN_TINT, radius=True)
text_box(s, 0.85, 6.15, 11.7, 0.8, [{"text": "**Flow:** input → MQTT → brain.py → InfluxDB + decision → pump / alert / dashboard",
                                     "size": 15}], anchor=MSO_ANCHOR.MIDDLE)
notes(s, "Inputs: six sensor types (including the camera) and dashboard buttons. Outputs: pump, alerts, dashboard, database.")

# ---- 6 14.4 Strengths / limitations
s = S[5]
clear_slide(s)
card(s, 0.65, 1.85, 5.85, 3.95, "Strengths", bullets([
    "Cheap: kit parts + free software",
    "Sensors + camera AI together",
    "Saves water: only when dry, not in rain",
    "New sensors are stored automatically",
], 16, 10), size=16, title_size=18)
card(s, 6.85, 1.85, 5.85, 3.95, "Limitations", bullets([
    f"OpenCV only {pct(CV.get('accuracy'))} accurate",
    "Gemini free tier ≈ 20 calls/day per model",
    "Cheap sensors need calibration",
    "One laptop server, MQTT without TLS",
], 16, 10), fill=ORANGE_TINT, title_color=ORANGE, size=16, title_size=18)
card(s, 0.65, 6.0, 12.05, 1.1, "Next steps", "TLS + passwords · AI model trained on our plant · solar power · more plants",
     fill=BLUE_TINT, title_color=BLUE, size=15, title_size=15)
notes(s, "Cheap, smart and water-saving; limited by simple OpenCV, the Gemini quota and one server.")

# ---- 7 14.5 Commercial comparison
s = S[6]
clear_slide(s)
Y, N = "✓", "✗"
table(s, 0.65, 1.9, 12.05, [
    ["", "Plantify (ours)", "Xiaomi Flower Care", "Gardena smart system", "Click & Grow"],
    ["Soil moisture", Y, Y, Y, N],
    ["Temp / light", Y, Y, Y, N],
    ["Auto watering", Y + " rules + AI", N, Y + " schedule", "wick (passive)"],
    ["Camera AI health check", Y, N, N, N],
    ["Rain-aware", Y, N, "–", N],
    ["Open / customisable", Y, N, N, N],
    ["Cost", "Low", "Low", "High", "Medium"],
], [2.45, 2.4, 2.4, 2.4, 2.4], size=15, row_h=0.56, first_col_bold=True)
text_box(s, 0.65, 6.6, 12.05, 0.9, [
    {"text": "**Ours:** camera AI + rain-aware + open, at low cost.     **Theirs:** polished, weather-proof, supported.",
     "size": 15},
])
notes(s, "Only Plantify has a camera AI check and rain-aware watering; commercial products are more polished.")

# ---- 8 15 Video
s = S[7]
crit = [sh for sh in s.shapes if sh.has_text_frame and "Criteria" in sh.text_frame.text]
clear_slide(s, keep_ids=[sh.shape_id for sh in crit])
rect(s, 0.92, 1.85, 7.2, 0.75, fill=GREEN_TINT, radius=True)
_vl = ROOT / "slides" / "video_link.txt"
VIDEO = _vl.read_text(encoding="utf-8").strip() if _vl.exists() else ""
text_box(s, 1.05, 1.85, 7.0, 0.75, [{"text": f"▶  Video: {VIDEO or '(paste link here)'}", "size": 16,
                                     "bold": True, "color": GREEN_DARK}], anchor=MSO_ANCHOR.MIDDLE)
table(s, 0.92, 2.8, 7.2, [
    ["Time", "Scene"],
    ["0:00–0:20", "Problem + team"],
    ["0:20–1:00", "Hardware tour"],
    ["1:00–2:15", "Live demo: dry soil → pump → alert"],
    ["2:15–3:00", "Camera + AI check"],
    ["3:00–3:30", "Grafana history"],
    ["3:30–4:15", "Evaluation"],
    ["4:15–5:00", "Strengths, limits, SDGs"],
], [1.5, 5.7], size=14, row_h=0.44)
notes(s, "Our 5-minute video. (Add the link.)")

# ---- 9 Section Part 1 (keep)
notes(S[8], "Part 1: hardware.")

# ---- 10 item 1: six sensor types
s = S[9]
clear_slide(s)
sensors = [
    ("DHT11", "ESP32 · digital", "Air temp + humidity"),
    ("Soil moisture", "ESP32 · analog", "Water in the soil → %"),
    ("LDR", "ESP32 · analog", "Light level"),
    ("Rain sensor", "Raspberry Pi · digital", "Rain → skip watering"),
    ("Water level", "Raspberry Pi · digital", "Tank empty → no pumping"),
    ("Pi Camera 3", "Raspberry Pi · CSI", "Leaf photos for AI"),
]
PHOTO_KEYS = ["dht11", "soil", "ldr", "rain", "water_level", "camera"]
for i, (name, where, desc) in enumerate(sensors):
    x = 0.65 + (i % 3) * 4.1  # 3 on top, 3 below
    y = 1.85 + (i // 3) * 2.7
    rect(s, x, y, 3.95, 2.55, fill=GREY_TINT, radius=True)
    hw_photo(s, x + 0.15, y + 0.15, 1.5, 2.25, PHOTO_KEYS[i], "photo")
    text_box(s, x + 1.8, y + 0.15, 2.05, 2.3, [
        {"text": name, "bold": True, "size": 17, "after": 3},
        {"text": where, "size": 12, "color": GREEN, "bold": True, "after": 6},
        {"text": desc, "size": 14, "color": MUTED},
    ])
notes(s, "Six sensor types: DHT11, soil and LDR on the ESP32; rain, water level and camera on the Pi.")

# ---- 11 item 2: I2C (no I2C sensor on the current hardware)
s = S[10]
clear_slide(s)
card(s, 0.92, 1.9, 5.4, 1.3, "Status", "No I2C sensor in the current build.", fill=ORANGE_TINT, title_color=ORANGE,
     size=18, title_size=18)
card(s, 0.92, 3.4, 5.4, 1.6, "Ready in code", "pi_gateway.py has I2C drivers (bus 1, pins 3 / 5): plug a sensor "
     "in and it is read automatically.", size=16, title_size=18)
code_box(s, 6.75, 1.9, 5.95, 2.6, '''
from smbus2 import SMBus, i2c_msg
bus = SMBus(1)                         # I2C bus 1

bus.write_i2c_block_data(addr, reg, data)  # write
msg = i2c_msg.read(addr, 6)            # read 6 bytes
bus.i2c_rdwr(msg)
''', size=13, title="devices/pi_gateway.py (I2C, not connected)")
notes(s, "We have no I2C sensor on the final hardware. The gateway code already supports I2C sensors.")

# ---- 12 item 3: sensor node
s = S[11]
clear_slide(s)
text_box(s, 0.92, 1.9, 6.0, 2.6, bullets([
    "**ESP32-S3** sensor node (Arduino)",
    "**DHT11**, **soil**, **LDR** + pump **relay**",
    "JSON every 5 s over **USB** → Pi → MQTT",
], 17, 12))
code_box(s, 0.92, 4.35, 6.0, 1.25, 'plantify/sensor/node1\n{"temp": 25.9, "humidity": 46.0,\n "soil_raw": 2419, "light": 647}',
         size=13)
card(s, 0.92, 5.85, 6.0, 1.3, "Wiring", "DHT11 GPIO7 · soil GPIO5 · LDR GPIO4 · relay GPIO10 · USB → Pi",
     size=13, title_size=14)
hw_photo(s, 7.2, 1.85, 5.42, 5.3, "esp32_node", "Photo of the ESP32 sensor node")
notes(s, "The ESP32 reads three sensors and sends them every 5 seconds over USB to the Pi.")

# ---- 13 item 4: gateway
s = S[12]
clear_slide(s)
text_box(s, 0.92, 1.9, 6.0, 2.6, bullets([
    "**Raspberry Pi 5** gateway",
    "Own sensors: **rain** + **water level** (digital) + **Pi Camera** (CSI)",
    "Bridges the ESP32 (USB) ↔ MQTT",
], 17, 12))
code_box(s, 0.92, 4.35, 6.0, 1.25, 'plantify/sensor/gateway  {"rain": 0, "tank_water": 1}\nplantify/camera/image    JPEG photo', size=13)
card(s, 0.92, 5.85, 6.0, 1.3, "Wiring", "rain DO → GPIO27 · tank S → GPIO17 · camera → CAM port · ESP32 → USB",
     size=13, title_size=14)
hw_photo(s, 7.2, 1.85, 5.42, 5.3, "pi_gateway", "Photo of the Raspberry Pi gateway")
notes(s, "The Pi is the gateway: its own rain and water level sensors and camera, and it bridges the ESP32 to MQTT.")

# ---- 14 item 5: actuator
s = S[13]
clear_slide(s)
text_box(s, 0.92, 1.9, 7.8, 3.4, bullets([
    "**Water pump** via **relay** on the ESP32",
    "MQTT **plantify/cmd/pump** {\"on\": true, \"seconds\": 1}",
    "On when: soil dry & no rain · AI says dry · **Water now** button",
    "Safety: max 20 s, 5-min cooldown, not when the tank is empty",
], 16, 10))
hw_photo(s, 9.0, 1.85, 3.7, 3.0, "pump", "Photo: pump + relay")
chain = [("Decision", "rule / AI / button"), ("MQTT", "cmd/pump"),
         ("Pi → USB", "\"PUMP 1\""), ("ESP32 relay", "pump ON 1 s")]
for i, (t_, b_) in enumerate(chain):
    x = 0.92 + i * 2.0
    card(s, x, 5.55, 1.75, 1.45, t_, b_, size=12, title_size=14, fill=BLUE_TINT if i == 1 else GREEN_TINT,
         title_color=BLUE if i == 1 else GREEN_DARK)
    if i < 3:
        arrow(s, x + 1.76, 6.27, x + 1.99, 6.27)
card(s, 9.0, 5.05, 3.7, 1.95, "Why it counts", "It moves water: it changes the physical world.", size=14, title_size=14)
notes(s, "The actuator is a water pump behind a relay, turned on by the soil rule, the AI or a button.")

# ---- 15 Section Part 2 (keep)
notes(S[14], "Part 2: camera and AI.")

# ---- 16 item 6: camera
s = S[15]
clear_slide(s)
picture(s, ASSETS / "camera_page.png", 0.65, 1.85, 6.6, 5.0, border=True)
text_box(s, 0.65, 6.9, 6.6, 0.35, [{"text": "Live camera panel", "size": 12, "color": MUTED, "italic": True}])
text_box(s, 7.6, 1.9, 5.1, 5.2, bullets([
    "**Pi Camera Module 3**, 1280×720 JPEG",
    "Every 30 s + **Take photo / Ask AI** button",
    "Sent on MQTT **plantify/camera/image**",
], 17, 14))
notes(s, "The Pi Camera sends a photo every 30 seconds, or on a button press, over MQTT.")

# ---- 17 item 7.1: OpenCV
s = S[16]
clear_slide(s)
picture(s, cv_pipeline, 0.65, 1.95, 12.05, 2.55)
steps = [
    ("1  HSV", "resize, blur, BGR → HSV"),
    ("2  Colour masks", "green · yellow · brown"),
    ("3  Plant region", "fill holes, drop background"),
    ("4  Verdict", f"green ≥ {vision.HEALTHY_GREEN_SHARE * 100:.1f} % → healthy"),
]
for i, (h_, b_) in enumerate(steps):
    x = 0.65 + i * 3.05
    card(s, x, 4.7, 2.9, 1.3, h_, b_, size=14, title_size=15)
text_box(s, 0.65, 6.25, 12.05, 0.8, [{"text": f"**OpenCV feature extraction** (no training) · ~{cv_ms:.0f} ms per photo "
                                             f"(~{cv_fps:.0f} fps)", "size": 16}])
notes(s, "OpenCV colour features: the share of green in the plant decides healthy or not.")

# ---- 18 item 7.2: Gemini
s = S[17]
clear_slide(s)
text_box(s, 0.65, 1.9, 6.4, 5.2, [{"text": "Google Gemini API", "bold": True, "size": 18,
                                   "color": GREEN_DARK, "after": 8}] + bullets([
    f"Model **{gem_model}**",
    "In: photo + sensor values",
    "Out: JSON {healthy, needs_water, reason}",
    "Every 20 min, on OpenCV alarm, or **Ask AI**",
    "Result → dashboard, database, pump",
], 16, 11))
ex_img, ex = gemini_example()
if ex_img and ex_img.exists():
    picture(s, ex_img, 7.35, 1.9, 2.1, 2.1, border=True)
    text_box(s, 9.6, 1.95, 3.1, 2.0, [{"text": "Real example", "bold": True, "size": 14, "after": 3},
                                      {"text": ex_img.name, "size": 11, "color": MUTED}])
    reply = json.dumps({"healthy": ex.get("ai_healthy"), "needs_water": ex.get("ai_needs_water"),
                        "status": ex.get("ai_status"), "reason": ex.get("ai_reason")}, indent=1, ensure_ascii=False)
    code_box(s, 7.35, 4.2, 5.35, 2.0, "Gemini reply:\n" + reply.replace('", "', '",\n "'), size=11)
else:
    photo_box(s, 7.35, 1.9, 5.35, 5.2, "run tools/evaluate.py --gemini to add a real example")
notes(s, "Gemini gets the photo plus sensor values and answers with a JSON verdict.")

# ---- 19 item 8: behaviour
s = S[18]
clear_slide(s)
node_s = s


def box(x, y, w, h, t, sub, fill, color=INK):
    rect(node_s, x, y, w, h, fill=fill, radius=True)
    text_box(node_s, x + 0.1, y + 0.05, w - 0.2, h - 0.1, [{"text": t, "bold": True, "size": 16, "color": color, "after": 3},
                                                           {"text": sub, "size": 13, "color": MUTED}], anchor=MSO_ANCHOR.MIDDLE)


box(0.65, 3.05, 2.6, 1.6, "Photo", "Pi Camera → MQTT", GREY_TINT)
box(3.75, 3.05, 2.9, 1.6, "Image result", "OpenCV + Gemini verdict", GREEN_TINT, GREEN_DARK)
arrow(s, 3.27, 3.85, 3.73, 3.85)
outs = [
    ("1  Alert", "sick plant → phone message", ORANGE_TINT, ORANGE),
    ("2  Log", "every verdict → InfluxDB → dashboard", BLUE_TINT, BLUE),
    ("3  Pump", "AI says dry & soil < 60 % & no rain → water", GREEN_TINT, GREEN_DARK),
]
for i, (t, sub, fill, col) in enumerate(outs):
    y = 1.9 + i * 1.45
    box(7.25, y, 5.45, 1.3, t, sub, fill, col)
    arrow(s, 6.67, 3.85, 7.23, y + 0.65)
code_box(s, 0.65, 5.3, 6.0, 1.3, "⚠️ Plant looks unhealthy\nbrowning (green 89%) · AI: 'leaf spots'", size=13,
         title="Example alert")
notes(s, "The image result sends alerts, is logged, and can start the pump.")

# ---- 20 item 9.1: quantitative
s = S[19]
clear_slide(s)
n_ai = AI.get("n", 0)
text_box(s, 0.65, 1.85, 6.0, 2.3, [{"text": "Test data", "bold": True, "size": 16, "color": GREEN_DARK, "after": 4}] + bullets([
    f"**{DS['total']} labelled images** ({DS['healthy']} healthy / {DS['unhealthy']} unhealthy), PlantVillage",
    "OpenCV threshold set on a separate 48 images",
    "Metrics: accuracy, precision, recall, F1, fps",
] + ([f"Gemini: {n_ai} of {DS['total']} images (daily quota)"] if AI and n_ai < DS["total"] else []), 14, 5))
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
    card(s, 0.65, 5.75, 6.0, 1.4, "Takeaway", f"OpenCV ~{CV['fps'] / max(AI['fps'], 1e-9):,.0f}× faster, Gemini "
         f"+{(AI['accuracy'] - CV['accuracy']) * 100:.1f} pts accuracy → OpenCV screens, Gemini confirms.",
         size=14, title_size=14)
picture(s, RESULTS / "confusion_opencv.png", 6.95, 4.8, 2.8, 2.4)
if AI:
    picture(s, RESULTS / "confusion_gemini.png", 9.9, 4.8, 2.8, 2.4)
else:
    picture(s, RESULTS / "speed.png", 9.9, 4.8, 2.8, 2.4)
notes(s, f"{DS['total']} test images: OpenCV is fast but {pct(CV.get('accuracy'))} accurate; Gemini is "
         + (f"{pct(AI.get('accuracy'))} accurate but slow" if AI else "more accurate but slow") + ", so we combine them.")

# ---- 21 item 9.2: qualitative
s = S[20]
clear_slide(s)
text_box(s, 0.65, 1.8, 5.9, 0.4, [{"text": "Successful cases", "bold": True, "size": 16, "color": GREEN_DARK}])
picture(s, RESULTS / "cases_success.jpg", 0.65, 2.25, 5.9, 3.7, border=True)
text_box(s, 6.8, 1.8, 5.9, 0.4, [{"text": "Unsuccessful cases", "bold": True, "size": 16, "color": ORANGE}])
picture(s, RESULTS / "cases_failure.jpg", 6.8, 2.25, 5.9, 3.7, border=True)
text_box(s, 0.65, 6.1, 5.9, 1.1, bullets([
    "Brown / yellow spots: found by both",
    "Healthy green leaves: correct",
], 14, 4))
text_box(s, 6.8, 6.1, 5.9, 1.1, bullets([
    "OpenCV: green-looking diseases, shadows",
    f"Gemini: some healthy leaves called sick",
], 14, 4))
notes(s, "Left: correct cases. Right: failures, such as diseases that keep leaves green, and shadows.")

# ---- 22 Section Part 3 (keep)
notes(S[21], "Part 3: MQTT, server, database, dashboard.")

# ---- 23 item 10: MQTT
s = S[22]
clear_slide(s)
table(s, 0.65, 1.98, 12.05, [
    ["Topic", "Source → receiver", "Purpose"],
    ["plantify/sensor/node1", "ESP32 → Pi → server", "temp, humidity, soil, light"],
    ["plantify/sensor/gateway", "Raspberry Pi → server", "rain + water tank"],
    ["plantify/camera/image", "Pi Camera → server", "photo for OpenCV + Gemini"],
    ["plantify/vision", "server (AI) → dashboard", "plant-health verdict"],
    ["plantify/cmd/pump", "server / button → ESP32", "pump on for N s"],
    ["plantify/pump/state", "ESP32 → server", "pump ON / OFF confirm"],
    ["plantify/cmd/camera", "button → camera", "take a photo now"],
    ["plantify/alert", "server → phone", "warnings"],
    ["plantify/status/<device>", "device → server", "online / offline"],
], [3.2, 3.6, 5.25], size=12, row_h=0.285, first_col_bold=True)
picture(s, ASSETS / "mqtt_topics.png", 0.65, 4.98, 8.0, 2.25, align="left", border=True)
card(s, 8.95, 4.98, 3.75, 2.25, "AI used?", "Yes: photo → OpenCV + Gemini → plantify/vision → can trigger the pump.",
     size=14, title_size=15)
notes(s, "Nine topics: one per data source plus AI results, commands, alerts and device status.")

# ---- 24 item 11: server
s = S[23]
clear_slide(s)
text_box(s, 0.65, 1.85, 5.9, 5.3, bullets([
    "**On-premise:** laptop on the same hotspot",
    "**Docker Compose:** Mosquitto · InfluxDB · Grafana · brain",
    "**brain.py** subscribes plantify/# → clean → store → rules → AI",
], 17, 14))
picture(s, ASSETS / "docker_ps.png", 6.85, 1.85, 5.85, 1.5, align="left", border=True)
code_box(s, 6.85, 3.55, 5.85, 1.6, '''on_message(topic, payload):
  sensor/<device> -> clean -> InfluxDB -> rules
  camera/image    -> OpenCV (+ Gemini) -> vision
  pump/state      -> InfluxDB''', size=11, title="brain.py")
code_box(s, 6.85, 5.35, 5.85, 1.8, 'Example (soil):\nIN  plantify/sensor/node1  {"soil_raw": 2600}\n'
         'OUT InfluxDB sensors  soil_raw=2600, soil=31.6', size=11)
notes(s, "On-premise laptop, Docker Compose, and our brain.py processes every message.")

# ---- 25 item 12: time-series DB
s = S[24]
clear_slide(s)
table(s, 0.65, 1.95, 7.0, [
    ["Measurement", "Fields", "Written when"],
    ["sensors", "temp, humidity, soil, light, rain, tank", "every reading"],
    ["vision", "green %, status, AI verdict", "every photo"],
    ["watering", "seconds, reason", "each watering"],
    ["pump", "on 1 / 0", "pump change"],
    ["alerts", "message", "each alert"],
    ["device_status", "online 1 / 0", "connect / lost"],
], [1.6, 3.7, 1.7], size=12, row_h=0.47, first_col_bold=True)
text_box(s, 0.65, 5.55, 7.0, 1.6, [{"text": "Dashboard query (InfluxQL)", "bold": True, "size": 15, "color": GREEN_DARK, "after": 4},
                                   {"text": "SELECT mean(\"soil\") FROM \"sensors\" WHERE $timeFilter GROUP BY time($__interval)",
                                    "size": 13, "font": "Consolas"}])
picture(s, ASSETS / "influx_query.png", 7.9, 1.95, 4.8, 3.3, align="left", border=True)
card(s, 7.9, 5.5, 4.8, 1.65, "Why time-series?", "Indexed by time → fast range queries and averages.", size=14,
     title_size=14)
notes(s, "InfluxDB stores everything by time; Grafana queries any time range with InfluxQL.")

# ---- 26 item 13: dashboard
s = S[25]
clear_slide(s)
picture(s, ASSETS / "dashboard.png", 0.65, 1.8, 6.9, 5.45, align="left", border=True)
text_box(s, 7.8, 1.85, 4.9, 5.4, bullets([
    "**Live tiles** (5 s): temp, humidity, soil, light, rain, tank, pump, health",
    "**Camera panel:** photo + AI verdict + buttons",
    "**History charts:** any time range",
    "**Logs:** alerts, watering, devices",
    "**Discord bot:** /check /photo /ai /water + phone alerts",
], 16, 12))
notes(s, "Grafana: live tiles, camera with AI result, history charts and logs. Discord bot: /check shows the sensors now, /photo and /ai check the plant, /water runs the pump.")

OUT.parent.mkdir(parents=True, exist_ok=True)
prs.save(str(OUT))
print(f"saved {OUT}")
