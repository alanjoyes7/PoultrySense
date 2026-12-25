"""Build a private offline detector comparison using the actual dashboard worker."""

import argparse
import base64
import hashlib
import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))
from vision.browser_score import LIMITS, score
from vision.detector_gate import Frames

REPORT = ROOT / "runs" / "detectors"


def display_name(name):
    return "model4 (shedD)" if name == "shedD" else html.escape(name)


def predictions(browser, frames, labels, name, path):
    expected = json.loads((REPORT / name / "val-gate.json").read_text())["sha256"]
    weights = path.read_bytes()
    if hashlib.sha256(weights).hexdigest() != expected:
        raise ValueError("Model changed since evaluation: " + name)
    result = {}
    score(browser, weights, frames, labels, observe=result.__setitem__)
    return {
        k: [b for b in boxes if b["score"] >= LIMITS["egg" if b["egg"] else "bird"]]
        for k, boxes in result.items()
    }


def make_report(candidate, active):
    import cv2
    from playwright.sync_api import sync_playwright

    frames = Frames("val")
    labels = {k: v for k, v in frames.labels.items() if frames.sources[k] == "shed"}
    name = candidate.parent.name if candidate.name == "browser.onnx" else candidate.stem
    if name == "reference" and not (REPORT / name / "val-gate.json").exists():
        name = "shedD"  # predictions() verifies the export against its measured hash
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        before = predictions(browser, frames, labels, active.stem, active)
        after = predictions(browser, frames, labels, name, candidate)
        browser.close()
    examples = []
    for key, truth in labels.items():
        boxes = [
            {"egg": bool(c), "x": x - w / 2, "y": y - h / 2, "w": w, "h": h}
            for c, x, y, w, h in truth
        ]
        frame = cv2.imread(
            str(ROOT / "dataset/sources/shed" / "images" / "val" / key.removeprefix("shed_"))
        )
        h, w = frame.shape[:2]
        if w > 960:
            frame = cv2.resize(
                frame, (960, round(h * 960 / w)), interpolation=cv2.INTER_AREA
            )
        encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 88])[1]
        examples.append(
            {
                "file": key,
                "src": base64.b64encode(encoded).decode(),
                "boxes": [before[key], after[key], boxes],
            }
        )
    tables = []
    test_file = REPORT / name / "test-gate.json"
    status = ""
    if test_file.exists():
        report = json.loads(test_file.read_text())
        misses = report["by_source"]["shed"]
        hens = report["by_source"]["nesthen"]
        if report["reasons"]:
            found = misses["bird_matches"]
            found_hens = hens["bird_matches"]
            status = (
                f"<section><h2>{display_name(name)} missed the release target</h2>"
                f"<p>On the held-out images it found {found} of {found + misses['bird_missed']} "
                f"labelled birds in the shed and {found_hens} of {found_hens + hens['bird_missed']} "
                "hens in the nest photos. Several shed frames can come from a single recording. "
                "The labels need a second review before making claims about performance on other farms.</p></section>"
            )
    for split, title in [("test", "Held-out test"), ("val", "Validation")]:
        rows = []
        for path in sorted(REPORT.glob("*/" + split + "-gate.json")):
            data = json.loads(path.read_text())
            if (
                "frames" not in data
                or data["frames"] != len(frames.labels)
                and split == "val"
            ):
                continue
            m = data["scores"]
            if path.parent.name == "shedD" and (REPORT / "reference" / path.name).exists():
                continue
            cells = [display_name(path.parent.name)]
            for k in ("bird", "egg"):
                cells += [f"{m[k][metric]:.1%}" for metric in ("precision", "recall")]
            cells.extend([str(data["false_boxes"]), str(data["egg_check_false_boxes"])])
            rows.append("<tr>" + "".join(f"<td>{v}</td>" for v in cells) + "</tr>")
            size, neg = data["frames"], data["negative_frames"]
        if rows:
            tables.append(
                f'<section><h2>{title}</h2><p>{size} images · {neg} without birds or eggs</p><div class="scroll"><table><thead><tr><th>Detector</th><th>Bird precision</th><th>Bird recall</th><th>Egg precision</th><th>Egg recall</th><th>False boxes</th><th>Egg check</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div></section>'
            )
    payload = json.dumps(examples, separators=(",", ":")).replace("<", "\\u003c")
    page = (
        TEMPLATE.replace("TABLES", "".join(tables))
        .replace("OUTCOME", status)
        .replace("BASELINE", html.escape(active.stem))
        .replace("CANDIDATE", display_name(name))
        .replace("EXAMPLES", payload)
    )
    (REPORT / "comparison.html").write_text(page, encoding="utf8")
    print(REPORT / "comparison.html", len(examples), "validation examples")


