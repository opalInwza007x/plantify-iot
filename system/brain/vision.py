"""Plant health from a camera image.

Method 1 - OpenCV colour feature extraction (rubric 7.1)
    Convert the image to HSV, find the plant, and measure which share of it is healthy green
    (vs yellow, brown and pale spots). Healthy when green share >= CV_HEALTHY_GREEN_SHARE.
    Fast (about 1 ms per frame), runs on the Raspberry Pi or the server, no internet needed.

Method 2 - Gemini vision API (rubric 7.2)
    Send the image (and the latest sensor values) to Gemini and ask for a JSON verdict:
        {"healthy": bool, "needs_water": bool, "status": "...", "reason": "..."}
"""
import json
import os
import time

import cv2
import numpy as np

# OpenCV hue is 0-179.
HEALTHY_GREEN_SHARE = float(os.environ.get("CV_HEALTHY_GREEN_SHARE", 0.955))
MIN_PLANT_SHARE = 0.02  # below 2 % plant pixels we say "no plant in view"
# Optional region of interest "x,y,w,h" as fractions of the frame, e.g. "0.2,0,0.6,0.8"
CV_ROI = os.environ.get("CV_ROI", "")
OVERLAY_BGR = {"green": (60, 200, 60), "yellow": (0, 215, 255), "brown": (30, 90, 190), "spots": (200, 60, 220)}
_K3 = np.ones((3, 3), np.uint8)
_K7 = np.ones((7, 7), np.uint8)


def shrink(img: np.ndarray, max_side: int) -> np.ndarray:
    h, w = img.shape[:2]
    if max(h, w) <= max_side:
        return img
    s = max_side / float(max(h, w))
    return cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)


def _crop_roi(img: np.ndarray) -> np.ndarray:
    if not CV_ROI:
        return img
    try:
        x, y, w, h = (float(v) for v in CV_ROI.split(","))
    except ValueError:
        return img
    H, W = img.shape[:2]
    x0, y0 = int(x * W), int(y * H)
    x1, y1 = min(W, x0 + int(w * W)), min(H, y0 + int(h * H))
    return img[y0:y1, x0:x1] if x1 > x0 and y1 > y0 else img


def _fill_small_holes(mask: np.ndarray, max_area: float) -> np.ndarray:
    """Fill enclosed holes (lesions inside a leaf) but not big background gaps."""
    n, lab, st, _ = cv2.connectedComponentsWithStats(cv2.bitwise_not(mask), 8)
    H, W = mask.shape
    out = mask.copy()
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if a <= max_area and x > 0 and y > 0 and x + w < W and y + h < H:
            out[lab == i] = 255
    return out


def analyze_colors(bgr: np.ndarray, threshold: float | None = None):
    """Leaf-colour feature extraction. Returns (result dict, masks dict, resized image).

    1. HSV colour masks: green leaf, yellow leaf, brown (dry / lesion) tissue.
    2. Plant region = those pixels, closed + small holes filled, keeping only blobs that contain green
       (so a brown table or a wall is not part of the plant).
    3. Inside the plant region, anything that is not green/yellow/brown counts as "spots" (pale lesions).
       White (glare, variegated leaves), very dark (shadow) and dark-brown (soil) pixels are ignored.
    4. Feature: green share of the plant. Healthy if green share >= threshold.
    """
    threshold = HEALTHY_GREEN_SHARE if threshold is None else threshold
    t0 = time.perf_counter()
    img = shrink(_crop_roi(bgr), 480)
    hsv = cv2.cvtColor(cv2.GaussianBlur(img, (5, 5), 0), cv2.COLOR_BGR2HSV)
    h, s, v = cv2.split(hsv)
    green = (h >= 35) & (h <= 90) & (s >= 35) & (v >= 25)
    green = cv2.morphologyEx(green.astype(np.uint8) * 255, cv2.MORPH_OPEN, _K3) > 0
    yellow = (h >= 20) & (h <= 34) & (s >= 60) & (v >= 80)
    brownish = ((h <= 19) | (h >= 165)) & (s >= 45)
    brown = brownish & (v >= 80) & (v <= 235)
    ignore = ((s < 40) & (v > 160)) | (v < 25) | (brownish & (v < 80))

    coloured = (green | yellow | brown).astype(np.uint8) * 255
    region = cv2.morphologyEx(coloured, cv2.MORPH_CLOSE, _K7)
    region = _fill_small_holes(region, 0.03 * region.size)
    n, lab, st, _ = cv2.connectedComponentsWithStats(region, 8)
    plant = np.zeros(region.shape, bool)
    for i in range(1, n):
        if st[i, 4] < 0.005 * region.size:
            continue
        comp = lab == i
        if green[comp].mean() >= 0.05:
            plant |= comp
    plant &= ~ignore
    masks = {"green": plant & green, "yellow": plant & yellow & ~green, "brown": plant & brown & ~green & ~yellow}
    masks["spots"] = plant & ~(masks["green"] | masks["yellow"] | masks["brown"])
    counts = {k: int(m.sum()) for k, m in masks.items()}
    total_plant = sum(counts.values())
    plant_share = total_plant / region.size
    if total_plant == 0 or plant_share < MIN_PLANT_SHARE:
        shares = {k: 0.0 for k in counts}
        status, healthy = "no plant", None
    else:
        shares = {k: counts[k] / total_plant for k in counts}
        healthy = shares["green"] >= threshold
        worst = max(("yellow", "brown", "spots"), key=lambda k: shares[k])
        status = "healthy" if healthy else {"yellow": "yellowing", "brown": "browning", "spots": "leaf spots"}[worst]
    ms = (time.perf_counter() - t0) * 1000
    result = {
        "green_pct": round(shares["green"] * 100, 1),
        "yellow_pct": round(shares["yellow"] * 100, 1),
        "brown_pct": round(shares["brown"] * 100, 1),
        "spots_pct": round(shares["spots"] * 100, 1),
        "plant_pct": round(plant_share * 100, 1),
        "cv_status": status,
        "cv_healthy": healthy,
        "cv_ms": round(ms, 2),
    }
    return result, masks, img


