"""Evaluate the two plant-health methods on a labelled image folder (rubric 9.1 + 9.2).

  evaluation/dataset/healthy/*.jpg      evaluation/dataset/unhealthy/*.jpg

  python tools/evaluate.py              # OpenCV only (seconds)
  python tools/evaluate.py --gemini     # + Gemini (answers are cached, so re-runs are free)

Writes evaluation/results/: metrics.md, metrics.json, predictions.csv, confusion_*.png,
speed.png, threshold_sweep.png, cases_success.jpg, cases_failure.jpg
"""
import argparse
import csv
import json
import statistics
import sys
import time
from pathlib import Path

import cv2
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "system" / "brain"))
import config  # noqa: E402,F401  (loads system/.env -> GEMINI_API_KEY, GEMINI_MODEL)
import vision  # noqa: E402

IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
ap = argparse.ArgumentParser()
ap.add_argument("--dataset", default=str(ROOT / "evaluation" / "dataset"))
ap.add_argument("--out", default=str(ROOT / "evaluation" / "results"))
ap.add_argument("--gemini", action="store_true", help="also evaluate Gemini (needs GEMINI_API_KEY)")
ap.add_argument("--gemini-interval", type=float, default=5, help="seconds between Gemini calls (rate limit)")
ap.add_argument("--gemini-model", default="", help="default: GEMINI_MODEL from system/.env")
ap.add_argument("--repeat", type=int, default=10, help="OpenCV timing runs per image")
args = ap.parse_args()
out = Path(args.out)
out.mkdir(parents=True, exist_ok=True)

# ------------------------------------------------------------------ data
items = []
for label in ("healthy", "unhealthy"):
    for p in sorted((Path(args.dataset) / label).glob("*")):
        if p.suffix.lower() in IMG_EXT:
            items.append({"file": p, "label": label, "y": int(label == "unhealthy")})
if not items:
    sys.exit(f"No images found. Put photos in {args.dataset}/healthy and {args.dataset}/unhealthy")
n_h = sum(1 for i in items if i["y"] == 0)
print(f"{len(items)} images ({n_h} healthy, {len(items) - n_h} unhealthy)")


def metrics(y_true, y_pred) -> dict:
    tp = sum(1 for t, p in zip(y_true, y_pred) if t == 1 and p == 1)
    tn = sum(1 for t, p in zip(y_true, y_pred) if t == 0 and p == 0)
    fp = sum(1 for t, p in zip(y_true, y_pred) if t == 0 and p == 1)
    fn = sum(1 for t, p in zip(y_true, y_pred) if t == 1 and p == 0)
    n = tp + tn + fp + fn
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    return {"n": n, "tp": tp, "tn": tn, "fp": fp, "fn": fn,
            "accuracy": (tp + tn) / n if n else 0.0, "precision": prec, "recall": rec,
            "f1": 2 * prec * rec / (prec + rec) if prec + rec else 0.0,
            "specificity": tn / (tn + fp) if tn + fp else 0.0}


# ------------------------------------------------------------------ OpenCV
print("OpenCV leaf-colour method ...")
for it in items:
    img = cv2.imread(str(it["file"]))
    it["img"] = img
    vision.analyze_colors(img)  # warm-up
    times = []
    for _ in range(args.repeat):
        t0 = time.perf_counter()
        res, masks, small = vision.analyze_colors(img)
        times.append((time.perf_counter() - t0) * 1000)
    it["cv"] = res
    it["cv_ms"] = statistics.median(times)
    it["cv_pred"] = 0 if res["cv_healthy"] else 1  # "no plant" counts as a problem
    it["overlay"] = vision.render_overlay(small, masks, res)
    it["small"] = small

cv_ms = [it["cv_ms"] for it in items]
y = [it["y"] for it in items]
results = {"dataset": {"total": len(items), "healthy": n_h, "unhealthy": len(items) - n_h},
           "opencv": {**metrics(y, [it["cv_pred"] for it in items]),
                      "threshold_green_share": vision.HEALTHY_GREEN_SHARE,
                      "mean_ms": statistics.mean(cv_ms), "fps": 1000 / statistics.mean(cv_ms),
                      "resolution": "longest side 480 px"}}

