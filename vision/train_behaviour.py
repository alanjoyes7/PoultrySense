"""Train an experimental three-action classifier on the NESTLER clips.

Run vision/download_behaviour.py first. Outputs are private until reviewed.
"""

import argparse
import json
import math
import time
from pathlib import Path

import cv2
import numpy as np
import torch
from torch import nn
from torchvision.models import MobileNet_V3_Small_Weights, mobilenet_v3_small

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "dataset/sources" / "nestler"
OUT = ROOT / "runs" / "behaviour"
CLASSES = ("stand", "peck", "walk")
SPLITS = {"train": (4, 9, 11), "validation": (7,), "test": (8, 10)}
SIZE = 128


def motion(box, old):
    """Half-second change in centre and size, in units of bird lengths."""
    x, y, w, h = box
    aspect = np.clip(math.log(w / h), -2, 2)
    if old is None:
        return [0, 0, 0, aspect, 0]
    u, v, a, b = old
    scale = max(a, b, w, h)
    return [
        min(2, abs(x - u) / scale),
        min(2, abs(y - v) / scale),
        min(2, abs(math.log(w * h / (a * b)))),
        aspect,
        1,
    ]


def crop(image, box):
    x, y, w, h = box
    side = max(w, h) * 1.25
    step = side / SIZE
    matrix = np.array(
        [[step, 0, x - side / 2], [0, step, y - side / 2]], dtype=np.float32
    )
    view = cv2.warpAffine(
        image,
        matrix,
        (SIZE, SIZE),
        flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
        borderValue=(114, 114, 114),
    )
    return cv2.cvtColor(view, cv2.COLOR_BGR2RGB)


def examples(job):
    labels = DATA / f"annotations_{job:06d}.json"
    clip = DATA / f"job_{job:06d}_400frames.mp4"
    ann = json.loads(labels.read_bytes())
    cap = cv2.VideoCapture(str(clip))
    window = max(1, round(ann["fps"] * 0.5))
    prior = {}
    counts = [0] * len(CLASSES)
    try:
        for idx, row in enumerate(ann["frames"]):
            valid, frame = cap.read()
            if not valid or row["frame_index"] != idx:
                raise ValueError(f"Unexpected frame at job {job}, index {idx}")
            sx, sy = (
                frame.shape[1] / ann["frame_width"],
                frame.shape[0] / ann["frame_height"],
            )
            actions = row.get("actions") or {}
            for x, y, r, b, track, _ in row.get("tracks_bbox", []):
                if (
                    not all(math.isfinite(n) for n in (x, y, r, b, track))
                    or min(r - x, b - y) < 12
                ):
                    continue
                box = ((x + r) * sx / 2, (y + b) * sy / 2, (r - x) * sx, (b - y) * sy)
                prior[idx, track] = box
                action = actions.get(str(int(track)))
                if idx % 2 or action not in CLASSES:
                    continue
                label = CLASSES.index(action)
                counts[label] += 1
                yield (
                    crop(frame, box),
                    motion(box, prior.get((idx - window, track))),
                    label,
                )
    finally:
        cap.release()
    print(f"Job {job} counts {counts}", flush=True)


class Encoder(nn.Module):
    def __init__(self):
        super().__init__()
        self.features = mobilenet_v3_small(
            weights=MobileNet_V3_Small_Weights.DEFAULT
        ).features
        self.register_buffer(
            "mean", torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1)
        )
        self.register_buffer(
            "std", torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1)
        )

    def stem(self, image):
        x = (image / 255.0 - self.mean) / self.std
        return self.features[:9](x)

    def forward(self, image):
        return self.features[9:](self.stem(image)).mean(dim=(2, 3))


class Behaviour(nn.Module):
    def __init__(self, encoder, head):
        super().__init__()
        self.encoder = encoder
        self.head = head

    def forward(self, image, motion):
        return self.head(self.encoder(image), motion).softmax(1)


class Head(nn.Module):
    def __init__(self):
        super().__init__()
        self.appearance = nn.Sequential(
            nn.LayerNorm(576), nn.Dropout(0.35), nn.Linear(576, 48), nn.ReLU()
        )
        self.change = nn.Sequential(nn.Linear(5, 24), nn.ReLU())
        self.predict = nn.Sequential(nn.Dropout(0.15), nn.Linear(72, 3))

    def forward(self, appearance, motion):
        x = torch.cat([self.appearance(appearance), self.change(motion * 5)], dim=1)
        return self.predict(x)


@torch.no_grad()
def extract(encoder, job, tune):
    cache = OUT / f"job{job}-128-{'stem' if tune else 'v1'}.npz"
    if cache.exists():
        with np.load(cache, allow_pickle=False) as items:
            return tuple(torch.from_numpy(items[key]) for key in ("x", "m", "y"))
    features, movement, labels, batch = [], [], [], []

    def flush():
        if batch:
            images = torch.from_numpy(np.stack(batch)).permute(0, 3, 1, 2).float()
            if tune and job in SPLITS["train"]:
                images = torch.cat([images, images.flip(-1)])
                movement.extend(movement[-len(batch) :])
                labels.extend(labels[-len(batch) :])
            features.append(encoder.stem(images) if tune else encoder(images))
            batch.clear()

    for image, m, y in examples(job):
        if not labels:
            cv2.imwrite(
                str(OUT / f"sample-{job}.jpg"), cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
            )
        batch.append(image)
        movement.append(m)
        labels.append(y)
        if len(batch) == 48:
            flush()
    flush()
    x, m, y = (
        torch.cat(features),
        torch.tensor(movement, dtype=torch.float32),
        torch.tensor(labels),
    )
    np.savez(cache, x=x.numpy(), m=m.numpy(), y=y.numpy())
    return x, m, y


