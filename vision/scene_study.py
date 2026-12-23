"""Fit a training-only scene verifier for offline model14 validation experiments."""

import hashlib
import json
import random
from pathlib import Path

import cv2
import numpy as np
import torch
from torchvision.models import MobileNet_V3_Small_Weights, mobilenet_v3_small

from vision.browser_score import decision
from vision.compare_pair import benchmark_hash, evaluate
from vision.view_study import DIGEST, MODEL, OUT, ROOT, Frames, fuse, overlap


def digest(data):
    return hashlib.sha256(data).hexdigest()


def train_rows():
    root = ROOT / "dataset/yolo"
    manifest = json.loads((root / "audit.json").read_text())["records"]
    for name, item in sorted(manifest.items()):
        if item["split"] != "train" or "excluded" in item:
            continue
        if Path(name).parent != Path("images/train"):
            raise ValueError("Expected a training image")
        raw = (root / name).read_bytes()
        label = (root / "labels/train" / (Path(name).stem + ".txt")).read_bytes()
        if digest(raw) != item["image"] or digest(label) != item["label"]:
            raise ValueError("Training input changed since review")
        yield (
            raw,
            [
                list(map(float, line.split()))
                for line in label.splitlines()
                if line.strip()
            ],
        )


def patch(img, cx, cy, w, h):
    height, width = img.shape[:2]
    x, y = cx * width, cy * height
    side = max(12, w * width, h * height) * 0.75
    return img[
        max(0, int(y - side)) : int(y + side + 1),
        max(0, int(x - side)) : int(x + side + 1),
    ]


def training_patches(images, labels):
    rng = random.Random(42)
    for raw, truth in zip(images, labels):
        img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if truth:
            for _, cx, cy, w, h in rng.sample(truth, min(2, len(truth))):
                yield patch(img, cx, cy, w, h), 1
        else:
            for size in [0.15, 0.35, 0.65]:
                yield patch(img, rng.random(), rng.random(), size, size), 0


def features(net, images):
    rows = []
    for pos in range(0, len(images), 32):
        batch = []
        for raw in images[pos : pos + 32]:
            img = (
                cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
                if isinstance(raw, bytes)
                else raw
            )
            rgb = cv2.cvtColor(cv2.resize(img, (224, 224)), cv2.COLOR_BGR2RGB)
            batch.append(rgb)
        x = torch.from_numpy(np.stack(batch)).permute(0, 3, 1, 2).float() / 255
        x = (x - torch.tensor([0.485, 0.456, 0.406])[:, None, None]) / torch.tensor(
            [0.229, 0.224, 0.225]
        )[:, None, None]
        with torch.no_grad():
            rows.append(net(x).mean((2, 3)))
    return torch.nn.functional.normalize(torch.cat(rows))


def fit(x, y):
    # Balanced binary ridge classifier on fixed ImageNet features.
    x = torch.cat([x, torch.ones(len(x), 1)], 1)
    weights = len(x) / (2 * y.bincount()[y].float())
    system = x.T * weights
    return torch.linalg.solve(
        system @ x + 0.5 * torch.eye(x.shape[1]), system @ (2 * y.float() - 1)
    )


def consensus(items, scene, bird):
    """Keep supported birds, allow recovery by three confident transformed views."""
    if scene < 0.2:
        return []
    keep = [b for b in fuse(items, 4, 4, 1) if b["egg"]]
    if bird >= 0:
        for box in fuse(items, 4, 2, 0.5):
            if box["egg"]:
                continue
            votes = {
                b["view"]
                for b in items
                if not b["egg"] and b["score"] >= 0.36 and overlap(box, b) >= 0.45
            }
            if 0 in votes or len(votes) >= 3:
                keep.append(box)
    return sorted(keep, key=lambda b: -b["score"])[:100]


