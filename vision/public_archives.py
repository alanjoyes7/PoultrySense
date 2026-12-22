"""Inspect public files, or explicitly resume interrupted downloads when no download is active."""

import argparse
import hashlib
from pathlib import Path

import requests

DATA = Path(__file__).resolve().parents[1] / "dataset/sources"


def files():
    for name, size, digest in [
        ("ChickenAct", 1974664090, "fa5962dfd9cf99df1b08df613891322c"),
        ("ChickenDet", 3974629604, "362a97f36a2b592e495d8175447e91e6"),
    ]:
        yield (
            DATA / "ChickenVerse" / (name + ".zip"),
            size,
            digest,
            f"https://zenodo.org/api/records/20672799/files/{name}.zip/content",
        )
    from vision.train_identity import DATA as IDDIR
    from vision.train_identity import FILES

    for name, size in [
        ("test-00000-of-00001.parquet", 356300758),
        ("train-00000-of-00003.parquet", 535208903),
        ("train-00001-of-00003.parquet", 489763581),
        ("train-00002-of-00003.parquet", 413019717),
    ]:
        yield (
            IDDIR / name,
            size,
            FILES[name],
            "https://huggingface.co/datasets/dariakern/Chicks4FreeID/resolve/5a98cf76d611088d9b1e25510d4ba98801ccff9d/chicken-re-id-all-visibility/"
            + name,
        )


def inspect(path, size, digest, url, resume):
    partial = path.with_suffix(".part")
    if not path.exists():
        offset = partial.stat().st_size if partial.exists() else 0
        print(path.name, f"{offset / size:.1%}", "incomplete", flush=True)
        if not resume:
            return
        path.parent.mkdir(exist_ok=True, parents=True)
        if offset < size:
            with requests.get(
                url,
                headers={"Range": f"bytes={offset}-", "Accept-Encoding": "identity"},
                stream=True,
                timeout=(15, 150),
            ) as resp:
                resp.raise_for_status()
                if (
                    resp.status_code != 206
                    or resp.headers.get("Content-Range")
                    != f"bytes {offset}-{size - 1}/{size}"
                ):
                    raise ValueError("Unexpected range")
                with partial.open("ab") as out:
                    if out.tell() != offset:
                        raise ValueError("Download already active")
                    for item in resp.iter_content(1024 * 1024):
                        out.write(item)
        if partial.stat().st_size != size:
            raise ValueError("File incomplete")
    src = path if path.exists() else partial
    with src.open("rb") as f:
        if (
            hashlib.file_digest(f, "sha256" if len(digest) == 64 else "md5").hexdigest()
            != digest
        ):
            raise ValueError(f"Source checksum mismatch on {src}")
    if src == partial:
        partial.replace(path)
    print(path.name, "verified", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Use only after any other transfers have stopped",
    )
    args = parser.parse_args()
    for spec in files():
        inspect(*spec, args.resume)
