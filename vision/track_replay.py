"""Measure visible-track continuity on NESTLER's public training/validation clips.

The source boxes and IDs are machine-generated proxies, not exhaustive bird labels.
No action labels, test clips, farm events or release scores are used here.
"""

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vision.browser_score import LIMITS, iou
from vision.compare_model5 import NAMES, OUT, ROOT, replay


class Clips:
    def __init__(self):
        import cv2

        folder = ROOT / "dataset/sources/nestler"
        self.labels, self.meta, self.images = {}, {}, {}
        for job in (4, 7):
            info = json.loads((folder / f"annotations_{job:06d}.json").read_bytes())
            video = cv2.VideoCapture(str(folder / f"job_{job:06d}_400frames.mp4"))
            w, h, fps = info["frame_width"], info["frame_height"], info["fps"]
            step = max(1, round(fps * 0.5))
            try:
                for n, row in enumerate(info["frames"]):
                    ok, frame = video.read()
                    if not ok or row["frame_index"] != n:
                        raise ValueError("Misaligned clip")
                    if n % step:
                        continue
                    key = f"{job}-{n}.jpg"
                    self.images[key] = cv2.imencode(
                        ".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 95]
                    )[1].tobytes()
                    refs = {}
                    for x, y, r, b, t, _ in row["tracks_bbox"]:
                        if (
                            not all(map(math.isfinite, (x, y, r, b, t)))
                            or min(r - x, b - y) < 12
                        ):
                            continue
                        refs[int(t)] = [
                            0,
                            (x + r) / (2 * w),
                            (y + b) / (2 * h),
                            (r - x) / w,
                            (b - y) / h,
                        ]
                    self.labels[key] = list(refs.values())
                    self.meta[key] = (job, n * 1000 / fps, refs)
            finally:
                video.release()

    def read(self, k):
        return self.images[k]


def continuity(frames, tracks):
    """Each reference and box can match once. A gap never counts as a switch."""
    prior = {}
    total = matched = consecutive = retained = blocked = 0
    for refs, predictions in zip(frames, tracks, strict=True):
        total += len(refs)
        current = {}
        for t in sorted(predictions, key=lambda t: t["box"]["score"], reverse=True):
            box = t["box"]
            ref = max(
                (k for k in refs if k not in current),
                key=lambda k: iou(box, refs[k]),
                default=None,
            )
            if ref is None or iou(box, refs[ref]) < 0.50:
                continue
            matched += 1
            current[ref] = None if t["blocked"] else t["id"]
            blocked += int(t["blocked"])
            if prior.get(ref) is not None and not t["blocked"]:
                consecutive += 1
                retained += int(prior[ref] == t["id"])
        prior = current
    return {
        "reference_boxes": total,
        "matched": matched,
        "blocked": blocked,
        "consecutive_unambiguous": consecutive,
        "same_id": retained,
        "id_changes": consecutive - retained,
    }


def analyze(meta, records):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page()
        for asset in (
            "aruco/cv.js",
            "aruco/aruco.js",
            "aruco/aruco_4x4_1000.js",
            "tracking.js",
        ):
            page.add_script_tag(path=str(ROOT / "static" / asset))
        result = {}
        for job in sorted({v[0] for v in meta.values()}):
            keys = [k for k in meta if meta[k][0] == job]
            result[job] = {"frames": len(keys)}
            for name in NAMES:
                frames = [
                    [
                        meta[k][1],
                        [
                            b
                            for b in records[k][name]["boxes"]
                            if not b["egg"] and b["score"] >= LIMITS["bird"]
                        ],
                    ]
                    for k in keys
                ]
                tracks = page.evaluate(
                    """rows=>{
                    const tracker=new BirdTracker();
                    return rows.map(([time,boxes])=>{
                        tracker.update(boxes,time,[]);
                        return tracker.tracks.map(({box,id,blocked})=>({box,id,blocked}));
                    });
                }""",
                    frames,
                )
                result[job][name] = continuity([meta[k][2] for k in keys], tracks)
        browser.close()
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--gpu", action="store_true")
    args = cli.parse_args()
    args.cages = False
    clips = Clips()
    backend, records = replay(clips, args)
    report = {"backend": backend, "jobs": analyze(clips.meta, records)}
    OUT.mkdir(exist_ok=True, parents=True)
    (OUT / "public-tracks.json").write_text(json.dumps(report, indent=2))
    print(report)
