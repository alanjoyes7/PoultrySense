"""Test whether a learned movement cue improves the expanded behaviour classifier.

Only the centre and size changes of a track train this branch. It cannot see a
farm ID, tag, feeder, background or absolute bird position. The original three
outputs and browser inputs remain unchanged. This is an offline research run.
"""

import copy
import csv
import json
import zlib

import cv2
import torch
from action_data import BROILER_IDS, CACHE, features, label_for_broiler
from download_actions import DATA, index, pick
from torch import nn
from train_actions import SEED, broiler_eval, combine, evaluate, load_data, sha256
from train_behaviour import Behaviour, Encoder, Head, measure, motion

FRESH = (50, 100)
# The release reserves 092-101 for agreement testing. Also reserve video 050.
TRAIN = tuple(i for i in range(92) if i != 50 and i % 5 != 4)
VAL = tuple(i for i in range(92) if i != 50 and i % 5 == 4)


def track_pairs(path):
    # The release uses 25 fps. Sample every 12 frames to match the half-second
    # displacement in the NESTLER classifier. Use only uninterrupted pairs.
    width = int(path.stem.split("_")[3])
    height = 1520 if width == 2688 else 1080
    prior = {}
    with path.open(newline="", encoding="utf-8-sig") as f:
        rows = csv.reader(f)
        fields = next(rows)
        indices = [
            fields.index(k)
            for k in (
                "frame",
                "track",
                "x1",
                "y1",
                "x2",
                "y2",
                "actions_ground",
                "postures_ground",
            )
        ]
        for row in rows:
            frame = int(row[indices[0]])
            if frame % 12:
                continue
            _, track, x, y, r, b, action, pose = [row[k] for k in indices]
            x, y, r, b = map(float, (x, y, r, b))
            if not (0 <= x < r <= 1 and 0 <= y < b <= 1):
                continue
            box = (
                (x + r) * width / 2,
                (y + b) * height / 2,
                (r - x) * width,
                (b - y) * height,
            )
            old = prior.get(track)
            label = label_for_broiler(action, pose)
            prior[track] = (frame, box, label)
            if label is not None and old and old[0] == frame - 12 and old[2] == label:
                yield motion(box, old[1])[:3], int(label == 2)


def tracks():
    lookup = {}
    for item in index("broiler"):
        if item.filename.endswith(".csv") and pick(
            "broiler", item.filename, TRAIN + VAL
        ):
            p = DATA / "broiler" / item.filename
            if zlib.crc32(p.read_bytes()) != item.CRC:
                raise ValueError(f"Unexpected annotation contents in {p}")
            lookup[int(p.stem[:3])] = p

    def group(numbers):
        moves, labels = [], []
        used = []
        for num in numbers:
            before = len(moves)
            for point, label in track_pairs(lookup[num]):
                moves.append(point)
                labels.append(label)
            if len(moves) > before:
                used.append(num)
        print(
            "Pairs",
            len(labels),
            "walking",
            sum(labels),
            "from",
            len(used),
            "videos",
            flush=True,
        )
        return (
            torch.tensor(moves, dtype=torch.float32),
            torch.tensor(labels, dtype=torch.float32),
            used,
        )

    return group(TRAIN), group(VAL)


class Movement(nn.Module):
    def __init__(self):
        super().__init__()
        self.net = nn.Sequential(nn.Linear(3, 16), nn.ReLU(), nn.Linear(16, 1))

    def forward(self, m):
        return self.net(torch.log(1 + 100 * m[:, :3])).flatten()


class WithMovement(nn.Module):
    def __init__(self, appearance, branch, strength):
        super().__init__()
        self.appearance = appearance
        self.branch = branch
        self.register_buffer("strength", torch.tensor(float(strength)))

    def forward(self, x, m):
        scores = self.appearance(x, m)
        # A missing movement history leaves the original predictions untouched.
        evidence = self.branch(m).clamp(-3, 3) * m[:, 4] * self.strength
        return torch.cat((scores[:, :2], scores[:, 2:3] + evidence[:, None]), dim=1)


