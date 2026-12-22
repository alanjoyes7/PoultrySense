"""Download a small training-only background pool. Inspect the contact sheet before use."""

import json
import random
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
import requests

from vision.prepare_detector import RAW

DEST = RAW / "coco_people"
URL = "https://huggingface.co/datasets/merve/coco/resolve/main/annotations/instances_val2017.json"


def main():
    DEST.mkdir(parents=True, exist_ok=True)
    source = DEST / "instances_val2017.json"
    if not source.exists():
        r = requests.get(URL, timeout=75)
        r.raise_for_status()
        source.write_bytes(r.content)
    data = json.loads(source.read_bytes())
    annotations = defaultdict(list)
    for a in data["annotations"]:
        annotations[a["image_id"]].append(a)
    people = []
    other = []
    for im in data["images"]:
        if im["license"] not in (4, 5, 7, 8):
            continue
        obj = annotations[im["id"]]
        if not obj or any(
            a["category_id"]
            in {
                16,
                17,
                18,
                19,
                20,
                21,
                22,
                23,
                24,
                25,
                44,
                46,
                47,
                48,
                49,
                50,
                51,
                52,
                53,
                54,
                55,
                56,
                57,
                58,
                59,
                60,
                61,
            }
            for a in obj
        ):
            continue
        boxes = [a["bbox"] for a in obj if a["category_id"] == 1 and not a["iscrowd"]]
        if boxes:
            _x, _y, w, h = max(boxes, key=lambda b: b[2] * b[3])
            if h / im["height"] > 0.42 and w / im["width"] > 0.18:
                people.append(im)
        elif not any(a["category_id"] == 1 for a in obj) and any(
            62 <= a["category_id"] <= 82 for a in obj
        ):
            other.append(im)
    rng = random.Random(41)
    rng.shuffle(people)
    rng.shuffle(other)
    selected = people[:104] + other[:24]
    print("pool", len(people), len(other), len(selected), flush=True)

    def fetch(im):
        file = f"{im['id']:012d}.jpg"
        dest = DEST / file
        if not dest.is_file():
            for _ in range(2):
                try:
                    r = requests.get(
                        "https://s3.amazonaws.com/images.cocodataset.org/val2017/"
                        + file,
                        timeout=16,
                    )
                    r.raise_for_status()
                    frame = cv2.imdecode(np.frombuffer(r.content, np.uint8), 1)
                    if frame is not None and frame.shape[:2] == (
                        im["height"],
                        im["width"],
                    ):
                        dest.write_bytes(r.content)
                        break
                except requests.RequestException:
                    pass
        return dest.is_file()

    with ThreadPoolExecutor(6) as pool:
        found = [im for im, ok in zip(selected, pool.map(fetch, selected)) if ok]
    (DEST / "credits.json").write_text(
        json.dumps(
            {"annotations": URL, "licenses": data["licenses"], "images": found},
            indent=2,
        )
    )
    thumbs = []
    for i, im in enumerate(found):
        photo = cv2.imread(str(DEST / im["file_name"]))
        thumb = cv2.resize(photo, (125, 86))
        cv2.putText(thumb, str(i), (1, 15), 0, 0.48, (0, 255, 255), 2)
        thumbs.append(thumb)
    while len(thumbs) % 10:
        thumbs.append(np.zeros_like(thumbs[0]))
    cv2.imwrite(
        str(DEST / "review.jpg"),
        np.vstack([np.hstack(thumbs[i : i + 10]) for i in range(0, len(thumbs), 10)]),
    )
    print(len(found), "downloaded")


if __name__ == "__main__":
    main()
