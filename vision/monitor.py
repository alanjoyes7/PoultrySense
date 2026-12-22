"""Local preview and optional live camera telemetry. Run from repository root."""

import argparse
import json
import math
import os
import time
import uuid
from collections import defaultdict, deque
from pathlib import Path

if __package__:
    from .selection import selected_weights
    from .worker import identify, open_camera, report
else:
    from selection import selected_weights
    from worker import identify, open_camera, report
import cv2
import requests
from ultralytics import YOLO


class StableCount:
    def __init__(self):
        self.window = deque(maxlen=5)

    def update(self, n):
        self.window.append(n)
        if len(self.window) == 5 and self.window.count(n) >= 4:
            return n
        return None


def send(item):
    url = os.getenv("FARM_URL", "http://127.0.0.1:8000").rstrip("/")
    if not (url.startswith("https://") or url == "http://127.0.0.1:8000"):
        raise ValueError("Use HTTPS or local dashboard")
    token = os.environ.get("DEVICE_TOKEN")
    if not token and url == "http://127.0.0.1:8000":
        token = next(
            (
                s.partition("=")[2]
                for s in Path(".env").read_text().splitlines()
                if s.startswith("DEVICE_TOKEN=")
            ),
            None,
        )
    if not token:
        raise ValueError("Missing DEVICE_TOKEN")
    try:
        response = requests.post(
            url + "/api/events",
            headers={"Authorization": "Bearer " + token},
            json=dict(item, id=uuid.uuid4().hex),
            timeout=2,
            allow_redirects=False,
        )
        if response.status_code != 200:
            print("Upload rejected", response.status_code, item, flush=True)
    except requests.RequestException as e:
        print("Dashboard unreachable", e, flush=True)


def label(frame, box, text, color):
    x, y, r, b = map(int, box)
    cv2.rectangle(frame, (x, y), (r, b), color, 2)
    y = max(y, 23)
    w = cv2.getTextSize(text, 0, 0.53, 1)[0][0]
    cv2.rectangle(frame, (x, y - 22), (x + w + 8, y), color, -1)
    cv2.putText(frame, text, (x + 4, y - 6), 0, 0.53, (20, 20, 20), 1, cv2.LINE_AA)


