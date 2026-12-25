"""Local YOLO26s evaluation. Never publish this larger graph via the farm API."""

import json
import math
import time
from zipfile import ZipFile

from model_store import ROOT, digest

SEED_SHA = "646f8bc3fe0a656803d95c294f7852321748cb29d13466a1af8862e2db384a1b"
# Measured on trusted two-class YOLO26s exports (Ultralytics 8.4.249,
# opset 17, 416, nms=None, simplify=False). Only weight values may vary.
GRAPH_SHA = "f692156f89861d87c4f15c2cffb016e6be1a30bb6f1a29c548bbc16efda88a40"
MAX_ONNX = 40 * 1024**2


def normalize(raw):
    """Discard model-level metadata and accept only the pinned dense-head graph."""
    import numpy as np
    import onnx

    if not 0 < len(raw) <= MAX_ONNX:
        raise ValueError("Invalid trial model size.")
    source = onnx.load_model_from_string(raw)
    meta = {p.key: p.value for p in source.metadata_props}
    if (
        meta.get("task") != "detect"
        or meta.get("names") != "{0: 'bird', 1: 'egg'}"
        or meta.get("end2end") != "False"
        or [(o.domain, o.version) for o in source.opset_import] != [("", 17)]
    ):
        raise ValueError("Expected a two-class YOLO26s raw camera export.")
    graph = source.graph
    values = []
    for tensor in graph.initializer:
        data = tensor.raw_data
        if (
            tensor.data_type != onnx.TensorProto.FLOAT
            or len(data) != 4 * math.prod(tensor.dims)
            or not np.isfinite(np.frombuffer(data, dtype="<f4")).all()
        ):
            raise ValueError("Invalid YOLO26s parameters.")
        values.append(data)
        tensor.ClearField("raw_data")
    if digest(graph.SerializeToString()) != GRAPH_SHA:
        raise ValueError(
            "Unexpected YOLO26s graph. Check the exporter version before scoring."
        )
    for tensor, data in zip(graph.initializer, values, strict=True):
        tensor.raw_data = data
    model = onnx.helper.make_model(
        graph, opset_imports=[onnx.helper.make_opsetid("", 17)], ir_version=8
    )
    onnx.helper.set_model_props(
        model, {k: meta[k] for k in ("task", "names", "end2end")}
    )
    onnx.checker.check_model(model)
    return model.SerializeToString()


def verify_recipe(reports, archive, checksum):
    """Only score the same audited archive, seed and camera resolution."""
    exp = json.loads(reports["validation/experiment.json"])
    check = json.loads(reports["validation/export_check.json"])
    with ZipFile(archive) as z:
        manifest = json.loads(z.read("training.json"))
        study = json.loads(z.read("study.json"))
    if (
        not isinstance(exp, dict)
        or not isinstance(check, dict)
        or exp.get("architecture") != "yolo26s"
        or exp.get("initial") != "yolo26s.pt"
        or exp.get("seed_sha256") != SEED_SHA
        or exp.get("input_sha256") != checksum
        or exp.get("camera_size") != 416
        or exp.get("quail_first") is not True
        or exp.get("training_images") != len(study["rows"])
        or exp.get("selection_images") != len(study["selection"])
        or check.get("images") != manifest["splits"]["val"]["images"]
    ):
        raise ValueError("Incomplete YOLO26s quail trial or mismatched package.")

    views = manifest.get("cage_views")
    if views is not None and (
        exp.get("view_manifest") != views
        or exp.get("training_views") != sum(views["counts"].values())
        or exp.get("train_size") != 640
    ):
        raise ValueError("Missing or mismatched cage training views or input size.")


# Same preselected recording groups used by the notebook. Never select by score.
WIRE = ("shed_shed4_", "shed_shed5_", "shed_clip_f5f659b394666bda_")


