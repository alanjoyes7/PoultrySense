"""Offline shed review using the selected YOLO weights and Khoroos tracking and actions."""

import argparse
import csv
import hashlib
from collections import defaultdict, deque
from pathlib import Path

import cv2
import numpy as np
import torch

from vision.browser_score import LIMITS
from vision.khoroos_models import fetch

MODEL4 = "190d29a632fdea0386fe772790c184611514b220af44962cd1682da50f967fcf"
WINDOW = 16


def crop(frame, box):
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = box
    size = max(2, min(h, w, round(1.3 * max(x2 - x1, y2 - y1))))
    x = max(0, min(w - size, round((x1 + x2 - size) / 2)))
    y = max(0, min(h - size, round((y1 + y2 - size) / 2)))
    square = cv2.resize(
        frame[y : y + size, x : x + size], (256, 256), interpolation=cv2.INTER_AREA
    )
    return torch.from_numpy(cv2.cvtColor(square, cv2.COLOR_BGR2RGB)).permute(2, 0, 1)


def analyse(path, output, detector, actions, device, seconds):
    from khoroos.tracking.tracker import BirdTracker

    tracker = BirdTracker(max_age=3, min_hits=3)
    capture = cv2.VideoCapture(str(path))
    fps = capture.get(cv2.CAP_PROP_FPS)
    if not capture.isOpened() or not fps > 0:
        capture.release()
        raise ValueError(f"Cannot decode {path}")
    step = max(1, round(fps / 6))
    queues = defaultdict(lambda: deque(maxlen=WINDOW))
    recent = {}
    writer = None
    frames = 0
    count = 0
    # A reviewer may have filled in the CSV, so don't replace a previous review.
    target = output / path.stem
    attempt = 1
    while target.exists():
        attempt += 1
        target = output / f"{path.stem}-{attempt}"
    target.mkdir(parents=True)
    print("Review folder", target, flush=True)
    try:
        with (
            (target / "activity.csv").open("w", newline="") as af,
            (target / "counts.csv").open("w", newline="") as cf,
        ):
            rows = csv.writer(af)
            rows.writerow(
                [
                    "track",
                    "start_s",
                    "end_s",
                    "suggested_action",
                    "score",
                    "reviewed_action",
                ]
            )
            counts = csv.writer(cf)
            counts.writerow(["time_s", "bird_boxes", "confirmed_tracks", "egg_boxes"])
            index = -1
            while capture.grab():
                index += 1
                if index / fps >= seconds:
                    break
                if index % step:
                    continue
                ok, image = capture.retrieve()
                if not ok:
                    raise ValueError(f"Unable to read frame {index}")
                if writer is None:
                    h, w = image.shape[:2]
                    writer = cv2.VideoWriter(
                        str(target / "review.mp4"),
                        cv2.VideoWriter_fourcc(*"mp4v"),
                        fps / step,
                        (w, h),
                    )
                    if not writer.isOpened():
                        raise RuntimeError("Cannot open video writer")
                now = round(index / fps, 3)
                result = detector.predict(
                    image,
                    device=device,
                    imgsz=416,
                    rect=False,
                    conf=LIMITS["bird"],
                    iou=0.45,
                    max_det=100,
                    verbose=False,
                )[0]
                det = result.boxes.data.cpu().numpy()
                birds = det[det[:, 5] == 0]
                eggs = det[(det[:, 5] == 1) & (det[:, 4] >= LIMITS["egg"])]
                tracks = tracker.update(frames, now, birds[:, :4], birds[:, 4])
                counts.writerow([now, len(birds), len(tracks), len(eggs)])
                active = {track for track, _ in tracks}
                for track in set(queues) - active:
                    del queues[track]
                    recent.pop(track, None)
                drawn = image.copy()
                for track, box in tracks:
                    queue = queues[track]
                    queue.append((now, crop(image, box)))
                    if len(queue) == WINDOW:
                        probs = actions.classify([torch.stack([v for _, v in queue])])[
                            0
                        ]
                        i = int(np.argmax(probs))
                        action = actions.classes[i]
                        score = round(float(probs[i]), 4)
                        rows.writerow([track, queue[0][0], now, action, score, ""])
                        recent[track] = f"{action}? {score:.2f}"
                        count += 1
                        queue.clear()
                    x, y, r, b = map(round, box)
                    cv2.rectangle(drawn, (x, y), (r, b), (124, 240, 143), 2)
                    cv2.putText(
                        drawn,
                        f"#{track} " + recent.get(track, ""),
                        (max(0, x), max(20, y - 4)),
                        0,
                        0.53,
                        (124, 240, 143),
                        2,
                        cv2.LINE_AA,
                    )
                for egg in eggs:
                    x, y, r, b = map(round, egg[:4])
                    cv2.rectangle(drawn, (x, y), (r, b), (0, 199, 255), 2)
                cv2.rectangle(drawn, (0, 0), (min(540, w), 31), (18, 37, 29), -1)
                cv2.putText(
                    drawn,
                    f"{now:.1f}s | {len(tracks)} tracks | {len(eggs)} eggs | actions need review",
                    (6, 22),
                    0,
                    0.52,
                    (245, 245, 245),
                    1,
                    cv2.LINE_AA,
                )
                writer.write(drawn)
                frames += 1
    finally:
        capture.release()
        if writer is not None:
            writer.release()
    if frames == 0:
        raise ValueError("No frames decoded")
    print(path.name, frames, "sampled frames,", count, "action suggestions", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("videos", type=Path, nargs="+")
    parser.add_argument("--weights", type=Path, default=Path("models/reference.pt"))
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument("--seconds", type=float, default=10)
    parser.add_argument("--out", type=Path, default=Path("runs/khoroos/review"))
    args = parser.parse_args()
    if hashlib.sha256(args.weights.read_bytes()).hexdigest() != MODEL4:
        raise ValueError("Expected the verified reference.pt for this benchmark")
    from khoroos.models.action import ActionRecognizer
    from ultralytics import YOLO

    torch.set_num_threads(3)
    cv2.setNumThreads(1)
    model = YOLO(str(args.weights))
    actions = ActionRecognizer(
        checkpoint=fetch("videomae"), device=args.device, action_format="onnx-fp32"
    )
    for video in args.videos:
        analyse(video, args.out, model, actions, args.device, args.seconds)


if __name__ == "__main__":
    main()
