"""Pick the OpenCV green-share threshold on a CALIBRATION folder (not the test set).

  python tools/calibrate_cv.py                          # uses evaluation/calibration/{healthy,unhealthy}
  python tools/calibrate_cv.py --folder my_plant_photos # your own labelled photos of the real plant

Prints the best threshold. Put it in system/.env as  CV_HEALTHY_GREEN_SHARE=0.xx
and restart the brain (docker compose restart brain).
"""
import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "system" / "brain"))
import vision  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--folder", default=str(ROOT / "evaluation" / "calibration"))
args = ap.parse_args()

greens, labels = [], []
for label in ("healthy", "unhealthy"):
    for p in sorted((Path(args.folder) / label).glob("*")):
        img = cv2.imread(str(p))
        if img is None:
            continue
        res, _, _ = vision.analyze_colors(img)
        greens.append(res["green_pct"] / 100)
        labels.append(int(label == "unhealthy"))
if not greens:
    sys.exit(f"no images in {args.folder}/healthy or /unhealthy")
g, y = np.array(greens), np.array(labels)
best_acc, best_t = 0.0, 0.0
for t in np.round(np.arange(0.50, 0.995, 0.005), 3):
    acc = ((g < t).astype(int) == y).mean()
    if acc > best_acc:
        best_acc, best_t = acc, t
print(f"{len(y)} calibration images: best threshold {best_t:.3f} -> accuracy {best_acc * 100:.1f}%")
print(f"healthy green share: median {np.median(g[y == 0]) * 100:.1f}%  |  unhealthy: median {np.median(g[y == 1]) * 100:.1f}%")
print(f"\nPut this in system/.env:\nCV_HEALTHY_GREEN_SHARE={best_t:.3f}")