def bird_slices(frames, predictions):
    """Score bird groups separately. The groups overlap and must never be summed."""
    from vision.browser_score import LIMITS, match, metrics

    groups = {"crowded": [], "wire_cages": [], "pairs": []}
    for key, truth in frames.labels.items():
        if frames.sources[key] != "shed":
            continue
        count = sum(row[0] == 0 for row in truth)
        if not count:
            continue
        tally = match(predictions[key], truth, 0, LIMITS["bird"])
        if count >= 4:
            groups["crowded"].append(tally)
        if key.startswith(WIRE):
            groups["wire_cages"].append(tally)
        if count == 2:
            groups["pairs"].append(tally)
    return {
        name: {"frames": len(rows), **metrics(*map(sum, zip(*rows)))}
        if rows
        else {"frames": 0}
        for name, rows in groups.items()
    }


def dashboard_assets():
    """Score the complete dashboard detector, including the optional specialist."""
    folder = ROOT / "models/trial"
    parts = {
        key: (folder / f"{key}.onnx").read_bytes()
        for key in ("balanced", "model3", "verify", "cage", "model5")
    }
    worker = (ROOT / "static/balanced.mjs").read_bytes()
    return parts.pop("balanced"), {"diagnostic_worker": worker, "balanced": parts}


def print_result(name, result):
    print(name, f"{result['seconds']:.1f}s including browser I/O")
    for key, row in result["scores"].items():
        print(f"  {key}: precision {row['precision']:.1%}, recall {row['recall']:.1%}")
    for key in ("crowded", "wire_cages", "pairs"):
        row = result[key]
        if row["frames"]:
            print(
                f"  {key} ({row['frames']} frames): {row['matched']} matched, "
                f"{row['missed']} missed, {row['extra']} extra, recall {row['recall']:.1%}"
            )
    print(
        "  false boxes",
        result["false_boxes"],
        "on",
        result["negative_frames"],
        "negatives, egg preview",
        result["egg_check_false_boxes"],
        "birds called eggs",
        result["birds_as_eggs"],
        flush=True,
    )


def compare_validation(models):
    """Compare the candidate with both the numbered fallback and dashboard pipeline."""
    from playwright.sync_api import sync_playwright

    from vision.browser_score import LIMITS, decision, score
    from vision.compare_pair import benchmark_hash, evaluate
    from vision.detector_gate import Frames

    fallback, new = models
    frames = Frames("val")
    results = {}
    jobs = {name: (data, {}) for name, data in models.items()}
    try:
        jobs["balanced"] = dashboard_assets()
    except FileNotFoundError:
        print("Dashboard files missing. Only the numbered models can be compared.")
    print("Local only. Camera validation on", len(frames.labels), "frames.", flush=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        for name, (data, options) in jobs.items():
            predictions = {}
            start = time.monotonic()
            print("Scoring", name, flush=True)
            score(
                browser,
                data,
                frames,
                frames.labels,
                observe=predictions.__setitem__,
                **options,
            )
            elapsed = time.monotonic() - start
            report = evaluate(frames, predictions)
            report.update(
                sha256=digest(data), seconds=elapsed, **bird_slices(frames, predictions)
            )
            if options:
                report["worker"] = digest(options["diagnostic_worker"])
                report["support_sha256"] = {
                    k: digest(v) for k, v in options["balanced"].items()
                }
            results[name] = report
            print_result(name, report)
        browser.close()
    candidate = results[new]
    reasons = list(candidate["reasons"])
    for name in (fallback, "balanced"):
        if name not in results:
            reasons.append("dashboard comparison unavailable")
            continue
        reference = results[name]
        reasons.extend(
            f"vs {name}: {reason}"
            for reason in decision(reference["shed_only"], candidate["shed_only"])
        )
    if sum(source == "shed" for source in frames.sources.values()) < 10:
        reasons.append("fewer than 10 reviewed frames")
    return {
        "split": "val",
        "mode": "standard-and-balanced" if "balanced" in results else "standard",
        "execution_provider": "wasm",
        "thresholds": LIMITS,
        "benchmark": benchmark_hash(frames),
        "frames": len(frames.labels),
        "models": results,
        "reasons": reasons,
    }
