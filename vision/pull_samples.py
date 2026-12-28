"""Move owner-selected stills to the training split, then propose labels."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
import shutil

import requests

ROOT = Path(__file__).resolve().parents[1]


def pull(call, folder):
    records = call("GET").json()
    for item in records:
        key, reason = item["id"], item["reason"]
        if not re.fullmatch("[0-9a-f]{64}", key) or reason not in ("missed", "wrong", "auto"):
            raise ValueError("Unexpected sample metadata")
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"phone_{reason}_{key}.jpg"
        if not target.exists():
            photo = call("GET", "/" + key).content
            if hashlib.sha256(photo).hexdigest() != key:
                raise ValueError("Download mismatch. Remote copy retained.")
            with NamedTemporaryFile(dir=folder, delete=False) as tmp:
                tmp.write(photo)
                tmp.flush()
                os.fsync(tmp.fileno())
            Path(tmp.name).replace(target)
        if hashlib.sha256(target.read_bytes()).hexdigest() != key:
            raise ValueError(f"Check {target}. Remote copy retained.")
        boxes = item.get("boxes")
        if boxes is not None:
            sidecar = target.with_suffix(".review.json")
            content = json.dumps(boxes)
            if sidecar.exists() and sidecar.read_text() != content:
                raise ValueError(f"Conflicting manual review: {sidecar}. Server copy retained.")
            tmp = sidecar.with_suffix(".tmp")
            tmp.write_text(content)
            tmp.replace(sidecar)
            if sidecar.read_text() != content:
                raise ValueError("Review verification failed")
        call("DELETE", "/" + key)
    return len(records)


def apply_reviews(folder, dataset):
    """Promote only explicit whole-frame reviews, never machine guesses."""
    records = json.loads((dataset / "imports.json").read_text(encoding="utf8"))
    for src in folder.glob("phone_*.review.json"):
        photo = src.with_suffix("").with_suffix(".jpg")
        key = photo.stem.split("_")[-1]
        info = records.get(key, {})
        if info.get("split") != "train" or info.get("frames") != 1:
            print("Skipped duplicate or reserved photo:", photo.name)
            continue
        stem = "clip_" + key[:16] + "_0000000"
        image = dataset / "images/train" / (stem + ".jpg")
        label = dataset / "labels/train" / (stem + ".txt")
        if not image.exists() or hashlib.sha256(photo.read_bytes()).hexdigest() != key:
            raise ValueError("Reviewed image mismatch")
        lines = []
        for c, x, y, r, b in json.loads(src.read_text()):
            if c not in (0, 1) or not 0 <= x < r <= 10000 or not 0 <= y < b <= 10000:
                raise ValueError("Invalid phone review")
            lines.append(f"{c} {(x+r)/20000:.6f} {(y+b)/20000:.6f} "
                         f"{(r-x)/10000:.6f} {(b-y)/10000:.6f}\n")
        text = "".join(lines)
        if label.exists():
            if label.read_text() != text:
                print("Preserved existing annotation:", label.name)
            continue
        label.parent.mkdir(parents=True, exist_ok=True)
        tmp = label.with_suffix(".phone.tmp")
        tmp.write_text(text)
        tmp.replace(label)
        print("Applied phone review:", label.name, len(lines), "boxes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true", help="Use localhost port 8000")
    args = parser.parse_args()
    base = "http://127.0.0.1:8000" if args.local else "https://poultrysense.onrender.com"
    token = os.getenv("ADMIN_TOKEN")
    if not token and (ROOT / ".env").exists():
        for line in (ROOT / ".env").read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "ADMIN_TOKEN":
                token = value.strip().strip(chr(34)).strip("'")
    if not token:
        sys.exit("Set ADMIN_TOKEN in the private project .env first.")
    with requests.Session() as session:
        session.trust_env = False
        session.headers["Authorization"] = "Bearer " + token

        def call(method, suffix=""):
            result = session.request(method, base + "/api/samples" + suffix,
                                     allow_redirects=False, timeout=90)
            if result.status_code != 200:
                sys.exit(f"Sample sync stopped (HTTP {result.status_code}). Retry after checking sign-in and server.")
            return result

        count = pull(call, ROOT / "videos/train")
    print("Verified photos moved to videos/train:", count, flush=True)
    if count or any((ROOT / "videos/train").glob("phone_*.jpg")):
        from update_dataset import ingest
        dataset = ROOT / "dataset/sources/shed"
        folder = ROOT / "videos/train"
        # Never let unrelated loose videos enter validation during a phone sync.
        with TemporaryDirectory() as temp:
            stage = Path(temp) / "train"
            stage.mkdir()
            for photo in folder.glob("phone_*.jpg"):
                shutil.copyfile(photo, stage / photo.name)
            ingest(stage.parent, dataset, 1)
        apply_reviews(folder, dataset)
        subprocess.run([sys.executable, "-B", "vision/auto_label.py", "--dataset", str(dataset)],
                       cwd=ROOT, check=True)
        print("Review with: python vision/annotate.py --dataset dataset/sources/shed")


if __name__ == "__main__":
    main()
