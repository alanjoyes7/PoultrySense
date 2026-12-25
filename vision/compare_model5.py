"""Compare live Balanced with optional Model5 on local validation frames in Chrome.

This is a replay, never an installation or promotion. All URLs are intercepted.
The two paths share sessions but never share a frame or detections. Warm up both,
alternate first runner, and time inside the worker, including preprocessing.
"""

import argparse
import hashlib
import json
import statistics
import sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from model_store import digest
from vision.browser_score import ASSETS, ORIGIN, START, decision
from vision.compare_pair import benchmark_hash, evaluate
from vision.detector_gate import ROOT, Frames
from vision.yolo26_trial import bird_slices

OUT = ROOT / "runs/model5/combo"
ROI = OUT.parent / "diagnostics/roi-scores.json"
MODELS = {
    "/weights": ROOT / "models/trial/balanced.onnx",
    "/model3": ROOT / "models/trial/model3.onnx",
    "/check": ROOT / "models/trial/verify.onnx",
    "/cage": ROOT / "models/trial/cage.onnx",
    "/model5": ROOT / "models/trial/model5.onnx",
}
SHA = "d4aa2f9d37d3c055e9472b53c36a6fc5d649533572eb272978f4e80fce5429f9"
WORKER = ROOT / "static/balanced.mjs"
MODULE = WORKER.with_name("model5_fusion.mjs")
GPU_ASSETS = {
    "/static/ort/" + asset
    for asset in (
        "ort.webgpu.min.mjs",
        "ort-wasm-simd-threaded.jsep.mjs",
        "ort-wasm-simd-threaded.jsep.wasm",
    )
}
CLIPS = ("1cc138c80bd95ef5", "f257e1b538e1ca3b", "5c5ac85f22063432", "4a1db594b619aa92")
NAMES = ("balanced", "fusion")

TIMED = """
const begin=performance.now();
const result=data.fusion ? await fusion.evaluate(data) : {boxes:await evaluate(data),path:"balanced"};
const boxes={...result,ms:performance.now()-begin};
"""


def worker_source():
    """Instrument timing only. Both paths come from the shipped worker."""
    source = WORKER.read_text(encoding="utf8")
    old = "const boxes=fusion ? (await fusion.evaluate(data)).boxes : await evaluate(data);"
    if source.count(old) != 1:
        raise ValueError("Balanced changed. Check the replay hook.")
    return source.replace(old, TIMED)


START_PAIR = (
    START.replace("30000", "120000")
    .replace(
        "clearTimeout(timer);",
        "if(e.data.preview){previews.push(e.data.preview);return;}clearTimeout(timer);",
    )
    .replace("async () => {", "async gpu => {window.previews=[];window.seq=0;")
    .replace(
        "await send({model}, [model]);",
        """
    const [model3,check,cage,model5]=await Promise.all(['/model3','/check','/cage','/model5'].map(async u=>(await fetch(u)).arrayBuffer()));
    const ready=await send({model,model3,check,cage,model5,gpu,parallel:!gpu},[model,model3,check,cage,model5]);
    if(!ready.ready || !!ready.gpu!==gpu)throw Error("Backend mismatch");
    return ready;""",
    )
)
PAIR = """async reverse=>{
  const blob=await (await fetch('/frame')).blob();
  const out={};
  for(const fusion of (reverse ? [true,false] : [false,true])){
    const bitmap=await createImageBitmap(blob);
    const ratio=416/Math.max(bitmap.width,bitmap.height);
    const width=Math.round(bitmap.width*ratio),height=Math.round(bitmap.height*ratio);
    const left=Math.floor((416-width)/2),top=Math.floor((416-height)/2);
    const {boxes}=await send({bitmap,width,height,left,top,fusion,moving:true,frame:++seq},[bitmap]);
    if(!boxes || boxes.path==="fallback") throw Error("Incomplete trial");
    out[fusion?"fusion":"balanced"]={...boxes,previews:previews.splice(0)};
  }
  return out;
}"""


def clip_paths():
    paths = {}
    for p in (ROOT / "videos").glob("*2026-12-25*"):
        if p.is_file():
            with p.open("rb") as stream:
                key = hashlib.file_digest(stream, "sha256").hexdigest()[:16]
            if key in CLIPS:
                paths[CLIPS.index(key) + 6] = p
    if len(paths) != len(CLIPS):
        raise ValueError(
            "Missing original cage clips. Omit --cages to score validation only."
        )
    return paths


