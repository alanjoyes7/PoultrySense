"""Exercise local-only trial boundaries without private weights or footage."""

import json
from argparse import Namespace
from zipfile import ZipFile

import pytest

import model_store as store
from vision import update_model as updater
from vision import yolo26_trial as trial


def test_egg_check_is_one_to_one_and_never_removes_a_bird():
    from vision.verify_eggs import confirm

    egg = {
        "egg": True,
        "score": 0.8,
        "x": 0.1,
        "y": 0.1,
        "cx": 0.2,
        "cy": 0.2,
        "w": 0.2,
        "h": 0.2,
    }
    bird = dict(egg, egg=False)
    proposal = [bird, egg, dict(egg, score=0.7)]
    assert confirm(proposal, [egg]) == [bird, egg]
    assert confirm(proposal, []) == [bird]
    assert confirm(proposal, [bird, dict(egg, score=0.59)]) == [bird]
    assert confirm(proposal, [dict(egg, cx=0.8)]) == [bird]
    assert confirm([], [egg]) == []


def test_trial_recipe_requires_full_quail_and_validation_counts(tmp_path):
    package = tmp_path / "study.zip"
    with ZipFile(package, "w") as z:
        z.writestr("training.json", json.dumps({"splits": {"val": {"images": 3}}}))
        z.writestr("study.json", json.dumps({"rows": ["a", "b"], "selection": ["v"]}))
    digest = store.digest(package.read_bytes())
    exp = {
        "architecture": "yolo26s",
        "initial": "yolo26s.pt",
        "seed_sha256": trial.SEED_SHA,
        "input_sha256": digest,
        "camera_size": 416,
        "quail_first": True,
        "training_images": 2,
        "selection_images": 1,
    }

    def check(count, **overrides):
        trial.verify_recipe(
            {
                "validation/experiment.json": json.dumps(exp | overrides),
                "validation/export_check.json": json.dumps({"images": count}),
            },
            package,
            digest,
        )

    check(3)
    for changes in (
        {"training_images": 1},
        {"camera_size": 640},
        {"seed_sha256": "bad"},
        {"selection_images": 2},
        {"quail_first": False},
        {"input_sha256": "bad"},
    ):
        with pytest.raises(ValueError):
            check(3, **changes)
    with pytest.raises(ValueError):
        check(2)
    views = {"version": "cage-v1", "counts": {"wire": 1, "right": 2}, "sha256": "a"}
    with ZipFile(package, "w") as z:
        z.writestr(
            "training.json",
            json.dumps(
                {
                    "splits": {"val": {"images": 3}},
                    "cage_views": views,
                }
            ),
        )
        z.writestr("study.json", json.dumps({"rows": ["a", "b"], "selection": ["v"]}))
    digest = store.digest(package.read_bytes())
    exp.update(input_sha256=digest, train_size=640)
    with pytest.raises(ValueError, match="cage"):
        check(3)
    exp.update(training_views=3, view_manifest=views)
    check(3)
    for changes in (
        {"training_views": 2},
        {"view_manifest": dict(views, sha256="other")},
        {"train_size": 416},
    ):
        with pytest.raises(ValueError, match="cage"):
            check(3, **changes)


def test_cage_metrics_only_use_prespecified_bird_frames():
    crowded, pair, other, eggs, public = (
        "shed_shed4_01.jpg",
        "shed_shed5_10.jpg",
        "shed_shed50_01.jpg",
        "shed_shed5_00.jpg",
        "shed_shed4_02.jpg",
    )
    birds = [(0, x, 0.5, 0.1, 0.1) for x in (0.2, 0.4, 0.6, 0.8)]
    labels = {
        crowded: birds,
        pair: birds[:2],
        other: birds[:1],
        eggs: [(1, 0.3, 0.5, 0.1, 0.1)],
        public: birds,
    }
    frames = Namespace(labels=labels, sources={k: "shed" for k in labels})
    frames.sources[public] = "quail"
    box = {"x": 0.15, "y": 0.45, "w": 0.1, "h": 0.1, "egg": False, "score": 0.9}
    predictions = {k: [] for k in labels}
    predictions[crowded] = [box, box, dict(box, x=0.35, score=0.35)]
    predictions[pair] = [dict(box, egg=True)]
    report = trial.bird_slices(frames, predictions)
    assert report["wire_cages"]["frames"] == 2
    assert report["wire_cages"]["matched"] == 1
    assert report["wire_cages"]["extra"] == 1
    assert report["wire_cages"]["missed"] == 5
    assert report["crowded"]["recall"] == 0.25
    assert report["pairs"]["missed"] == 2
    assert trial.bird_slices(Namespace(labels={}), {})["pairs"] == {"frames": 0}


