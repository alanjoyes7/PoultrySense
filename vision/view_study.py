"""Validation-only multiview diagnostic for the active model14 browser export."""

import hashlib
import json

from vision.browser_score import decision, iou, score
from vision.compare_pair import benchmark_hash, evaluate
from vision.detector_gate import ROOT, Frames

OUT = ROOT / "runs/model14/view-study"
MODEL = ROOT / "models/model14.onnx"
DIGEST = "16406c1c3f6bae0c235048c9e584c70dfd38165ca37c2b1d1c0c5fdb310a81db"

# Use the exact RGBA input from the camera benchmark. Decode lower-score
# proposals only inside this diagnostic. Final scores still use camera cutoffs.
VIEWS = """
    const all = [];
    for (const [view, scale, flip] of [[0,1,false],[1,1,true],[2,.82,false],[3,.82,true]]) {
      const width = Math.round(scale*data.width), height = Math.round(scale*data.height);
      const left = Math.floor((416-width)/2), top = Math.floor((416-height)/2);
      let pixels = data.pixels;
      if (view) {
        const canvas = new OffscreenCanvas(416,416);
        const ctx = canvas.getContext("2d");
        ctx.putImageData(new ImageData(data.pixels,416,416),0,0);
        const copy = canvas.transferToImageBitmap();
        ctx.fillStyle="#727272";
        ctx.fillRect(0,0,416,416);
        if (flip) {ctx.translate(2*left+width,0); ctx.scale(-1,1);}
        ctx.drawImage(copy,data.left,data.top,data.width,data.height,left,top,width,height);
        copy.close();
        pixels = ctx.getImageData(0,0,416,416).data;
      }
"""
RETURN = """
      for(const b of decode(result[session.outputNames[0]], {left,top,width,height})) {
        if (flip) {b.cx=1-b.cx; b.x=b.cx-b.w/2;}
        all.push({...b,view});
      }
    }
    self.postMessage({boxes:all});
"""


def predict(frames):
    from playwright.sync_api import sync_playwright

    weights = MODEL.read_bytes()
    if hashlib.sha256(weights).hexdigest() != DIGEST:
        raise ValueError("Expected the verified model14 export")
    worker = (ROOT / "static/detector.mjs").read_text(encoding="utf8")
    worker = (
        worker.replace("const pixels = data.pixels;", VIEWS)
        .replace(
            "self.postMessage({ boxes: decode(result[session.outputNames[0]], data) });",
            RETURN,
        )
        .replace("score < (egg ? 0.25 : 0.36)", "score < 0.12")
    )
    if VIEWS not in worker or RETURN not in worker or "score < 0.12" not in worker:
        raise ValueError("Camera worker changed")
    cache = OUT / "views.json"
    stamp = {
        "worker": hashlib.sha256(worker.encode()).hexdigest(),
        "model": DIGEST,
        "benchmark": benchmark_hash(frames),
    }
    if cache.exists():
        prev = json.loads(cache.read_text())
        if prev["stamp"] == stamp:
            return prev
    boxes = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        score(
            browser,
            weights,
            frames,
            frames.labels,
            observe=boxes.__setitem__,
            diagnostic_worker=worker,
        )
        browser.close()
    result = {"stamp": stamp, "boxes": boxes}
    cache.write_text(json.dumps(result))
    return result


def overlap(a, b):
    return iou(a, (0, b["cx"], b["cy"], b["w"], b["h"]))


def fuse(rows, count, votes, blend):
    # At most one vote per view, and never reuse a vote across clusters.
    pool = sorted((b for b in rows if b["view"] < count), key=lambda b: -b["score"])
    keep = []
    while pool:
        seed = pool.pop(0)
        group = [seed]
        for view in range(count):
            if view == seed["view"]:
                continue
            options = [b for b in pool if b["view"] == view and b["egg"] == seed["egg"]]
            best = max(options, key=lambda b: overlap(seed, b), default=None)
            if best and overlap(seed, best) >= 0.45:
                group.append(best)
                pool.remove(best)
        if len(group) < votes:
            continue
        total = sum(b["score"] for b in group)
        confidence = blend * seed["score"] + (1 - blend) * total / count
        if confidence < (0.25 if seed["egg"] else 0.36):
            continue
        coords = {
            k: sum(b[k] * b["score"] for b in group) / total
            for k in ("cx", "cy", "x", "y", "w", "h")
        }
        keep.append(dict(**coords, egg=seed["egg"], score=confidence))
    result = []
    for box in sorted(keep, key=lambda b: -b["score"]):
        if not any(b["egg"] == box["egg"] and overlap(b, box) > 0.45 for b in result):
            result.append(box)
    return result[:100]


def main():
    frames = Frames("val")
    OUT.mkdir(exist_ok=True, parents=True)
    data = predict(frames)
    reports = {}
    for count, votes, blend in [
        (1, 1, 1),
        (2, 2, 0.5),
        (4, 2, 0.5),
        (4, 3, 0.5),
        (4, 3, 0.75),
        (4, 3, 1),
        (4, 4, 1),
        (4, 4, 0.5),
    ]:
        key = f"{count}views-{votes}votes-{blend}"
        rows = {
            n: fuse(items, count, votes, blend) for n, items in data["boxes"].items()
        }
        report = evaluate(frames, rows)
        reports[key] = report
        report["shed_reasons"] = decision(
            next(iter(reports.values()))["shed_only"], report["shed_only"]
        )
        print(
            key,
            [
                (v["matched"], v["extra"], round(v["f1"], 3))
                for v in report["scores"].values()
            ],
            report["false_boxes"],
            report["egg_check_false_boxes"],
            report["birds_as_eggs"],
            report["shed_reasons"],
        )
    (OUT / "validation.json").write_text(
        json.dumps(
            {
                "split": "val",
                "frames": len(frames.labels),
                "stamp": data["stamp"],
                "trials": reports,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