# Threshold sweep (how the green-share threshold changes accuracy)
greens = [it["cv"]["green_pct"] / 100 for it in items]
ths = np.round(np.arange(0.40, 0.99, 0.01), 2)
acc = [metrics(y, [0 if g >= t else 1 for g in greens])["accuracy"] for t in ths]
best_t = float(ths[int(np.argmax(acc))])
results["opencv"]["best_threshold_on_this_set"] = best_t
results["opencv"]["best_accuracy_on_this_set"] = max(acc)

# ------------------------------------------------------------------ Gemini
cache_file = out / "gemini_cache.json"
cache = json.loads(cache_file.read_text(encoding="utf-8")) if cache_file.exists() else {}
cache = {k: v for k, v in cache.items() if "error" not in v}  # failed calls are retried
if args.gemini:
    if not vision.gemini_available():
        sys.exit("GEMINI_API_KEY is not set (system/.env or Windows environment variable)")
    model = args.gemini_model or config.GEMINI_MODEL
    print(f"Gemini ({model}) ... cached answers are reused")
    last = 0.0
    # alternate healthy / unhealthy so a partial run (quota) still has both classes
    hs = [i for i in items if i["y"] == 0]
    us = [i for i in items if i["y"] == 1]
    order = [x for pair in zip(hs, us) for x in pair] + hs[len(us):] + us[len(hs):]
    for k, it in enumerate(order, 1):
        key = f"{model}|{it['label']}/{it['file'].name}"
        if key not in cache:
            wait = args.gemini_interval - (time.time() - last)
            if wait > 0:
                time.sleep(wait)
            last = time.time()
            try:
                cache[key] = vision.ask_gemini(it["img"], None, model)
            except Exception as e:
                if vision.is_quota_error(e):
                    print(f"\nGemini quota reached after {k - 1} images. Answers so far are cached; run again later "
                          "(or with another --gemini-model) to continue.")
                    break
                print(f"  {k:3d}/{len(items)} {it['file'].name:45s} -> error: {str(e)[:80]}")
                continue
            cache_file.write_text(json.dumps(cache, indent=1), encoding="utf-8")
            r = cache[key]
            print(f"  {k:3d}/{len(items)} {it['file'].name:45s} -> {r.get('ai_status', r.get('error', ''))[:50]}")
        it["ai"] = cache[key]
else:
    for it in items:  # use cached Gemini answers if a previous --gemini run made them
        want = args.gemini_model or config.GEMINI_MODEL
        hit = [v for k, v in cache.items() if k == f"{want}|{it['label']}/{it['file'].name}"]
        if hit:
            it["ai"] = hit[-1]

ai_items = [it for it in items if it.get("ai") and "error" not in it["ai"]]
for it in ai_items:
    it["ai_pred"] = 0 if it["ai"]["ai_healthy"] else 1
if ai_items:
    ai_ms = [it["ai"]["ai_ms"] for it in ai_items]
    results["gemini"] = {**metrics([it["y"] for it in ai_items], [it["ai_pred"] for it in ai_items]),
                         "model": ai_items[0]["ai"].get("ai_model", config.GEMINI_MODEL),
                         "mean_ms": statistics.mean(ai_ms), "median_ms": statistics.median(ai_ms),
                         "fps": 1000 / statistics.mean(ai_ms),
                         "errors": sum(1 for it in items if it.get("ai") and "error" in it["ai"])}

# ------------------------------------------------------------------ files
(out / "metrics.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
with open(out / "predictions.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["file", "true_label", "green_pct", "yellow_pct", "brown_pct", "spots_pct", "opencv_pred", "opencv_ms",
                "gemini_pred", "gemini_status", "gemini_reason", "gemini_ms"])
    for it in items:
        ai = it.get("ai") or {}
        w.writerow([it["file"].name, it["label"], it["cv"]["green_pct"], it["cv"]["yellow_pct"], it["cv"]["brown_pct"],
                    it["cv"]["spots_pct"],
                    "unhealthy" if it["cv_pred"] else "healthy", round(it["cv_ms"], 2),
                    ("unhealthy" if it["ai_pred"] else "healthy") if "ai_pred" in it else "",
                    ai.get("ai_status", ai.get("error", "")), ai.get("ai_reason", ""), ai.get("ai_ms", "")])


