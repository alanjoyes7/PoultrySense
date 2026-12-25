"""Use temporary files and synthetic scores to exercise both promotion outcomes."""

import io
import json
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
    # Even a small real gain counts when neither class gets worse.
    small = {"bird": metrics(500, 5, 500), "egg": metrics(20, 0, 2)}
    assert not decision(small, {**small, "bird": metrics(501, 5, 499)})
    assert decision(active, dict(colab, egg=metrics(43, 0, 13)))
    assert decision(active, {"bird": metrics(1, 0, 60), "egg": metrics(56, 0, 0)})
    assert not decision(active, dict(colab, egg=metrics(46, 8, 10)))
    with pytest.raises(ValueError):
        metrics(0, 3, 0)


def test_release_compares_dashboard_below_long_term_goals(monkeypatch):
    from vision import detector_gate

    monkeypatch.setattr(store, "local_info", lambda: {"sha256": store.TRIAL_PARENT})
    monkeypatch.setattr(updater.yolo26_trial, "dashboard_assets", lambda: "complete")
    reference = {"bird": metrics(50, 10, 50), "egg": metrics(40, 0, 10)}
    candidate = dict(reference, bird=metrics(51, 10, 49))
    def assess(models, split, *, dashboard):
        assert dashboard == "complete"
        return {"dashboard": {"scores": reference},
                "model6": {"scores": candidate.copy(), "reasons": []}}

    monkeypatch.setattr(detector_gate, "assess", assess)
    assert set(updater.release_check("model6", b"fixture")) == {"val", "test"}
    candidate["bird"] = metrics(49, 10, 51)
    blocked = updater.release_check("model6", b"fixture")
    assert set(blocked) == {"val"} and blocked["val"]["reasons"]


def test_download_selection(tmp_path):
    first = tmp_path / "PoultrySense-results.zip"
    first.touch()
    os.utime(first, (1, 1))
    new = tmp_path / "PoultrySense-results (12).zip"
    new.touch()
    (tmp_path / "PoultrySense-Shed.zip").touch()
    (tmp_path / "PoultrySense-results (13).zip.crdownload").touch()
    assert updater.latest(tmp_path) == new


def test_archived_numbers_stay_reserved(tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(store, "MODELS", tmp_path / "models")
    store.MODELS.mkdir()
    store.model_path("model4").write_bytes(b"baseline")
    old = tmp_path / "runs/model12/import.json"
    old.parent.mkdir(parents=True)
    old.write_text(json.dumps({"sha256": store.digest(b"archived")}))
    monkeypatch.setattr(
        updater,
        "read_export",
        lambda path: (b"checkpoint", path.read_bytes(), {}, None),
    )
    zip_path = tmp_path / "results.zip"
    zip_path.write_bytes(b"archived")
    with pytest.raises(ValueError, match="archived model12"):
        updater.import_zip(zip_path)
    assert not (tmp_path / "runs/model13").exists()
    zip_path.write_bytes(b"new")
    assert updater.import_zip(zip_path) == "model13"
    assert updater.import_zip(zip_path) == "model13"


def test_restarted_series_keeps_single_number_and_rollback(tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(store, "MODELS", tmp_path / "models")
    monkeypatch.setattr(store, "POINTER", tmp_path / "state/active-model.json")
    monkeypatch.setattr(
        updater, "read_export", lambda p: (b"pt", p.read_bytes(), {}, None)
    )
    legacy = updater.RUNS / "history/legacy"
    for name, data in [
        ("model4", b"rollback"),
        ("model14", b"active"),
        ("model15", b"retired"),
    ]:
        updater.save(
            legacy / name / "import.json",
            {"version": name, "sha256": store.digest(data)},
        )
    active = {"version": "model1", "sha256": store.digest(b"active")}
    reference = {"version": "reference", "sha256": store.digest(b"rollback")}
    updater.write(store.model_path("model1"), b"active")
    updater.write(store.model_path("reference"), b"rollback")
    updater.save(
        updater.RUNS / "model1/import.json", dict(active, hosted_version="model14")
    )
    updater.save(store.POINTER, active)
    updater.save(store.POINTER.with_name("previous-model.json"), reference)
    assert updater.versions() == ["model1"]
    path = tmp_path / "test.zip"
    path.write_bytes(b"active")
    assert updater.import_zip(path) == "model1"
    path.write_bytes(b"retired")
    with pytest.raises(ValueError, match="archived model15"):
        updater.import_zip(path)
    for local in (2, 3, 4):
        path.write_bytes(str(local).encode())
        version = updater.import_zip(path)
        assert version == f"model{local}"
        assert updater.import_zip(path) == version
        info = {"version": version, "sha256": store.digest(path.read_bytes())}
        updater.verify_identity(info)
        record = json.loads((updater.RUNS / version / "import.json").read_text())
        assert record["version"] == version and "hosted_version" not in record
    with pytest.raises(ValueError, match="identity"):
        updater.verify_identity(dict(active, sha256="changed"))
    uploads = []
    monkeypatch.setattr(
        updater,
        "hosted_upload",
        lambda old, new, data: uploads.append(
            (old["version"], new["version"])
        ),
    )
    updater.rollback(active)
    assert store.local_info() == reference
    updater.rollback(reference)
    assert store.local_info() == active
    assert uploads == [("model1", "reference"), ("reference", "model1")]
    assert store.model_path("reference").read_bytes() == b"rollback"


def test_export_safety():
    import onnx

    data = store.model_path(store.DEFAULT).read_bytes()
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


def test_report_links_the_original_files_to_the_numeric_check(tmp_path, monkeypatch):
    pt = io.BytesIO()
    with ZipFile(pt, "w") as checkpoint:
        checkpoint.writestr("model/data.pkl", b"never loaded")
    data = pt.getvalue()
    original = b"with metadata"
    dataset = store.digest(b"training data")
    monkeypatch.setattr(store, "browser_export", lambda raw: b"normalized")
    report = {
        "version": 1,
        "images": 182,
        "checkpoint_sha256": store.digest(data),
        "onnx_sha256": store.digest(original),
        "dataset_sha256": dataset,
        "max_errors": {"selected_to_pt": [0, 0], "pt_to_onnx": [0.01, 0.0001]},
    }

    def read(**changes):
        path = tmp_path / "result.zip"
        with ZipFile(path, "w") as z:
            z.writestr("candidate.pt", data)
            z.writestr("candidate.onnx", original)
            z.writestr("dataset.sha256", dataset)
            z.writestr("validation/export_check.json", json.dumps(report | changes))
        return updater.read_export(path)

    _, weights, reports, sha = read()
    assert weights == b"normalized" and sha == dataset
    assert "validation/export_check.json" in reports
    for field in ("checkpoint_sha256", "onnx_sha256", "dataset_sha256"):
        with pytest.raises(ValueError, match="does not match"):
            read(**{field: store.digest(b"different")})
    for bad in (0.002, float("nan"), -1, None):
        with pytest.raises(ValueError, match="verification failed"):
            read(max_errors=report["max_errors"] | {"pt_to_onnx": [0, bad]})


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
