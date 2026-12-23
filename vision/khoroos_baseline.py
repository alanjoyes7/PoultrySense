"""Capture the original model4 dashboard outputs for a paired Khoroos benchmark."""

import hashlib
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

from vision.browser_score import score
from vision.detector_gate import Frames, summarize


def capture():
    weights = Path("models/reference.onnx").read_bytes()
    out = Path("runs/khoroos")
    out.mkdir(exist_ok=True, parents=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        for split in ("val", "test"):
            frames = Frames(split)
            boxes = {}
            print(
                split,
                score(
                    browser, weights, frames, frames.labels, observe=boxes.__setitem__
                ),
            )
            data = {
                "sha": hashlib.sha256(weights).hexdigest(),
                "boxes": boxes,
                "summary": summarize(frames, boxes),
                "frame_sha": {
                    name: hashlib.sha256(frames.read(name)).hexdigest()
                    for name in frames.labels
                },
            }
            (out / f"chrome-{split}.json").write_text(json.dumps(data))
        browser.close()


if __name__ == "__main__":
    capture()