def fit(train, validation):
    x, y, _ = train
    vx, vy, _ = validation
    branch = Movement()
    opt = torch.optim.AdamW(branch.parameters(), lr=0.006)
    criterion = nn.BCEWithLogitsLoss(pos_weight=(1 - y).sum() / y.sum())
    best_score = -1
    for epoch in range(20):
        for idx in torch.randperm(len(y)).split(512):
            opt.zero_grad(set_to_none=True)
            loss = criterion(branch(x[idx]), y[idx])
            loss.backward()
            opt.step()
        with torch.no_grad():
            p = branch(vx) > 0
            score = float(
                0.5 * ((~p[vy == 0]).float().mean() + p[vy == 1].float().mean())
            )
        if score > best_score:
            best_score = score
            best_epoch = epoch + 1
            chosen = copy.deepcopy(branch.state_dict())
    branch.load_state_dict(chosen)
    print("Movement validation balanced accuracy", best_score, flush=True)
    return branch.eval(), {"balanced_accuracy": best_score, "epoch": best_epoch}


def save_model(head, encoder):
    import onnx

    net = Behaviour(encoder, head).eval()
    torch.save(net.state_dict(), CACHE / "behaviour_v3.pt")
    export = CACHE / "behaviour_v3.onnx"
    torch.onnx.export(
        net,
        (torch.zeros(1, 3, 128, 128), torch.zeros(1, 5)),
        str(export),
        opset_version=17,
        dynamo=False,
        input_names=["image", "motion"],
        output_names=["probability"],
    )
    onnx.checker.check_model(str(export))
    return sha256(export)


def main():
    torch.set_num_threads(4)
    cv2.setNumThreads(1)
    torch.manual_seed(SEED)
    parent = json.loads((CACHE / "comparison.json").read_text(encoding="utf8"))
    if sha256(CACHE / "behaviour_v2.onnx") != parent["candidate_sha256"]:
        raise ValueError("Run train_actions.py first")
    train, val = tracks()
    branch, summary = fit(train, val)
    v2 = Behaviour(Encoder(), Head())
    v2.load_state_dict(
        torch.load(CACHE / "behaviour_v2.pt", map_location="cpu", weights_only=True)
    )
    v2.eval()
    validation = load_data(v2.encoder, "validation")
    scores = {}
    for strength in (0.0, 0.25, 0.5, 0.75, 1.0, 1.25):
        result = measure(WithMovement(v2.head, branch, strength), validation["nestler"])
        scores[strength] = result["macro_f1"]
    strength = max(scores, key=scores.get)
    print("Validation F1 by strength", scores, "selected", strength, flush=True)
    v3 = WithMovement(v2.head, branch, strength).eval()
    digest = save_model(v3, v2.encoder)
    # Two new recordings whose videos were excluded from every earlier test.
    fresh = combine([features(v2.encoder, "broiler", i) for i in FRESH])
    external = combine([features(v2.encoder, "broiler", i) for i in BROILER_IDS])
    test = load_data(v2.encoder, "test")
    baseline = Behaviour(Encoder(), Head())
    baseline.load_state_dict(
        torch.load(CACHE.parent / "behaviour.pt", map_location="cpu", weights_only=True)
    )
    result = {
        "use": "Local research. No automatic publication or deployment.",
        "source": parent["sources"],
        "train_videos_used": train[2],
        "validation_videos_used": val[2],
        "training_pairs": len(train[0]),
        "validation_pairs": len(val[0]),
        "movement_validation": summary,
        "nestler_validation_macro_f1": scores,
        "strength": strength,
        "fresh_video_ids": FRESH,
        "previous_video_ids": BROILER_IDS,
        "live_sha256": parent["live_sha256"],
        "v2_sha256": parent["candidate_sha256"],
        "v3_sha256": digest,
    }
    for key, head in (("live", baseline.head), ("v2", v2.head), ("v3", v3)):
        result[key] = {
            "fresh": broiler_eval(head, fresh),
            "external": broiler_eval(head, external),
            "test": evaluate(head, test),
        }
        print(key, "fresh", result[key]["fresh"], flush=True)
        print(
            key,
            "previous",
            result[key]["external"]["accuracy"],
            "NESTLER",
            result[key]["test"]["nestler"]["accuracy"],
        )
    (CACHE / "movement.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf8"
    )


if __name__ == "__main__":
    main()
