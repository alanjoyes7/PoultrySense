"""Run the temporary combined browser worker on validation images only."""

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import statistics

from playwright.sync_api import sync_playwright

from model_store import digest
from vision.browser_score import ASSETS, ORIGIN, PREDICT, START, match
from vision.compare_pair import benchmark_hash, evaluate
from vision.detector_gate import ROOT, Frames

cli = argparse.ArgumentParser(description=__doc__)
cli.add_argument("--balanced", action="store_true", help="Use the phone trial and its bundled base")
cli.add_argument("--gpu", action="store_true", help="Require real WebGPU for Balanced validation")
cli.add_argument("modes", nargs="*", help="live and/or photo (default is both)")
options = cli.parse_args()
if options.gpu and not options.balanced:
    cli.error("Use --gpu with --balanced")
modes = options.modes or (["live"] if options.balanced else ["live", "photo"])
if options.balanced and modes != ["live"]:
    cli.error("Balanced uses one detection path for camera, video and photos. Use live.")
if not set(modes) <= {"live", "photo"}:
    cli.error("Choose live or photo")
d = ROOT / ("runs/model3/mobile-balanced" if options.balanced else "runs/model3/mobile")
if options.gpu:
    d = d / "webgpu"
d.mkdir(parents=True, exist_ok=True)
f = Frames("val")
worker = ROOT / "static/combined.mjs"
sources = {"/weights": ROOT / "models/model1.onnx", "/static/detector.mjs": worker}
for name in ("model3", "check", "cage"):
    sources["/" + name] = ROOT / "models/trial" / (name + ".onnx")
if options.balanced:
    worker = ROOT / "static/balanced.mjs"
    sources["/static/detector.mjs"] = worker
    sources["/weights"] = ROOT / "models/trial/balanced.onnx"
    sources["/check"] = ROOT / "models/trial/verify.onnx"
    sources["/model5"] = ROOT / "models/trial/model5.onnx"
if options.gpu:
    for asset in ("ort.webgpu.min.mjs", "ort-wasm-simd-threaded.jsep.mjs", "ort-wasm-simd-threaded.jsep.wasm"):
        sources["/static/ort/" + asset] = ROOT / "static/ort" / asset


def serve(route):
    path = route.request.url.removeprefix(ORIGIN)
    if path == "/":
        return route.fulfill(body="<!doctype html>", content_type="text/html")
    if path in sources or path in ASSETS:
        mime = (
            "text/javascript"
            if path.endswith(".mjs")
            else "application/wasm"
            if path.endswith(".wasm")
            else "application/octet-stream"
        )
        return route.fulfill(path=sources.get(path, ROOT / path[1:]), content_type=mime)
    return route.abort()


def serve_frame(key):
    # Playwright can supply the Request as a second positional argument.
    # Capture the image and MIME type outside the handler's signature.
    mime = "image/png" if key.endswith(".png") else "image/jpeg"
    raw = f.read(key)

    def reply(route):
        return route.fulfill(content_type=mime, body=raw)

    return reply


start = START.replace(
    "await send({model}, [model]);",
    """
 const [model3,check,cage]=await Promise.all(['/model3','/check','/cage'].map(async u=>(await fetch(u)).arrayBuffer()));
 const model5=window.balanced ? await (await fetch('/model5')).arrayBuffer() : null;
 const ready=await send({model,model3,check,cage,model5,gpu:window.requireGpu}, [model,model3,check,cage,...(model5?[model5]:[])]);
 if(window.requireGpu && !ready.gpu) throw Error("No GPU detector");
""",
).replace("30000", "90000")
predict = (
    PREDICT.replace(
        "image.close();",
        """
 const small = document.createElement('canvas');small.width=small.height=224;
 const reduced=small.getContext('2d',{willReadFrequently:true});reduced.drawImage(image,0,0,224,224);
 const scene=reduced.getImageData(0,0,224,224).data;
""",
    )
    .replace("{pixels, width,", "{scene, bitmap:image,full:window.deep,pixels, width,")
    .replace("[pixels.buffer]", "[pixels.buffer,scene.buffer,image]")
)
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome")
    page = b.new_page(service_workers="block")
    page.route("**/*", serve)
    page.goto(ORIGIN + "/")
    page.evaluate("gpu => window.requireGpu=gpu", options.gpu)
    page.evaluate("value => window.balanced=value", options.balanced)
    page.evaluate(start)
    print("loaded", flush=True)
    for mode in modes:
        page.evaluate("window.deep=" + str(mode != "live").lower())
        out = {}
        times = []
        for i, k in enumerate(f.labels):
            page.route(ORIGIN + "/frame", serve_frame(k), times=1)
            t = time.monotonic()
            out[k] = page.evaluate(predict)
            times.append(time.monotonic() - t)
            if i % 40 == 0:
                print(mode, i, round(sum(times), 2), flush=True)
        r = evaluate(f, out)
        egg_groups = [
            match(out[k], lab, 1, 0.60)
            for k, lab in f.labels.items()
            if sum(t[0] == 1 for t in lab) >= 3
        ]
        r["egg_groups"] = {
            "frames": len(egg_groups),
            "matched": sum(hit for hit, _, _ in egg_groups),
            "missed": sum(miss for _, _, miss in egg_groups),
            "extra": sum(extra for _, extra, _ in egg_groups),
            "nothing_shown": sum(hit + extra == 0 for hit, extra, _ in egg_groups),
        }
        pair = [
            match(out[k], lab, 0, 0.36)
            for k, lab in f.labels.items()
            if f.sources[k] == "shed" and sum(t[0] == 0 for t in lab) == 2
        ]
        r.update(
            pairs=[sum(x) for x in zip(*pair)],
            seconds=sum(times),
            median_shed=statistics.median(
                t for t, k in zip(times, f.labels) if f.sources[k] == "shed"
            ),
            mode=mode,
            benchmark=benchmark_hash(f),
            worker=digest(worker.read_bytes()),
            execution_provider="webgpu" if options.gpu else "wasm",
        )
        (d / (mode + ".json")).write_text(json.dumps(r, indent=2))
        (d / (mode + "-boxes.json")).write_text(json.dumps(out))
        print(
            mode,
            r["scores"],
            r["false_boxes"],
            r["birds_as_eggs"],
            r["pairs"],
            r["median_shed"],
            flush=True,
        )
    b.close()
