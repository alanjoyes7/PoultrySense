r"""Compare two camera workers on the same crowded validation frames in local Chrome.

From the project root run .edge\Scripts\python -B tests/gpu_crowds.py --baseline 853496d --fixed
Add --validation --mode full to include mixed scenes and all validation negatives.
Only the worker changes. Both use the current weights, fusion rules and tracker.
Timing starts after image decode and ends after a final response and ID update.
Preview messages, cold start, camera exposure and UI painting are excluded.
"""

import argparse
import statistics
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vision.browser_score import ASSETS, LIMITS, ORIGIN, match
from vision.compare_model5 import GPU_ASSETS, MODELS, START_PAIR, WORKER
from vision.detector_gate import ROOT, Frames

SCRIPTS = ("aruco/cv.js", "aruco/aruco.js", "aruco/aruco_4x4_1000.js", "tracking.js")
PAIR = """async ({frame, quick, reverse, reset, fixed}) => {
  const raw=await (await fetch('/frame')).blob();
  if(reset) window.trackers=[new BirdTracker(),new BirdTracker()];
  const results=[];
  for (const index of reverse ? [1,0] : [0,1]) {
    const bitmap=await createImageBitmap(raw);
    const ratio=416/Math.max(bitmap.width,bitmap.height);
    const width=Math.round(bitmap.width*ratio),height=Math.round(bitmap.height*ratio);
    const left=Math.floor((416-width)/2),top=Math.floor((416-height)/2);
    const start=performance.now();
    const response=await workers[index]({frame,bitmap,width,height,left,top,
      moving:true,fastHints:!fixed,quickCrowd:quick,foreground:quick && !fixed,
      confirmOnly:fixed,returnFrame:fixed},[bitmap]);
    if(fixed && !response.checkedFrame) throw Error("Missing checked camera frame");
    response.checkedFrame?.close();
    if (!response.boxes) throw Error("Missing final result");
    const tracker=trackers[index], at=performance.now();
    tracker.update(response.boxes.filter(b=>!b.egg),frame*300,[]);
    const end=performance.now();
    results[index]={total:end-start, tracking:end-at, boxes:response.boxes,
      ids:tracker.tracks.map(t=>[t.id,t.blocked])};
    previews.length=0;
  }
  return results;
}"""


def compare(revision, repeats, modes, fixed=False, validation=False):
    frames = Frames("val")
    keys = sorted(
        k
        for k, labels in frames.labels.items()
        if validation or (frames.sources[k] == "shed" and sum(row[0] == 0 for row in labels) >= 4)
    )
    if not keys:
        raise ValueError("No reviewed crowded validation images")
    commit = subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", revision + "^{commit}"],
        cwd=ROOT,
        text=True,
    ).strip()
    baseline = subprocess.check_output(
        ["git", "show", commit + ":static/balanced.mjs"], cwd=ROOT
    )
    scripts = {"/static/" + x for x in SCRIPTS}
    body = frames.read(keys[0])

    def serve(route):
        if not route.request.url.startswith(ORIGIN + "/"):
            return route.abort()
        path = urlsplit(route.request.url).path
        if path == "/":
            return route.fulfill(
                body="<!doctype html>",
                content_type="text/html",
                headers={
                    "Cross-Origin-Opener-Policy": "same-origin",
                    "Cross-Origin-Embedder-Policy": "require-corp",
                },
            )
        if path == "/frame":
            return route.fulfill(body=body, content_type="image/jpeg")
        if path in MODELS:
            return route.fulfill(
                path=MODELS[path], content_type="application/octet-stream"
            )
        if path in ("/static/baseline.mjs", "/static/detector.mjs"):
            return route.fulfill(
                body=baseline if path.endswith("baseline.mjs") else WORKER.read_bytes(),
                content_type="text/javascript",
                headers={"Cross-Origin-Embedder-Policy": "require-corp"},
            )
        if path in ASSETS | GPU_ASSETS | scripts:
            mime = "application/wasm" if path.endswith(".wasm") else "text/javascript"
            return route.fulfill(path=ROOT / path[1:], content_type=mime)
        return route.abort()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(service_workers="block")
        page.route("**/*", serve)
        page.goto(ORIGIN + "/")
        for name in SCRIPTS:
            page.add_script_tag(url=ORIGIN + "/static/" + name)
        page.evaluate("window.workers=[]")
        for name in ("baseline", "detector"):
            page.evaluate(
                START_PAIR.replace("/static/detector.mjs", f"/static/{name}.mjs"), True
            )
            page.evaluate("workers.push(send)")
        print(
            f"Chrome {browser.version} WebGPU, baseline {commit[:7]}, {len(keys)} frames"
        )
        for mode in modes:
            quick = mode == "moving"
            for i in (1, 2):
                page.evaluate(
                    PAIR, {"frame": i, "quick": quick, "reverse": i == 2, "reset": True, "fixed": fixed}
                )
            results = []
            previous = None
            for i, key in enumerate(keys * repeats):
                body = frames.read(key)
                group = key.rsplit("_", 1)[0]
                reset = i % len(keys) == 0 or group != previous
                previous = group
                pair = page.evaluate(
                    PAIR,
                    {
                        "frame": i + 1,
                        "quick": quick,
                        "fixed": fixed,
                        "reverse": bool(i % 2),
                        "reset": reset,
                    },
                )
                for field in ("boxes", "ids"):
                    if pair[0][field] != pair[1][field]:
                        raise AssertionError(
                            f"Changed {field} on {mode} sample {i + 1}"
                        )
                results.append(pair)
                if validation and (i + 1) % 50 == 0:
                    print(f"{i + 1} frames checked", flush=True)
            print(f"{mode} | {len(results)} identical final box and ID lists")
            for cls, (name, cutoff) in enumerate(LIMITS.items()):
                hits, extras, misses = map(sum, zip(*(
                    match(pair[1]["boxes"], frames.labels[key], cls, cutoff)
                    for key, pair in zip(keys, results)
                )))
                print(f"{name}: {hits} matched, {extras} extra, {misses} missed (first pass)")
            negatives = [pair[1]["boxes"] for key, pair in zip(keys, results) if not frames.labels[key]]
            if negatives:
                false = sum(b["score"] >= LIMITS["egg" if b["egg"] else "bird"]
                            for boxes in negatives for b in boxes)
                print(f"{false} false boxes on {len(negatives)} negative images")
            for name, runs in zip(("baseline", "current"), zip(*results)):
                ms = sorted(row["total"] for row in runs)
                tracking = statistics.median(row["tracking"] for row in runs)
                birds = [row for row in runs if row["ids"]]
                fast = sum(row["total"] < 100 for row in birds)
                print(
                    f"{name} median {statistics.median(ms):.1f} ms, "
                    f"p90 {ms[(9 * len(ms) - 1) // 10]:.1f} ms, tracker {tracking:.3f} ms, "
                    f"under 100 ms with birds {fast}/{len(birds)}",
                    flush=True,
                )
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, help="Trusted local Git revision")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--fixed", action="store_true", help="Replay fixed-camera confirmation and bitmap return")
    parser.add_argument("--validation", action="store_true", help="Use every validation image")
    parser.add_argument("--mode", choices=("moving", "full", "both"), default="both")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("Use at least one repetition")
    compare(
        args.baseline,
        args.repeats,
        ["moving", "full"] if args.mode == "both" else [args.mode],
        fixed=args.fixed,
        validation=args.validation,
    )
