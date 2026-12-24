"""Incrementally import videos and photos, propose boxes, review and export for Colab."""

import argparse
import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2
from export_shed import export
from extract import samples

VIDEO = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".webm"}
PHOTO = {".jpg", ".jpeg", ".png", ".webp"}
MEDIA = VIDEO | PHOTO
SPLITS = ("train", "val")
HERE = Path(__file__).resolve().parent


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def save_index(path, records):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf8")
    tmp.replace(path)


def images(root):
    for split in SPLITS:
        for p in sorted((root / "images" / split).glob("*")):
            if p.suffix.lower() in (".jpg", ".jpeg", ".png"):
                yield split, p, root / "labels" / split / (p.stem + ".txt")


def plan(videos, records):
    # Explicit assignments take priority over loose copies of the same file.
    seen = set(records)
    auto = sum(r.get("auto", False) for r in records.values())
    held_out = {
        digest(p)
        for p in (videos / "test").glob("*")
        if p.is_file() and p.suffix.lower() in MEDIA
    }
    if held_out.intersection(seen):
        print(
            "Warning: a test file was already imported. Choose a genuinely unseen test."
        )
    for folder in (*SPLITS, ""):
        for video in sorted((videos / folder).glob("*")):
            if not video.is_file() or video.suffix.lower() not in MEDIA:
                continue
            key = digest(video)
            if key in held_out or key in seen:
                print("Skip known or reserved:", video)
                continue
            seen.add(key)
            # Keep loose photos in training so bursts of the same animal
            # cannot silently straddle validation. Use val/ for independent sessions.
            if not folder and video.suffix.lower() in PHOTO:
                yield key, video, "train", False
                continue
            if not folder:
                auto += 1
            split = folder or ("val" if auto % 5 == 0 else "train")
            yield key, video, split, not folder


def media_frames(path, seconds):
    if path.suffix.lower() in PHOTO:
        frame = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if frame is None or not frame.size:
            raise ValueError(f"Cannot read photo: {path}")
        yield 0, frame
    else:
        yield from samples(path, seconds)


def ingest(videos, root, seconds, dry_run=False):
    index = root / "imports.json"
    records = json.loads(index.read_text(encoding="utf8")) if index.exists() else {}
    existing = list(images(root))
    if existing and not index.exists():
        raise ValueError(
            "Missing imports.json. Restore it with the dataset before importing."
        )
    if not videos.is_dir():
        raise ValueError(f"Missing input folder: {videos}")
    jobs = list(plan(videos, records))
    print(len(jobs), "new file(s)")
    for _, video, split, _ in jobs:
        print(video, "->", split)
    if dry_run or not jobs:
        return
    known = {digest(p) for _, p, _ in existing}
    for key, video, split, auto in jobs:
        dest = root / "images" / split
        dest.mkdir(parents=True, exist_ok=True)
        # Stage each recording before changing the dataset. A retry skips exact
        # frames already written if interrupted during the final moves.
        with tempfile.TemporaryDirectory(dir=root) as td:
            staged = {}
            for i, frame in media_frames(video, seconds):
                p = Path(td) / f"clip_{key[:16]}_{i:07d}.jpg"
                if not cv2.imwrite(str(p), frame):
                    raise OSError(p)
                checksum = digest(p)
                if checksum in known or checksum in staged:
                    continue
                target = dest / p.name
                if (
                    target.exists()
                    or (root / "labels" / split / (p.stem + ".txt")).exists()
                ):
                    raise ValueError(f"Existing data conflicts with {target}")
                staged[checksum] = p
            if digest(video) != key:
                raise ValueError(
                    f"Recording changed during import. Finish copying {video} first."
                )
            for p in staged.values():
                p.rename(dest / p.name)
            known.update(staged)
        records[key] = {
            "file": video.relative_to(videos).as_posix(),
            "split": split,
            "auto": auto,
            "seconds": seconds,
            "frames": len(staged),
        }
        save_index(index, records)
        print(video.name, "added", len(staged), "frames to", split, flush=True)


def run_tool(name, root, *args):
    subprocess.run(
        [sys.executable, "-B", str(HERE / name), "--dataset", str(root), *args],
        check=True,
    )


def publish(root, output):
    # Build and integrity-check beside the destination before replacing the last ZIP.
    with tempfile.TemporaryDirectory(dir=output.parent) as td:
        tmp = Path(td) / output.name
        export(root, tmp)
        tmp.replace(output)
    print("Ready:", output)


def draft(root, output):
    """Combine reviewed pairs with nonempty training predictions in a disposable copy."""
    added = skipped = 0
    with tempfile.TemporaryDirectory(dir=root) as td:
        copy = Path(td)
        if (root / "imports.json").exists():
            shutil.copyfile(root / "imports.json", copy / "imports.json")
        for split, image, label in images(root):
            target = copy / label.relative_to(root)
            target.parent.mkdir(parents=True, exist_ok=True)
            if label.exists():
                shutil.copyfile(label, target)
            else:
                proposal = root / "proposals" / split / (image.stem + ".json")
                boxes = json.loads(proposal.read_text()) if split == "train" else []
                if not boxes:
                    skipped += 1
                    continue
                target.write_text(
                    "".join(" ".join(map(str, b[:5])) + "\n" for b in boxes)
                )
                added += 1
            dest = copy / image.relative_to(root)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(image, dest)
            proposal = root / "proposals" / split / (image.stem + ".json")
            if proposal.exists():
                mapped = copy / proposal.relative_to(root)
                mapped.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(proposal, mapped)
        print("Unverified training images:", added, "omitted pending images:", skipped)
        if not added:
            raise ValueError(
                "No usable pending training predictions. No new draft created. Run review."
            )
        publish(copy, output)
    print("Experimental only. Missed objects and incorrect boxes can harm training.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--seconds", type=float, default=3, help="Interval for new recordings"
    )
    parser.add_argument(
        "--weights", type=Path, help="Trusted two-class model for new proposals"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run", action="store_true", help="Show planned assignments only"
    )
    mode.add_argument(
        "--prepare-only", action="store_true", help="Generate proposals and pause"
    )
    mode.add_argument(
        "--draft",
        action="store_true",
        help="Export experimental train predictions separately",
    )
    args = parser.parse_args()
    if not math.isfinite(args.seconds) or args.seconds <= 0:
        parser.error("Use a positive interval")
    if args.weights and not args.weights.is_file():
        parser.error("Missing checkpoint")
    root = Path("dataset/sources/shed")
    ingest(Path("videos"), root, args.seconds, args.dry_run)
    if args.dry_run:
        return
    missing = [label for _, _, label in images(root) if not label.exists()]
    print("Awaiting review:", len(missing), flush=True)
    if missing:
        for split in SPLITS:
            (root / "images" / split).mkdir(parents=True, exist_ok=True)
        extra = ["--weights", str(args.weights)] if args.weights else []
        run_tool("auto_label.py", root, *extra)
    if args.prepare_only:
        print("Run again without --prepare-only to review and export.")
        return
    if args.draft:
        (HERE.parent / ".local").mkdir(exist_ok=True)
        draft(root, HERE.parent / ".local/PoultrySense-Draft.zip")
        return
    if missing:
        run_tool("annotate.py", root)
    remaining = sum(not label.exists() for _, _, label in images(root))
    if remaining:
        print(
            remaining, "still pending. ZIP unchanged. Run this command again to resume."
        )
        return
    subprocess.run(
        [sys.executable, "-B", str(HERE / "prepare_t4.py"), "--refresh"],
        check=True,
        cwd=HERE.parent,
    )


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Update stopped: {error}")