def test_trial_graph_pins_computation_and_rejects_invalid_parameters(monkeypatch):
    from onnx import TensorProto as T
    from onnx import helper as h

    x = h.make_tensor_value_info("x", T.FLOAT, [1])
    y = h.make_tensor_value_info("y", T.FLOAT, [1])
    graph = h.make_graph(
        [h.make_node("Add", ["x", "bias"], ["y"])],
        "example",
        [x],
        [y],
        [h.make_tensor("bias", T.FLOAT, [1], b"\0" * 4, raw=True)],
    )
    model = h.make_model(graph, opset_imports=[h.make_opsetid("", 17)], ir_version=8)
    h.set_model_props(
        model,
        {
            "task": "detect",
            "names": "{0: 'bird', 1: 'egg'}",
            "end2end": "False",
            "unused": "strip me",
        },
    )
    raw = model.SerializeToString()
    with pytest.raises(ValueError, match="Unexpected"):
        trial.normalize(raw)
    graph.initializer[0].ClearField("raw_data")
    monkeypatch.setattr(trial, "GRAPH_SHA", store.digest(graph.SerializeToString()))
    normalized = trial.normalize(raw)
    assert normalized == trial.normalize(normalized) and b"strip me" not in normalized
    model.graph.node[0].op_type = "Sub"
    with pytest.raises(ValueError, match="Unexpected"):
        trial.normalize(model.SerializeToString())
    model.graph.initializer[0].raw_data = b"\x00\x00\xc0\x7f"
    with pytest.raises(ValueError, match="parameters"):
        trial.normalize(model.SerializeToString())


def test_trial_never_promotes_or_opens_test(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "MODELS", tmp_path)
    monkeypatch.setattr(store, "MAX_BYTES", 4)
    monkeypatch.setattr(updater, "DATASET", tmp_path / "data.zip")
    monkeypatch.setattr(updater, "RUNS", tmp_path / "runs")
    updater.DATASET.write_bytes(b"data")
    store.model_path("model1").write_bytes(b"old")
    store.model_path("model3").write_bytes(b"trial")
    active = {"version": "model1", "sha256": store.digest(b"old")}
    monkeypatch.setattr(store, "local_info", lambda: active)
    updater.save(
        updater.RUNS / "model3/import.json",
        {
            "sha256": store.digest(b"trial"),
            "dataset_sha256": "sha",
            "architecture": "yolo26s",
        },
    )
    monkeypatch.setattr(updater, "training_archive_matches", lambda *args: True)
    monkeypatch.setattr(trial, "normalize", lambda data: data)
    monkeypatch.setattr(trial, "compare_validation", lambda models: {"reasons": []})

    def forbidden(*args):
        pytest.fail("Unexpected test or activation")

    monkeypatch.setattr(updater, "release_check", forbidden)
    monkeypatch.setattr(updater, "hosted_upload", forbidden)
    monkeypatch.setattr(updater, "import_zip", lambda path: "model3")
    args = Namespace(
        list=False, rollback=False, compare=None, test=None, zip="new", dry_run=False
    )
    updater.run(args)
    assert (updater.RUNS / "model3/val-vs-model1.json").exists()
    args.test = "model3"
    with pytest.raises(ValueError, match="reserved"):
        updater.run(args)
    with pytest.raises(ValueError, match="local validation"):
        updater.activate(active, {}, b"trial")