def pct(v):
    return f"{v * 100:.1f}%"


lines = [f"# Plant-health evaluation\n",
         f"Test set: **{len(items)} images** ({n_h} healthy, {len(items) - n_h} unhealthy). Positive class = unhealthy.\n",
         "| Method | Accuracy | Precision | Recall | F1 | Avg time / image | FPS |",
         "|---|---|---|---|---|---|---|"]
for name, key in (("OpenCV leaf colour (HSV)", "opencv"), ("Gemini vision API", "gemini")):
    if key in results:
        r = results[key]
        lines.append(f"| {name} | {pct(r['accuracy'])} | {pct(r['precision'])} | {pct(r['recall'])} | {pct(r['f1'])} "
                     f"| {r['mean_ms']:.1f} ms | {r['fps']:.1f} |")
lines.append(f"\nOpenCV threshold: green share >= {vision.HEALTHY_GREEN_SHARE:.3f}, chosen on a separate calibration set "
             f"(tools/calibrate_cv.py). For reference, the best threshold on this test set would be "
             f"{best_t:.3f} -> {pct(max(acc))}.")
(out / "metrics.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

# ---- charts
plt.rcParams.update({"font.size": 12, "axes.spines.top": False, "axes.spines.right": False})


def confusion_png(r: dict, title: str, path: Path):
    m = np.array([[r["tn"], r["fp"]], [r["fn"], r["tp"]]])
    fig, ax = plt.subplots(figsize=(4.2, 3.8), dpi=150)
    ax.imshow(m, cmap="Greens")
    for (i, j), v in np.ndenumerate(m):
        ax.text(j, i, str(v), ha="center", va="center", fontsize=20, fontweight="bold",
                color="white" if v > m.max() / 2 else "#1a1a1a")
    ax.set_xticks([0, 1], ["healthy", "unhealthy"])
    ax.set_yticks([0, 1], ["healthy", "unhealthy"])
    ax.set_xlabel("Predicted")
    ax.set_ylabel("Actual")
    ax.set_title(f"{title}\naccuracy {r['accuracy'] * 100:.1f}%", fontsize=12)
    for s in ax.spines.values():
        s.set_visible(False)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


confusion_png(results["opencv"], "OpenCV leaf colour", out / "confusion_opencv.png")
if "gemini" in results:
    confusion_png(results["gemini"], "Gemini vision", out / "confusion_gemini.png")

fig, ax = plt.subplots(figsize=(6, 3.6), dpi=150)
ax.plot(ths, [a * 100 for a in acc], color="#2e7d32", lw=2.5)
ax.axvline(vision.HEALTHY_GREEN_SHARE, color="#888", ls="--", lw=1.5)
ax.text(vision.HEALTHY_GREEN_SHARE - 0.01, 52, f"used: {vision.HEALTHY_GREEN_SHARE:.3f}", color="#555", ha="right")
ax.set_xlabel("Green-share threshold (healthy if green share ≥ threshold)")
ax.set_ylabel("Accuracy (%)")
ax.set_ylim(45, 100)
ax.set_title("OpenCV: accuracy vs threshold")
fig.tight_layout()
fig.savefig(out / "threshold_sweep.png")
plt.close(fig)

fig, ax = plt.subplots(figsize=(6, 3.2), dpi=150)
names = ["OpenCV (local)"] + (["Gemini (cloud)"] if "gemini" in results else [])
fps = [results["opencv"]["fps"]] + ([results["gemini"]["fps"]] if "gemini" in results else [])
bars = ax.barh(names, fps, color=["#2e7d32", "#1f78c1"][: len(names)])
ax.set_xscale("log")
ax.set_xlabel("Frames per second (log scale)")
for b, v, ms in zip(bars, fps, [results["opencv"]["mean_ms"]] + ([results["gemini"]["mean_ms"]] if "gemini" in results else [])):
    ax.text(v * 1.08, b.get_y() + b.get_height() / 2, f"{v:.1f} fps  ({ms:.0f} ms)", va="center")
ax.set_xlim(min(fps) / 3, max(fps) * 12)
ax.set_title("Processing speed per image")
fig.tight_layout()
fig.savefig(out / "speed.png")
plt.close(fig)


# ---- success / failure grids (qualitative evaluation)
def tile(it, w=300) -> np.ndarray:
    small = it["small"]
    h = int(small.shape[0] * w / small.shape[1])
    a = cv2.resize(small, (w, h))
    b = cv2.resize(it["overlay"][: small.shape[0]], (w, h))
    pair = np.hstack([a, np.full((h, 4, 3), 255, np.uint8), b])
    cap_h = 84
    canvas = np.full((h + cap_h, pair.shape[1], 3), 255, np.uint8)
    canvas[:h] = pair
    cvp = "unhealthy" if it["cv_pred"] else "healthy"
    ai = it.get("ai") or {}
    aip = ("unhealthy" if it.get("ai_pred") else "healthy") if "ai_pred" in it else "-"
    rows = [(f"Actual: {it['label']}", (30, 30, 30)),
            (f"OpenCV: {cvp} (green {it['cv']['green_pct']:.0f}%)", (40, 140, 40) if it["cv_pred"] == it["y"] else (30, 30, 200)),
            (f"Gemini: {aip} {('- ' + ai.get('ai_status', ''))[:28] if ai.get('ai_status') else ''}",
             (40, 140, 40) if it.get("ai_pred") == it["y"] else ((30, 30, 200) if "ai_pred" in it else (120, 120, 120)))]
    for k, (txt, col) in enumerate(rows):
        cv2.putText(canvas, txt, (6, h + 22 + 25 * k), cv2.FONT_HERSHEY_SIMPLEX, 0.6, col, 1, cv2.LINE_AA)
    return cv2.copyMakeBorder(canvas, 6, 6, 6, 6, cv2.BORDER_CONSTANT, value=(255, 255, 255))


def grid(tiles, cols=3) -> np.ndarray | None:
    if not tiles:
        return None
    hmax = max(t.shape[0] for t in tiles)
    tiles = [cv2.copyMakeBorder(t, 0, hmax - t.shape[0], 0, 0, cv2.BORDER_CONSTANT, value=(255, 255, 255)) for t in tiles]
    while len(tiles) % cols:
        tiles.append(np.full_like(tiles[0], 255))
    return np.vstack([np.hstack(tiles[i:i + cols]) for i in range(0, len(tiles), cols)])


def correct_all(it):
    # also require a clean plant region (< 65 % of the photo), so a "success" is not right for the wrong reason
    return it["cv_pred"] == it["y"] and it.get("ai_pred", it["y"]) == it["y"] and it["cv"]["plant_pct"] < 65


good_h = [it for it in items if correct_all(it) and it["y"] == 0][:2]
good_u = [it for it in items if correct_all(it) and it["y"] == 1]
# prefer different diseases for the success examples
seen, good_u2 = set(), []
for it in good_u:
    tag = it["file"].stem.rsplit("_", 1)[0]
    if tag not in seen:
        seen.add(tag)
        good_u2.append(it)
success = good_h + good_u2[:2]
fail = [it for it in items if it["cv_pred"] != it["y"] or ("ai_pred" in it and it["ai_pred"] != it["y"])]
# 2 cases where OpenCV is wrong + 2 where Gemini is wrong (if there are any)
fail.sort(key=lambda it: it["file"].name)
cv_wrong = [it for it in fail if it["cv_pred"] != it["y"]]
ai_wrong = [it for it in fail if "ai_pred" in it and it["ai_pred"] != it["y"] and it not in cv_wrong[:2]]
fail_pick = (cv_wrong[:2] + ai_wrong[:2]) if ai_wrong else cv_wrong[:4]
for name, chosen in (("cases_success.jpg", success), ("cases_failure.jpg", fail_pick)):
    g = grid([tile(it) for it in chosen], cols=2)
    if g is not None:
        cv2.imwrite(str(out / name), g)

print("\n".join(lines))
print(f"\nResults written to {out}")