def cages():
    import cv2

    for i, path in sorted(clip_paths().items()):
        video = cv2.VideoCapture(str(path))
        try:
            for at in range(45, int(video.get(cv2.CAP_PROP_FRAME_COUNT)), 90):
                video.set(cv2.CAP_PROP_POS_FRAMES, at)
                ok, image = video.read()
                if not ok:
                    raise ValueError(f"Failed reading clip {i} at {at}")
                yield f"{i}_{at}.png", cv2.imencode(".png", image)[1].tobytes()
        finally:
            video.release()


def replay(frames, args):
    from playwright.sync_api import sync_playwright

    source = worker_source()
    body = b""

    def serve(route):
        url = route.request.url
        if not url.startswith(ORIGIN + "/"):
            return route.abort()
        path = urlsplit(url).path
        if path == "/":
            return route.fulfill(body="<!doctype html>", content_type="text/html")
        if path == "/frame":
            return route.fulfill(
                body=body,
                content_type="image/png"
                if body.startswith(b"\x89PNG")
                else "image/jpeg",
            )
        if path == "/static/detector.mjs":
            return route.fulfill(body=source, content_type="text/javascript")
        if path in MODELS:
            return route.fulfill(
                path=MODELS[path], content_type="application/octet-stream"
            )
        if path in ASSETS | GPU_ASSETS:
            mime = "application/wasm" if path.endswith(".wasm") else "text/javascript"
            return route.fulfill(path=ROOT / path[1:], content_type=mime)
        return route.abort()

    def stream():
        if args.cages:
            yield from cages()
        for k in frames.labels:
            yield k, frames.read(k)

    with sync_playwright() as pw:
        chrome = pw.chromium.launch(channel="chrome")
        page = chrome.new_page(service_workers="block")
        page.route("**/*", serve)
        page.goto(ORIGIN + "/")
        info = page.evaluate(START_PAIR, args.gpu)
        info["chrome"] = chrome.version
        print(info, flush=True)
        # Warm shader caches on a flock, eggs and a cage before timing.
        for cls in (0, 1):
            key = max(
                frames.labels, key=lambda k: sum(r[0] == cls for r in frames.labels[k])
            )
            body = frames.read(key)
            page.evaluate(PAIR, False)
        records = {}
        for i, (key, body) in enumerate(stream()):
            if i == 0:
                page.evaluate(PAIR, False)
            records[key] = page.evaluate(PAIR, bool(i % 2))
            if i % 25 == 0:
                print(i + 1, "frames paired", flush=True)
        chrome.close()
    return info, records


