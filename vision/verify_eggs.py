"""Validation-only trial: confirm four-view egg proposals with a YOLO26s pass."""

import argparse
import json
import time
from pathlib import Path

from model_store import digest
from vision.browser_score import LIMITS, decision, iou, score
from vision.compare_pair import benchmark_hash, evaluate
from vision.detector_gate import ROOT, Frames
from vision.view_study import DIGEST, MODEL
from vision.yolo26_trial import normalize


def confirm(proposals, secondary):
    """Match in descending confidence order, with at most one use per confirmation."""
    candidates = [b for b in secondary if b["egg"] and b["score"] >= LIMITS["egg"]]
    kept = []
    for box in proposals:
        if not box["egg"]:
            kept.append(box)
            continue
        overlaps = [iou(box, (1, b["cx"], b["cy"], b["w"], b["h"])) for b in candidates]
        if overlaps and max(overlaps) >= 0.30:
            candidates.pop(overlaps.index(max(overlaps)))
            kept.append(box)
    return kept


def run(path):
    from playwright.sync_api import sync_playwright

    frames = Frames("val")
    base = MODEL.read_bytes()
    verifier = (ROOT / "models/scene14.onnx").read_bytes()
    worker = (ROOT / "static/consensus.mjs").read_bytes()
    if (
        digest(base) != DIGEST
        or digest(verifier)
        != "a6911760b5330d1128aefb165ef7b00190344d9409dc4d47df32d128db55b3e4"
    ):
        raise ValueError(
            "Expected the model1 four-view trial and matching scene checker."
        )
    extra = normalize(path.read_bytes())
    boxes, checks = {}, {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        start = time.monotonic()
        score(
            browser,
            base,
            frames,
            frames.labels,
            diagnostic_worker=worker,
            scene_weights=verifier,
            observe=boxes.__setitem__,
        )
        halfway = time.monotonic()
        # No ground truth used to decide whether to request confirmation.
        selected = {
            k: frames.labels[k]
            for k, rows in boxes.items()
            if any(b["egg"] for b in rows)
        }
        print("Frames needing a second pass:", len(selected), flush=True)
        score(browser, extra, frames, selected, observe=checks.__setitem__)
        end = time.monotonic()
        browser.close()
    confirmed = {k: confirm(rows, checks.get(k, [])) for k, rows in boxes.items()}
    before, after = evaluate(frames, boxes), evaluate(frames, confirmed)
    result = {
        "benchmark": benchmark_hash(frames),
        "split": "val",
        "frames": len(boxes),
        "model": digest(base),
        "worker": digest(worker),
        "scene": digest(verifier),
        "confirmation": digest(extra),
        "confirmation_frames": len(selected),
        "baseline_seconds": halfway - start,
        "additional_seconds": end - halfway,
        "baseline": before,
        "confirmed": after,
        "shed_reasons": decision(before["shed_only"], after["shed_only"]),
    }
    dest = ROOT / "runs/yolo26s" / (digest(extra)[:16] + "-confirmation.json")
    dest.parent.mkdir(exist_ok=True, parents=True)
    dest.write_text(json.dumps(result, indent=2), encoding="utf8")
    for summary in (before, after):
        print(summary["scores"], summary["birds_as_eggs"], summary["reasons"])
    print("Validation only. Report:", dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "path", type=Path, nargs="?", default=ROOT / "runs/yolo26s/pilot-export.onnx"
    )
    run(parser.parse_args().path)
