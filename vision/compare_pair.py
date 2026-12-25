"""Evaluate a bird detector and model4 egg predictions using the same camera frames."""

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

from vision.browser_score import LIMITS, match, metrics, score
from vision.browser_score import frames as read_labels
from vision.detector_gate import ROOT, Frames, rejection, summarize, target_gaps

RESULTS = ROOT / "runs/detectors/pairs"


class T4Frames:
    """Use exactly the held-out images shipped to Colab, including the quail set."""

    def __init__(self, split, path=ROOT / "PoultrySense-T4.zip"):
        if split not in ("val", "test"):
            raise ValueError("Only val and test are held out")
        self.images = {}
        self.sources = {}
        with ZipFile(path) as z:
            records = json.loads(z.read("audit.json"))["records"]
            self.labels = read_labels(z, split)
            expected = {
                k
                for k, v in records.items()
                if v["split"] == split and "excluded" not in v
            }
            if expected != self.labels.keys():
                raise ValueError("T4 split does not match the audit manifest")
            for key in self.labels:
                row = records[key]
                data = z.read(key)
                label = z.read(f"labels/{split}/{Path(key).stem}.txt")
                if (
                    hashlib.sha256(data).hexdigest() != row["image"]
                    or hashlib.sha256(label).hexdigest() != row["label"]
                ):
                    raise ValueError(f"Image or label changed since audit: {key}")
                self.images[key] = data
                self.sources[key] = row["source"]

    def read(self, name):
        return self.images[name]


def evaluate(frames, boxes):
    def tally(names):
        return {
            k: metrics(
                *map(
                    sum,
                    zip(*(match(boxes[n], frames.labels[n], cls, t) for n in names)),
                )
            )
            for cls, (k, t) in enumerate(LIMITS.items())
        }

    row = summarize(frames, boxes)
    row["scores"] = tally(frames.labels)
    row["shed_only"] = tally([n for n in frames.labels if frames.sources[n] == "shed"])
    row["affected_negative_frames"] = sum(
        any(b["score"] >= LIMITS["egg" if b["egg"] else "bird"] for b in boxes[n])
        for n, truth in frames.labels.items()
        if not truth
    )
    row["reasons"] = rejection(row)
    row["target_gaps"] = target_gaps(row)
    return row


def combine(birds, eggs):
    if birds.keys() != eggs.keys():
        raise ValueError("Mismatched evaluation images")
    return {
        n: sorted(
            [b for b in birds[n] if not b["egg"]] + [b for b in eggs[n] if b["egg"]],
            key=lambda b: -b["score"],
        )
        for n in eggs
    }


def benchmark_hash(frames):
    h = hashlib.sha256((ROOT / "static/detector.mjs").read_bytes())
    for n, labels in frames.labels.items():
        h.update(json.dumps([n, labels]).encode())
        h.update(frames.read(n))
    return h.hexdigest()


def compare(paths, split, *, t4=False):
    from playwright.sync_api import sync_playwright

    frames = T4Frames(split) if t4 else Frames(split)
    benchmark = benchmark_hash(frames)
    dest = (RESULTS / "t4" if t4 else RESULTS) / split
    dest.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        chrome = pw.chromium.launch(channel="chrome")
        for index, path in enumerate([ROOT / "models/reference.onnx", *paths]):
            model = path.parent.name if path.name == "browser.onnx" else path.stem
            if index and model == "reference":
                raise ValueError(
                    "Use a distinct candidate name, reference is the baseline"
                )
            weights = path.read_bytes()
            sha = hashlib.sha256(weights).hexdigest()
            cache = dest / (model + "-predictions.json")
            prev = json.loads(cache.read_text()) if cache.exists() else {}
            if prev.get("sha256") == sha and prev.get("benchmark") == benchmark:
                predictions = prev["boxes"]
            else:
                predictions = {}
                score(
                    chrome,
                    weights,
                    frames,
                    frames.labels,
                    observe=predictions.__setitem__,
                )
                cache.write_text(
                    json.dumps(
                        {
                            "sha256": sha,
                            "benchmark": benchmark,
                            "boxes": predictions,
                        }
                    )
                )
            if not index:
                baseline = predictions
                base_sha = sha
            combined = combine(predictions, baseline)
            report = {
                "model": model,
                "split": split,
                "dataset": "PoultrySense-T4.zip" if t4 else "mixed with faces",
                "frames": len(frames.labels),
                "sha256": sha,
                "egg_sha256": base_sha,
                "benchmark": benchmark,
                "thresholds": LIMITS,
                "alone": evaluate(frames, predictions),
                "pair": evaluate(frames, combined),
            }
            (dest / (model + ".json")).write_text(json.dumps(report, indent=2))
            for mode in ("alone", "pair") if index else ("alone",):
                outcome = report[mode]
                scores = outcome["scores"]
                name = model if mode == "alone" else model + " birds + reference eggs"
                print(
                    f"{split} | {name} | "
                    + " | ".join(
                        f"{cls} P {m['precision']:.1%} R {m['recall']:.1%}"
                        for cls, m in scores.items()
                    )
                    + f" | false boxes on negatives {outcome['false_boxes']}"
                    + f" | birds called eggs {outcome['birds_as_eggs']}",
                    flush=True,
                )
        chrome.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--split", choices=["val", "test"], default="val")
    p.add_argument("--t4", action="store_true", help="Use the current Colab ZIP")
    p.add_argument("models", nargs="+", type=Path)
    args = p.parse_args()
    compare(args.models, args.split, t4=args.t4)
