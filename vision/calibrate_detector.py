"""Diagnostic only. Explore confidence cutoffs on validation without changing the app."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from vision.browser_score import LIMITS, match, metrics, score
from vision.detector_gate import Frames


def scan(frames, predictions, cls):
    # NMS returns descending confidences, so a change of cutoff can only remove
    # a suffix of each image's detections for this class.
    actual = sum(
        sum(row[0] == cls for row in labels) for labels in frames.labels.values()
    )
    events = []
    for name, truth in frames.labels.items():
        subset = []
        matched = 0
        for box in predictions[name]:
            if int(box["egg"]) != cls:
                continue
            subset.append(box)
            hits = match(subset, truth, cls, 0)[0]
            events.append((box["score"], hits - matched, int(not truth)))
            matched = hits
    events.sort(reverse=True)
    tp = negatives = 0
    best = None
    possible = 0
    max_precision = 0
    max_recall = 0
    for i, (cutoff, hit, neg) in enumerate(events, 1):
        tp += hit
        negatives += neg
        if i < len(events) and cutoff == events[i][0]:
            continue
        if negatives:
            break
        m = metrics(tp, i - tp, actual - tp)
        if m["precision"] >= 0.95:
            max_recall = max(max_recall, m["recall"])
            if m["recall"] >= 0.85:
                possible += 1
        if m["recall"] >= 0.85:
            max_precision = max(max_precision, m["precision"])
        if best is None or m["f1"] > best["f1"]:
            best = {"cutoff": cutoff, **m}
    return {
        "passing_cutoffs": possible,
        "best_f1_with_clean_negatives": best,
        "max_recall_at_95_precision": max_recall,
        "max_precision_at_85_recall": max_precision,
    }


def evaluate(path):
    from playwright.sync_api import sync_playwright

    frames = Frames("val")
    worker = (ROOT / "static/detector.mjs").read_text(encoding="utf8")
    expected = "if (score < (egg ? 0.25 : 0.36))"
    if worker.count(expected) != 1:
        raise ValueError("Recheck the worker cutoffs before calibration")
    probe = worker.replace(expected, "if (score < 0.01)")
    predictions = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        score(
            browser,
            path.read_bytes(),
            frames,
            frames.labels,
            observe=predictions.__setitem__,
            diagnostic_worker=probe,
        )
        browser.close()
    result = {key: scan(frames, predictions, cls) for cls, key in enumerate(LIMITS)}
    folder = (
        ROOT
        / "runs"
        / "detectors"
        / (path.parent.name if path.name == "browser.onnx" else path.stem)
    )
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "val-cutoffs.json").write_text(json.dumps(result, indent=2) + "\n")
    print(path, result, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("onnx", type=Path)
    evaluate(parser.parse_args().onnx)
