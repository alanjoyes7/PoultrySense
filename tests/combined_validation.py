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
cli.add_argument("modes", nargs="*", help="live and/or photo (default is both)")
modes = cli.parse_args().modes or ["live", "photo"]
if not set(modes) <= {"live", "photo"}:
    cli.error("Choose live or photo")
d = ROOT / "runs/model3/mobile"
d.mkdir(parents=True, exist_ok=True)
f = Frames("val")
worker = ROOT / "static/combined.mjs"
sources = {"/weights": ROOT / "models/model1.onnx", "/static/detector.mjs": worker}
for name in ("model3", "check", "cage"):
    sources["/" + name] = ROOT / "models/trial" / (name + ".onnx")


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


start = START.replace(
    "await send({model}, [model]);",
    """
 const [model3,check,cage]=await Promise.all(['/model3','/check','/cage'].map(async u=>(await fetch(u)).arrayBuffer()));
 await send({model,model3,check,cage}, [model,model3,check,cage]);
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
    page.evaluate(start)
    print("loaded", flush=True)
    for mode in modes:
        page.evaluate("window.deep=" + str(mode != "live").lower())
        out = {}
        times = []
        for i, k in enumerate(f.labels):
            mime = "image/png" if k.endswith(".png") else "image/jpeg"
            page.route(
                ORIGIN + "/frame",
                lambda r, kind=mime, key=k: r.fulfill(content_type=kind, body=f.read(key)),
                times=1,
            )
            t = time.monotonic()
            out[k] = page.evaluate(predict)
            times.append(time.monotonic() - t)
            if i % 40 == 0:
                print(mode, i, round(sum(times), 2), flush=True)
        r = evaluate(f, out)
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
