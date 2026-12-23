"""Combine compatible offline training sources, keeping the existing split assignments."""

import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile, ZipInfo

import cv2
import numpy as np


def checked(path, digest):
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != digest:
            raise ValueError(f"Recheck changed annotation source: {path.name}")
    return ZipFile(path)


def decode(raw):
    im = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    if im is None:
        raise ValueError("Image failed to decode")
    return im


def encode(image):
    ok, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 94])
    if not ok:
        raise ValueError("Cannot encode training crop")
    return buf.tobytes()


def normalized(corners):
    x, y, r, b = corners
    if not (0 <= x < r <= 1 and 0 <= y < b <= 1):
        raise ValueError("Bad label bounds")
    return ((x + r) / 2, (y + b) / 2, r - x, b - y)


def egg_box(row):
    # Rectangle or segmentation polygon, normalized in the uncropped photo.
    values = list(map(float, row.split()[1:]))
    if len(values) == 4:
        x, y, w, h = values
        return x - w / 2, y - h / 2, x + w / 2, y + h / 2
    if len(values) < 6 or len(values) % 2 or not all(map(math.isfinite, values)):
        raise ValueError("Invalid egg outline")
    return min(values[::2]), min(values[1::2]), max(values[::2]), max(values[1::2])


def crop(image, rects, window):
    """Only accept crops that retain whole labels. Reject partial objects at edges."""
    h, w = image.shape[:2]
    x, y, r, b = window
    if not (0 <= x < r <= w and 0 <= y < b <= h):
        return None
    boxes = []
    for l, t, right, bottom in rects:
        a, c, d, e = l * w - x, t * h - y, right * w - x, bottom * h - y
        if d <= 0 or e <= 0 or a >= r - x or c >= b - y:
            continue
        if min(a, c, r - x - d, b - y - e) < 0:
            return None
        boxes.append(normalized((a / (r - x), c / (b - y), d / (r - x), e / (b - y))))
    if not boxes:
        return None
    return image[y:b, x:r], boxes


