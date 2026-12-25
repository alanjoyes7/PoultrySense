"""Regression checks for detector releases. No camera, model or cloud needed."""

import json
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from vision import update_model
from vision.calibrate_detector import scan
from vision.compare_pair import T4Frames, combine, evaluate
from vision.detector_gate import rejection, summarize, target_gaps


def baseline():
    return {
        "scores": {k: {"precision": 0.95, "recall": 0.85} for k in ("bird", "egg")},
        "negative_frames": 308,
        "false_boxes": 0,
        "egg_check_false_boxes": 0,
    }


@pytest.mark.parametrize("key", ["bird", "egg"])
@pytest.mark.parametrize("metric", ["precision", "recall"])
def test_per_class_targets_are_advisory_but_invalid_scores_block(key, metric):
    good = baseline()
    assert not rejection(good)
    assert not target_gaps(good)
    good["scores"][key][metric] -= 0.000001
    assert target_gaps(good)
    assert not rejection(good)
    good["scores"][key][metric] = float("nan")
    assert rejection(good)


def test_distinct_negative_modes():
    frames = SimpleNamespace(
        labels={"a": [], "b": []}, sources={"a": "legs", "b": "head"}
    )
    egg = {"egg": True, "score": 0.35}
    result = summarize(frames, {"a": [egg], "b": [{"egg": False, "score": 0.36}]})
    assert result["negative_frames"] == 2
    assert result["false_boxes"] == 1
    assert result["false_by_source"] == {"head": 1}
    assert result["egg_check_false_boxes"] == 1
    assert rejection(dict(baseline(), false_boxes=1))
    assert rejection(dict(baseline(), negative_frames=0))
    assert rejection(dict(baseline(), egg_check_false_boxes=1))


def test_pair_uses_current_zip_and_preserves_egg_errors(tmp_path):
    path = tmp_path / "sample.zip"
    digest = update_model.store.digest
    records = {}
    with ZipFile(path, "w") as z:
        for source, label in [
            ("quail", b"0 0.5 0.5 0.5 0.5"),
            ("shed", b"0 0.5 0.5 0.5 0.5\n1 0.1 0.1 0.1 0.1"),
            ("head", b""),
        ]:
            key = f"images/test/{source}.jpg"
            data = source.encode()
            records[key] = {
                "split": "test",
                "source": source,
                "image": digest(data),
                "label": digest(label),
            }
            z.writestr(key, data)
            z.writestr(f"labels/test/{source}.txt", label)
        z.writestr("audit.json", json.dumps({"records": records}))
    with pytest.raises(ValueError, match="held out"):
        T4Frames("train", path)
    frames = T4Frames("test", path)
    assert frames.read("images/test/quail.jpg") == b"quail"
    bird = {"x": 0.25, "y": 0.25, "w": 0.5, "h": 0.5, "score": 0.7, "egg": False}
    eggs = {key: [] for key in frames.labels}
    eggs["images/test/quail.jpg"] = [dict(bird, egg=True)]
    birds = {key: [bird] for key in frames.labels}
    result = evaluate(frames, combine(birds, eggs))
    assert result["by_source"]["quail"]["bird_matches"] == 1
    assert result["birds_as_eggs"] == 1
    assert result["false_boxes"] == result["affected_negative_frames"] == 1
    assert result["scores"]["egg"]["missed"] == 1
    with ZipFile(path, "a") as z:
        z.writestr("images/test/extra.jpg", b"extra")
        z.writestr("labels/test/extra.txt", b"")
    with pytest.raises(ValueError, match="manifest"):
        T4Frames("test", path)


def test_expanded_training_identity(tmp_path, monkeypatch):
    path = tmp_path / "expanded.zip"
    monkeypatch.setattr(update_model, "EXPANDED", path)
    digest = update_model.store.digest
    with ZipFile(path, "w") as z:
        z.writestr("shed.sha256", digest(b"original"))
    expected = digest(path.read_bytes())
    assert update_model.training_archive_matches(expected, digest(b"original"))
    assert not update_model.training_archive_matches(expected, digest(b"modified"))
    assert not update_model.training_archive_matches(None, digest(b"original"))
    assert not update_model.training_archive_matches(
        digest(b"other"), digest(b"original")
    )


def test_threshold_ties_and_duplicate_detections():
    frames = SimpleNamespace(
        labels={"positive": [(0, 0.5, 0.5, 0.5, 0.5)], "negative": []}
    )
    box = {"egg": False, "score": 0.77, "x": 0.25, "y": 0.25, "w": 0.5, "h": 0.5}
    predictions = {"positive": [box], "negative": [box]}
    assert scan(frames, predictions, 0)["passing_cutoffs"] == 0
    predictions["negative"] = [dict(box, score=0.76)]
    assert scan(frames, predictions, 0)["passing_cutoffs"] == 1
    predictions["positive"].append(box)
    assert scan(frames, predictions, 0)["passing_cutoffs"] == 0


