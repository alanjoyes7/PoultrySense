"""Build a separate, reproducible YOLO dataset without editing the shed labels."""

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import cv2
import numpy as np
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "dataset/sources" / "detection"
OUT = RAW / "prepared"
COCO = "https://github.com/ultralytics/assets/releases/download/v0.0.0/coco128.zip"


def rows(raw, egg=False):
    result = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        cls, x, y, w, h = map(float, line.split())
        if cls not in (0, 1) or not (
            0 <= x <= 1 and 0 <= y <= 1 and 0 < w <= 1 and 0 < h <= 1
        ):
            raise ValueError(line)
        result.append((1 if egg else int(cls), x, y, w, h))
    return result


class Collection:
    def __init__(self, name):
        self.path = OUT / name
        self.manifest = []
        self.seen = {}
        self.groups = {}
        for split in ("train", "val", "test"):
            for kind in ("images", "labels"):
                (self.path / kind / split).mkdir(parents=True, exist_ok=True)

    def put(self, split, source, key, image, boxes, group):
        if image is None or not image.size:
            raise ValueError(f"Empty image {key}")
        if self.groups.setdefault(group, split) != split:
            raise ValueError(f"Split overlap: {group}")
        if max(image.shape[:2]) > 800:
            scale = 800 / max(image.shape[:2])
            image = cv2.resize(
                image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA
            )
        ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 94])
        if not ok:
            raise ValueError(key)
        digest = hashlib.sha256(encoded).hexdigest()
        if digest in self.seen:
            if self.seen[digest] != split:
                raise ValueError(f"Duplicate across splits {key}")
            return
        self.seen[digest] = split
        stem = source + "_" + key
        path = self.path / "images" / split / (stem + ".jpg")
        encoded.tofile(str(path))
        labels = "".join(" ".join(map(str, b)) + "\n" for b in boxes)
        (self.path / "labels" / split / (stem + ".txt")).write_text(
            labels, encoding="ascii"
        )
        self.manifest.append(
            {
                "split": split,
                "source": source,
                "name": stem,
                "group": group,
                "bird": sum(b[0] == 0 for b in boxes),
                "egg": sum(b[0] == 1 for b in boxes),
                "sha256": digest,
            }
        )

    def save(self):
        # Lists keep previously generated files outside this version's manifest.
        for split in ("train", "val", "test"):
            selected = [r for r in self.manifest if r["split"] == split]
            images = [
                str((self.path / "images" / split / (r["name"] + ".jpg")).resolve())
                for r in selected
            ]
            if len(set(images)) != len(images):
                raise ValueError("Repeated image names")
            (self.path / (split + ".txt")).write_text(
                "\n".join(images) + "\n", encoding="utf8"
            )
            print(
                split,
                len(images),
                dict(Counter(r["source"] for r in selected)),
                "birds",
                sum(r["bird"] for r in selected),
                "eggs",
                sum(r["egg"] for r in selected),
            )
        config = f"path: {self.path.as_posix()}\ntrain: train.txt\nval: val.txt\ntest: test.txt\nnames:\n  0: bird\n  1: egg\n"
        (self.path / "data.yaml").write_text(config, encoding="utf8")
        (self.path / "sources.json").write_text(
            json.dumps(self.manifest, indent=2), encoding="utf8"
        )


def shed(data):
    source = ROOT / "dataset/sources/shed"
    for r in csv.DictReader(
        (source / "manifest.csv").open(encoding="utf-8-sig", newline="")
    ):
        name = Path(r["filename"])
        split = r["split"]
        labels = source / "labels" / split / name.with_suffix(".txt")
        boxes = rows(labels.read_text(encoding="utf-8-sig"))
        image = cv2.imread(str(source / "images" / split / name))
        data.put(split, "shed", name.stem, image, boxes, r["recording"])


