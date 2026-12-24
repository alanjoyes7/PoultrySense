"""Verify still-image imports without touching the real dataset."""

import json
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vision"))
import update_dataset as update

with TemporaryDirectory() as tmp:
    root = Path(tmp) / "dataset"
    src = Path(tmp) / "videos"
    (src / "val").mkdir(parents=True)
    (src / "test").mkdir()
    for i, name in enumerate(
        ("one.JPG", "two.png", "val/three.webp", "test/four.jpeg")
    ):
        assert cv2.imwrite(str(src / name), np.full((36, 64, 3), i * 40, np.uint8))
    shutil.copyfile(src / "one.JPG", src / "duplicate.jpg")
    shutil.copyfile(src / "test/four.jpeg", src / "reserved.jpg")
    update.ingest(src, root, 2)
    update.ingest(src, root, 2)
    assert sorted(s for s, _, _ in update.images(root)) == ["train", "train", "val"]
    records = json.loads((root / "imports.json").read_text())
    assert len(records) == 3
    assert all(v["frames"] == 1 and not v["auto"] for v in records.values())
    (src / "corrupt.jpg").write_bytes(b"oops")
    try:
        update.ingest(src, root, 2)
    except ValueError as exc:
        assert "Cannot read photo" in str(exc)
    else:
        raise AssertionError("Invalid photo was accepted")
    assert records == json.loads((root / "imports.json").read_text())
    print("Photo import passed")