def main():
    torch.set_num_threads(4)
    torch.manual_seed(42)
    frames = Frames("val")
    study = json.loads((OUT / "views.json").read_text())
    if (
        study["stamp"]["model"] != DIGEST
        or digest(MODEL.read_bytes()) != DIGEST
        or study["stamp"]["benchmark"] != benchmark_hash(frames)
    ):
        raise ValueError("Rerun the matching view study")
    images, labels = zip(*train_rows())
    targets = [int(bool(y)) for y in labels]
    if {digest(raw) for raw in images} & {
        digest(raw) for raw in frames.images.values()
    }:
        raise ValueError("Duplicate validation image in training")
    net = mobilenet_v3_small(weights=MobileNet_V3_Small_Weights.DEFAULT).features.eval()
    print(
        "Fitting verifier on",
        len(images),
        "training images",
        "negatives",
        targets.count(0),
        flush=True,
    )
    train_x = features(net, images)
    coef = fit(train_x, torch.tensor(targets))
    torch.save(coef, OUT / "scene-ridge.pt")
    names = list(frames.labels)
    x = features(net, [frames.read(n) for n in names])
    margins = dict(zip(names, (x @ coef[:-1] + coef[-1]).tolist()))
    # Similarity to training positives. Derive the lower-tail cutoff without
    # the validation set. Exclude self from each positive's nearest neighbour.
    examples = train_x[torch.tensor(targets).bool()]
    similarity = examples @ examples.T
    similarity.fill_diagonal_(-1)
    near = similarity.max(1).values
    support = dict(zip(names, (x @ examples.T).max(1).values.tolist()))
    cuts = {f"support-{q}": near.quantile(q).item() for q in [0.01, 0.05, 0.1]}
    print("Training similarity quantiles", cuts, flush=True)
    # A scene containing eggs alone is negative for the bird verifier.
    bird_y = torch.tensor([int(any(r[0] == 0 for r in rows)) for rows in labels])
    bird_coef = fit(train_x, bird_y)
    torch.save(bird_coef, OUT / "bird-scene-ridge.pt")
    bird_scores = dict(zip(names, (x @ bird_coef[:-1] + bird_coef[-1]).tolist()))
    crops, y = zip(*training_patches(images, labels))
    print("Training on", len(crops), "local crops", flush=True)
    local = fit(features(net, crops), torch.tensor(y))
    torch.save(local, OUT / "patch-ridge.pt")
    result = {
        "stamp": study["stamp"],
        "split": "val",
        "training": len(images),
        "train_hash": digest(
            "".join(digest(i) + str(t) for i, t in zip(images, targets)).encode()
        ),
        "bird_scores": bird_scores,
        "support": support,
        "cuts": cuts,
        "margins": margins,
        "trials": {},
    }
    for count, votes, blend in [(1, 1, 1), (2, 2, 0.5), (4, 2, 0.5), (4, 4, 1)]:
        raw = {
            n: fuse(items, count, votes, blend) for n, items in study["boxes"].items()
        }
        if count == 4 and votes == 2:
            # Max-score egg detections only when all views agree.
            for n, items in raw.items():
                eggs = [b for b in fuse(study["boxes"][n], 4, 4, 1) if b["egg"]]
                raw[n] = sorted(
                    [b for b in items if not b["egg"]] + eggs, key=lambda b: -b["score"]
                )
        coords = []
        for n in names:
            img = cv2.imdecode(
                np.frombuffer(frames.read(n), np.uint8), cv2.IMREAD_COLOR
            )
            for b in raw[n]:
                coords.append(patch(img, b["cx"], b["cy"], b["w"], b["h"]))
        values = iter((features(net, coords) @ local[:-1] + local[-1]).tolist())
        checks = {n: [next(values) for b in raw[n]] for n in names}
        for threshold in ([None] if count == 1 else []) + [
            0,
            0.2,
            "joint",
            "local",
            "bird",
            "bird-strict",
            *cuts,
        ]:

            def accept(scene, region, score, bird, box, threshold=threshold):
                if threshold in ("bird", "bird-strict"):
                    return scene > 0.2 and (
                        box["egg"]
                        or bird >= (0.25 if threshold == "bird-strict" else 0)
                    )
                if threshold in cuts:
                    return scene > 0 and score >= cuts[threshold]
                if threshold == "joint":
                    return scene + region > 0
                if threshold == "local":
                    return scene > 0 and region > 0
                return threshold is None or scene >= threshold

            boxes = {
                n: [
                    b
                    for b, v in zip(items, checks[n])
                    if accept(margins[n], v, support[n], bird_scores[n], b)
                ]
                for n, items in raw.items()
            }
            row = evaluate(frames, boxes)
            key = f"{count}views-{votes}votes-{threshold}" + (
                "-egg4" if count == 4 and votes == 2 else ""
            )
            result["trials"][key] = row
            row["shed_reasons"] = decision(
                result["trials"]["1views-1votes-None"]["shed_only"], row["shed_only"]
            )
            print(
                key,
                [
                    (m["matched"], m["extra"], round(m["f1"], 3))
                    for m in row["scores"].values()
                ],
                row["false_boxes"],
                row["egg_check_false_boxes"],
                row["birds_as_eggs"],
                row["shed_reasons"],
            )
    proposed = {
        n: consensus(study["boxes"][n], margins[n], bird_scores[n]) for n in names
    }
    row = evaluate(frames, proposed)
    active = result["trials"]["1views-1votes-None"]
    row["shed_reasons"] = decision(active["shed_only"], row["shed_only"])
    result["trials"]["consensus"] = row
    print(
        "Consensus",
        row["scores"],
        row["false_boxes"],
        row["egg_check_false_boxes"],
        row["birds_as_eggs"],
        row["reasons"],
        row["shed_reasons"],
    )
    (OUT / "consensus-val-predictions.json").write_text(json.dumps(proposed))
    (OUT / "scene-validation.json").write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