class Tune(nn.Module):
    def __init__(self, encoder, head):
        super().__init__()
        self.blocks = encoder.features[9:]
        self.head = head

    def forward(self, features, motion):
        return self.head(self.blocks(features).mean(dim=(2, 3)), motion)


@torch.no_grad()
def measure(head, split):
    x, m, y = split
    head.eval()
    p = torch.cat([head(a, b) for a, b in zip(x.split(128), m.split(128))]).softmax(1)
    confidence, predicted = p.max(1)
    matrix = torch.bincount(3 * y + predicted, minlength=9).reshape(3, 3)
    tp = matrix.diag()
    precision = tp / matrix.sum(0).clamp_min(1)
    recall = tp / matrix.sum(1).clamp_min(1)
    f1 = 2 * tp / (matrix.sum(0) + matrix.sum(1)).clamp_min(1)
    high = confidence >= 0.7
    return {
        "crops": len(y),
        "confusion_true_rows": matrix.tolist(),
        "accuracy": float((predicted == y).float().mean()),
        "macro_f1": float(f1.mean()),
        "precision": precision.tolist(),
        "recall": recall.tolist(),
        "f1": f1.tolist(),
        "coverage_70": float(high.float().mean()),
        "accuracy_70": float((predicted[high] == y[high]).float().mean())
        if high.any()
        else None,
    }


def main(wait, tune):
    torch.manual_seed(17)
    torch.set_num_threads(4)
    cv2.setNumThreads(1)
    OUT.mkdir(parents=True, exist_ok=True)
    encoder = Encoder().eval()
    jobs = {}
    pending = set(sum(SPLITS.values(), ()))
    while pending:
        ready = [
            n
            for n in sorted(pending)
            if (DATA / f"job_{n:06d}_400frames.mp4").exists()
            and not (DATA / f"job_{n:06d}_400frames.partial").exists()
        ]
        if not ready:
            if not wait:
                raise RuntimeError(f"Download jobs {pending} first")
            time.sleep(4)
        for job in ready:
            jobs[job] = extract(encoder, job, tune)
            pending.remove(job)
    split = {
        key: tuple(torch.cat(group) for group in zip(*(jobs[i] for i in ids)))
        for key, ids in SPLITS.items()
    }
    counts = {
        key: values[-1].bincount(minlength=3).tolist() for key, values in split.items()
    }
    print("Crops per split", counts, flush=True)
    x, m, y = split["train"]
    loss = nn.CrossEntropyLoss(
        weight=(y.bincount().float().mean() / y.bincount()).sqrt()
    )
    head = Head()
    if tune:
        head = Tune(encoder, head)
        params = [
            {"params": head.blocks.parameters(), "lr": 0.00025},
            {"params": head.head.parameters()},
        ]
    else:
        params = head.parameters()
    opt = torch.optim.AdamW(params, lr=0.002, weight_decay=0.01)
    best, top = -1, None
    for epoch in range(12 if tune else 32):
        head.train()
        for batch in torch.randperm(len(y)).split(128):
            opt.zero_grad()
            error = loss(head(x[batch], m[batch]), y[batch])
            error.backward()
            opt.step()
        results = measure(head, split["validation"])
        if results["macro_f1"] > best:
            best, epoch_best = results["macro_f1"], epoch + 1
            top = {k: v.detach().clone() for k, v in head.state_dict().items()}
            print(f"Epoch {epoch_best} validation macro F1 {best:.3f}", flush=True)
    head.load_state_dict(top)
    model = Behaviour(encoder, head.head if tune else head).eval()
    dest = OUT / "tuned" if tune else OUT
    dest.mkdir(exist_ok=True)
    report = {
        "dataset": "https://doi.org/10.5281/zenodo.20924893",
        "classes": CLASSES,
        "fine_tune_with_train_flips": tune,
        "split_jobs": SPLITS,
        "crop_counts": counts,
        "best_epoch": epoch_best,
        "validation": measure(head, split["validation"]),
        "test": measure(head, split["test"]),
    }
    print(json.dumps(report, indent=2))
    (dest / "results.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf8"
    )
    torch.save(model.state_dict(), dest / "behaviour.pt")
    torch.onnx.export(
        model,
        (torch.zeros(1, 3, SIZE, SIZE), torch.zeros(1, 5)),
        str(dest / "behaviour.onnx"),
        opset_version=17,
        dynamo=False,
        input_names=["image", "motion"],
        output_names=["probability"],
    )
    import onnx

    onnx.checker.check_model(str(dest / "behaviour.onnx"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--wait", action="store_true", help="Process clips as they finish downloading"
    )
    parser.add_argument(
        "--tune",
        action="store_true",
        help="Unfreeze final blocks and mirror training crops",
    )
    args = parser.parse_args()
    main(args.wait, args.tune)
