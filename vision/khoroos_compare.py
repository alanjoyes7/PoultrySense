"""Paired offline detector comparison. Run from the repository root with -m."""

import argparse
import json
import time
from pathlib import Path

from vision.browser_score import LIMITS, match, metrics

OUT = Path("runs/khoroos")
BENCH = Path("bench")
MODELS = ("model4", "dfine_n", "dfine_l")
SHA = "83f706076a703b734f24f0dfecae896350588b0ea9f5df1b00b67b533c6bcafe"


def samples(split):
    if (BENCH / split / "labels.json").exists():
        data = json.loads((BENCH / split / "labels.json").read_text())
        return data, lambda name: (BENCH / split / name).read_bytes()
    from vision.detector_gate import Frames

    frames = Frames(split)
    return {
        name: [frames.sources[name], rows] for name, rows in frames.labels.items()
    }, frames.read


def dfine(name, device):
    from khoroos.models.dfine import DFineDetector

    from vision.khoroos_models import fetch

    m = DFineDetector(
        checkpoint=fetch(name), device=device, detector_format="onnx-fp32"
    )

    def predict(images):
        results = []
        for det, img in zip(
            m.detect(
                images, confidence_threshold=0.10, nms_threshold=0.60, box_padding=0.0
            ),
            images,
            strict=True,
        ):
            h, w = img.shape[:2]
            results.append(
                [
                    {
                        "x": x1 / w,
                        "y": y1 / h,
                        "w": (x2 - x1) / w,
                        "h": (y2 - y1) / h,
                        "score": float(s),
                        "egg": False,
                    }
                    for (x1, y1, x2, y2), s in zip(
                        det.boxes.tolist(), det.scores, strict=True
                    )
                ]
            )
        return results

    return predict


def run(name, device, batch):
    import cv2
    import numpy as np

    predict = dfine(name, device)
    for split in ("val", "test"):
        labels, read = samples(split)
        names = list(labels)
        boxes = {}
        elapsed = 0
        for start in range(0, len(names), batch):
            keys = names[start : start + batch]
            images = [
                cv2.cvtColor(
                    cv2.imdecode(np.frombuffer(read(k), np.uint8), 1), cv2.COLOR_BGR2RGB
                )
                for k in keys
            ]
            t = time.perf_counter()
            boxes.update(zip(keys, predict(images), strict=True))
            elapsed += time.perf_counter() - t
            if start % 40 == 0:
                print(
                    name,
                    split,
                    len(boxes),
                    "/",
                    len(labels),
                    round(elapsed, 1),
                    "s",
                    flush=True,
                )
        (OUT / f"{name}-{split}.json").write_text(
            json.dumps({"seconds": elapsed, "boxes": boxes})
        )


def evaluate(labels, boxes, cls, threshold):
    totals = {}
    false = {}
    for name, (source, truth) in labels.items():
        counts = match(boxes[name], truth, cls, threshold)
        for key in [source, "all"]:
            tally = totals.setdefault(key, [0, 0, 0])
            for i, n in enumerate(counts):
                tally[i] += n
        if not truth and counts[1]:
            false[source] = false.get(source, 0) + counts[1]
    return {
        **{k: metrics(*v) for k, v in totals.items() if v[0] + v[2]},
        "false_boxes": sum(false.values()),
        "false_sources": false,
    }


def calibrate(labels, boxes):
    # Only validation data is supplied. Prefer the requested operating point.
    def rank(t):
        result = evaluate(labels, boxes, 0, t)
        s = result["all"]
        passes = (
            s["precision"] >= 0.95
            and s["recall"] >= 0.85
            and result["false_boxes"] == 0
        )
        return passes, s["f1"], -result["false_boxes"], t

    return max([i / 100 for i in range(10, 100, 5)] + [0.99], key=rank)


def report():
    settings = {"model4": LIMITS["bird"]}
    results = {}
    for split in ("val", "test"):
        labels, _ = samples(split)
        r = {
            "frames": len(labels),
            "negatives": sum(not truth for _, truth in labels.values()),
        }
        for name in MODELS:
            file = OUT / f"{'chrome' if name == 'model4' else name}-{split}.json"
            content = json.loads(file.read_text())
            boxes = content["boxes"]
            if boxes.keys() != labels.keys():
                raise ValueError("Mismatched benchmark")
            if name == "model4":
                if content["sha"] != SHA:
                    raise ValueError("Unexpected model4")
                r["eggs"] = evaluate(labels, boxes, 1, LIMITS["egg"])
            else:
                if split == "val":
                    settings[name] = calibrate(labels, boxes)
                r[name + "_default"] = evaluate(labels, boxes, 0, 0.65)
            entry = evaluate(labels, boxes, 0, settings[name])
            r[name] = entry
            print(
                split,
                name,
                settings[name],
                "bird",
                entry["all"],
                "shed",
                entry["shed"],
                "false",
                entry["false_boxes"],
            )
        results[split] = r
    results["thresholds"] = settings
    (OUT / "comparison.json").write_text(json.dumps(results, indent=2))
    return results


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    ap.add_argument("--batch", type=int, default=1)
    ap.add_argument("--reports-only", action="store_true")
    args = ap.parse_args()
    OUT.mkdir(exist_ok=True, parents=True)
    if not args.reports_only:
        import cv2
        import torch

        torch.set_num_threads(3)
        cv2.setNumThreads(1)
        if args.batch < 1:
            ap.error("--batch must be positive")
        for name in MODELS[1:]:
            run(name, args.device, args.batch)
    report()


if __name__ == "__main__":
    main()