def timing(records, keys, name):
    ms = sorted(records[k][name]["ms"] for k in keys)
    if not ms:
        return None
    return {
        "frames": len(ms),
        "median_ms": round(statistics.median(ms), 2),
        "p90_ms": round(ms[(9 * len(ms) - 1) // 10], 2),
        "mean_ms": round(statistics.mean(ms), 2),
    }


def region_hits(regions, rows, egg):
    # An observed centre in a small manually marked region. This is not IoU
    # ground truth. These same-session recordings cannot enter release scores.
    def hit(box, x, y, w, h):
        return (
            box["egg"] == egg
            and box["score"] >= (0.60 if egg else 0.36)
            and abs(box["cx"] * 424 - x) <= w / 2
            and abs(box["cy"] * 239 - y) <= h / 2
        )

    return [
        key for key, roi in regions.items() if any(hit(box, *roi) for box in rows[key])
    ]


def summarize(target, frames, split="val"):
    from collections import Counter

    raw = json.loads(target.read_text())
    records = raw["records"]
    val = frames.labels
    extra = records.keys() - val.keys()
    if extra:
        rois = json.loads(ROI.read_text())
        if not (rois["corner"].keys() | rois["lock"].keys()) <= extra:
            raise ValueError("Cage replay and region keys differ")
    summary = {k: raw[k] for k in ("hashes", "backend")}
    if extra:
        summary["hashes"]["regions"] = digest(ROI.read_bytes())
    groups = {
        split: list(val),
        "positive": [k for k in val if val[k]],
        "negative": [k for k in val if not val[k]],
        "cages": sorted(extra),
        "crowded": [
            k
            for k, labels in val.items()
            if frames.sources[k] == "shed" and sum(r[0] == 0 for r in labels) >= 4
        ],
    }
    for name in NAMES:
        rows = {k: v[name]["boxes"] for k, v in records.items()}
        scored = {k: rows[k] for k in val}
        result = evaluate(frames, scored)
        result.update(bird_slices(frames, scored))
        result["negative_preview_frames"] = sum(
            bool(records[k][name]["previews"]) for k in groups["negative"]
        )
        result["timing"] = {
            group: timing(records, keys, name) for group, keys in groups.items()
        }
        result["paths"] = {
            group: dict(Counter(records[k][name]["path"] for k in groups[group]))
            for group in (split, "cages")
        }
        if extra:
            for key in ("lock", "corner"):
                hits = region_hits(rois[key], rows, key == "corner")
                result[key] = {
                    "frames": len(rois[key]),
                    "hits": len(hits),
                    "keys": hits,
                }
        summary[name] = result
        print(name, result["scores"], result["timing"], flush=True)
        if extra:
            print(
                "Lock hits",
                result["lock"]["hits"],
                "corner hits",
                result["corner"]["hits"],
            )
    reasons = []
    if split == "val":
        reasons.extend(decision(*(summary[name]["shed_only"] for name in NAMES)))
        if sum(frames.sources[k] == "shed" for k in val) < 10:
            reasons.append("fewer than 10 reviewed frames")
    else:
        for cls in ("bird", "egg"):
            if (
                summary["fusion"]["scores"][cls]["f1"]
                < summary["balanced"]["scores"][cls]["f1"]
            ):
                reasons.append(f"lower held-out {cls} F1")
    reasons += summary["fusion"]["reasons"]
    if summary["fusion"]["negative_preview_frames"]:
        reasons.append("provisional boxes on negative images")
    summary["split"] = split
    summary["validation_blockers" if split == "val" else "test_blockers"] = reasons
    path = target.with_suffix(".summary.json")
    path.write_text(json.dumps(summary, indent=2))
    print(
        path,
        split,
        reasons,
        "Long-term targets remaining",
        summary["fusion"]["target_gaps"],
    )
    return summary


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--gpu", action="store_true", help="Require hardware WebGPU instead of WASM"
    )
    cli.add_argument(
        "--cages",
        action="store_true",
        help="Also replay the private December cage regions",
    )
    cli.add_argument(
        "--final-test",
        action="store_true",
        help="One held-out check after a frozen validation pass",
    )
    args = cli.parse_args()
    frames = Frames("val")
    if args.cages and not ROI.is_file():
        cli.error("Cannot score cage regions without the local diagnostics")
    hashes = {k: digest(p.read_bytes()) for k, p in MODELS.items()}
    if hashes["/model5"] != SHA:
        cli.error("Model5 changed, check the experiment and matching hashes")
    hashes.update(
        benchmark=benchmark_hash(frames),
        worker=digest(WORKER.read_bytes()),
        fusion=digest(MODULE.read_bytes()),
    )
    OUT.mkdir(exist_ok=True, parents=True)
    name = "release-webgpu" if args.gpu else "release-wasm"
    target = OUT / (name + ("-cages" if args.cages else "") + ".json")
    if args.final_test:
        if args.cages:
            cli.error("Keep cage diagnostics separate from the final test.")
        source = OUT / (name + "-cages.summary.json")
        if not source.exists():
            source = target.with_suffix(".summary.json")
        validation = json.loads(source.read_text())
        if (
            validation.get("split") != "val"
            or validation.get("validation_blockers") != []
        ):
            cli.error("Validation has not passed")
        if any(validation["hashes"].get(k) != v for k, v in hashes.items()):
            cli.error("Worker, weights or validation inputs changed")
        target = OUT / "release-final.json"
        if target.exists():
            cli.error("Final replay already recorded. Review its report instead.")
        frames = Frames("test")
        hashes["validation"] = hashes["benchmark"]
        hashes["benchmark"] = benchmark_hash(frames)
    info, records = replay(frames, args)
    target.write_text(
        json.dumps({"hashes": hashes, "backend": info, "records": records})
    )
    summarize(target, frames, "test" if args.final_test else "val")


if __name__ == "__main__":
    main()
