"""Prepare a training-only transfer experiment, preserving the farm benchmark."""

import hashlib
import json
import random
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

import cv2

from vision.prepare_detector import OUT, ROOT, Collection

DATA = ROOT / "dataset/sources"
GIT_REVISION = "1f1bab335e76ba588359ab5ce8a71c6cc0e12b0a"


def github():
    """Verify the published PNG/XML pairs against the pinned repository tree."""
    from concurrent.futures import ThreadPoolExecutor

    import requests

    url = "https://api.github.com/repos/TaherehZarratEhsan/Chicken-Behavior-Analysis"
    res = requests.get(f"{url}/git/trees/{GIT_REVISION}?recursive=1", timeout=45)
    res.raise_for_status()
    tree = res.json()
    if tree["sha"] != GIT_REVISION:
        raise ValueError("Unexpected revision")

    def get(item):
        name = Path(item["path"])
        if name.parent.as_posix() not in ("img", "xml") or name.suffix not in (
            ".png",
            ".xml",
        ):
            return
        dest = DATA / "ChickenBehavior" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.is_file():
            r = requests.get(
                f"https://raw.githubusercontent.com/TaherehZarratEhsan/Chicken-Behavior-Analysis/{GIT_REVISION}/{name.as_posix()}",
                timeout=60,
            )
            r.raise_for_status()
            raw = r.content
        else:
            raw = dest.read_bytes()
        if hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest() != item["sha"]:
            raise ValueError(name)
        if not dest.exists():
            dest.write_bytes(raw)

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(get, tree["tree"]))


def add_boxes(dataset, source, path, rectangles, shape, crop):
    frame = cv2.imread(str(path))
    if frame is None or frame.shape[:2] != shape:
        raise ValueError(path)
    h, w = shape
    # Retain a central view of crowded pens at a useful pixel scale.
    if crop:
        dx, dy = w // 4, h // 4
        frame = frame[dy : h - dy, dx : w - dx]
    else:
        dx = dy = 0
    hh, ww = frame.shape[:2]
    labels = []
    for x, y, r, b in rectangles:
        if not (0 <= x < r <= w + 1 and 0 <= y < b <= h + 1):
            raise ValueError((path, x, y, r, b))
        left, right = max(0, x - dx), min(ww, r - dx)
        top, bot = max(0, y - dy), min(hh, b - dy)
        if min(right - left, bot - top) < 3:
            continue
        labels.append(
            (
                0,
                (left + right) / (2 * ww),
                (top + bot) / (2 * hh),
                (right - left) / ww,
                (bot - top) / hh,
            )
        )
    if not labels:
        raise ValueError(path)
    dataset.put(
        "train",
        source,
        path.stem,
        frame,
        list(dict.fromkeys(labels)),
        source + "-train",
    )


def training_sources(dataset):
    files = sorted((DATA / "ChickenBehavior/xml").glob("*.xml"))
    if len(files) != 20:
        raise ValueError("Download all 20 annotated frames first")
    for file in files:
        a = ET.parse(file).getroot()
        if any(e.text != "0" for e in a.findall("object/name")):
            raise ValueError(file)
        boxes = [
            [int(b.findtext(t)) for t in ("xmin", "ymin", "xmax", "ymax")]
            for b in a.findall("object/bndbox")
        ]
        shape = tuple(int(a.findtext("size/" + t)) for t in ("height", "width"))
        add_boxes(
            dataset,
            "behavior",
            DATA / "ChickenBehavior/img" / (file.stem + ".png"),
            boxes,
            shape,
            True,
        )
    cv = DATA / "ChickenVerse"
    data = json.loads((cv / "annotations/instances_Train.json").read_bytes())
    print("ChickenDet categories", data["categories"])
    if len(data["categories"]) != 1:
        raise ValueError("Check class map")
    images = {Path(r["file_name"]).name: r for r in data["images"]}
    boxes = defaultdict(list)
    for a in data["annotations"]:
        x, y, w, h = a["bbox"]
        boxes[a["image_id"]].append((x, y, x + w, y + h))
    paths = sorted((cv / "images/Train").glob("*"))
    if len(paths) != 24:
        raise ValueError("Complete the ChickenDet sample download first")
    for i, path in enumerate(paths):
        info = images[path.name]
        add_boxes(
            dataset,
            "chickendet",
            path,
            boxes[info["id"]],
            (info["height"], info["width"]),
            i % 2 == 0,
        )


