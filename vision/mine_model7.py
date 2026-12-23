"""Rank only training negatives with the actual browser detector, then mix with positives."""

import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

from vision.browser_score import score
from vision.prepare_detector import OUT, ROOT, rows


class Samples:
    def __init__(self, paths):
        self.paths = {p.name: p for p in paths}
        if len(self.paths) != len(paths):
            raise ValueError("Duplicate filename")

    def read(self, name):
        return self.paths[name].read_bytes()


def truth(p):
    return rows(
        (p.parents[2] / "labels/train" / p.with_suffix(".txt").name).read_text()
    )


def main():
    from playwright.sync_api import sync_playwright

    result = OUT / "hard7"
    result.mkdir(exist_ok=True)
    model = (ROOT / ".local/archive/2026-12-22-review/models/model7.onnx").read_bytes()
    if (
        hashlib.sha256(model).hexdigest()
        != json.loads((ROOT / "runs/history/legacy/model7/import.json").read_text())["sha256"]
    ):
        raise ValueError("Wrong starting model")
    source = OUT / "all"
    manifest = json.loads((source / "sources.json").read_text())
    groups = defaultdict(list)
    held = {r["sha256"] for r in manifest if r["split"] != "train"}
    reserved = {r["group"] for r in manifest if r["split"] != "train"}
    for r in manifest:
        if r["split"] == "train":
            if r["group"] in reserved:
                raise ValueError("Split overlap")
            p = source / "images/train" / (r["name"] + ".jpg")
            if hashlib.sha256(p.read_bytes()).hexdigest() != r["sha256"]:
                raise ValueError(p)
            groups[r["source"]].append(p)
    negatives = [p for g in groups.values() for p in g if not truth(p)]
    # Include two positive training controls so the scorer can report both classes.
    controls = [groups["nesthen"][0], groups["speckled"][0]]
    samples = Samples(negatives + controls)
    predicted = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        score(
            browser,
            model,
            samples,
            {p.name: truth(p) for p in negatives + controls},
            observe=predicted.__setitem__,
        )
        browser.close()
    peaks = {
        p.name: max((b["score"] for b in predicted[p.name] if not b["egg"]), default=0)
        for p in negatives
    }
    (result / "negative_scores.json").write_text(json.dumps(peaks, indent=2))
    keep = [p for p in negatives if peaks[p.name] > 0]
    rng = random.Random(734)
    for g in groups.values():
        easy = [p for p in g if peaks.get(p.name) == 0]
        keep.extend(rng.sample(easy, min(7, len(easy))))
    images = keep.copy()
    for key, limit in [
        ("shed", 105),
        ("shedcrop", 58),
        ("nesthen", 26),
        ("yard", 20),
        ("speckled", 14),
        ("carton", 9),
    ]:
        pool = [
            p
            for p in groups[key]
            if truth(p) and (key != "shedcrop" or truth(p)[0][0] == 0)
        ]
        images.extend(rng.sample(pool, min(len(pool), limit)))
    # The farm manifest has already restricted Roboflow quail and ChickenDet to train.
    for prefix, limit in [("rf_", 32), ("farm_", 22)]:
        pool = [
            Path(p)
            for p in (OUT / "farm/train.txt").read_text().splitlines()
            if Path(p).name.startswith(prefix)
        ]
        images.extend(rng.sample(pool, min(len(pool), limit)))
    seen = set()
    for p in images:
        d = hashlib.sha256(p.read_bytes()).hexdigest()
        if d in held or d in seen or p.parent.name != "train":
            raise ValueError(p)
        seen.add(d)
    for split in ("val", "test"):
        (result / (split + ".txt")).write_bytes(
            (source / (split + ".txt")).read_bytes()
        )
    (result / "train.txt").write_text("".join(str(p) + "\n" for p in images))
    (result / "data.yaml").write_text(
        (source / "data.yaml").read_text().replace(source.as_posix(), result.as_posix())
    )
    info = {
        "checked": len(negatives),
        "hard": sum(x > 0 for x in peaks.values()),
        "negatives": len(keep),
        "total": len(images),
        "sources": Counter(p.stem.split("_")[0] for p in images),
        "objects": Counter(int(row[0]) for p in images for row in truth(p)),
    }
    (result / "mix.json").write_text(json.dumps(info, indent=2))
    print(info, flush=True)


if __name__ == "__main__":
    main()
