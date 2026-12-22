"""Validate YOLO labels and fine-tune a small detector."""

import argparse
import hashlib
from pathlib import Path
import cv2
import yaml


def dataset_spec(root, labelled_only=False):
    seen = set()
    splits = ["train", "val"]
    if (root / "images/test").is_dir():
        splits.append("test")
    for split in splits:
        folder = root / "images" / split
        images = [
            f for f in folder.iterdir() if f.suffix.lower() in (".jpg", ".jpeg", ".png")
        ]
        if labelled_only:
            images = [p for p in images if (root / "labels" / split / (p.stem + ".txt")).is_file()]
        if not images:
            raise ValueError(f"Add labelled images under {folder}")
        counts = [0, 0]
        for image in images:
            digest = hashlib.sha256(image.read_bytes()).digest()
            if digest in seen:
                raise ValueError(f"Duplicate image: {image}")
            seen.add(digest)
            if cv2.imread(str(image)) is None:
                raise ValueError(f"Unreadable {image}")
            label = root / "labels" / split / (image.stem + ".txt")
            if not label.is_file():
                raise ValueError(f"Missing {label} (use an empty file for a negative)")
            for line in label.read_text(encoding="utf-8-sig").splitlines():
                if not line.strip():
                    continue
                cls, *parts = line.split()
                if cls not in ("0", "1") or len(parts) != 4:
                    raise ValueError(f"Invalid class or format in {label}")
                x, y, w, h = map(float, parts)
                if not (
                    0 < w <= 1
                    and 0 < h <= 1
                    and w / 2 - 1e-5 <= x <= 1 - w / 2 + 1e-5
                    and h / 2 - 1e-5 <= y <= 1 - h / 2 + 1e-5
                ):
                    raise ValueError(f"Invalid normalized box in {label}")
                counts[int(cls)] += 1
        print(split, len(images), "images,", counts[0], "birds,", counts[1], "eggs")
        if not all(counts):
            raise ValueError(f"Missing class in {split}")
    return {
        "path": root.resolve().as_posix(),
        **{split: "images/" + split for split in splits},
        "names": {0: "bird", 1: "egg"},
    }


def validate(root):
    config = root / "poultry.yaml"
    config.write_text(yaml.safe_dump(dataset_spec(root)), encoding="utf8")
    return config


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dataset", type=Path, default=Path("dataset/sources/shed"))
    p.add_argument("--epochs", type=int, default=50)
    p.add_argument("--batch", type=int, default=4)
    p.add_argument("--size", type=int, default=640)
    p.add_argument("--check", action="store_true")
    p.add_argument("--project", default="runs/poultry")
    args = p.parse_args()
    for split in ("train", "val"):
        for kind in ("images", "labels"):
            (args.dataset / kind / split).mkdir(exist_ok=True, parents=True)
    try:
        config = validate(args.dataset)
    except ValueError as error:
        p.error(str(error))
    if not args.check:
        from ultralytics import YOLO
        import torch

        m = YOLO("models/yolo11n.pt")
        m.train(
            data=str(config.resolve()),
            epochs=args.epochs,
            batch=args.batch,
            imgsz=args.size,
            device=0 if torch.cuda.is_available() else "cpu",
            workers=0,
            project=str(Path(args.project).resolve()),
            name="flock",
            patience=12,
            amp=False,
            plots=False,
        )
        print("Use --weights", m.trainer.best)