def negatives(data):
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / "coco128.zip"
    if not path.is_file():
        result = requests.get(COCO, timeout=90)
        result.raise_for_status()
        path.write_bytes(result.content)
    if (
        hashlib.sha256(path.read_bytes()).hexdigest()
        != "61e5e3028863d8ffc3b81d6a514603954889f0edd5e4b44c4ce60b2da99aeb8e"
    ):
        raise ValueError("COCO128 archive changed")
    with ZipFile(path) as z:
        for index, p in enumerate(
            sorted(x for x in z.namelist() if x.endswith(".jpg"))
        ):
            # Exclude ambiguous food scenes and images containing other birds.
            if index in {0, 27, 28, 37, 46, 73, 105, 110, 116, 117}:
                continue
            key = Path(p).stem
            labels = p.replace("images", "labels").replace(".jpg", ".txt")
            if labels not in z.namelist():
                continue
            items = [
                list(map(float, l.split()))
                for l in z.read(labels).decode().splitlines()
                if l.strip()
            ]
            if any(b[0] == 14 for b in items):
                continue
            image = cv2.imdecode(np.frombuffer(z.read(p), np.uint8), cv2.IMREAD_COLOR)
            group = "coco" + key
            split = "test" if index % 6 == 1 else "val" if index % 6 == 4 else "train"
            persons = [b for b in items if b[0] == 0]
            data.put(
                split, "people" if persons else "background", key, image, [], group
            )
            if persons:
                _, x, y, w, h = max(persons, key=lambda b: b[3] * b[4])
                H, W = image.shape[:2]
                if h * H < 96 or w * W < 38:
                    continue
                for part, offset in [("upper", -0.29), ("lower", 0.30)]:
                    side = max(0.52 * h * H, 0.85 * w * W)
                    cx, cy = x * W, (y + h * offset) * H
                    crop = image[
                        max(0, int(cy - side / 2)) : int(cy + side / 2),
                        max(0, int(cx - side / 2)) : int(cx + side / 2),
                    ]
                    if min(crop.shape[:2]) >= 40:
                        data.put(split, part, key, crop, [], group)
    for i, level in enumerate([0, 24, 57, 91, 114, 146, 177, 205, 231, 255]):
        blank = np.full((360, 640, 3), level, np.uint8)
        data.put(
            "test" if i % 2 == 0 else "val", "blank", str(level), blank, [], f"flat{i}"
        )


def carton(data):
    root = RAW / "eggs" / "data"
    for image in sorted((root / "images").rglob("*.jpg")):
        split = image.parent.name
        labels = root / "labels" / split / image.with_suffix(".txt").name
        boxes = rows(labels.read_text(encoding="utf-8-sig"), egg=True)
        data.put(
            split,
            "carton",
            image.stem,
            cv2.imread(str(image), cv2.IMREAD_REDUCED_COLOR_4),
            boxes,
            "carton" + image.stem,
        )


def crop_labels(boxes, width, height, window):
    """Use the exact pixel window. Skip an entire view if it leaves a sliver."""
    x0, y0, x1, y1 = window
    cw, ch = x1 - x0, y1 - y0
    fixed = []
    for k, x, y, a, b in boxes:
        left = max((x - a / 2) * width, x0)
        right = min((x + a / 2) * width, x1)
        top = max((y - b / 2) * height, y0)
        bottom = min((y + b / 2) * height, y1)
        w, h = right - left, bottom - top
        if w <= 0 or h <= 0:
            continue
        if min(w, h) < 3 or w * h < 0.45 * a * width * b * height:
            return []
        fixed.append(
            (
                k,
                ((left + right) / 2 - x0) / cw,
                ((top + bottom) / 2 - y0) / ch,
                w / cw,
                h / ch,
            )
        )
    return fixed


def crop_views(data):
    """Add at most one fully labelled view per training frame."""
    source = ROOT / "dataset/sources/shed"
    rng = np.random.default_rng(134)
    for sample in list(data.manifest):
        if sample["source"] != "shed" or sample["split"] != "train":
            continue
        label = (
            source / "labels/train" / (sample["name"].removeprefix("shed_") + ".txt")
        )
        image = cv2.imread(str(source / "images/train" / (label.stem + ".jpg")))
        if image is None:
            continue
        h, w = image.shape[:2]
        boxes = rows(label.read_text(encoding="utf-8-sig"))
        if not boxes:
            continue
        size = float(rng.uniform(0.67, 0.92))
        u, v = rng.uniform(0, 1 - size, size=2)
        x0, x1 = int(w * u), int(w * (u + size))
        y0, y1 = int(h * v), int(h * (v + size))
        fixed = crop_labels(boxes, w, h, (x0, y0, x1, y1))
        if fixed:
            cropped = image[y0:y1, x0:x1]
            data.put("train", "shedcrop", label.stem, cropped, fixed, sample["group"])


def quail_eggs(data):
    """Re-annotated single shots from jan-martens0124/quail_egg, CC BY 4.0."""
    paths = sorted((RAW / "quail_egg").rglob("2023*.jpg"))
    if len(paths) != 85:
        raise ValueError("Download the pinned quail_egg set first")
    for line in (
        Path(__file__).with_name("quail_egg_boxes.txt").read_text().splitlines()
    ):
        idx, *coords = map(int, line.split())
        boxes = []
        for x, y, w, h in zip(*[iter(coords)] * 4, strict=True):
            boxes.append((1, x / 150, y / 108, w / 150, h / 108))
        frame = cv2.imread(str(paths[idx]))
        data.put("train", "speckled", str(idx), frame, boxes, "quail-eggs-training")


def checked_archive(filename, expected):
    path = RAW / filename
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != expected:
            raise ValueError("Dataset release changed: " + filename)
    return ZipFile(path)


