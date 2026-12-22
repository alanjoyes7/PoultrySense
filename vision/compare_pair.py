"""Evaluate a bird detector and model4 egg predictions using the same camera frames."""

import argparse
import hashlib
import json
from pathlib import Path

from vision.browser_score import LIMITS, match, metrics, score
from vision.detector_gate import ROOT, Frames, rejection, summarize

RESULTS = ROOT / "runs/detectors/pairs"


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


def compare(paths, split):
    from playwright.sync_api import sync_playwright

    frames = Frames(split)
    h = hashlib.sha256((ROOT / "static/detector.mjs").read_bytes())
    for n, labels in frames.labels.items():
        h.update(json.dumps([n, labels]).encode())
        h.update(frames.read(n))
    dest = RESULTS / split
    dest.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        chrome = pw.chromium.launch(channel="chrome")
        for path in [ROOT / "models/model4.onnx", *paths]:
            model = path.parent.name if path.name == "browser.onnx" else path.stem
            weights = path.read_bytes()
            sha = hashlib.sha256(weights).hexdigest()
            cache = dest / (model + "-predictions.json")
            prev = json.loads(cache.read_text()) if cache.exists() else {}
            if prev.get("sha256") == sha and prev.get("benchmark") == h.hexdigest():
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
                            "benchmark": h.hexdigest(),
                            "boxes": predictions,
                        }
                    )
                )
            if model == "model4":
                baseline = predictions
                base_sha = sha
            combined = combine(predictions, baseline)
            report = {
                "model": model,
                "split": split,
                "frames": len(frames.labels),
                "sha256": sha,
                "egg_sha256": base_sha,
                "benchmark": h.hexdigest(),
                "thresholds": LIMITS,
                "alone": evaluate(frames, predictions),
                "pair": evaluate(frames, combined),
            }
            (dest / (model + ".json")).write_text(json.dumps(report, indent=2))
            print(
                model,
                report["pair"]["scores"]["bird"],
                report["pair"]["false_boxes"],
                flush=True,
            )
        chrome.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--split", choices=["val", "test"], default="val")
    p.add_argument("models", nargs="+", type=Path)
    args = p.parse_args()
    compare(args.models, args.split)