def render_overlay(img: np.ndarray, masks: dict, result: dict) -> np.ndarray:
    """Grey background + coloured leaf classes + a caption bar (for the dashboard and slides)."""
    grey = cv2.cvtColor(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    out = (grey * 0.35).astype(np.uint8)
    for name, m in masks.items():
        out[m] = OVERLAY_BGR[name]
    status = result.get("cv_status", "?").upper()
    line1 = f"green {result['green_pct']:.0f}%  yellow {result['yellow_pct']:.0f}%  brown {result['brown_pct']:.0f}%  spots {result['spots_pct']:.0f}%"
    line2 = f"-> {status}"
    scale = max(0.35, min(0.8, img.shape[1] / 700))
    th = int(28 * scale) + 6
    out = cv2.copyMakeBorder(out, 0, 2 * th + 6, 0, 0, cv2.BORDER_CONSTANT, value=(25, 25, 25))
    color = (80, 220, 80) if result.get("cv_healthy") else (60, 160, 255)
    base = img.shape[0]
    cv2.putText(out, line1, (6, base + th), cv2.FONT_HERSHEY_SIMPLEX, scale, (230, 230, 230), 1, cv2.LINE_AA)
    cv2.putText(out, line2, (6, base + 2 * th), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1 if scale < 0.6 else 2, cv2.LINE_AA)
    return out


def side_by_side(img: np.ndarray, overlay: np.ndarray) -> np.ndarray:
    pad = overlay.shape[0] - img.shape[0]
    left = cv2.copyMakeBorder(img, 0, max(0, pad), 0, 0, cv2.BORDER_CONSTANT, value=(25, 25, 25))
    return np.hstack([left, overlay])


# ---------------------------------------------------------------- Gemini (AI service)
GEMINI_PROMPT = """You are a plant-care assistant looking at a photo from a home plant-monitoring camera.
Latest sensor readings (may be empty): SENSORS
Judge only what you can see, using the sensors as extra context.
- healthy: true if the visible leaves look healthy (green, firm). false if wilted, drooping, yellowing, browning, spotted, diseased or dry.
- needs_water: true if the plant looks wilted/dry, or the soil moisture reading is clearly low.
- If there is no plant in the photo, set healthy to false and status to "no plant".
Reply with JSON only, no markdown:
{"healthy": true, "needs_water": false, "status": "<2-4 words>", "reason": "<one short sentence>"}"""

_client = None


def is_quota_error(e: Exception) -> bool:
    text = str(e)
    return "429" in text or "RESOURCE_EXHAUSTED" in text


def is_model_error(e: Exception) -> bool:
    """The model name does not exist / is not available for this key."""
    text = str(e)
    return "404" in text or "NOT_FOUND" in text or "not supported" in text.lower()


def gemini_available() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))


def _get_client():
    global _client
    if _client is None:
        from google import genai
        from google.genai import types

        # Gemini sometimes answers 503 "high demand": retry those with short backoff (from Lab 4).
        # Never retry 429 (quota): every retry would use up more of the free daily quota.
        _client = genai.Client(http_options=types.HttpOptions(
            timeout=60_000,
            retry_options=types.HttpRetryOptions(attempts=4, initial_delay=1.0, max_delay=8.0,
                                                 http_status_codes=[408, 500, 502, 503, 504]),
        ))
    return _client


def _parse_json(text: str) -> dict:
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{"):]
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


def ask_gemini(bgr: np.ndarray, sensors: dict | None = None, model: str | None = None) -> dict:
    """Returns ai_* fields. Raises on network/API errors so the caller can decide what to do."""
    from google.genai import types

    model = model or os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    ok, buf = cv2.imencode(".jpg", shrink(bgr, 640), [cv2.IMWRITE_JPEG_QUALITY, 85])
    if not ok:
        raise ValueError("could not encode image")
    prompt = GEMINI_PROMPT.replace("SENSORS", json.dumps(sensors) if sensors else "not available")
    t0 = time.perf_counter()
    resp = _get_client().models.generate_content(
        model=model,
        contents=[prompt, types.Part.from_bytes(data=buf.tobytes(), mime_type="image/jpeg")],
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    ms = (time.perf_counter() - t0) * 1000
    data = _parse_json(resp.text)
    return {
        "ai_healthy": bool(data.get("healthy")),
        "ai_needs_water": bool(data.get("needs_water")),
        "ai_status": str(data.get("status", ""))[:60],
        "ai_reason": str(data.get("reason", ""))[:200],
        "ai_ms": round(ms, 1),
        "ai_model": model,
    }
