"""Build the local, offline review page from compare_pair results."""

import argparse
import base64
import json
import re

import cv2
import numpy as np

from vision.browser_score import LIMITS
from vision.compare_pair import RESULTS, T4Frames, benchmark_hash, combine
from vision.detector_gate import Frames
from vision.detector_report import TEMPLATE

MODELS = {
    "reference": "Original model4",
    "model7": "Original 7",
    "hard7A": "7A · mined negatives",
    "hard7B": "7B · public backgrounds",
    "hard7C": "7C · classification only",
    "colabDec22": "Colab · transferred weights",
}


def build(paired=(), singles=()):
    versions = [*paired, *singles]
    if any(not re.fullmatch(r"model[1-9][0-9]*", v) for v in versions):
        raise ValueError("Expected a model version such as model9")
    if len(set(versions)) != len(versions):
        raise ValueError("Choose distinct models. The original model4 is the reference.")
    dest = RESULTS / "t4" if versions else RESULTS
    preview = "test" if versions else "val"
    models = (
        {
            "reference": "Original model4",
            **{v: v + " + reference" for v in paired},
            **{v: v for v in singles},
        }
        if versions
        else MODELS
    )
    hashes = {}
    tables = []
    shots = []
    for split in ["val", "test"]:
        folder = dest / split
        current = T4Frames(split) if versions else Frames(split)
        if split == preview:
            frames = current
        rows = []
        reference = json.loads((folder / "reference.json").read_text())
        if reference["thresholds"] != LIMITS or reference[
            "benchmark"
        ] != benchmark_hash(current):
            raise ValueError("Rerun compare_pair on the current images and worker")
        for model, label in models.items():
            file = folder / (model + ".json")
            if not file.exists() and not versions:
                continue
            report = json.loads(file.read_text())
            if any(
                report[k] != reference[k]
                for k in ("benchmark", "thresholds", "egg_sha256")
            ):
                raise ValueError("Rerun the comparison for " + model)
            if hashes.setdefault(model, report["sha256"]) != report["sha256"]:
                raise ValueError("Mismatched validation and test models")
            r = report["alone" if model in singles else "pair"]
            scores = r["scores"]
            bird = scores["bird"]
            egg = scores["egg"]
            quail = r["by_source"].get("quail")
            detail = ""
            if quail:
                hits = quail["bird_matches"]
                detail = f"<td>{hits}/{hits + quail['bird_missed']}</td>"
            rows.append(
                f"<tr><td>{label}</td><td>{bird['matched']}/{bird['matched'] + bird['missed']}</td>{detail}<td>{bird['precision']:.1%}</td><td>{bird['recall']:.1%}</td><td>{bird['f1']:.1%}</td><td>{egg['matched']}/{egg['matched'] + egg['missed']}</td><td>{egg['precision']:.1%}</td><td>{egg['recall']:.1%}</td><td>{r['birds_as_eggs']}</td><td>{r['false_boxes']}</td><td>{r['affected_negative_frames']}</td></tr>"
            )
            if split == preview:
                cache = json.loads((folder / (model + "-predictions.json")).read_text())
                if (
                    cache["benchmark"] != reference["benchmark"]
                    or cache["sha256"] != report["sha256"]
                ):
                    raise ValueError("Predictions changed")
                if model == "reference":
                    baseline = cache["boxes"]
                    if baseline.keys() != frames.labels.keys():
                        raise ValueError("Refresh the comparison benchmark")
                predictions = (
                    cache["boxes"]
                    if model in singles
                    else combine(cache["boxes"], baseline)
                )
                shots.append((label, predictions))
        title = "Validation" if split == "val" else "Held-out test"
        tables.append(f"""<section><h2>{title} \u00b7 {reference["frames"]} images</h2>
            <p>{reference["pair"]["negative_frames"]} images have no labelled bird or egg. Scroll across for egg scores and false alarms.</p>
            <div class="scroll"><table><thead><tr><th>Setup</th><th>Birds found</th>{"<th>Quail subset</th>" if "quail" in reference["pair"]["by_source"] else ""}<th>Bird precision</th><th>Bird recall</th><th>Bird F1</th><th>Eggs found</th><th>Egg precision</th><th>Egg recall</th><th>Birds called eggs</th><th>False boxes</th><th>Images affected</th></tr></thead>
            <tbody>{"".join(rows)}</tbody></table></div></section>""")
    names = [
        k
        for group in ("quail", "shed")
        for k in frames.labels
        if frames.sources[k] == group
    ]
    n_quail = sum(frames.sources[k] == "quail" for k in names)
    n_shed = len(names) - n_quail
    names.extend(
        k
        for k, truth in frames.labels.items()
        if not truth
        and any(
            b["score"] >= LIMITS["egg" if b["egg"] else "bird"]
            for _, output in shots
            for b in output[k]
        )
    )
    overview = f"Review {n_shed} shed frames followed by negative scenes that triggered a detection."
    if n_quail:
        overview = f"The first {n_quail} photos show quails. {overview}"
    examples = []
    for k in names:
        img = cv2.imdecode(np.frombuffer(frames.read(k), np.uint8), 1)
        if img.shape[1] > 960:
            img = cv2.resize(
                img,
                (960, round(960 * img.shape[0] / img.shape[1])),
                interpolation=cv2.INTER_AREA,
            )
        label = [
            {"egg": bool(c), "x": x - w / 2, "y": y - h / 2, "w": w, "h": h}
            for c, x, y, w, h in frames.labels[k]
        ]
        boxes = [
            [
                b
                for b in output[k]
                if b["score"] >= LIMITS["egg" if b["egg"] else "bird"]
            ]
            for _, output in shots
        ]
        examples.append(
            {
                "file": k,
                "src": base64.b64encode(cv2.imencode(".jpg", img)[1]).decode(),
                "boxes": boxes + [label],
            }
        )
    start = TEMPLATE.index('<button data-v="0">')
    stop = TEMPLATE.index("</nav>", start)
    buttons = "".join(
        f'<button data-v="{i}">{text}</button>'
        for i, text in enumerate([name for name, _ in shots] + ["Reference labels"])
    )
    template = TEMPLATE[:start] + buttons + TEMPLATE[stop:]
    template = template.replace(
        "</style>",
        "td:first-child,th:first-child{position:sticky;left:0;background:#fffef8;white-space:nowrap}#detail{line-height:1.5}</style>",
    )
    page = template.replace(
        "OUTCOME",
        f"<p>The paired setup takes birds from the first model and eggs from the original model4 reference. Bird and egg thresholds are {LIMITS['bird']:.2f} and {LIMITS['egg']:.2f}. These repeated checks use the same data. They cannot predict performance on a new farm.</p>",
    ).replace("TABLES", "".join(tables))
    page = (
        page.replace(
            "Egg check counts egg boxes in the more sensitive preview on those same images. The two columns overlap.",
            "Images affected counts each negative image only once.",
        )
        .replace("Your shed footage", "Review the boxes")
        .replace(
            "Compare the same validation frame across detectors.",
            f"{overview} Switch detectors below and use the arrow keys to change frames.",
        )
        .replace("Shed validation frame", "Detector comparison frame")
    )
    page = page.replace(
        "EXAMPLES", json.dumps(examples, separators=(",", ":")).replace("<", r"\u003c")
    )
    (dest / "comparison.html").write_text(page, encoding="utf8")
    print(dest / "comparison.html", len(examples))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--t4",
        nargs="+",
        default=[],
        metavar="MODEL",
        help="Pair each bird detector with model4 for eggs",
    )
    parser.add_argument(
        "--single",
        nargs="+",
        default=[],
        metavar="MODEL",
        help="Add standalone detectors to a T4 report",
    )
    args = parser.parse_args()
    build(args.t4, args.single)