def farm_photos(data):
    from vision.farm_sample import verified_sample

    root = DATA / "ChickenVerse"
    paths = verified_sample(root)
    coco = json.loads((root / "annotations/instances_Train.json").read_bytes())
    images = {Path(r["file_name"]).name: r for r in coco["images"]}
    boxes = defaultdict(list)
    for row in coco["annotations"]:
        if row["category_id"] != 1:
            raise ValueError("Expected single-class chicken annotations")
        x, y, w, h = row["bbox"]
        boxes[row["image_id"]].append((x, y, x + w, y + h))
    for path in paths:
        im = images[path.name]
        add_boxes(
            data, "farm", path, boxes[im["id"]], (im["height"], im["width"]), False
        )


def prepare(farm=False):
    local = OUT / "all"
    rng = random.Random(27)
    data = Collection("farm" if farm else "transfer")
    if farm:
        farm_photos(data)
    else:
        training_sources(data)
    groups = defaultdict(list)
    for r in json.loads((local / "sources.json").read_text()):
        if r["split"] == "train":
            groups[r["source"]].append(local / "images/train" / (r["name"] + ".jpg"))
    # Retain all farm frames, small egg scenes and a mixture of negative sources.
    caps = {
        "shed": 105000,
        "shedcrop": 60,
        "carton": 32,
        "speckled": 35,
        "nesthen": 15,
        "yard": 12,
    }
    if farm:
        caps.update(shedcrop=103, carton=16, nesthen=12, yard=10)
    for key, paths in sorted(groups.items()):
        groups[key] = rng.sample(
            paths, min(len(paths), caps.get(key, 20 if farm else 14))
        )
    # Use quail examples only from the training split of the latest local export.
    from zipfile import ZipFile

    quail = DATA / "roboflow/Quail Detector.v7i.yolov8.zip"
    with ZipFile(quail) as z:
        paths = []
        for n in z.namelist():
            if not n.startswith("train/images/") or not n.endswith(".jpg"):
                continue
            digest = hashlib.sha256(z.read(n)).hexdigest()
            path = OUT / "roboflow/images/train" / ("rf_" + digest[:32] + ".jpg")
            if (
                path.exists()
                and hashlib.sha256(path.read_bytes()).hexdigest() == digest
            ):
                paths.append(path)
        groups["quail"] = rng.sample(
            sorted(set(paths)), min(32 if farm else 55, len(set(paths)))
        )
    external = data.manifest
    data.save()
    for r in external:
        groups[r["source"]].append(data.path / "images/train" / (r["name"] + ".jpg"))
    paths = [p for items in groups.values() for p in items]
    holdout = {
        r["sha256"]
        for r in json.loads((local / "sources.json").read_text())
        if r["split"] != "train"
    }
    seen = set()
    counts = Counter()
    for p in paths:
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
        if digest in holdout or digest in seen:
            raise ValueError("Duplicate " + p.name)
        seen.add(digest)
        labels = (p.parents[2] / "labels/train" / (p.stem + ".txt")).read_text().strip()
        if not labels:
            counts["negative"] += 1
        else:
            counts.update(
                "egg" if line.startswith("1 ") else "bird"
                for line in labels.splitlines()
            )
    (data.path / "train.txt").write_text(
        "".join(str(p) + "\n" for p in paths), encoding="utf8"
    )
    for s in ("val", "test"):
        (data.path / (s + ".txt")).write_bytes((local / (s + ".txt")).read_bytes())
    summary = {
        "images": len(paths),
        "sources": {k: len(v) for k, v in groups.items()},
        "counts": counts,
    }
    (data.path / "mix.json").write_text(json.dumps(summary, indent=2))
    print(summary)


if __name__ == "__main__":
    import sys

    if "--fetch-github" in sys.argv:
        github()
    prepare(farm="--farm" in sys.argv)
