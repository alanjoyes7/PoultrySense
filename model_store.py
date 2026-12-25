"""Versioned browser detectors. Only the packaged YOLO graph can be published."""

import ast
import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODELS = ROOT / "models"
DEFAULT = "packaged"
TRIAL_PARENT = "16406c1c3f6bae0c235048c9e584c70dfd38165ca37c2b1d1c0c5fdb310a81db"
REFERENCE = "reference"
REFERENCE_SHA = "83f706076a703b734f24f0dfecae896350588b0ea9f5df1b00b67b533c6bcafe"
POINTER = ROOT / ".local" / "active-model.json"
MAX_BYTES = 14 * 1024**2
VERSION = r"model[1-9][0-9]{0,8}"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def model_path(version):
    if version not in (DEFAULT, REFERENCE) and not re.fullmatch(VERSION, version):
        raise ValueError("Use a numbered model such as model1.")
    return MODELS / f"{version}.onnx"


@lru_cache(maxsize=1)
def packaged():
    return {"version": DEFAULT, "sha256": digest(model_path(DEFAULT).read_bytes())}


def local_info():
    if not POINTER.exists():
        return packaged()
    info = json.loads(POINTER.read_text(encoding="utf-8"))
    if digest(model_path(info["version"]).read_bytes()) != info["sha256"]:
        raise ValueError("Local detector changed. Restore its original file.")
    return info


def browser_export(data):
    """Use only the new learned tensors. Discard paths and other Colab metadata."""
    import numpy as np
    import onnx

    if not 0 < len(data) <= MAX_BYTES:
        raise ValueError("Invalid detector size.")
    source = onnx.load_model_from_string(data)
    meta = {p.key: p.value for p in source.metadata_props}
    if meta.get("task") != "detect" or ast.literal_eval(meta.get("names", "{}")) != {
        0: "bird",
        1: "egg",
    }:
        raise ValueError("Expected class 0 bird, class 1 egg.")
    base = onnx.load(model_path(DEFAULT), load_external_data=False)
    mismatch = "Incompatible YOLO graph. Export using the PoultrySense Colab notebook."
    if len(source.graph.initializer) != len(base.graph.initializer):
        raise ValueError(mismatch)
    for src, dst in zip(source.graph.initializer, base.graph.initializer):
        if (
            len(src.raw_data) != len(dst.raw_data)
            or not np.isfinite(np.frombuffer(src.raw_data, dtype="<f4")).all()
        ):
            raise ValueError("Invalid detector weights.")
        dst.raw_data = src.raw_data
    if source.graph.SerializeToString() != base.graph.SerializeToString() or list(
        source.opset_import
    ) != list(base.opset_import):
        raise ValueError(mismatch)
    return base.SerializeToString()


def cloud_info(db):
    record = db.detectors.find_one({"_id": "active"}, {"_id": 0, "weights": 0})
    return record or packaged()


def publish(db, expected, version, data):
    """Compare and swap a single Mongo document, including on first publish."""
    from fastapi import HTTPException
    from pymongo.errors import DuplicateKeyError

    current = cloud_info(db)
    if expected != current["sha256"]:
        raise HTTPException(409, "The live detector changed. Compare again.")
    try:
        # Require the exact normalized export scored by the local tool.
        if browser_export(data) != data:
            raise ValueError("Use the model updater.")
    except Exception as exc:
        raise HTTPException(422, "Invalid browser detector") from exc
    info = {"version": version, "sha256": digest(data)}
    if version == REFERENCE and info["sha256"] != REFERENCE_SHA:
        raise HTTPException(409, "Only the original rollback model may use reference.")
    if version == current["version"] or (version == DEFAULT and info != packaged()):
        raise HTTPException(409, "Cannot overwrite an existing version.")
    try:
        db.detectors.replace_one(
            {"_id": "active", "sha256": expected},
            {"_id": "active", **info, "weights": data},
            upsert=True,
        )
    except DuplicateKeyError as exc:
        raise HTTPException(409, "The live detector changed. Compare again.") from exc
    return info
