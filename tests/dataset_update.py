"""Exercise the incremental importer in a temporary workspace with the .edge interpreter."""

import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vision"))
import update_dataset as update


def check():
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        root = base / "shed_dataset"
        videos = base / "videos"
        for folder in ("train", "val", "test"):
            (videos / folder).mkdir(parents=True)
        for i in range(7):
            video = (
                videos / ("test" if i == 6 else "train" if i == 5 else "") / f"{i}.avi"
            )
            writer = cv2.VideoWriter(
                str(video), cv2.VideoWriter_fourcc(*"MJPG"), 5, (64, 64)
            )
            assert writer.isOpened()
            for _ in range(5):
                writer.write(np.full((64, 64, 3), 30 * i, dtype=np.uint8))
            writer.release()
        shutil.copyfile(videos / "0.avi", videos / "another.avi")
        shutil.copyfile(videos / "test/6.avi", videos / "reserved.avi")
        update.ingest(videos, root, 0.2, dry_run=True)
        assert not root.exists()
        update.ingest(videos, root, 0.2)
        items = list(update.images(root))
        assert len(items) == 6 and sum(s == "val" for s, _, _ in items) == 1
        assert len(json.loads((root / "imports.json").read_text())) == 6
        update.ingest(videos, root, 0.2)
        assert list(update.images(root)) == items
        example = "0 0.3 0.3 0.2 0.2\n1 0.7 0.7 0.2 0.2\n"
        for i, (split, image, label) in enumerate(items):
            label.parent.mkdir(exist_ok=True, parents=True)
            if i in (0, 1):
                p = root / "proposals" / split / (image.stem + ".json")
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("[]" if i else "[[1,0.5,0.5,0.2,0.2,0.91]]")
            else:
                label.write_text(example)
        output = base / "draft.zip"
        update.draft(root, output)
        with zipfile.ZipFile(output) as archive:
            assert len([n for n in archive.namelist() if n.endswith(".jpg")]) == 5
            assert not any(n.startswith("proposals") for n in archive.namelist())
        assert not items[0][2].exists()
        assert not items[1][2].exists()
        reviewed = base / "reviewed.zip"
        reviewed.write_bytes(b"previous export")
        try:
            update.publish(root, reviewed)
        except ValueError:
            assert reviewed.read_bytes() == b"previous export"
        else:
            raise AssertionError("Missing labels did not block export")
        for _, _, label in items[:2]:
            label.write_text(example)
        update.publish(root, reviewed)
        with zipfile.ZipFile(reviewed) as archive:
            assert archive.testzip() is None
            assert len([n for n in archive.namelist() if n.endswith(".txt")]) == 6
            assert b"4.avi" in archive.read("manifest.csv")
        # A partial export skips unlabelled frames and keeps a separate test set.
        for name in ("images", "labels"):
            (root / name / "test").mkdir()
        cv2.imwrite(str(root / "images/test/reserved.jpg"), np.full((64,64,3), 231, np.uint8))
        (root / "labels/test/reserved.txt").write_text(example)
        items[0][2].unlink()
        update.export(root, reviewed, labelled_only=True)
        with zipfile.ZipFile(reviewed) as archive:
            assert b"test: images/test" in archive.read("poultry.yaml")
            assert "images/test/reserved.jpg" in archive.namelist()
            assert items[0][1].relative_to(root).as_posix() not in archive.namelist()
        # A failed decode must not claim the recording or alter the previous export.
        bad = videos / "broken.mp4"
        bad.write_bytes(b"invalid")
        with patch.object(update, "samples", side_effect=ValueError("bad video")):
            try:
                update.ingest(videos, root, 3)
            except ValueError:
                assert update.digest(bad) not in json.loads(
                    (root / "imports.json").read_text()
                )
            else:
                raise AssertionError("Bad file was accepted")
        print("Dataset update checks passed")


if __name__ == "__main__":
    check()
