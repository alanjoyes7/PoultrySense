"""Review proposed bird and egg boxes offline. Existing labels are skipped by default."""

import argparse
import json
import shutil
import cv2
from pathlib import Path

ROOT = Path("dataset/sources/shed")
WIN = "PoultrySense | Annotate"
COLORS = [(118, 230, 130), (60, 200, 255)]


def serialize(boxes, w, h):
    return "".join(
        f"{cls} {(x + r) / (2 * w):.7f} {(y + b) / (2 * h):.7f} {(r - x) / w:.7f} {(b - y) / h:.7f}\n"
        for cls, x, y, r, b in boxes
    )


def annotate(image, path, initial=(), review=False):
    h, w = image.shape[:2]
    s = min(1, 1150 / w, 630 / h)
    frame = cv2.resize(image, (int(w * s), int(h * s)))
    h, w = frame.shape[:2]
    cls = 0
    boxes = []
    for category, x, y, width, height, *_ in initial:
        boxes.append(
            (
                int(category),
                max(0, round((x - width / 2) * w)),
                max(0, round((y - height / 2) * h)),
                min(w, round((x + width / 2) * w)),
                min(h, round((y + height / 2) * h)),
            )
        )
    start = None
    cursor = None

    def mouse(event, x, y, flags, param):
        nonlocal start, cursor
        x, y = max(0, min(x, w - 1)), max(0, min(y, h - 1))
        cursor = (x, y)
        if event == cv2.EVENT_RBUTTONDOWN:
            hits = [
                ((r - l) * (b - t), i)
                for i, (_, l, t, r, b) in enumerate(boxes)
                if l <= x <= r and t <= y <= b
            ]
            if hits:
                boxes.pop(min(hits)[1])
        if event == cv2.EVENT_LBUTTONDOWN:
            start = cursor
        if event == cv2.EVENT_LBUTTONUP and start:
            a, b = start
            if abs(x - a) > 2 and abs(y - b) > 2:
                boxes.append((cls, min(a, x), min(b, y), max(a, x), max(b, y)))
            start = None

    cv2.namedWindow(WIN)
    cv2.setMouseCallback(WIN, mouse)
    while True:
        canvas = cv2.copyMakeBorder(
            frame, 0, 62, 0, 0, cv2.BORDER_CONSTANT, value=(33, 38, 34)
        )
        for c, x, y, r, b in boxes:
            cv2.rectangle(canvas, (x, y), (r, b), COLORS[c], 2)
        if start:
            cv2.rectangle(canvas, start, cursor, COLORS[cls], 2)
        cv2.putText(
            canvas,
            f"{path.name} | {['Bird', 'Egg'][cls]} | {len(boxes)} boxes",
            (5, h + 21),
            0,
            0.55,
            COLORS[cls],
            1,
        )
        cv2.putText(
            canvas,
            "C bird  E egg  U undo  R-click delete  S save  N no birds/eggs  Space unsure  Q quit",
            (5, h + 49),
            0,
            0.5,
            (250, 250, 250),
            1,
        )
        cv2.imshow(WIN, canvas)
        key = cv2.waitKey(30) & 255
        if (
            key in (27, ord("q"))
            or cv2.getWindowProperty(WIN, cv2.WND_PROP_VISIBLE) < 1
        ):
            return False
        if key == ord("c"):
            cls = 0
        if key == ord("e"):
            cls = 1
        if key == ord("u") and boxes:
            boxes.pop()
        if key == 32:
            return True
        if (key == ord("s") and boxes) or (key == ord("n") and not boxes):
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists() and review:
                backup = (
                    path.parents[2] / "label_backups" / path.parent.name / path.name
                )
                backup.parent.mkdir(parents=True, exist_ok=True)
                if not backup.exists():
                    shutil.copy2(path, backup)
            with path.open("w" if review else "x", encoding="ascii") as out:
                out.write(serialize(boxes, w, h))
            return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=ROOT)
    parser.add_argument(
        "--review",
        action="store_true",
        help="Edit existing labels, backing up originals on first save",
    )
    args = parser.parse_args()
    root = args.dataset
    for split in ("train", "val", "test"):
        for image in sorted((root / "images" / split).glob("*")):
            path = root / "labels" / split / (image.stem + ".txt")
            if (path.exists() and not args.review) or image.suffix.lower() not in (
                ".jpg",
                ".jpeg",
                ".png",
            ):
                continue
            proposal = root / "proposals" / split / (image.stem + ".json")
            initial = []
            if path.exists():
                initial = [
                    list(map(float, line.split()))
                    for line in path.read_text().splitlines()
                    if line.strip()
                ]
            elif proposal.exists():
                initial = json.loads(proposal.read_text())
            print(split, image)
            if not annotate(cv2.imread(str(image)), path, initial, args.review):
                return
    print("Review complete. Run train.py --check on", root)


if __name__ == "__main__":
    try:
        main()
    finally:
        cv2.destroyAllWindows()
