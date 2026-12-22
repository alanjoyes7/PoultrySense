"""Create a verified, private file backup. Never replaces an existing directory."""

import argparse
import hashlib
import json
import os
import shutil
import stat
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = {
    ".git",
    ".venv",
    ".edge",
    ".pio",
    ".local",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "node_modules",
}
INDEX = "PoultrySense-backup.json"


def files(root):
    def error(exc):
        raise exc

    for folder, dirs, names in os.walk(root, onerror=error):
        base = Path(folder)
        dirs[:] = [
            d for d in dirs if d not in SKIP and not (base == root and d == "data")
        ]
        for name in dirs + names:
            p = base / name
            if (
                p.is_symlink()
                or getattr(p.lstat(), "st_file_attributes", 0)
                & stat.FILE_ATTRIBUTE_REPARSE_POINT
            ):
                raise ValueError(f"Review linked file before backup: {p}")
        for name in names:
            p = base / name
            if (
                name.lower().startswith(".env")
                or name.lower() in ("farm_config.h", INDEX.lower())
                or p.suffix.lower()
                in (
                    ".pem",
                    ".key",
                    ".db",
                    ".sqlite",
                    ".sqlite3",
                    ".pfx",
                    ".p12",
                    ".log",
                    ".cache",
                    ".pyc",
                )
            ):
                continue
            yield p
    for name in ("active-model.json", "selected-detector.json", "previous-model.json"):
        p = root / ".local" / name
        if p.is_file() and p.resolve().is_relative_to(root):
            yield p


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify(dest, index):
    for name, expected in index.items():
        path = (dest / name).resolve(strict=True)
        if not path.is_relative_to(dest) or digest(path) != expected:
            raise ValueError("Verification failed for " + name)
    print("Verified", len(index), "files.")


def backup(root, dest):
    if dest.is_relative_to(root) or dest.exists():
        raise ValueError(
            "Choose a NEW folder outside the project, on your own private backup drive."
        )
    paths = list(files(root))
    if (
        sum(p.stat().st_size for p in paths)
        > shutil.disk_usage(next(p for p in dest.parents if p.exists())).free
    ):
        raise ValueError("Insufficient space. Choose another destination.")
    dest.mkdir(parents=True)
    index = {}
    for i, src in enumerate(paths):
        name = src.relative_to(root).as_posix()
        target = dest / name
        target.parent.mkdir(exist_ok=True, parents=True)
        index[name] = digest(src)
        shutil.copy2(src, target)
        if i % 1000 == 0:
            print(i, "of", len(paths), flush=True)
    verify(dest, index)
    (dest / INDEX).write_text(json.dumps(index, indent=2), encoding="utf8")
    print(
        "Backup complete. Keep this copy private. Known credential files, root data and installed environments are excluded."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    dest = args.destination.resolve()
    if args.verify:
        verify(dest, json.loads((dest / INDEX).read_text(encoding="utf8")))
    else:
        backup(ROOT, dest)