def outdoor_hens(data, full):
    with checked_archive(
        "chicken-detection.zip",
        "e4ae17d682fd0a51cb22c66ba52f4fe06ee6efca6763e099397c367184bfd7e3",
    ) as archive:
        info = json.loads(archive.read("dataset/train/_annotations.coco.json"))
        for n, image in enumerate(sorted(info["images"], key=lambda i: i["file_name"])):
            if not full and n % 4:
                continue
            frame = cv2.imdecode(
                np.frombuffer(
                    archive.read("dataset/train/" + image["file_name"]), np.uint8
                ),
                1,
            )
            h, w = frame.shape[:2]
            assert (w, h) == (image["width"], image["height"])
            labels = []
            for box in info["annotations"]:
                if box["image_id"] != image["id"]:
                    continue
                x, y, a, b = box["bbox"]
                x1, y1, x2, y2 = max(0, x), max(0, y), min(x + a, w), min(y + b, h)
                if min(x2 - x1, y2 - y1) < 3:
                    continue
                labels.append(
                    (
                        0,
                        (x1 + x2) / (2 * w),
                        (y1 + y2) / (2 * h),
                        (x2 - x1) / w,
                        (y2 - y1) / h,
                    )
                )
            if labels:
                data.put("train", "yard", str(n), frame, labels, "yard-training-only")


def nest_hens(data, full):
    with checked_archive(
        "chicken-nests-eggs-and-hens.zip",
        "8d6f382f61b3e8f8242d47eab8e6099804319bbb2f4cf32c967a77cd97cf25c3",
    ) as z:
        for row in Path(__file__).with_name("nest_boxes.txt").read_text().splitlines():
            i, x, y, r, b = map(int, row.split())
            assert 0 <= x < r <= 100 and 0 <= y < b <= 100
            split = (
                "test" if 975 <= i <= 1001 else "val" if 912 <= i <= 931 else "train"
            )
            if not full and split == "train" and i % 2:
                continue
            name = z.namelist()[i]
            im = cv2.imdecode(
                np.frombuffer(z.read(name), np.uint8), cv2.IMREAD_REDUCED_COLOR_2
            )
            data.put(
                split,
                "nesthen",
                str(i),
                im,
                [(0, (x + r) / 200, (y + b) / 200, (r - x) / 100, (b - y) / 100)],
                "nest-" + split,
            )


def pedestrians(data, full):
    """Keep people in this academic dataset local. No automatic publication."""
    import re

    with checked_archive(
        "PennFudanPed.zip",
        "9095a9613c95586f1c7f2a327d454833d16e0f5e17e5f83d35027ffd315b48e2",
    ) as z:
        for i, p in enumerate(
            sorted(n for n in z.namelist() if "/PNGImages/" in n and n.endswith(".png"))
        ):
            name = Path(p).stem
            # Different streets for training and held-out scores.
            if name.startswith("Fudan"):
                split = "train"
            else:
                split = "val" if int(name[-5:]) <= 25 else "test"
            if split == "train" and not full and i % 2:
                continue
            im = cv2.imdecode(np.frombuffer(z.read(p), np.uint8), 1)
            lines = z.read("PennFudanPed/Annotation/" + name + ".txt").decode("latin1")
            coords = [
                tuple(map(int, coords))
                for coords in re.findall(
                    r": \((\d+), (\d+)\) - \((\d+), (\d+)\)", lines
                )
            ]
            if not coords:
                raise ValueError(p)
            x, y, r, b = max(coords, key=lambda c: (c[2] - c[0]) * (c[3] - c[1]))
            width = max(r - x, int((b - y) * 0.48))
            mid = (x + r) // 2
            views = [
                ("ped", im),
                (
                    "head",
                    im[
                        max(0, y - width // 6) : y + width * 5 // 6,
                        max(0, mid - width // 2) : mid + width // 2,
                    ],
                ),
                (
                    "legs",
                    im[
                        max(0, b - width) : b,
                        max(0, mid - width // 2) : mid + width // 2,
                    ],
                ),
            ]
            for j, (kind, v) in enumerate(views):
                if split == "train" and not full and i // 2 % 3 != j:
                    continue
                if v.size and min(v.shape[:2]) >= 28:
                    data.put(split, kind, name, v, [], name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", default="pilot")
    parser.add_argument("--expanded", action="store_true")
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    if not args.name.isalnum():
        parser.error("Choose a short alphanumeric name")
    collection = Collection(args.name)
    shed(collection)
    negatives(collection)
    carton(collection)
    if args.expanded or args.full:
        crop_views(collection)
        outdoor_hens(collection, args.full)
        nest_hens(collection, args.full)
        pedestrians(collection, args.full)
    if args.full:
        quail_eggs(collection)
    collection.save()
