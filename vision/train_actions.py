"""Fit a research candidate without changing the deployed browser models.

Use download_behaviour.py and download_actions.py first. A local copy of the
original checkpoint from train_behaviour.py is needed for the baseline.
"""

import copy
import hashlib
import json

import cv2
import numpy as np
import torch
from action_data import BROILER_IDS, CACHE, FARMS, features
from torch import nn
from train_behaviour import (
    CLASSES,
    OUT,
    SIZE,
    SPLITS,
    Behaviour,
    Encoder,
    Head,
    extract,
    measure,
)

SEED = 291
# This is the behaviour preview that the live endpoint served when the study began.
BASELINE_SHA = "fa44c2efca20b7aae20ac44aa7d245ca4db7c07499b7eaacc96ac0be75e6d90a"


def combine(parts):
    return tuple(torch.cat(batch, 0) for batch in zip(*parts, strict=True))


def load_data(encoder, stage):
    nestler = combine([extract(encoder, job, False) for job in SPLITS[stage]])
    chicken = combine([features(encoder, "chickenact", farm) for farm in FARMS[stage]])
    return {"nestler": nestler, "chickenact": chicken}


def fit(training, validation, power, dropout):
    """Select on the unweighted mean of two validation macro F1s, never test."""
    torch.manual_seed(SEED)
    x, m, y = training
    head = Head()
    head.appearance[1].p = dropout
    optimizer = torch.optim.AdamW(head.parameters(), lr=0.001, weight_decay=0.02)
    # Limit the influence of the most common action in the combined training set.
    best, best_epoch, state = -1, 0, None
    counts = y.bincount(minlength=3).float()
    criterion = nn.CrossEntropyLoss(
        weight=(counts.mean() / counts).pow(power), label_smoothing=0.05
    )
    for epoch in range(1, 21):
        head.train()
        for idx in torch.randperm(len(y)).split(128):
            optimizer.zero_grad(set_to_none=True)
            loss = criterion(head(x[idx], m[idx]), y[idx])
            loss.backward()
            optimizer.step()
        scores = [measure(head, split)["macro_f1"] for split in validation.values()]
        score = sum(scores) / len(scores)
        if score > best:
            best = score
            best_epoch = epoch
            state = copy.deepcopy(head.state_dict())
    head.load_state_dict(state)
    details = {
        "class_weight_power": power,
        "dropout": dropout,
        "epoch": best_epoch,
        "validation_mean_macro_f1": best,
    }
    print(details, flush=True)
    return head.eval(), details


def evaluate(head, splits):
    return {key: measure(head, data) for key, data in splits.items()}


def broiler_eval(head, data):
    result = measure(head, data)
    # There is no clean peck class in this external subset. Preserve all three
    # output columns, including predictions of peck on stand/walk examples.
    return {
        "crops": result["crops"],
        "confusion_true_rows": result["confusion_true_rows"],
        "accuracy": result["accuracy"],
        "standing_recall": result["recall"][0],
        "locomotion_recall": result["recall"][2],
        "balanced_accuracy": (result["recall"][0] + result["recall"][2]) / 2,
    }


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def export(model, dest):
    import onnx

    dest.mkdir(parents=True, exist_ok=True)
    torch.save(model.state_dict(), dest / "behaviour_v2.pt")
    path = dest / "behaviour_v2.onnx"
    torch.onnx.export(
        model,
        (torch.zeros(1, 3, SIZE, SIZE), torch.zeros(1, 5)),
        str(path),
        opset_version=17,
        dynamo=False,
        input_names=["image", "motion"],
        output_names=["probability"],
    )
    onnx.checker.check_model(str(path))
    return sha256(path)


def main():
    torch.set_num_threads(4)
    torch.manual_seed(SEED)
    np.random.seed(SEED)
    cv2.setNumThreads(1)
    if sha256(OUT / "behaviour.onnx") != BASELINE_SHA:
        raise RuntimeError(
            "Reproduce the original frozen NESTLER run before this comparison."
        )
    encoder = Encoder().eval()
    base = Behaviour(copy.deepcopy(encoder), Head())
    base.load_state_dict(
        torch.load(OUT / "behaviour.pt", map_location="cpu", weights_only=True)
    )
    base.eval()
    if any(
        not torch.equal(a, b)
        for a, b in zip(
            encoder.state_dict().values(),
            base.encoder.state_dict().values(),
            strict=True,
        )
    ):
        raise RuntimeError("Different encoder weights. Rebuild the original baseline.")
    train = load_data(encoder, "train")
    val = load_data(encoder, "validation")
    print("Training with", {k: len(v[-1]) for k, v in train.items()}, flush=True)
    merged = combine(list(train.values()))
    trials = [fit(merged, val, power, p) for power, p in ((0.5, 0.35), (1.0, 0.55))]
    head, config = max(trials, key=lambda t: t[1]["validation_mean_macro_f1"])
    model = Behaviour(encoder, head).eval()
    digest = export(model, CACHE)
    # The whole ChickenAct F05 farm and the external broiler videos are used
    # only after freezing the selected checkpoint.
    test = load_data(encoder, "test")
    additional = combine([features(encoder, "broiler", i) for i in BROILER_IDS])
    reports = {}
    for name, candidate in (("live", base.head), ("candidate", head)):
        scores = evaluate(candidate, test)
        reports[name] = {
            "validation": evaluate(candidate, val),
            "test": scores,
            "external_broiler": broiler_eval(candidate, additional),
        }
        for k, row in scores.items():
            print(
                f"{name} {k}: {row['accuracy']:.4f} accuracy {row['macro_f1']:.4f} macro F1"
            )
        print(name, "external", reports[name]["external_broiler"])
    report = {
        "sources": {
            "nestler": "https://doi.org/10.5281/zenodo.20924893",
            "chickenact": "https://doi.org/10.5281/zenodo.20672799",
            "broiler": "https://github.com/decide-ugent/big-broiler-dataset",
        },
        "use": "Research only. ChickenAct is CC BY-NC-SA 4.0. Big Broiler is evaluation only.",
        "clipping": "ChickenAct train uses three views per video. Evaluation uses one midpoint per clip.",
        "classes": CLASSES,
        "seed": SEED,
        "nestler_jobs": SPLITS,
        "chickenact_prefix": FARMS,
        "external_test_ids": BROILER_IDS,
        "trials": [t[1] for t in trials],
        "chosen": config,
        "crop_counts": {
            stage: {
                k: val[-1].bincount(minlength=3).tolist() for k, val in split.items()
            }
            for stage, split in [("train", train), ("validation", val), ("test", test)]
        },
        "live_sha256": BASELINE_SHA,
        "candidate_sha256": digest,
        **reports,
    }
    (CACHE / "comparison.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print("Saved research candidate to", CACHE)


if __name__ == "__main__":
    main()
