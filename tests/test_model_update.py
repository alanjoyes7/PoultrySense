"""Use temporary files and synthetic scores to exercise both promotion outcomes."""

import io
import os
from argparse import Namespace
from zipfile import ZipFile

import pytest

import model_store as store
from vision import update_model as updater
from vision.browser_score import decision, match, metrics


def test_counts_and_gates():
    box = {"egg": True, "score": 0.8, "x": 0.25, "y": 0.25, "w": 0.5, "h": 0.5}
    assert match([box, box], [(1, 0.5, 0.5, 0.5, 0.5)], 1, 0.6) == (1, 1, 0)
    active = {"bird": metrics(35, 71, 26), "egg": metrics(44, 9, 12)}
    colab = {"bird": metrics(40, 83, 21), "egg": metrics(46, 11, 10)}
    assert len(decision(active, colab)) == 1
    assert "extra egg" in decision(active, colab)[0]
    assert decision(active, active)
    assert decision(active, dict(colab, egg=metrics(43, 0, 13)))
    assert decision(active, {"bird": metrics(1, 0, 60), "egg": metrics(56, 0, 0)})
    assert not decision(active, dict(colab, egg=metrics(46, 8, 10)))
    with pytest.raises(ValueError):
        metrics(0, 3, 0)


def test_download_selection(tmp_path):
    first = tmp_path / "PoultrySense-results.zip"
    first.touch()
    os.utime(first, (1, 1))
    new = tmp_path / "PoultrySense-results (12).zip"
    new.touch()
    (tmp_path / "PoultrySense-Shed.zip").touch()
    (tmp_path / "PoultrySense-results (13).zip.crdownload").touch()
    assert updater.latest(tmp_path) == new


def test_export_safety():
    import onnx

    data = store.model_path("model2").read_bytes()
    assert store.browser_export(data) == data
    model = onnx.load_model_from_string(data)
    model.graph.input[0].type.tensor_type.shape.dim[-1].dim_value = 640
    with pytest.raises(ValueError, match="Incompatible"):
        store.browser_export(model.SerializeToString())
    next(
        p for p in model.metadata_props if p.key == "names"
    ).value = "{0:'egg',1:'bird'}"
    with pytest.raises(ValueError, match="class 0"):
        store.browser_export(model.SerializeToString())


def test_workflow(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "MODELS", tmp_path / "models")
    monkeypatch.setattr(store, "POINTER", tmp_path / "state" / "active-model.json")
    monkeypatch.setattr(updater, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(updater, "DATASET", tmp_path / "dataset.zip")
    updater.DATASET.write_bytes(b"fixture")
    baseline = {"version": "model2", "sha256": store.digest(b"old")}
    monkeypatch.setattr(store, "packaged", lambda: baseline)
    monkeypatch.setattr(store, "browser_export", lambda data: data)
    updater.write(store.model_path("model2"), b"old")
    uploads = []
    monkeypatch.setattr(updater, "hosted_upload", lambda *args: uploads.append(args))
    new = tmp_path / "PoultrySense-results.zip"
    args = Namespace(
        list=False, test=None, compare=None, zip=new, rollback=False, dry_run=False
    )

    with ZipFile(new, "w") as z:
        z.writestr("candidate.pt", b"broken")
    with pytest.raises(ValueError, match="Both candidate"):
        updater.run(args)
    assert updater.versions() == ["model2"]

    def make_zip(weights, dataset=b"fixture"):
        pt = io.BytesIO()
        with ZipFile(pt, "w") as z:
            z.writestr("test/data.pkl", b"not executable")
        with ZipFile(new, "w") as z:
            z.writestr("candidate.pt", pt.getvalue())
            z.writestr("candidate.onnx", weights)
            z.writestr("dataset.sha256", store.digest(dataset))
            z.writestr("shed/results.csv", "metrics")
            z.writestr("../escape.txt", b"invalid")

    def score(models, dataset, split):
        return {
            "split": split,
            "frames": 20,
            "scores": {
                name: dict.fromkeys(
                    ["bird", "egg"],
                    metrics(8, 2, 2) if data == b"old" else metrics(10, 0, 0),
                )
                for name, data in models.items()
            },
        }

    monkeypatch.setattr(updater, "compare", score)
    monkeypatch.setattr(updater, "T4", tmp_path / "PoultrySense-T4.zip")
    monkeypatch.setattr(
        updater,
        "release_check",
        lambda *args: {"val": {"reasons": []}, "test": {"reasons": []}},
    )
    make_zip(b"changed", b"different archive")
    updater.run(args)
    assert not uploads
    assert updater.versions() == ["model2", "model3"]
    assert not list(tmp_path.rglob("escape.txt"))
    assert (updater.RUNS / "model3/shed/results.csv").read_text() == "metrics"
    make_zip(b"better")
    args.dry_run = True
    updater.run(args)
    args.dry_run = False
    args.test = "model4"
    updater.run(args)
    args.test = None
    assert not uploads and store.local_info() == baseline
    with monkeypatch.context() as patch:
        patch.setattr(
            updater,
            "release_check",
            lambda *args: {
                "val": {"reasons": []},
                "test": {"reasons": ["false alarm"]},
            },
        )
        updater.run(args)
        assert not uploads and store.local_info() == baseline
    with monkeypatch.context() as patch:

        def offline(*args):
            raise OSError("No connection")

        patch.setattr(updater, "hosted_upload", offline)
        with pytest.raises(OSError):
            updater.run(args)
        assert store.local_info() == baseline
    updater.run(args)
    updater.run(args)
    assert len(uploads) == 1 and store.local_info()["version"] == "model4"
    assert updater.versions() == ["model2", "model3", "model4"]
    args.rollback = True
    updater.run(args)
    assert len(uploads) == 2 and store.local_info() == baseline
