"""Convert the reviewed public action releases to the same inputs as the browser.

ChickenAct filenames carry farm IDs (these differ from the paper's numbers).
Big Broiler video pixels are reserved for an independent two-action check.
"""

import csv
import hashlib
import json
import zlib
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np
import torch
from download_actions import DATA, index, pick
from train_behaviour import CLASSES, OUT, crop, motion

FARMS = {"train": ("F01", "F02", "F03"), "validation": ("F04",), "test": ("F05",)}
ACTIONS = {"standing": "stand", "litter_pecking": "peck", "walking": "walk"}
BROILER_IDS = (92, 94, 95, 99, 101)
CACHE = OUT / "expanded"


def label_for_broiler(action, posture):
    # Use released consensus fields. Eating and foraging aren't synonyms for pecking.
    if (action, posture) == ("Inactive", "Standing"):
        return 0
    if (action, posture) == ("Locomotion", "Locomotion"):
        return 2
    return None


def sources(dataset, group):
    ids = [int(group)] if dataset == "broiler" else []
    for info in sorted(index(dataset), key=lambda i: i.filename):
        if not pick(dataset, info.filename, ids):
            continue
        if dataset == "chickenact" and not Path(info.filename).stem.startswith(
            group + "_"
        ):
            continue
        file = DATA / dataset / info.filename
        if (
            not file.is_file()
            or file.stat().st_size != info.file_size
            or zlib.crc32(file.read_bytes()) != info.CRC
        ):
            raise ValueError(
                f"Missing or invalid {file}. Run download_actions.py {dataset} first."
            )
        yield file, info.CRC


def chicken_frames(path, train):
    """Use three views for training and just the centre frame per evaluation clip."""
    action = ACTIONS[path.parent.name]
    cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 1])
    try:
        length = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if not cap.isOpened() or length <= 0:
            raise ValueError(f"Cannot open {path}")
        targets = (
            {length // 4, length // 2, (3 * length) // 4} if train else {length // 2}
        )
        for i in range(max(targets) + 1):
            if not cap.grab():
                raise ValueError(f"Video stopped at {path.name} frame {i}")
            if i in targets:
                ok, frame = cap.retrieve()
                if not ok:
                    raise ValueError(f"Cannot decode {path.name} frame {i}")
                h, w = frame.shape[:2]
                box = (w / 2, h / 2, w, h)
                # Clips follow a single bird. Absolute centre movement is unavailable.
                yield crop(frame, box), motion(box, None), CLASSES.index(action)
    finally:
        cap.release()


def broiler_frames(video, annotation):
    rows = defaultdict(list)
    with annotation.open(encoding="utf-8-sig", newline="") as csv_file:
        for row in csv.DictReader(csv_file):
            rows[int(row["frame"])].append(row)
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise ValueError(f"Cannot open {video}")
    try:
        half = round(cap.get(cv2.CAP_PROP_FPS) * 0.5)
        if half < 1:
            raise ValueError("No valid fps")
        frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        # Clip 050 has a terminal annotation at 7500 but only frames 0..7499.
        if video.stem.startswith("050_") and frames == 7500:
            rows.pop(frames, None)
        if not rows or min(rows) < 0 or max(rows) >= frames:
            raise ValueError(f"Annotation outside {frames} frames in {video}")
        prior = {}
        for idx in range(max(rows) + 1):
            if not cap.grab():
                raise ValueError(f"Frame {idx} is missing in {video}")
            if idx % half:
                continue
            ok, frame = cap.retrieve()
            if not ok:
                raise ValueError(f"Cannot decode {video.name} frame {idx}")
            h, w = frame.shape[:2]
            current = {}
            for row in rows[idx]:
                x, y, r, b = (float(row[key]) for key in ("x1", "y1", "x2", "y2"))
                if not (0 <= x < r <= 1 and 0 <= y < b <= 1):
                    continue
                box = ((x + r) * w / 2, (y + b) * h / 2, (r - x) * w, (b - y) * h)
                key = row["track"]
                current[key] = box
                label = label_for_broiler(row["actions_ground"], row["postures_ground"])
                if label is not None and min(box[2:]) >= 12:
                    yield crop(frame, box), motion(box, prior.get(key)), label
            prior = current
    finally:
        cap.release()


def examples(dataset, group, files):
    if dataset == "broiler":
        by_type = {p.suffix: p for p, _ in files}
        assert len(files) == 2 and by_type[".mp4"].stem == by_type[".csv"].stem
        yield from broiler_frames(by_type[".mp4"], by_type[".csv"])
    else:
        for p, _ in files:
            yield from chicken_frames(p, group in FARMS["train"])


@torch.no_grad()
def features(encoder, dataset, group):
    files = list(sources(dataset, group))
    if not files:
        raise RuntimeError(f"Empty source {dataset} {group}")
    manifest = [(str(p.relative_to(DATA).as_posix()), crc) for p, crc in files]
    digest = hashlib.sha256(json.dumps(manifest).encode()).hexdigest()
    CACHE.mkdir(parents=True, exist_ok=True)
    cache = CACHE / f"{dataset}-{group}-v1.npz"
    if cache.exists():
        with np.load(cache, allow_pickle=False) as d:
            if str(d["digest"]) == digest:
                return tuple(torch.from_numpy(d[key]) for key in ("x", "m", "y"))
    print("Encoding", dataset, group, len(files), "files", flush=True)
    feats, batch, motions, labels = [], [], [], []

    def flush():
        if batch:
            inp = torch.from_numpy(np.stack(batch)).permute(0, 3, 1, 2).float()
            feats.append(encoder(inp))
            batch.clear()

    for image, movement, label in examples(dataset, group, files):
        if label not in labels:
            cv2.imwrite(
                str(CACHE / f"{dataset}-{group}-{label}.jpg"),
                cv2.cvtColor(image, cv2.COLOR_RGB2BGR),
            )
        batch.append(image)
        motions.append(movement)
        labels.append(label)
        if len(batch) == 48:
            flush()
    flush()
    x, m, y = (
        torch.cat(feats),
        torch.tensor(motions, dtype=torch.float32),
        torch.tensor(labels),
    )
    print(dataset, group, y.bincount(minlength=3).tolist(), flush=True)
    with cache.with_suffix(".partial").open("wb") as out:
        np.savez(out, x=x.numpy(), m=m.numpy(), y=y.numpy(), digest=digest)
    cache.with_suffix(".partial").replace(cache)
    return x, m, y


if __name__ == "__main__":
    from train_behaviour import Encoder

    torch.set_num_threads(4)
    cv2.setNumThreads(1)
    encoder = Encoder().eval()
    for video in BROILER_IDS:
        features(encoder, "broiler", video)
    for groups in FARMS.values():
        for farm in groups:
            features(encoder, "chickenact", farm)
