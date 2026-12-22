"""Propose YOLO boxes for review. Never write to the human label directories."""

import argparse
import json
from pathlib import Path

import cv2
from ultralytics import YOLO

if __package__:
    from .selection import selected_weights
else:
    from selection import selected_weights


def propose(image, models, bird_conf, egg_conf):
    boxes = []
    for model, classes in models:
        raw = model.predict(
            image,
            classes=list(classes),
            conf=min(bird_conf, egg_conf),
            iou=0.55,
            verbose=False,
        )[0]
        for det in raw.boxes:
            cls = classes[int(det.cls.item())]
            score = float(det.conf.item())
            if score < (egg_conf if cls else bird_conf):
                continue
            boxes.append((cls, *det.xywhn[0].tolist(), score))
    return boxes


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dataset", type=Path, default=Path("dataset/sources/shed"))
    p.add_argument("--weights", type=Path, help="Trusted two-class checkpoint")
    p.add_argument("--bird-conf", type=float, default=0.25)
    p.add_argument("--egg-conf", type=float, default=0.4)
    p.add_argument(
        "--audit",
        action="store_true",
        help="Also propose alternatives for existing labels",
    )
    args = p.parse_args()
    if not args.weights:
        args.weights = selected_weights()
    root = args.dataset
    if args.weights:
        m = YOLO(str(args.weights.resolve(strict=True)))
        if m.names.get(1) not in ("egg", "eggs") or m.names.get(0) not in (
            "bird",
            "chicken",
            "hen",
        ):
            p.error("Expected class 0 bird/chicken/hen and class 1 egg")
        models = [(m, {0: 0, 1: 1})]
    else:
        models = [
            (YOLO("models/yolo11n.pt"), {14: 0}),
            (YOLO("models/poultry.pt"), {1: 1}),
        ]
    for split in ("train", "val"):
        for f in sorted((root / "images" / split).iterdir()):
            if f.suffix.lower() not in (".png", ".jpg", ".jpeg"):
                continue
            label = root / "labels" / split / (f.stem + ".txt")
            out = root / "proposals" / split / (f.stem + ".json")
            if out.exists() or (label.exists() and not args.audit):
                continue
            frame = cv2.imread(str(f))
            if frame is None:
                raise ValueError(f"Cannot read {f}")
            boxes = propose(frame, models, args.bird_conf, args.egg_conf)
            out.parent.mkdir(exist_ok=True, parents=True)
            tmp = out.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(boxes), encoding="utf8")
            tmp.replace(out)
            print(split, f.name, len(boxes), flush=True)
    print("Review with vision/annotate.py --dataset", root)


if __name__ == "__main__":
    main()
