"""Offline only. Evaluate extra overlapping windows on the same val camera views."""

import hashlib
import json

from playwright.sync_api import sync_playwright

from vision.browser_score import decision, score
from vision.compare_pair import benchmark_hash, evaluate
from vision.detector_gate import ROOT, Frames
from vision.view_study import DIGEST, MODEL, OUT, overlap


def proposals(frames):
    original = (ROOT / "static/consensus.mjs").read_text(encoding="utf8")
    worker = (
        original.replace("view<4; view++", "view<8; view++")
        .replace(
            "const scale = view<2 ? 1 : .82, flip = view%2;",
            """const scale = view<2 ? 1 : view<4 ? .82 : 1.45, flip = view<4 && view%2;""",
        )
        .replace(
            "const left = Math.floor((416-width)/2), top = Math.floor((416-height)/2);",
            """const left = view<4 ? Math.floor((416-width)/2) : data.left + (view%2 ? data.width-width:0);
           const top = view<4 ? Math.floor((416-height)/2) : data.top + (view>=6 ? data.height-height:0);""",
        )
        .replace(
            "all.push({...b,view});",
            """
        if (view>=4) {
          if (left<0 && b.x*width+left<4 || top<0 && b.y*height+top<4 ||
              left+width>416 && (b.x+b.w)*width+left>412 ||
              top+height>416 && (b.y+b.h)*height+top>412) continue;
        }
        if (b.egg || bird>=0) all.push({...b,view});
    """,
        )
        .replace(
            "const keep = fuse(all,true);", "return all; const keep = fuse(all,true);"
        )
    )
    weights = MODEL.read_bytes()
    verifier = (ROOT / "models/scene14.onnx").read_bytes()
    if hashlib.sha256(weights).hexdigest() != DIGEST or "view<8" not in worker:
        raise ValueError("Unexpected worker or model")
    stamp = hashlib.sha256(
        worker.encode() + verifier + weights + benchmark_hash(frames).encode()
    ).hexdigest()
    cache = OUT / "zoom-val.json"
    if cache.exists():
        previous = json.loads(cache.read_text())
        if previous["stamp"] == stamp:
            return previous["boxes"]
    boxes = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        score(
            browser,
            weights,
            frames,
            frames.labels,
            diagnostic_worker=worker,
            scene_weights=verifier,
            observe=boxes.__setitem__,
        )
        browser.close()
    cache.write_text(json.dumps({"stamp": stamp, "boxes": boxes}))
    return boxes


def recover(baseline, items, support, floor):
    keep = list(baseline)
    for b in sorted(items, key=lambda b: -b["score"]):
        if b["view"] < 4 or b["score"] < max(floor, 0.60 if b["egg"] else 0.36):
            continue
        if any(overlap(b, x) > 0.35 for x in keep):
            continue
        other = {
            x["view"]
            for x in items
            if x["egg"] == b["egg"] and x["view"] != b["view"] and overlap(b, x) >= 0.4
        }
        if len(other) >= support:
            keep.append(b)
    return sorted(keep, key=lambda b: -b["score"])[:100]


def main():
    frames = Frames("val")
    baseline = json.loads((OUT / "browser-val.json").read_text())
    if baseline["benchmark"] != benchmark_hash(frames):
        raise ValueError("Update the browser comparison first")
    pred = json.loads((OUT / "browser-val-predictions.json").read_text())
    boxes = proposals(frames)
    trials = {}
    for support in (0, 1, 2):
        for floor in (0.36, 0.5, 0.65):
            proposed = {
                n: recover(pred[n], row, support, floor) for n, row in boxes.items()
            }
            trial = evaluate(frames, proposed)
            trial["vs_trial"] = decision(baseline["shed_only"], trial["shed_only"])
            trials[f"{support}-{floor}"] = trial
            print(
                support,
                floor,
                [(m["matched"], m["extra"]) for m in trial["scores"].values()],
                trial["false_boxes"],
                trial["egg_check_false_boxes"],
                trial["birds_as_eggs"],
            )
    (OUT / "zoom-scores.json").write_text(json.dumps(trials, indent=2))


if __name__ == "__main__":
    main()