def cage(folder):
    # Full cage frames also show unannotated hens. Only use the egg belt.
    with (
        checked(
            folder / "CageAwareEggDataset_v1.0_images_part01.zip",
            "bcd5ffadeedfc8ff682e8b536c451943f32cc7924c11e7d7dcb6b8034c2afc10",
        ) as images,
        checked(
            folder / "labels.zip",
            "224ece440605e87fb4d4f44425e038f2aae0b68ebeae9ff9f58b02f20d934e56",
        ) as labels,
    ):
        used = set()
        for name in sorted(images.namelist()):
            group = Path(name).name.split("_")[0]
            if group in {"2-35", "2-41", "2-48", "2-55", "2-5"}:
                continue
            if (
                group in used
                or not name.startswith("images/train/")
                or not name.endswith(".jpg")
            ):
                continue
            label = name.replace("images/train/", "labels/train/")[:-4] + ".txt"
            if label not in labels.NameToInfo:
                continue
            rows = labels.read(label).decode("utf-8-sig").splitlines()
            rects = [egg_box(row) for row in rows if row.split()[:1] == ["2"]]
            if len(rects) < 3:
                continue
            top = min(t for _, t, _, _ in rects)
            bottom = max(b for _, _, _, b in rects)
            if bottom - top > 0.135:
                continue
            im = decode(images.read(name))
            h, w = im.shape[:2]
            for x in (w // 4, w // 8, 3 * w // 8, w // 2, w // 16, 0):
                win = (x, int(h * top) - 19, x + w // 3, math.ceil(h * bottom) + 19)
                result = crop(im, rects, win)
                if result and 2 <= len(result[1]) <= 6:
                    used.add(group)
                    yield "belt", group, name, win, encode(result[0]), 1, result[1]
                    break
            if len(used) >= 59:
                break


def conveyor(folder):
    files = sorted(p for p in folder.iterdir() if p.suffix in (".jpg", ".txt"))
    if (
        hashlib.sha256(b"".join(p.read_bytes() for p in files)).hexdigest()
        != "8024cabc391ed60f578339d7d52538819e1e6976a024fdb604032696393ef838"
    ):
        raise ValueError("Conveyor examples changed")
    for path in sorted(folder.glob("*.jpg")):
        im = decode(path.read_bytes())
        rows = [
            s for s in path.with_suffix(".txt").read_text().splitlines() if s.strip()
        ]
        if any(s.split()[0] != "0" for s in rows):
            raise ValueError("Unexpected conveyor class")
        rects = [egg_box(row) for row in rows]
        count = 0
        for x, y, r, b in sorted(rects, key=lambda v: v[1]):
            if min(x, y) < 0.025 or max(r, b) > 0.96:
                continue
            h, w = im.shape[:2]
            win = (
                int(x * w) - 12,
                int(y * h) - 5,
                math.ceil(r * w) + 12,
                math.ceil(y * h) + 314,
            )
            result = crop(im, rects, win)
            if result and len(result[1]) == 3:
                edge = max(v + dy / 2 for _, v, _, dy in result[1])
                win = (
                    *win[:3],
                    min(win[3], win[1] + math.ceil(edge * (win[3] - win[1])) + 3),
                )
                result = crop(im, rects, win)
                yield (
                    "conveyor",
                    "conveyor",
                    path.name,
                    win,
                    encode(result[0]),
                    1,
                    result[1],
                )
                count += 1
                if count == 2:
                    break


# This fixed ChickenDet release marks every annotation iscrowd=1. Include
# only visually screened frames with separate boxes on individual birds.
REVIEWED_FLOCK = {
    "fD10_S20231204060934_E20231204061809_0168.jpg",
    "fD10_S20231204112655_E20231204113529_0015.jpg",
    "fD10_S20231129085134_E20231129090008_0163.jpg",
    "fD9_S20231204163547_E20231204164422_0166.jpg",
    "fD8_S20231126065725_E20231126070600_0047.jpg",
    "fD8_S20231227075623_E20231227080458_0121.jpg",
    "fD16_S20231125190206_E20231125191041_0151.jpg",
    "fD10_S20231205074027_E20231205074902_0017.jpg",
    "fD10_S20231121061955_E20231121062830_0125.jpg",
    "fD10_S20231119192544_E20231119193418_0001.jpg",
    "fD8_S20231229105041_E20231229105915_0017.jpg",
    "fD16_S20231126064605_E20231126065440_0101.jpg",
    "fD10_S20231118065714_E20231118070550_0011.jpg",
    "fD9_S20231127132335_E20231127133209_0117.jpg",
    "fD10_S20231204081820_E20231204082655_0035.jpg",
    "fD6_S20231123074601_E20231123075435_0005.jpg",
    "fD9_S20231125100318_E20231125101152_0006.jpg",
    "fD8_S20231126071436_E20231126072311_0007.jpg",
    "fD8_S20231229101625_E20231229102459_0158.jpg",
    "fD9_S20231128161618_E20231128162452_0111.jpg",
    "fD16_S20231126173720_E20231126174554_0021.jpg",
    "fD9_S20231127160621_E20231127161455_0077.jpg",
    "fD10_S20231206173821_E20231206174657_0092.jpg",
    "fD16_S20231126103727_E20231126104601_0056.jpg",
    "fD10_S20231210151148_E20231210152022_0122.jpg",
    "fD10_S20231125095149_E20231125100023_0006.jpg",
    "fD16_S20231126091146_E20231126092020_0135.jpg",
    "fD9_S20231203180819_E20231203181654_0147.jpg",
    "fD10_S20231205063145_E20231205064020_0009.jpg",
    "fD10_S20231121150257_E20231121151132_0010.jpg",
    "fD9_S20231118141235_E20231118142109_0001.jpg",
    "fD10_S20231203133334_E20231203134208_0138.jpg",
    "fD13_S20231126084009_E20231126084843_0005.jpg",
    "fD9_S20231122082517_E20231122083352_0156.jpg",
}


def chickens(root):
    # Choose at most one photo per additional recording. Exclude existing subsets.
    base = root / "dataset/sources/ChickenVerse"
    existing = {
        p.stem.rsplit("_", 1)[0]
        for sub in ("farm_sample", "images/Train")
        for p in (base / sub).glob("*")
    }
    pen = json.loads(
        (root / "dataset/sources/detection/prepared/hard7B/sources.json").read_text()
    )
    existing.update(r["group"].removeprefix("pen") for r in pen if r["source"] == "pen")
    with ZipFile(base / "ChickenDet.zip") as z:
        raw = z.read("annotations/instances_Train.json")
        if (
            hashlib.sha256(raw).hexdigest()
            != "d55463015f5cb86b7910625eb41f00cd54b59457ad0d1705da011c5009ee1c05"
        ):
            raise ValueError("Changed ChickenDet annotations")
        data = json.loads(raw)
        by_id = defaultdict(list)
        for ann in data["annotations"]:
            if ann["category_id"] != 1:
                raise ValueError("Unexpected ChickenDet category")
            by_id[ann["image_id"]].append(ann)
        count = 0
        for row in sorted(
            data["images"], key=lambda r: (len(by_id[r["id"]]), r["file_name"])
        ):
            name = Path(row["file_name"]).name
            group = Path(name).stem.rsplit("_", 1)[0]
            anns = by_id[row["id"]]
            if (
                name not in REVIEWED_FLOCK
                or group in existing
                or not 1 <= len(anns) <= 8
                or any(a["attributes"]["occluded"] for a in anns)
            ):
                continue
            w, h = row["width"], row["height"]
            boxes = []
            for ann in anns:
                x, y, a, b = ann["bbox"]
                if min(x, y) < 0 or min(a, b) < 8 or x + a > w or y + b > h:
                    break
                boxes.append(normalized((x / w, y / h, (x + a) / w, (y + b) / h)))
            if len(boxes) != len(anns):
                continue
            raw = z.read("images/Train/" + name)
            if decode(raw).shape[:2] != (h, w):
                raise ValueError("ChickenDet size mismatch")
            yield "flock", group, name, None, raw, 0, boxes
            existing.add(group)
            count += 1
            if count >= 85:
                break


def road(folder):
    # The upstream "empty" directory contains a chicken. Use manually drawn boxes.
    positions = {
        6: (0, 55, 21, 88),
        12: (9, 53, 25, 82),
        18: (23, 49, 39, 78),
        24: (31, 46, 51, 79),
        33: (52, 40, 70, 75),
        36: (55, 39, 74, 69),
        42: (70, 40, 88, 69),
        45: (79, 38, 102, 66),
        51: (97, 38, 112, 69),
        54: (99, 37, 120, 68),
        60: (111, 36, 130, 65),
        66: (119, 36, 139, 67),
        69: (28, 25, 82, 135),
        72: (44, 19, 113, 144),
    }
    with checked(
        folder / "chicken-detection-and-tracking-dataset.zip",
        "e23810a568f842a340dc43a065817a3cc8dc1164f70515b32797a660d9d3cef5",
    ) as z:
        names = sorted(
            n for n in z.namelist() if n.startswith("train/") and n.endswith(".jpg")
        )
        for i, coords in positions.items():
            yield (
                "road",
                "road",
                names[i],
                None,
                z.read(names[i]),
                0,
                [normalized([v / 144 for v in coords])],
            )


def integrate(root, out, seen, origins):
    folder = root / "dataset/sources/detection"
    counts = Counter()
    records = {}
    for path, reader in [
        (folder / "cage", cage),
        (folder / "conveyor", conveyor),
        (folder / "chicken-detection-and-tracking-dataset.zip", lambda _: road(folder)),
        (folder.parent / "ChickenVerse/ChickenDet.zip", lambda _: chickens(root)),
    ]:
        if not path.exists():
            continue
        for source, group, name, win, raw, cls, boxes in reader(path):
            digest = hashlib.sha256(raw).hexdigest()
            if digest in seen:
                continue
            seen.add(digest)
            key = source + "_" + digest[:24]
            origins[key] = (source, source + "_" + group, [])
            records[key] = {"source": source, "member": name, "window": win}
            labels = "".join(
                f"{cls} " + " ".join(f"{v:.9f}" for v in b) + "\n" for b in boxes
            )
            out.writestr(ZipInfo("images/train/" + key + ".jpg"), raw)
            out.writestr(ZipInfo("labels/train/" + key + ".txt"), labels)
            counts[source] += 1
    out.writestr(
        ZipInfo("additional-training.json"), json.dumps(records, sort_keys=True)
    )
    return counts
