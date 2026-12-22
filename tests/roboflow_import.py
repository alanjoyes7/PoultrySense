"""Run with .edge Python to validate the real transfer package and class map."""

import hashlib
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from vision.prepare_t4 import TRUSTED_PT, categories, latest_exports, remap, sha
from vision.selection import selected_weights
from vision.update_model import training_archive_matches


def verify():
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
            == sha(selected_weights())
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
