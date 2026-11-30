"""Download a small labelled test set from the public PlantVillage dataset.

  python tools/get_test_images.py            # test set: 5 images per class -> 40 healthy + 40 unhealthy
  python tools/get_test_images.py --per-class 3 --seed 2026 --out evaluation/calibration --exclude evaluation/dataset
                                             # separate calibration set (never overlaps the test set)

Source: PlantVillage (Hughes & Salathe, 2015, arXiv:1511.08060), github.com/spMohanty/PlantVillage-Dataset
Images go to evaluation/dataset/<label>/pv_<class>_<n>.jpg. Add your own photos to the same folders:
  evaluation/dataset/healthy/    evaluation/dataset/unhealthy/
"""
import argparse
import http.client
import json
import random
import time
import urllib.parse
import urllib.request
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.github.com/repos/spMohanty/PlantVillage-Dataset/contents/raw/color"
TREES = "https://api.github.com/repos/spMohanty/PlantVillage-Dataset/git/trees/"
RAW = "https://raw.githubusercontent.com/spMohanty/PlantVillage-Dataset/master/raw/color/"

HEALTHY = ["Apple___healthy", "Blueberry___healthy", "Cherry_(including_sour)___healthy", "Grape___healthy",
           "Peach___healthy", "Pepper,_bell___healthy", "Potato___healthy", "Tomato___healthy"]
UNHEALTHY = ["Tomato___Early_blight", "Tomato___Tomato_Yellow_Leaf_Curl_Virus", "Grape___Black_rot",
             "Potato___Early_blight", "Strawberry___Leaf_scorch", "Apple___Black_rot",
             "Orange___Haunglongbing_(Citrus_greening)", "Squash___Powdery_mildew"]

ap = argparse.ArgumentParser()
ap.add_argument("--per-class", type=int, default=5)
ap.add_argument("--seed", type=int, default=575)
ap.add_argument("--out", default=str(ROOT / "evaluation" / "dataset"))
ap.add_argument("--exclude", default="", help="folder whose images must not be downloaded again")
args = ap.parse_args()


def pixel_hash(img) -> str:
    import hashlib
    return hashlib.md5(cv2.resize(img, (64, 64)).tobytes()).hexdigest()


excluded = set()
if args.exclude:
    for f in Path(args.exclude).rglob("*.jpg"):
        im = cv2.imread(str(f))
        if im is not None:
            excluded.add(pixel_hash(im))
random.seed(args.seed)


def get(url: str, tries: int = 4) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "plantify-class-project"})
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except (OSError, http.client.HTTPException):
            if attempt == tries - 1:
                raise
            time.sleep(2 * (attempt + 1))


def short(cls: str) -> str:
    plant, _, cond = cls.partition("___")
    plant = plant.split("_(")[0].split(",")[0].lower()
    cond = cond.split("_(")[0].lower().strip("_").replace(" ", "_")
    return f"{plant}_{cond}"[:40]


# One small listing of the class folders, then the (compact) git tree of each folder we need
folder_sha = {d["name"]: d["sha"] for d in json.loads(get(API)) if d.get("type") == "dir"}
total = 0
for label, classes in (("healthy", HEALTHY), ("unhealthy", UNHEALTHY)):
    out = Path(args.out) / label
    out.mkdir(parents=True, exist_ok=True)
    for cls in classes:
        tree = json.loads(get(TREES + folder_sha[cls]))["tree"]
        files = sorted(f["path"] for f in tree if f["path"].lower().endswith((".jpg", ".jpeg", ".png")))
        random.shuffle(files)
        i = 0
        for name in files:
            if i >= args.per_class:
                break
            dest = out / f"pv_{short(cls)}_{i + 1}.jpg"
            if dest.exists():
                i += 1
                continue
            data = get(RAW + urllib.parse.quote(cls) + "/" + urllib.parse.quote(name))
            img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            if img is None or pixel_hash(img) in excluded:  # not an image, or already in the test set
                continue
            cv2.imwrite(str(dest), img)
            i += 1
            total += 1
        print(f"{label:9s} {cls}")
print(f"downloaded {total} new images into {args.out}")
