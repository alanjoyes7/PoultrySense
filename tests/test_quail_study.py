"""Regression checks for fold isolation without requiring the owner's private footage."""

from pathlib import Path

import pytest

from vision.quail_study import plan, session


def fixture():
    records = {}
    for i in range(9):
        for source in ("shed", "shedcrop"):
            records[f"images/train/{source}_clip_new{i}_000.jpg"] = {
                "group": f"farm{i}",
                "split": "train",
                "source": source,
                "birds": 6,
                "eggs": 2,
            }
        for source in ("ped", "head", "legs"):
            records[f"images/train/{source}_{i}.jpg"] = {
                "group": f"human{i}",
                "split": "train",
                "source": source,
                "birds": 0,
                "eggs": 0,
            }
    for split in ("val", "test"):
        for i in range(2):
            records[f"images/{split}/shed_clip_{split}{i}_003.jpg"] = {
                "group": split + str(i),
                "split": split,
                "source": "shed",
                "birds": 6 * i,
                "eggs": 3 * i,
            }
    records["images/train/hen.jpg"] = {
        "group": "hen",
        "split": "train",
        "source": "nesthen",
        "birds": 1,
        "eggs": 0,
    }
    records["images/train/reject.jpg"] = {
        "group": "held",
        "split": "train",
        "source": "quail",
        "birds": 12,
        "eggs": 0,
        "excluded": "review",
    }
    return records


def test_grouped_quail_study():
    data = fixture()
    study = plan(data)
    assert study == plan(dict(reversed(list(data.items()))))
    assert study["training"] == {
        "images": 45,
        "birds": 108,
        "eggs": 36,
        "negatives": 27,
        "crowded": 18,
    }
    assert all(data[k]["split"] == "val" for k in study["selection"])
    assert len(study["selection"]) == 2
    assert sum(f["validation"]["images"] for f in study["folds"]) == 36
    partitions = {}
    for key, row in study["rows"].items():
        assert data[key]["split"] == "train" and "excluded" not in data[key]
        assert data[key]["source"] != "nesthen"
        assert partitions.setdefault(data[key]["group"], row["fold"]) == row["fold"]
    assert set(partitions.values()) == {0, 1, 2}


def test_visually_related_shed_recordings():
    keys = [
        "images/train/shed_clip_847f9d53d1173ce5_000.jpg",
        "images/train/shedcrop_clip_0ad4163d06b8fceb_000.jpg",
        "images/val/shed_clip_06d7aef102619bea_090.jpg",
    ]
    data = fixture()
    for i, key in enumerate(keys):
        data[key] = {
            "group": str(i),
            "source": Path(key).stem.split("_")[0],
            "split": key.split("/")[1],
            "birds": 6,
            "eggs": 0,
        }
    study = plan(data)
    assert study["rows"][keys[0]] == study["rows"][keys[1]]
    assert session(keys[-1], data[keys[-1]]) == study["rows"][keys[0]]["group"]
    assert keys[-1] not in study["selection"]


def test_study_refuses_unusable_folds():
    records = fixture()
    for row in records.values():
        if row["split"] == "train":
            row["group"] = "single-recording"
    with pytest.raises(ValueError, match="balanced fold"):
        plan(records)
