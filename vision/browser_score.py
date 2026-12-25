"""Score browser exports against reviewed YOLO labels using the real camera worker."""

from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
LIMITS = {"bird": 0.36, "egg": 0.60}
ORIGIN = "https://compare.invalid"
ASSETS = {
    "/static/detector.mjs",
    "/static/model5_fusion.mjs",
    "/static/ort/ort.wasm.min.mjs",
    "/static/ort/ort-wasm-simd-threaded.mjs",
    "/static/ort/ort-wasm-simd-threaded.wasm",
}

START = """async () => {
  const worker = new Worker('/static/detector.mjs', {type:'module'});
  window.send = (data, transfer) => new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(Error('Detector timed out')), 30000);
    worker.onmessage = e => {
      clearTimeout(timer);
      if (e.data.error) reject(Error('Detector failed'));
      else resolve(e.data);
    };
    worker.onerror = e => reject(Error(e.message));
    worker.postMessage(data, transfer);
  });
  const model = await (await fetch('/weights')).arrayBuffer();
  await send({model}, [model]);
}"""

PREDICT = """async () => {
  const image = await createImageBitmap(await (await fetch('/frame', {signal: AbortSignal.timeout(20000)})).blob());
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 416;
  const ctx = canvas.getContext('2d', {willReadFrequently:true});
  const scale = 416 / Math.max(image.width, image.height);
  const width = Math.round(image.width * scale), height = Math.round(image.height * scale);
  const left = Math.floor((416-width)/2), top = Math.floor((416-height)/2);
  ctx.fillStyle = '#727272';
  ctx.fillRect(0, 0, 416, 416);
  ctx.drawImage(image, left, top, width, height);
  image.close();
  const pixels = ctx.getImageData(0,0,416,416).data;
  return (await send({pixels, width, height, left, top}, [pixels.buffer])).boxes;
}"""


def iou(box, label):
    _, cx, cy, w, h = label
    x, y = cx - w / 2, cy - h / 2
    dx = min(box["x"] + box["w"], x + w) - max(box["x"], x)
    dy = min(box["y"] + box["h"], y + h) - max(box["y"], y)
    overlap = max(0, dx) * max(0, dy)
    return overlap / (box["w"] * box["h"] + w * h - overlap)


def confused_birds(boxes, labels, threshold):
    """Count birds covered by egg predictions that do not match any true egg."""
    eggs = [row for row in labels if row[0] == 1]
    misplaced = [
        b
        for b in boxes
        if b["egg"]
        and b["score"] >= threshold
        and not any(iou(b, egg) >= 0.5 for egg in eggs)
    ]
    return sum(
        any(iou(b, row) >= 0.5 for b in misplaced) for row in labels if row[0] == 0
    )


def match(boxes, labels, cls, threshold):
    # The worker returns the most confident detections first.
    remaining = [row for row in labels if row[0] == cls]
    hits = extras = 0
    for box in boxes:
        if int(box["egg"]) != cls or box["score"] < threshold:
            continue
        best = max(remaining, key=lambda label: iou(box, label), default=None)
        if best and iou(box, best) >= 0.5:
            remaining.remove(best)
            hits += 1
        else:
            extras += 1
    return hits, extras, len(remaining)


def metrics(hits, extra, missed):
    if not hits + missed:
        raise ValueError("Add reviewed examples of both birds and eggs to this split.")
    return {
        "matched": hits,
        "extra": extra,
        "missed": missed,
        "precision": hits / max(1, hits + extra),
        "recall": hits / (hits + missed),
        "f1": 2 * hits / (2 * hits + extra + missed),
    }


def decision(active, new):
    reasons = []
    gain = sum(new[k]["f1"] - active[k]["f1"] for k in LIMITS) / 2
    if not gain > 0:
        reasons.append("no average F1 improvement")
    for key in LIMITS:
        if new[key]["f1"] < active[key]["f1"]:
            reasons.append(f"lower {key} F1")
    for k, text in [("extra", "extra egg detections"), ("missed", "missed eggs")]:
        if new["egg"][k] > active["egg"][k]:
            reasons.append(f"more {text} ({active['egg'][k]} to {new['egg'][k]})")
    return reasons


def frames(archive, split):
    result = {}
    for name in sorted(archive.namelist()):
        if not name.startswith(f"images/{split}/") or Path(name).suffix.lower() not in (
            ".jpg",
            ".jpeg",
            ".png",
        ):
            continue
        raw = archive.read(f"labels/{split}/{Path(name).stem}.txt").decode("utf-8-sig")
        labels = [
            list(map(float, line.split())) for line in raw.splitlines() if line.strip()
        ]
        for cls, x, y, w, h in labels:
            if cls not in (0, 1) or not (
                0 <= x <= 1 and 0 <= y <= 1 and 0 < w <= 1 and 0 < h <= 1
            ):
                raise ValueError(f"Invalid label for {name}")
        result[name] = labels
    if not result:
        raise ValueError(f"No images for {split} in the labelled dataset ZIP.")
    return result


