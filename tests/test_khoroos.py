"""Detector evaluation tests require no downloads or GPU."""

from vision.khoroos_compare import calibrate, evaluate


def box(score, egg=False):
    return {"x": 0.2, "y": 0.2, "w": 0.4, "h": 0.4, "score": score, "egg": egg}


def test_separate_eggs_and_negative_boxes():
    labels = {
        "a": ["shed", [[0, 0.4, 0.4, 0.4, 0.4]]],
        "b": ["face", []],
        "c": ["shed", [[1, 0.4, 0.4, 0.4, 0.4]]],
    }
    predictions = {
        "a": [box(0.90), box(0.70)],
        "b": [box(0.50), box(0.4, True)],
        "c": [box(0.85, True), box(0.45)],
    }
    r = evaluate(labels, predictions, 0, 0.36)
    assert r["all"]["matched"] == 1
    assert r["all"]["extra"] == 3
    assert r["shed"]["extra"] == 2
    assert r["false_sources"] == {"face": 1}
    eggs = evaluate(labels, predictions, 1, 0.60)
    assert eggs["all"]["matched"] == 1 and eggs["false_boxes"] == 0


def test_threshold_selection_preserves_clean_recall():
    labels = {"a": ["shed", [[0, 0.4, 0.4, 0.4, 0.4]]], "b": ["head", []]}
    predictions = {"a": [box(0.85)], "b": [box(0.76)]}
    t = calibrate(labels, predictions)
    assert 0.76 < t <= 0.85
    r = evaluate(labels, predictions, 0, t)
    assert r["all"]["f1"] == 1.0
    assert r["false_boxes"] == 0
