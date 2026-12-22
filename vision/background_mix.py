"""Create the second model7 training mix without using any benchmark frames."""

import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

import cv2
import numpy as np

from vision.mine_model7 import truth
from vision.prepare_detector import OUT, RAW, ROOT, Collection


def main():
    dest = Collection("hard7B")
    folder = RAW / "coco_people"
    credits = folder / "credits.json"
    if (
        hashlib.sha256(credits.read_bytes()).hexdigest()
        != "d0cd88cc9292e2ee807a133b30a16b128eeaaa60741f7925623b35296d580d24"
    ):
        raise ValueError("Review changed contact sheet before assigning empty labels")
    for im in json.loads(credits.read_text())["images"]:
        if im["id"] in (315492, 163117, 329323):
            continue
        dest.put(
            "train",
            "indoor_people",
            str(im["id"]),
            cv2.imread(str(folder / im["file_name"])),
            [],
            f"coco{im['id']:012d}",
        )
    rng = random.Random(179)
    base = ROOT / "dataset/sources/ChickenVerse"
    with ZipFile(base / "ChickenDet.zip") as z:
        anno = json.loads(z.read("annotations/instances_Train.json"))
        boxes = defaultdict(list)
        for a in anno["annotations"]:
            if a["category_id"] != 1:
                raise ValueError("Unexpected category")
            boxes[a["image_id"]].append(a["bbox"])
        candidates = anno["images"]
        rng.shuffle(candidates)
        seen = {p.stem.rsplit("_", 1)[0] for p in (base / "farm_sample").glob("*")}
        selected = 0
        for im in candidates:
            name = Path(im["file_name"]).name
            group = Path(name).stem.rsplit("_", 1)[0]
            w, h = im["width"], im["height"]
            rects = boxes[im["id"]]
            if (
                group in seen
                or not 2 <= len(rects) <= 12
                or sum(x * y for _, _, x, y in rects) < 0.17 * w * h
            ):
                continue
            raw = z.read("images/Train/" + name)
            img = cv2.imdecode(np.frombuffer(raw, np.uint8), 1)
            if img.shape[:2] != (h, w) or any(
                x < 0 or y < 0 or x + dx > w or y + dy > h or min(dx, dy) < 2
                for x, y, dx, dy in rects
            ):
                continue
            labels = [
                (0, (x + dx / 2) / w, (y + dy / 2) / h, dx / w, dy / h)
                for x, y, dx, dy in rects
            ]
            dest.put("train", "pen", str(im["id"]), img, labels, "pen" + group)
            seen.add(group)
            selected += 1
            if selected == 32:
                break
    dest.save()
    prior = OUT / "hard7"
    paths = [Path(p) for p in (dest.path / "train.txt").read_text().splitlines()]
    scores = json.loads((prior / "negative_scores.json").read_text())
    for path in map(Path, (prior / "train.txt").read_text().splitlines()):
        if not truth(path) and scores[path.name] == 0:
            continue
        if path.stem.startswith("farm_"):
            continue
        paths.append(path)
    held = {
        r["sha256"]
        for r in json.loads((OUT / "all/sources.json").read_text())
        if r["split"] != "train"
    }
    for p in paths:
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
        if digest in held or p.parent.name != "train":
            raise ValueError(p)
        held.add(digest)
    for split in ("val", "test"):
        (dest.path / (split + ".txt")).write_bytes(
            (OUT / "all" / (split + ".txt")).read_bytes()
        )
    (dest.path / "train.txt").write_text("".join(str(p) + "\n" for p in paths))
    summary = {
        "photos": len(paths),
        "negatives": sum(not truth(p) for p in paths),
        "objects": Counter(int(b[0]) for p in paths for b in truth(p)),
        "sources": Counter(p.stem.split("_")[0] for p in paths),
    }
    print(summary)
    (dest.path / "mix.json").write_text(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