TEMPLATE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>PoultrySense · Detector review</title>
<style>
*{box-sizing:border-box}body{background:#f5f4eb;color:#183a2d;margin:0 auto;padding:4vw 20px 6rem;max-width:1090px;font:16px/1.55 system-ui,sans-serif}
h1,h2{letter-spacing:-.035em;line-height:1.1;margin:10px 0}h1{font-size:clamp(2.1rem,6vw,4.3rem)}p{margin:6px 0 16px;color:#44594d;max-width:80ch}section{margin-top:24px;border:1px solid #d2dbcf;border-radius:20px;background:#fffef8;padding:clamp(12px,3vw,26px)}
.scroll{overflow:auto}table{border-collapse:collapse;width:100%;font:15px ui-monospace,monospace}td,th{padding:12px;text-align:right;border-bottom:1px solid #d2dbcf}th{font:600 13px system-ui;white-space:nowrap}td:first-child,th:first-child{text-align:left}small{letter-spacing:.1em;font-weight:700}button{cursor:pointer;padding:10px 14px;background:#f0f3ea;border:none;border-radius:10px;color:inherit;font:inherit;font-weight:600}button[aria-pressed=true]{background:#154835;color:white}button:focus-visible{outline:3px solid #b95a26}
nav{display:flex;gap:6px;flex-wrap:wrap;margin:12px 0 18px}figure{position:relative;margin:0;width:100%;background:#23312b;border-radius:10px;overflow:hidden}img{display:block;width:100%;max-height:70vh;object-fit:contain}canvas{position:absolute;inset:0;display:block;width:100%;height:100%;object-fit:contain}#detail{overflow-wrap:anywhere;font:14px ui-monospace,monospace;margin-top:15px}
</style><body>
<small>POULTRYSENSE &nbsp; / &nbsp; LOCAL REVIEW</small><h1>Bird and egg detection</h1>
<p>Our long-term goals are 95% precision and 85% recall per class. Compare each candidate with the running detector and check for false alarms on empty scenes. A match requires at least 50% intersection over union.</p>
OUTCOME
TABLES
<p>False boxes count individual detections on negative images at the normal camera settings. Egg check counts egg boxes in the more sensitive preview on those same images. The two columns overlap.</p>
<section><h2>Your shed footage</h2><p>Compare the same validation frame across detectors. Green outlines mark birds and gold outlines mark eggs. Some reference boxes are approximate.</p>
<nav><button id="prev" aria-label="Previous frame">←</button><button id="next" aria-label="Next frame">→</button>
<button data-v="0">BASELINE</button><button data-v="1" aria-pressed="true">CANDIDATE</button><button data-v="2">Reference labels</button></nav>
<figure><img id="photo" alt="Shed validation frame"><canvas id="overlay" aria-hidden="true"></canvas></figure>
<div id="detail" aria-live="polite"></div></section>
<p>These images come from a few recordings. Adjacent frames can look alike. Use new recordings for an independent check before relying on these counts. This report contains private farm images.</p>
<script>
const samples=EXAMPLES,photo=document.querySelector('#photo'),cv=document.querySelector('#overlay'),ctx=cv.getContext('2d');
let index=0,view=1;
function draw(){
 const s=samples[index],boxes=s.boxes[view],eggs=boxes.filter(b=>b.egg).length;
 cv.width=photo.naturalWidth;cv.height=photo.naturalHeight;
 for(const b of boxes){ctx.strokeStyle=b.egg?'#ffcc40':'#58ff89';ctx.lineWidth=3;ctx.strokeRect(b.x*cv.width,b.y*cv.height,b.w*cv.width,b.h*cv.height)}
 document.querySelector('#detail').textContent=[(index+1)+' / '+samples.length,(boxes.length-eggs)+' birds',eggs+' eggs',s.file].join(' · ');
 document.querySelectorAll('[data-v]').forEach(b=>b.setAttribute('aria-pressed',Number(b.dataset.v)===view));
}
function show(delta){index=(index+delta+samples.length)%samples.length;photo.onload=draw;photo.src='data:image/jpeg;base64,'+samples[index].src}
document.querySelector('#prev').onclick=()=>show(-1);document.querySelector('#next').onclick=()=>show(1);
document.querySelectorAll('[data-v]').forEach(b=>b.onclick=()=>{view=Number(b.dataset.v);draw()});
document.addEventListener('keydown',e=>{if(e.key==='ArrowRight')show(1);if(e.key==='ArrowLeft')show(-1)});show(0)
</script></body></html>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--baseline", type=Path, default=ROOT / "models/packaged.onnx")
    args = parser.parse_args()
    make_report(args.candidate, args.baseline)