def test_t4_source_chain(tmp_path, monkeypatch):
    base = tmp_path / "expanded.zip"
    t4 = tmp_path / "T4.zip"
    monkeypatch.setattr(update_model, "EXPANDED", base)
    monkeypatch.setattr(update_model, "T4", t4)
    digest = update_model.store.digest
    with ZipFile(base, "w") as z:
        z.writestr("shed.sha256", digest(b"original"))
    with ZipFile(t4, "w") as z:
        z.writestr("shed.sha256", digest(b"original"))
        z.writestr("expanded.sha256", digest(base.read_bytes()))
    expected = digest(t4.read_bytes())
    assert update_model.training_archive_matches(expected, digest(b"original"))
    assert not update_model.training_archive_matches(expected, digest(b"other"))
    with ZipFile(base, "a") as z:
        z.writestr("changed", "test")
    assert not update_model.training_archive_matches(expected, digest(b"original"))


def test_handoff_requires_exact_local_package_and_both_parent_hashes(
    tmp_path, monkeypatch
):
    base = tmp_path / "expanded.zip"
    study = tmp_path / "study.zip"
    monkeypatch.setattr(update_model, "EXPANDED", base)
    monkeypatch.setattr(update_model, "T4", tmp_path / "missing.zip")
    monkeypatch.setattr(update_model, "STUDY", study)
    digest = update_model.store.digest
    shed = digest(b"shed")
    with ZipFile(base, "w") as archive:
        archive.writestr("shed.sha256", shed)
    with ZipFile(study, "w") as archive:
        archive.writestr("shed.sha256", shed)
        archive.writestr("expanded.sha256", digest(base.read_bytes()))
    original = digest(study.read_bytes())
    assert update_model.training_archive_matches(original, shed)
    assert not update_model.training_archive_matches(original, digest(b"new shed"))
    with ZipFile(study, "a") as archive:
        archive.writestr("extra", b"foo")
    assert not update_model.training_archive_matches(original, shed)
    with ZipFile(base, "a") as archive:
        archive.writestr("changed", b"bar")
    assert not update_model.training_archive_matches(digest(study.read_bytes()), shed)


def test_unified_training_identity_requires_current_shed_and_zip(tmp_path, monkeypatch):
    t4 = tmp_path / "PoultrySense-T4.zip"
    monkeypatch.setattr(update_model, "T4", t4)
    digest = update_model.store.digest
    shed = digest(b"current-shed")
    with ZipFile(t4, "w") as archive:
        archive.writestr("shed.sha256", shed)
        archive.writestr("training.json", '{"version":1,"checkpoint":"model4.pt"}')
        archive.writestr("model4.pt", b"training fixture")
    original = digest(t4.read_bytes())
    assert update_model.training_archive_matches(original, shed)
    assert not update_model.training_archive_matches(original, digest(b"next-shed"))
    with ZipFile(t4, "a") as archive:
        archive.writestr("images/train/change.jpg", b"new")
    assert not update_model.training_archive_matches(original, shed)


def test_unified_training_identity_rejects_incomplete_zip(tmp_path, monkeypatch):
    t4 = tmp_path / "PoultrySense-T4.zip"
    monkeypatch.setattr(update_model, "T4", t4)
    digest = update_model.store.digest
    shed = digest(b"shed")
    with ZipFile(t4, "w") as archive:
        archive.writestr("training.json", '{"version":1,"checkpoint":"model4.pt"}')
        archive.writestr("shed.sha256", shed)
    assert not update_model.training_archive_matches(digest(t4.read_bytes()), shed)


def test_wrong_class_on_quail_and_genuine_nearby_egg():
    from vision.browser_score import confused_birds

    labels = [[0, 0.5, 0.5, 0.4, 0.4], [1, 0.12, 0.5, 0.1, 0.1]]
    boxes = [
        {"x": 0.3, "y": 0.3, "w": 0.4, "h": 0.4, "egg": True, "score": 0.629},
        {"x": 0.07, "y": 0.45, "w": 0.1, "h": 0.1, "egg": True, "score": 0.91},
    ]
    assert confused_birds(boxes, labels, 0.60) == 1
    assert confused_birds(boxes, labels, 0.70) == 0
    assert confused_birds(boxes, labels + [[1, 0.5, 0.5, 0.4, 0.4]], 0.60) == 0
    frames = SimpleNamespace(labels={"x": labels}, sources={"x": "quail"})
    result = summarize(frames, {"x": boxes})
    assert result["birds_as_eggs"] == 1
    assert rejection({**baseline(), "birds_as_eggs": 1})
