"""Build the local, offline review page from compare_pair results."""

import base64
import json

import cv2
import numpy as np

from vision.browser_score import LIMITS
from vision.compare_pair import RESULTS, combine
from vision.detector_gate import Frames
from vision.detector_report import TEMPLATE

MODELS = {
    "model4": "Model4",
    "model7": "Original 7",
    "hard7A": "7A · mined negatives",
    "hard7B": "7B · public backgrounds",
    "hard7C": "7C · classification only",
    "colabDec22": "Colab · transferred weights",
}


def build():
    frames = Frames("val")
    tables = []
    shots = []
    for split in ["val", "test"]:
        folder = RESULTS / split
        rows = []
        reference = json.loads((folder / "model4.json").read_text())
        if reference["thresholds"] != LIMITS:
            raise ValueError("Please rerun compare_pair with current thresholds")
        for model, label in MODELS.items():
            file = folder / (model + ".json")
            if not file.exists():
                continue
            report = json.loads(file.read_text())
            if any(
                report[k] != reference[k]
                for k in ("benchmark", "thresholds", "egg_sha256")
            ):
                raise ValueError("Rerun the comparison for " + model)
            r = report["pair"]
            scores = r["scores"]
            bird = scores["bird"]
            rows.append(
                f"<tr><td>{label}</td><td>{bird['matched']}/{bird['matched'] + bird['missed']}</td><td>{bird['precision']:.1%}</td><td>{bird['recall']:.1%}</td><td>{r['false_boxes']}</td><td>{r['affected_negative_frames']}</td></tr>"
            )
            if split == "val":
                cache = json.loads((folder / (model + "-predictions.json")).read_text())
                if (
                    cache["benchmark"] != reference["benchmark"]
                    or cache["sha256"] != report["sha256"]
                ):
                    raise ValueError("Predictions changed")
                if model == "model4":
                    baseline = cache["boxes"]
                    if any(n not in baseline for n in frames.labels):
                        raise ValueError("Refresh the validation benchmark")
                shots.append((label, combine(cache["boxes"], baseline)))
        title = "Validation" if split == "val" else "Held-out test"
        eggs = reference["pair"]["scores"]["egg"]
        tables.append(f"""<section><h2>{title} · {reference["frames"]} images</h2>
            <p>{r["negative_frames"]} images have no labelled bird or egg. Every row uses Model4 for eggs, with {eggs["precision"]:.1%} precision and {eggs["recall"]:.1%} recall.</p>
            <div class="scroll"><table><thead><tr><th>Bird detector</th><th>Found</th><th>Precision</th><th>Recall</th><th>False boxes</th><th>Images affected</th></tr></thead>
            <tbody>{"".join(rows)}</tbody></table></div></section>""")
    names = [k for k in frames.labels if frames.sources[k] == "shed"]
    n_shed = len(names)
    for group in ("legs", "head", "ped", "background", "lower"):
        pool = [k for k in frames.labels if frames.sources[k] == group]
        names.extend(sorted(pool, key=lambda n: -len(shots[1][1][n]))[:2])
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
    page = template.replace(
        "OUTCOME",
        "<p>All comparisons use the same camera thresholds. A combined detector uses Model4 for eggs and the indicated model for birds. These are offline results. No camera settings were changed.</p>",
    ).replace("TABLES", "".join(tables))
    page = (
        page.replace(
            "Egg check counts egg boxes in the more sensitive preview on those same images. The two columns overlap.",
            "Images affected counts each negative image only once.",
        )
        .replace("Your shed footage", "Review the boxes")
        .replace(
            "Compare the same validation frame across detectors.",
            f"The first {n_shed} examples show your shed. The final ten show negative scenes. Switch detectors below and use the arrow keys to change frames.",
        )
    )
    page = page.replace(
        "EXAMPLES", json.dumps(examples, separators=(",", ":")).replace("<", r"\u003c")
    )
    (RESULTS / "comparison.html").write_text(page, encoding="utf8")
    print(RESULTS / "comparison.html", len(examples))


if __name__ == "__main__":
    build()