def score(browser, weights, archive, labels, *, observe=None, diagnostic_worker=None, scene_weights=None, predict_only=False, balanced=None):
    if balanced is not None and (
        set(balanced) != {"model3", "verify", "cage", "model5"}
        or scene_weights is not None or diagnostic_worker is None
    ):
        raise ValueError("Balanced requires its camera worker and all supporting models.")
    if predict_only and observe is None:
        raise ValueError("A prediction callback is required without ground truth.")
    # Intercept every request. The comparison needs no server, webcam or farm credentials.
    page = browser.new_page(service_workers="block")

    def serve(route):
        path = route.request.url.removeprefix(ORIGIN)
        if path == "/":
            return route.fulfill(content_type="text/html", body="<!doctype html>")
        if path == "/scene" and scene_weights is not None:
            return route.fulfill(body=scene_weights, content_type="application/octet-stream")
        if path == "/weights":
            return route.fulfill(body=weights, content_type="application/octet-stream")
        if balanced is not None and path[1:] in balanced:
            return route.fulfill(body=balanced[path[1:]], content_type="application/octet-stream")
        if path == "/static/detector.mjs" and diagnostic_worker is not None:
            return route.fulfill(body=diagnostic_worker, content_type="text/javascript")
        if path in ASSETS:
            mime = "application/wasm" if path.endswith(".wasm") else "text/javascript"
            return route.fulfill(path=ROOT / path[1:], content_type=mime)
        return route.abort()

    page.route("**/*", serve)
    page.goto(ORIGIN + "/")
    start, predict = START, PREDICT
    if balanced is not None:
        # Same original-size source and 416/224 canvases as combined_validation.py.
        # No motion messages or provisional outlines enter the detection metrics.
        start = START.replace("await send({model}, [model]);", """
          const [model3,check,cage,model5]=await Promise.all(
            ['/model3','/verify','/cage','/model5'].map(async u=>(await fetch(u)).arrayBuffer()));
          const ready=await send({model,model3,check,cage,model5},[model,model3,check,cage,model5]);
          if(!ready.ready) throw Error('Balanced failed to start');
        """).replace("30000","90000")
        predict = PREDICT.replace("image.close();", """
          const small = document.createElement('canvas');
          small.width = small.height = 224;
          const reduced = small.getContext('2d',{willReadFrequently:true});
          reduced.drawImage(image,0,0,224,224);
          const scene = reduced.getImageData(0,0,224,224).data;
        """).replace("send({pixels,", "send({bitmap:image,scene,pixels,").replace(
            "[pixels.buffer]", "[image,scene.buffer,pixels.buffer]"
        )
    elif scene_weights is not None:
        if diagnostic_worker is None:
            raise ValueError("Scene scoring requires an explicit trial worker.")
        start = START.replace("await send({model}, [model]);", """
          const verifier = await (await fetch('/scene')).arrayBuffer();
          await send({model,verifier}, [model,verifier]);""")
        predict = PREDICT.replace("image.close();", """
          const small = document.createElement('canvas');
          small.width = small.height = 224;
          const reduced = small.getContext('2d',{willReadFrequently:true});
          reduced.drawImage(image,0,0,224,224);
          const scene = reduced.getImageData(0,0,224,224).data;
          image.close();""").replace("send({pixels,", "send({scene,pixels,")
    page.evaluate(start)
    totals = {k: [0, 0, 0] for k in LIMITS}
    for name, truth in labels.items():
        raw = archive.read(name)
        mime = "image/png" if name.lower().endswith(".png") else "image/jpeg"
        page.route(
            ORIGIN + "/frame",
            lambda r, _request, data=raw, kind=mime: r.fulfill(
                body=data, content_type=kind
            ),
            times=1,
        )
        boxes = page.evaluate(predict)
        if observe is not None:
            observe(name, boxes)
        if predict_only:
            continue
        for cls, (key, threshold) in enumerate(LIMITS.items()):
            counts = match(boxes, truth, cls, threshold)
            totals[key] = [a + b for a, b in zip(totals[key], counts)]
    page.close()
    if predict_only:
        return None
    return {key: metrics(*values) for key, values in totals.items()}


def compare(models, dataset, split):
    from playwright.sync_api import sync_playwright

    results = {}
    with ZipFile(dataset) as archive, sync_playwright() as pw:
        labels = frames(archive, split)
        print(f"Browser comparison on {len(labels)} {split} images (IoU >= 0.50)")
        browser = pw.chromium.launch(channel="chrome")
        print("Model       Class   Matched  Extra  Missed  Precision  Recall     F1")
        for name, weights in models.items():
            results[name] = score(browser, weights, archive, labels)
            for cls, m in results[name].items():
                print(
                    f"{name:12}{cls:7}{m['matched']:8}{m['extra']:7}{m['missed']:8}"
                    f"{m['precision']:11.1%}{m['recall']:8.1%}{m['f1']:8.1%}",
                    flush=True,
                )
        browser.close()
    return {"split": split, "frames": len(labels), "scores": results}
