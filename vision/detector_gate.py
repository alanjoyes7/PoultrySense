"""Run the dashboard detector in Chrome on a fixed, disjoint benchmark."""

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from vision.browser_score import LIMITS, confused_birds, match, score


def target_gaps(report):
    """Aspirational scores, reported separately from release decisions."""
    reasons = []
    for key in LIMITS:
        m = report["scores"][key]
        if not m["precision"] >= 0.95:
            reasons.append(f"{key} precision below 95%")
        if not m["recall"] >= 0.85:
            reasons.append(f"{key} recall below 85%")
    return reasons


def rejection(report):
    """Data and false-alarm checks independent of comparative accuracy."""
    reasons = []
    for key in LIMITS:
        for metric in ("precision", "recall"):
            if not 0 <= report["scores"][key][metric] <= 1:
                reasons.append(f"invalid {key} {metric}")
    if not report["negative_frames"]:
        reasons.append("missing negative images")
    if report["false_boxes"]:
        reasons.append("false detections on negatives")
    if report["egg_check_false_boxes"]:
        reasons.append("egg check fired on negatives")
    if report.get("birds_as_eggs", 0):
        reasons.append("egg predictions overlapping labeled birds")
    return reasons


class Frames:
    def __init__(self, split):
        import cv2
        import numpy as np

        from vision.prepare_detector import OUT, checked_archive, rows

        folder = OUT / "mixed"
        self.labels = {}
        self.sources = {}
        self.images = {}
        if split not in ("val", "test"):
            raise ValueError("Only val and test are held out")
        if not (folder / "sources.json").exists():
            raise ValueError("Prepare the mixed detector dataset first. See GUIDE.md.")
        manifest = json.loads((folder / "sources.json").read_text())
        with ZipFile(ROOT / "dataset/sources/shed/reviewed.zip") as archive:
            wanted = {p for p in archive.namelist() if p.startswith(f"images/{split}/")}
            for r in manifest:
                if r["source"] != "shed" or r["split"] != split:
                    continue
                key = r["name"].removeprefix("shed_")
                filename = f"images/{split}/{key}.jpg"
                if (
                    filename not in wanted
                    or archive.read(filename)
                    != (ROOT / "dataset/sources/shed" / filename).read_bytes()
                ):
                    raise ValueError(
                        "Shed photos changed. Rebuild the benchmark before evaluation."
                    )
                wanted.remove(filename)
                label = f"labels/{split}/{key}.txt"
                if rows(archive.read(label).decode("utf-8-sig")) != rows(
                    (ROOT / "dataset/sources/shed" / label).read_text(
                        encoding="utf-8-sig"
                    )
                ):
                    raise ValueError("Shed labels changed. Rebuild both exports.")
            if wanted:
                raise ValueError(
                    "Rebuild the mixed dataset to include all shed recordings."
                )
        for r in manifest:
            if r["split"] != split:
                continue
            key = r["name"]
            name = key + ".jpg"
            raw = (folder / "images" / split / name).read_bytes()
            if hashlib.sha256(raw).hexdigest() != r["sha256"]:
                raise ValueError(name)
            truth = rows((folder / "labels" / split / (key + ".txt")).read_text())
            if r["source"] == "shed":
                filename = name.removeprefix("shed_")
                raw = (
                    ROOT / "dataset/sources/shed/images" / split / filename
                ).read_bytes()
                if truth != rows(
                    (
                        ROOT
                        / "dataset/sources/shed/labels"
                        / split
                        / Path(filename).with_suffix(".txt")
                    ).read_text(encoding="utf-8-sig")
                ):
                    raise ValueError("Rebuild the mixed dataset after label edits")
            if [sum(b[0] == i for b in truth) for i in range(2)] != [
                r["bird"],
                r["egg"],
            ]:
                raise ValueError(name)
            self.images[name] = raw
            self.labels[name] = truth
            self.sources[name] = r["source"]
        if split == "test":
            # Independent hen egg scenes. The existing shed test has eggs from just one clip.
            with checked_archive(
                "chicken-nests-eggs-and-hens.zip",
                "8d6f382f61b3e8f8242d47eab8e6099804319bbb2f4cf32c967a77cd97cf25c3",
            ) as z:
                for line in (
                    Path(__file__)
                    .with_name("nest_egg_boxes.txt")
                    .read_text()
                    .splitlines()
                ):
                    index, *coords = map(int, line.split())
                    key = f"nestegg_{index}.jpg"
                    frame = cv2.imdecode(
                        np.frombuffer(z.read(z.namelist()[index]), np.uint8),
                        cv2.IMREAD_REDUCED_COLOR_2,
                    )
                    self.images[key] = cv2.imencode(
                        ".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 94]
                    )[1].tobytes()
                    self.sources[key] = "nestegg"
                    self.labels[key] = [
                        (1, x / 144, y / 91, w / 144, h / 91)
                        for x, y, w, h in zip(*[iter(coords)] * 4, strict=True)
                    ]
        with checked_archive(
            "faces.zip",
            "509d763bd2276aa054d260d7f1000e8be212738134f2f83d8ff13bc2adf1c8ec",
        ) as z:
            for s in range(1, 11) if split == "val" else range(11, 41):
                for i in (1, 6):
                    name = f"face_{s}_{i}.png"
                    img = cv2.imdecode(
                        np.frombuffer(z.read(f"s{s}/{i}.pgm"), np.uint8), 1
                    )
                    self.images[name] = cv2.imencode(".png", img)[1].tobytes()
                    self.labels[name] = []
                    self.sources[name] = "face"
        needed = {
            "people",
            "background",
            "head",
            "legs",
            "blank",
            "face",
            "ped",
            "upper",
            "lower",
            "nesthen",
            "shed",
        }
        if not needed.issubset(self.sources.values()):
            raise ValueError("Incomplete benchmark. Rebuild the mixed dataset.")
        if split == "test" and Counter(self.sources.values())["nestegg"] != 20:
            raise ValueError("Missing hen egg test photos")
        if (
            sum(not labels for labels in self.labels.values())
            < {"test": 308, "val": 143}[split]
        ):
            raise ValueError("Missing required negative images")

    def read(self, name):
        return self.images[name]


