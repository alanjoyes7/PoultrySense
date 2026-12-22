"""Check a trusted YOLO11 checkpoint on a labelled export at browser thresholds."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import torch
from torchvision.ops import box_convert, box_iou
from ultralytics import YOLO

LIMITS = (0.36, 0.60)


def evaluate(model, archive, split):
    totals = [[0, 0, 0], [0, 0, 0]]
    with ZipFile(archive) as z, TemporaryDirectory() as tmp:
        files = sorted(name for name in z.namelist() if
                       name.startswith(f"images/{split}/") and
                       Path(name).suffix.lower() in (".jpg", ".jpeg", ".png"))
        if not files:
            raise ValueError(f"No {split} images in {archive}")
        for name in files:
            image = Path(tmp) / Path(name).name
            image.write_bytes(z.read(name))
            lines = z.read(f"labels/{split}/{image.stem}.txt").decode("utf-8-sig")
            truth = torch.tensor([list(map(float, line.split())) for line in
                                  lines.splitlines() if line.strip()]).reshape(-1, 5)
            result = model.predict(image, imgsz=416, rect=False, conf=min(LIMITS),
                                   iou=0.45, verbose=False)[0].boxes.cpu()
            for cls, limit in enumerate(LIMITS):
                gt = box_convert(truth[truth[:, 0] == cls, 1:], "cxcywh", "xyxy")
                pred = result.xyxyn[(result.cls == cls) & (result.conf >= limit)]
                overlaps = box_iou(pred, gt)
                hits = 0
                for row in overlaps:
                    if row.numel() and row.max() >= 0.5:
                        hits += 1
                        overlaps[:, row.argmax()] = 0
                totals[cls][0] += hits
                totals[cls][1] += len(pred)
                totals[cls][2] += len(gt)
    print(split, len(files), "images at 416 px. One match per label, IoU >= 0.5.")
    for cls, (hits, count, actual) in enumerate(totals):
        print(model.names[cls], "threshold", LIMITS[cls], "matched", hits,
              "missed", actual - hits, "extra", count - hits,
              "precision", round(hits / max(1, count), 3),
              "recall", round(hits / max(1, actual), 3))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights", required=True)
    parser.add_argument("--archive", default="dataset/sources/shed/reviewed.zip")
    parser.add_argument("--split", choices=["val", "test"], default="val")
    args = parser.parse_args()
    evaluate(YOLO(str(Path(args.weights).resolve(strict=True))), args.archive, args.split)
