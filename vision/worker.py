"""Sample registered visual IDs. Run locally on the camera host."""

import argparse
import json
import math
import os
import time
import uuid
from collections import defaultdict
from pathlib import Path

if os.name == "nt":
    os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")
import cv2
import requests

dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
detector = cv2.aruco.ArucoDetector(dictionary)


def open_camera(index):
    """Verify actual frame delivery before returning a webcam handle."""
    backends = (cv2.CAP_MSMF, cv2.CAP_DSHOW) if os.name == "nt" else (cv2.CAP_ANY,)
    for backend in backends:
        camera = cv2.VideoCapture(index, backend)
        if camera.isOpened():
            ok, frame = camera.read()
            if ok and frame is not None and frame.size:
                print(
                    f"Camera {index} ready via {camera.getBackendName()} at {frame.shape[1]}x{frame.shape[0]}",
                    flush=True,
                )
                return camera
        camera.release()
    raise RuntimeError(
        f"No frames from camera {index}. Close other camera apps, check the shutter and camera permissions, or try another index."
    )


def identify(frame, mapping, boxes=None):
    corners, ids, _ = detector.detectMarkers(frame)
    found = {}
    if ids is None:
        return found
    for marker, corner in zip(ids.flatten(), corners):
        tag = mapping.get(str(marker))
        if not tag:
            continue
        x, y = corner[0].mean(axis=0)
        matches = (
            [i for i, (a, b, c, d) in enumerate(boxes) if a <= x <= c and b <= y <= d]
            if boxes is not None
            else [tag]
        )
        if tag in found or len(matches) != 1:
            return {}
        found[tag] = (float(x), float(y), matches[0])
    if len({p[2] for p in found.values()}) != len(found):
        return {}
    return found


def report(samples):
    events = []
    for tag, values in samples.items():
        if len(values) >= 30:
            events.append(
                dict(
                    kind="activity",
                    tag=tag,
                    value=round(100 * sum(values) / len(values), 1),
                )
            )
    return events or [dict(kind="uncertain")]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--camera", type=int, default=0)
    p.add_argument("--mapping", default="vision/tags.json")
    p.add_argument(
        "--weights", help="Trusted local YOLO weights with bird or chicken class"
    )
    p.add_argument("--pixels", type=float, default=8)
    args = p.parse_args()
    mapping = json.loads(Path(args.mapping).read_text(encoding="utf-8-sig"))
    if not mapping or len(set(mapping.values())) != len(mapping):
        raise ValueError("Each marker needs a distinct registered tag")
    url = os.environ["FARM_URL"].rstrip("/")
    if not url.startswith("https://") and not url.startswith("http://127.0.0.1:"):
        raise ValueError("Use HTTPS")
    headers = {"Authorization": "Bearer " + os.environ["DEVICE_TOKEN"]}
    model = None
    if args.weights:
        from ultralytics import YOLO

        model = YOLO(str(Path(args.weights).resolve(strict=True)))
        classes = [
            i for i, n in model.names.items() if n.lower() in ("bird", "hen", "chicken")
        ]
        if not classes:
            raise ValueError("Missing bird, chicken or hen class")
    cap = open_camera(args.camera)
    samples = defaultdict(list)
    start = time.monotonic()
    last = 0
    previous = {}
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                raise RuntimeError("Camera unavailable")
            now = time.monotonic()
            if now - last < 0.45:
                time.sleep(0.01)
                continue
            boxes = None
            if model:
                result = model.track(
                    frame,
                    classes=classes,
                    persist=True,
                    tracker="bytetrack.yaml",
                    verbose=False,
                )[0]
                boxes = result.boxes.xyxy.cpu().tolist()
            seen = identify(frame, mapping, boxes)
            for tag, (x, y, _) in seen.items():
                if tag in previous and now - last <= 1.5:
                    samples[tag].append(
                        math.dist((x, y), previous[tag][:2]) >= args.pixels
                    )
            previous, last = seen, now
            if now - start >= 60:
                for item in report(samples):
                    try:
                        res = requests.post(
                            url + "/api/events",
                            headers=headers,
                            json=dict(item, id=uuid.uuid4().hex),
                            timeout=5,
                        )
                        res.raise_for_status()
                    except requests.RequestException as error:
                        print("Dropped observation", error, flush=True)
                samples.clear()
                previous = {}
                start = time.monotonic()
    finally:
        cap.release()


if __name__ == "__main__":
    main()