def run(a, on_frame=None, should_stop=lambda: False, region=None):
    live = a.source.isdecimal()
    if a.publish and not live:
        raise ValueError("Recorded files cannot publish to the live farm")
    if a.publish and not (a.nest or a.select_nest or a.birds_only):
        raise ValueError("Select a nest or specify --birds-only before publishing")
    mapping = (
        json.loads(Path(a.mapping).read_text(encoding="utf-8-sig")) if a.mapping else {}
    )
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("Each marker needs a distinct tag")
    # Match browser preprocessing for our custom two-class checkpoint.
    image_options = {"imgsz": 416, "rect": False, "iou": 0.45} if a.weights else {}
    birds = YOLO(str(Path(a.weights or "models/yolo11n.pt").resolve(strict=True)))
    eggs = (
        None
        if a.birds_only
        else YOLO(str(Path(a.weights).resolve(strict=True)))
        if a.weights
        else YOLO(str(Path("models/poultry.pt").resolve(strict=True)))
    )
    bird_ids = [
        i
        for i, n in birds.names.items()
        if n.lower() in ("chicken", "hen", "bird", "broiler")
    ]
    egg_ids = (
        []
        if eggs is None
        else [i for i, n in eggs.names.items() if n.lower() in ("egg", "eggs")]
    )
    if not bird_ids or (eggs and not egg_ids):
        raise ValueError(
            "Expected chicken and egg classes. Use --birds-only if appropriate."
        )
    still = not live and Path(a.source).suffix.lower() in (
        ".jpg",
        ".png",
        ".jpeg",
        ".webp",
    )
    if should_stop():
        return
    cap = (
        None
        if still
        else open_camera(int(a.source))
        if live
        else cv2.VideoCapture(str(Path(a.source).resolve(strict=True)))
    )
    writer = None
    stable = StableCount()
    trails = {}
    samples = defaultdict(list)
    previous = {}
    start = time.monotonic()
    last_sample = last_sent = 0
    count = 0
    nest = a.nest
    try:
        while not should_stop():
            frame = cv2.imread(a.source) if still else cap.read()[1]
            if frame is None:
                if live or not count:
                    raise RuntimeError(
                        "No image received. Check device index, permissions or video path."
                    )
                break
            h, w = frame.shape[:2]
            if not count and a.select_nest:
                scale = min(1, 1150 / w, 640 / h)
                display = cv2.resize(frame, None, fx=scale, fy=scale)
                left, top, nw, nh = cv2.selectROI(
                    "Select nest and press Enter", display, False, False
                )
                nest = (
                    round(left / scale),
                    round(top / scale),
                    min(round(nw / scale), w - round(left / scale)),
                    min(round(nh / scale), h - round(top / scale)),
                )
                cv2.destroyWindow("Select nest and press Enter")
                print("Reuse with --nest", *nest)
            if region:
                bounds = region()
                selected = None
                if bounds:
                    l, t, r, b = bounds
                    selected = (
                        int(l * w),
                        int(t * h),
                        int(r * w) - int(l * w),
                        int(b * h) - int(t * h),
                    )
                if selected != nest:
                    stable = StableCount()
                    nest = selected
            x, y, rw, rh = nest or (0, 0, w, h)
            if min(x, y) < 0 or min(rw, rh) <= 0 or x + rw > w or y + rh > h:
                raise ValueError("Select a rectangle within the frame")
            result = birds.track(
                frame,
                classes=bird_ids,
                tracker="bytetrack.yaml",
                persist=True,
                conf=a.conf,
                **image_options,
                verbose=False,
            )[0]
            boxes = result.boxes.xyxy.cpu().tolist()
            ids = (
                result.boxes.id.int().cpu().tolist()
                if result.boxes.is_track
                else [None] * len(boxes)
            )
            seen = identify(frame, mapping, boxes) if mapping else {}
            tags = {v[2]: tag for tag, v in seen.items()}
            found = []
            if eggs:
                detections = eggs.predict(
                    frame,
                    classes=egg_ids,
                    conf=a.egg_conf,
                    **image_options,
                    verbose=False,
                )[0]
                for (l, t, r, b), score in zip(
                    detections.boxes.xyxy.tolist(), detections.boxes.conf.tolist()
                ):
                    # Keep the surroundings for inference, then filter by nest.
                    cx, cy = (l + r) / 2, (t + b) / 2
                    if not (x <= cx < x + rw and y <= cy < y + rh):
                        continue
                    # A two-class checkpoint can see an egg in front of a bird.
                    # The legacy independent models need an overlap guard.
                    if a.weights or not any(
                        left <= cx <= right and top <= cy <= bottom
                        for left, top, right, bottom in boxes
                    ):
                        found.append(((l, t, r, b), score))
            n = stable.update(len(found)) if eggs else None
            now = time.monotonic()
            if (
                a.publish
                and now - last_sent >= 15
                and (n is not None or not eggs or count >= 5)
            ):
                send({"kind": "birds_visible", "value": len(boxes)})
                if n is not None:
                    send({"kind": "eggs_visible", "value": n})
                last_sent = now
            if a.publish and now - last_sample >= 0.45:
                for tag, pos in seen.items():
                    if tag in previous and now - last_sample <= 1.5:
                        samples[tag].append(
                            math.dist(pos[:2], previous[tag][:2]) >= a.pixels
                        )
                previous, last_sample = seen, now
                if now - start >= 60:
                    if mapping:
                        for item in report(samples):
                            send(item)
                    samples.clear()
                    start = now
            trails = {i: pts for i, pts in trails.items() if i in ids}
            for j, (box, tid, score) in enumerate(
                zip(boxes, ids, result.boxes.conf.tolist())
            ):
                if tid is not None:
                    pts = trails.setdefault(tid, deque(maxlen=24))
                    pts.append((int((box[0] + box[2]) / 2), int((box[1] + box[3]) / 2)))
                    for p, q in zip(pts, list(pts)[1:]):
                        cv2.line(frame, p, q, (255, 195, 80), 2)
                name = tags.get(j, f"Track {tid or '?'}")
                label(frame, box, f"{name} {score:.0%}", (135, 240, 124))
            if nest:
                cv2.rectangle(
                    frame, (x, y), (x + rw - 1, y + rh - 1), (230, 190, 50), 2
                )
            for box, score in found:
                label(frame, box, f"Egg {score:.0%}", (55, 205, 255))
            status = f"Birds: {len(boxes)} | Eggs: {len(found) if eggs else 'off'} | Tagged: {len(seen)}"
            cv2.rectangle(frame, (0, h - 34), (min(490, w), h), (30, 45, 30), -1)
            cv2.putText(
                frame, status, (8, h - 10), 0, 0.65, (255, 255, 255), 1, cv2.LINE_AA
            )
            if (on_frame is None and count % 30 == 0) or a.verbose:
                print(status, "IDs", ids, flush=True)
            count += 1
            if on_frame:
                on_frame(frame, len(boxes), len(found), n)
            if a.output:
                if still:
                    if not cv2.imwrite(a.output, frame):
                        raise OSError(a.output)
                else:
                    if writer is None:
                        writer = cv2.VideoWriter(
                            a.output,
                            cv2.VideoWriter_fourcc(*"mp4v"),
                            a.fps if live else cap.get(cv2.CAP_PROP_FPS) or 25,
                            (w, h),
                        )
                        if not writer.isOpened():
                            raise OSError(a.output)
                    writer.write(frame)
            if not a.headless:
                scale = min(1, 1200 / w, 740 / h)
                cv2.imshow(
                    "PoultrySense | Q to close",
                    cv2.resize(frame, None, fx=scale, fy=scale),
                )
                if cv2.waitKey(0 if still else 1) & 255 in (27, ord("q")):
                    break
            if still or count == a.frames:
                break
    finally:
        if cap:
            cap.release()
        if writer:
            writer.release()
        cv2.destroyAllWindows()
    print("Frames processed:", count)


def arguments(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", default="0", help="Camera number, video or photo")
    p.add_argument("--weights", help="Trusted custom chicken + egg checkpoint")
    p.add_argument("--mapping", help="ArUco to registered tag JSON")
    p.add_argument("--birds-only", action="store_true")
    p.add_argument("--select-nest", action="store_true")
    p.add_argument("--nest", nargs=4, type=int, metavar=("X", "Y", "WIDTH", "HEIGHT"))
    p.add_argument("--conf", type=float, default=0.36)
    p.add_argument("--egg-conf", type=float, default=0.6)
    p.add_argument("--pixels", type=float, default=8)
    p.add_argument("--publish", action="store_true")
    p.add_argument("--verbose", action="store_true")
    p.add_argument("--headless", action="store_true")
    p.add_argument("--output")
    p.add_argument("--fps", type=float, default=5)
    p.add_argument("--frames", type=int, default=0)
    a = p.parse_args(argv)
    if not a.weights:
        a.weights = selected_weights()
    if a.output and (
        Path(a.output).exists()
        or Path(a.output).suffix.lower()
        not in (
            (".png", ".jpg")
            if Path(a.source).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
            else (".mp4",)
        )
    ):
        p.error("Choose an unused .mp4 output for video or .jpg/.png for an image")
    return a


if __name__ == "__main__":
    run(arguments())
