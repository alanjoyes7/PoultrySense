"""Run with .edge Python to validate the real transfer package and class map."""

import hashlib
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from vision.prepare_t4 import TRUSTED_PT, categories, latest_exports, remap, sha
from vision.update_model import training_archive_matches


def verify():
    from vision.prepare_t4 import retry_rename

    source = Mock()
    source.rename.side_effect = [PermissionError(), None]
    with patch("vision.prepare_t4.time.sleep"):
        retry_rename(source, "published")
    assert source.rename.call_count == 2
    with tempfile.TemporaryDirectory() as folder:
        inbox = Path(folder)
        for filename, workspace, version in [
            ("old", "farm", 9),
            ("new", "farm", 10),
            ("other", "shed", 2),
        ]:
            with ZipFile(inbox / (filename + ".zip"), "w") as out:
                out.writestr(
                    "data.yaml",
                    f"roboflow: {{workspace: {workspace}, project: birds, version: {version}}}",
                )
        assert [p.name for p in latest_exports(inbox)] == ["new.zip", "other.zip"]
        with ZipFile(inbox / "conflict.zip", "w") as out:
            out.writestr(
                "data.yaml",
                "roboflow: {workspace: farm, project: birds, version: 10}\nnames: [chicken]",
            )
        try:
            latest_exports(inbox)
        except ValueError as error:
            assert "Conflicting exports" in str(error)
        else:
            raise AssertionError("Conflicting same-version exports accepted")
    config = categories(b"names: [Damage, Egg, Mating, Quail, Tag]")
    assert (
        remap(b"3 .5 .5 .6 .6\n4 .5 .5 .3 .3\n1 .75 .75 .2 .2", config)
        == b"0 0.5 0.5 0.6 0.6\n1 0.75 0.75 0.2 0.2\n"
    )
    assert not remap(b"4 .5 .5 .2 .2", config)
    assert not remap(b"3 .5 .5 .1 .1\n99 .2 .2 .1 .1", config)
    for invalid in (b"3 nan .5 .3 .2", b"3 .5 .5 .2 .2 .3 .3", b"1 .8 .8 .9 .9"):
        try:
            remap(invalid, config)
        except ValueError:
            continue
        raise AssertionError("Invalid box accepted")
    import numpy as np

    from vision.integrate_detector import crop, egg_box
    from vision.prepare_detector import crop_labels

    sample = np.zeros((100, 100, 3), dtype=np.uint8)
    egg = egg_box("0 0.3 0.3 0.7 0.3 0.7 0.7 0.3 0.7")
    assert crop(sample, [egg], (0, 0, 50, 100)) is None
    _, boxes = crop(sample, [egg], (10, 10, 90, 90))
    assert np.allclose(boxes, [[0.5, 0.5, 0.5, 0.5]])
    # Keep an intact bird, reject the whole view if a second bird would
    # be visible with no label, and clip against the actual pixel window.
    birds = [(0, 0.25, 0.5, 0.2, 0.4), (0, 0.8, 0.5, 0.4, 0.4)]
    assert not crop_labels(birds, 100, 50, (0, 0, 70, 50))
    assert np.allclose(
        crop_labels(birds, 100, 50, (0, 0, 80, 50)),
        [(0, 0.3125, 0.5, 0.25, 0.4), (0, 0.875, 0.5, 0.25, 0.4)],
    )
    target = ROOT / "PoultrySense-T4.zip"
    assert training_archive_matches(
        sha(target), sha(ROOT / "dataset/sources/shed/reviewed.zip")
    )
    with ZipFile(target) as merged:
        assert merged.testzip() is None
        names = set(merged.namelist())
        assert len(names) == len(merged.namelist())
        assert (
            hashlib.sha256(merged.read("model4.pt")).hexdigest()
            == TRUSTED_PT
            == sha(ROOT / "models/reference.pt")
        )
        from vision.prepare_t4 import summary

        manifest = json.loads(merged.read("training.json"))
        assert summary(merged) == manifest["splits"]
        audit = json.loads(merged.read("audit.json"))
        assert audit["policy"] == "grouped-v2"
        assert audit["checked"] == len(audit["records"])
        assert audit["excluded"] == Counter(
            row["excluded"] for row in audit["records"].values() if "excluded" in row
        )
        kept = {k: r for k, r in audit["records"].items() if "excluded" not in r}
        assert set(kept) == {n for n in names if n.startswith("images/")}
        groups = {}
        for filename, row in kept.items():
            split = filename.split("/")[1]
            assert groups.setdefault(row["group"], split) == row["split"] == split
            assert split != "train" or not row["flags"]
            assert hashlib.sha256(merged.read(filename)).hexdigest() == row["image"]
            label = f"labels/{split}/{Path(filename).stem}.txt"
            assert hashlib.sha256(merged.read(label)).hexdigest() == row["label"]
        from vision.quail_study import GENERIC, MODEL14, RECIPE, plan

        assert manifest["recipe"] == RECIPE and manifest["checkpoint"] == "model14.pt"
        assert (
            hashlib.sha256(merged.read("model14.pt")).hexdigest()
            == MODEL14
            == sha(ROOT / "models/model1.pt")
        )
        assert hashlib.sha256(merged.read("yolo11n.pt")).hexdigest() == GENERIC
        raw = merged.read("study.json")
        assert raw == (ROOT / "dataset/yolo/study.json").read_bytes()
        assert hashlib.sha256(raw).hexdigest() == manifest["study_sha256"]
        study = json.loads(raw)
        assert study == plan(audit["records"])
        assert (
            study["folds"] == manifest["folds"]
            and study["training"] == manifest["focus"]
        )
        seen_groups = {}
        for key, row in study["rows"].items():
            assert kept[key]["split"] == "train"
            assert (
                seen_groups.setdefault(kept[key]["group"], row["fold"]) == row["fold"]
            )
            assert not kept[key]["birds"] or kept[key]["source"] in {
                "quail",
                "fieldquail",
                "shed",
                "shedcrop",
            }
        assert len(study["folds"]) == 3
        assert all(kept[n]["split"] == "val" for n in study["selection"])
        assert sum(f["validation"]["images"] for f in study["folds"]) == sum(
            kept[n]["source"] != "shedcrop" for n in study["rows"]
        )
        review = audit["shed_review"]
        assert review == manifest["audit"]["shed_review"]
        if review:
            shed = ROOT / "dataset/sources/shed"
            index = shed / "label-review.json"
            assert review["sha256"] == sha(index)
            original = json.loads(index.read_text())
            assert review["held"] == len(original["held"])
            revised = {
                Path(k).stem.removeprefix("shed_"): v
                for k, v in audit["records"].items()
                if v.get("review") == "shed-v2"
            }
            assert revised.keys() == original["revised"].keys()
            assert Counter(r["split"] for r in revised.values()) == review["revised"]
            for stem, row in revised.items():
                split = row["split"]
                assert row["source"] == "shed"
                label = (shed / "labels" / split / (stem + ".txt")).read_text()
                assert (
                    hashlib.sha256(label.encode()).hexdigest()
                    == original["revised"][stem]["label"]
                )
                if "excluded" not in row:
                    packed = merged.read(f"labels/{split}/shed_{stem}.txt").decode()
                    assert list(map(float, packed.split())) == list(
                        map(float, label.split())
                    )
            for name in kept:
                assert Path(name).stem.split("_", 1)[-1] not in original["held"]
        held = json.loads((ROOT / "vision/held_quail.json").read_text())
        assert not any(
            r["image"] in held for r in kept.values() if r["split"] == "train"
        )
        shed = ROOT / "dataset/sources/shed"
        flags = shed / "review-flags.json"
        if flags.exists():
            for stem, flag in json.loads(flags.read_text()).items():
                if sha(shed / "labels/train" / (stem + ".txt")) == flag["label"]:
                    for prefix in ("shed_", "shedcrop_"):
                        assert f"images/train/{prefix}{stem}.jpg" not in kept
        provenance = json.loads(merged.read("additional-training.json"))
        for path, meta in kept.items():
            if meta["source"] not in {"flock", "road", "belt", "conveyor"}:
                continue
            entry = provenance[Path(path).stem]
            assert entry["source"] == meta["source"] and meta["split"] == "train"
            if meta["source"] in {"belt", "conveyor"}:
                assert meta["eggs"] > 0 and meta["birds"] == 0
                x, y, right, bottom = entry["window"]
                assert 0 <= x < right and 0 <= y < bottom
            else:
                assert meta["birds"] > 0 and meta["eggs"] == 0
        if "fieldquail" in audit["training_by_source"]:
            credits = json.loads(merged.read("field-quail-credits.json"))
            for path, row in kept.items():
                if row["source"] == "fieldquail":
                    assert row["split"] == "train"
                    assert (
                        row["image"] == credits[Path(path).stem.split("_")[1]]["sha256"]
                    )
        for name in names:
            if name.startswith(("images/", "labels/")):
                assert (ROOT / "dataset/yolo" / name).read_bytes() == merged.read(name)
        new = {n for n in names if n.startswith("images/train/rf_")}
        assert any(n.startswith("images/train/indoor_people_") for n in names)
        images = [p for p in names if p.startswith("images/")]
        assert len(images) == len(
            {hashlib.sha256(merged.read(p)).digest() for p in images}
        )
        print("Verified splits", Counter(p.split("/")[1] for p in images))
        counts = Counter()
        for name in new:
            if name.startswith("images/"):
                labels = merged.read("labels/train/" + Path(name).stem + ".txt")
                assert labels.strip()
                for line in labels.splitlines():
                    cls, *coords = map(float, line.split())
                    assert cls in (0, 1) and len(coords) == 4
                    counts[int(cls)] += 1
        print("New training boxes", counts)
    for cell in json.loads(
        (ROOT / "PoultrySense_Colab.ipynb").read_text(encoding="utf8")
    )["cells"]:
        code = "".join(cell["source"])
        if cell["cell_type"] == "code" and not code.startswith("%"):
            compile(code, "T4", "exec")


if __name__ == "__main__":
    verify()
