"""Sample unlabelled frames. Keep an entire recording in one split."""

import argparse
import math
from pathlib import Path

import cv2


def samples(video, seconds):
    """Yield source frame indices and images, decoding only requested frames."""
    cap = cv2.VideoCapture(str(video.resolve(strict=True)))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not cap.isOpened() or not math.isfinite(fps) or fps <= 0:
            raise ValueError(f"Could not open video or read FPS: {video}")
        if not math.isfinite(seconds) or seconds <= 0:
            raise ValueError("Use a positive sampling interval")
        step = max(1, round(fps * seconds))
        i = 0
        while cap.grab():
            if i % step == 0:
                ok, frame = cap.retrieve()
                if not ok:
                    raise ValueError(f"Could not decode {video} frame {i}")
                yield i, frame
            i += 1
        if not i:
            raise ValueError(f"Empty recording: {video}")
    finally:
        cap.release()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("video", type=Path)
    p.add_argument("--dataset", type=Path, default=Path("dataset/sources/shed"))
    p.add_argument("--split", choices=["train", "val"], required=True)
    p.add_argument("--seconds", type=float, default=3)
    a = p.parse_args()
    folder = a.dataset / "images" / a.split
    folder.mkdir(parents=True, exist_ok=True)
    written = 0
    for i, frame in samples(a.video, a.seconds):
        path = folder / f"{a.video.stem}_{i:07d}.jpg"
        if path.exists():
            raise FileExistsError(path)
        if not cv2.imwrite(str(path), frame):
            raise OSError(path)
        written += 1
    print("Saved", written, "frames to", folder)


if __name__ == "__main__":
    main()
