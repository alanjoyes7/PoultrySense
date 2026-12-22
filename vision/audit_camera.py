"""Offline camera benchmark for the balanced T4 ZIP. No activation or upload."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

from vision.browser_score import LIMITS, ROOT, confused_birds, frames, match, score


def diagnostics(labels, predictions):
    counts = Counter()
    for path, truth in labels.items():
        boxes = predictions[path]
        birds = [row for row in truth if row[0] == 0]
        eggs = [row for row in truth if row[0] == 1]
        counts["images"] += 1
        for cls, (name, cutoff) in enumerate(LIMITS.items()):
            for key, n in zip(
                ("hits", "extra", "missed"),
                match(boxes, truth, cls, cutoff),
                strict=True,
            ):
                counts[name + "_" + key] += n
        if not truth:
            counts["negative_images"] += 1
            counts["negative_boxes"] += sum(
                b["score"] >= LIMITS["egg" if b["egg"] else "bird"] for b in boxes
            )
        for mode, cut in (("preview", 0.25), ("normal", LIMITS["egg"])):
            predicted = [b for b in boxes if b["egg"] and b["score"] >= cut]
            if birds and not eggs:
                counts[mode + "_egg_boxes_on_bird_only"] += len(predicted)
            counts[mode + "_birds_as_eggs"] += confused_birds(boxes, truth, cut)
    return dict(counts)


def run(path, split):
    weights = path.read_bytes()
    archive = ROOT / "PoultrySense-T4.zip"
    with ZipFile(archive) as z, sync_playwright() as pw:
        metadata = json.loads(z.read("audit.json"))["records"]
        labels = frames(z, split)
        predictions = {}
        browser = pw.chromium.launch(channel="chrome")
        metrics = score(browser, weights, z, labels, observe=predictions.__setitem__)
        browser.close()
        groups = {"all": diagnostics(labels, predictions)}
        for s in ("shed", "quail", "nesthen", "nestegg"):
            subset = {k: v for k, v in labels.items() if metadata[k]["source"] == s}
            if subset:
                groups[s] = diagnostics(subset, predictions)
        result = {
            "model_sha256": hashlib.sha256(weights).hexdigest(),
            "audit_sha256": hashlib.sha256(z.read("audit.json")).hexdigest(),
            "split_sha256": hashlib.sha256(
                json.dumps(
                    [
                        (k, metadata[k]["image"], metadata[k]["label"])
                        for k in sorted(labels)
                    ]
                ).encode()
            ).hexdigest(),
            "metrics": metrics,
            "groups": groups,
        }
        print(split, json.dumps(result), flush=True)
        dest = (
            ROOT
            / "runs/detectors/camera_audit"
            / result["audit_sha256"][:12]
            / result["model_sha256"][:12]
        )
        dest.mkdir(parents=True, exist_ok=True)
        (dest / (split + ".json")).write_text(
            json.dumps(dict(**result, predictions=predictions), indent=2)
        )
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("weights", type=Path)
    parser.add_argument(
        "--test", action="store_true", help="Only after freezing the candidate"
    )
    args = parser.parse_args()
    run(args.weights, "test" if args.test else "val")
