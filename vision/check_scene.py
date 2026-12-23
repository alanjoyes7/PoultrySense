"""Check the deployed trial worker on Chrome validation frames without publishing."""

import hashlib
import json
import time

from playwright.sync_api import sync_playwright

from vision.browser_score import decision, score
from vision.compare_pair import benchmark_hash, evaluate
from vision.detector_gate import ROOT, Frames
from vision.view_study import DIGEST, MODEL, OUT


def main():
    frames = Frames("val")
    benchmark = benchmark_hash(frames)
    weights = MODEL.read_bytes()
    worker = (ROOT / "static/consensus.mjs").read_bytes()
    verifier = (ROOT / "models/scene14.onnx").read_bytes()
    if hashlib.sha256(weights).hexdigest() != DIGEST:
        raise ValueError("Wrong model14 export")
    baseline = json.loads(
        (ROOT / "runs/model14/comparison/val/model14.json").read_text()
    )
    if baseline["benchmark"] != benchmark or baseline["sha256"] != DIGEST:
        raise ValueError("Regenerate the matching baseline first")
    predictions = {}
    start = time.monotonic()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        score(
            browser,
            weights,
            frames,
            frames.labels,
            diagnostic_worker=worker,
            scene_weights=verifier,
            observe=predictions.__setitem__,
        )
        browser.close()
    row = evaluate(frames, predictions)
    row.update(
        split="val",
        frames=len(frames.labels),
        benchmark=benchmark,
        seconds=time.monotonic() - start,
        model=DIGEST,
        verifier=hashlib.sha256(verifier).hexdigest(),
        worker=hashlib.sha256(worker).hexdigest(),
        shed_reasons=decision(baseline["alone"]["shed_only"], row["shed_only"]),
    )
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "browser-val.json").write_text(json.dumps(row, indent=2))
    (OUT / "browser-val-predictions.json").write_text(json.dumps(predictions))
    print(
        row["scores"],
        row["false_boxes"],
        row["egg_check_false_boxes"],
        row["birds_as_eggs"],
        row["reasons"],
        row["shed_reasons"],
        row["seconds"],
    )


if __name__ == "__main__":
    main()