def summarize(frames, predictions):
    negatives = Counter()
    false = Counter()
    egg_check = 0
    confused = 0
    by_source = defaultdict(Counter)
    for name, truth in frames.labels.items():
        boxes = predictions[name]
        confused += confused_birds(boxes, truth, LIMITS["egg"])
        source = frames.sources[name]
        if not truth:
            negatives[source] += 1
            egg_check += sum(b["egg"] for b in boxes)
        for cls, (key, threshold) in enumerate(LIMITS.items()):
            tp, fp, fn = match(boxes, truth, cls, threshold)
            if not truth and fp:
                false[source] += fp
            by_source[source].update(
                {key + "_matches": tp, key + "_extra": fp, key + "_missed": fn}
            )
    return {
        "birds_as_eggs": confused,
        "negative_frames": sum(negatives.values()),
        "negative_sources": negatives,
        "false_boxes": sum(false.values()),
        "false_by_source": false,
        "egg_check_false_boxes": egg_check,
        "by_source": by_source,
    }


def assess(models, split, *, dashboard=None):
    from playwright.sync_api import sync_playwright

    frames = Frames(split)
    print("Camera worker", split, len(frames.labels), "frames")
    results = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        jobs = {name: (weights, {}) for name, weights in models.items()}
        if dashboard is not None:
            jobs["dashboard"] = dashboard
        for name, (weights, options) in jobs.items():
            predictions = {}
            scores = score(
                browser, weights, frames, frames.labels, observe=predictions.__setitem__, **options
            )
            result = dict(
                split=split,
                frames=len(frames.labels),
                thresholds=LIMITS,
                sha256=hashlib.sha256(weights).hexdigest(),
                scores=scores,
                **summarize(frames, predictions),
            )
            result["target_gaps"] = target_gaps(result)
            if options:
                result["support_sha256"] = {
                    k: hashlib.sha256(v).hexdigest()
                    for k, v in options["balanced"].items()
                }
            result["reasons"] = rejection(result)
            results[name] = result
            folder = ROOT / "runs" / "detectors" / name
            folder.mkdir(exist_ok=True, parents=True)
            (folder / (split + "-gate.json")).write_text(
                json.dumps(result, indent=2) + "\n"
            )
            print(
                name,
                scores,
                "false boxes",
                result["false_boxes"],
                "egg check",
                result["egg_check_false_boxes"],
                result["reasons"],
                flush=True,
            )
        browser.close()
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--split", choices=["val", "test"], default="val")
    p.add_argument("weights", type=Path, nargs="+")
    args = p.parse_args()
    assess(
        {
            (m.parent.name if m.name == "browser.onnx" else m.stem): m.read_bytes()
            for m in args.weights
        },
        args.split,
    )
