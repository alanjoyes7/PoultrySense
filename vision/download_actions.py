"""Download only the action clips used by the local research experiments.

ChickenAct (CC BY-NC-SA 4.0) and Big Broiler (AGPL-3.0) stay in separate
directories. See GUIDE.md for attribution, class mapping and usage.
"""

import argparse
import hashlib
import io
import re
import time
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

DATA = Path(__file__).resolve().parents[1] / "dataset/sources"
SOURCES = {
    "chickenact": (
        "https://zenodo.org/api/records/20672799/files/ChickenAct.zip/content",
        1974664090,
        3200000,
        "605ad52a0a35f1977e2a0bc82be1c07d656a44a11d31b34519195ed1d7c71c68",
    ),
    "broiler": (
        "https://datasets.ilabt.imec.be/broilertracking/big-broiler_v1.zip",
        33304319904,
        131072,
        "d851aa3dfcd317706fd01cef61d29c258798f2c61b4b7071953f3175901bb077",
    ),
}


class Window(io.BytesIO):
    """Expose a byte range at its real ZIP offset, including for ZIP64."""

    def __init__(self, blob, start):
        super().__init__(blob)
        self.base = start

    def seek(self, offset, whence=0):
        super().seek(offset if whence else offset - self.base, whence)
        return self.tell()

    def tell(self):
        return super().tell() + self.base


def fetch(source, start, end):
    url, size, _, _ = SOURCES[source]
    data = bytearray()
    for attempt in range(6):
        pos = start + len(data)
        try:
            with requests.get(
                url,
                headers={
                    "Range": f"bytes={pos}-{end - 1}",
                    "Accept-Encoding": "identity",
                },
                timeout=(20, 90),
                stream=True,
            ) as r:
                r.raise_for_status()
                if (
                    r.status_code != 206
                    or r.headers.get("Content-Range") != f"bytes {pos}-{end - 1}/{size}"
                ):
                    raise ValueError(f"Unexpected range from {source}")
                for chunk in r.iter_content(128 * 1024):
                    data.extend(chunk)
                if len(data) == end - start:
                    return bytes(data)
        except requests.RequestException:
            if attempt == 5:
                raise
        time.sleep(2**attempt)
    raise OSError("Incomplete byte range")


def index(source):
    _, size, length, digest = SOURCES[source]
    path = DATA / source / "index.bin"
    path.parent.mkdir(exist_ok=True, parents=True)
    data = path.read_bytes() if path.exists() else fetch(source, size - length, size)
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"{source} release changed, review the archive before use")
    if not path.exists():
        path.write_bytes(data)
    with zipfile.ZipFile(Window(data, size - length)) as archive:
        return archive.infolist()


def pick(source, name, ids):
    if source == "chickenact":
        return bool(
            re.fullmatch(r"(standing|walking|litter_pecking)/F0[1-5]_\d+\.mp4", name)
        )
    match = re.fullmatch(
        r"big-broiler/(annotations|videos)/(\d{3})_[\d_]+\.(csv|mp4)", name
    )
    return bool(match and int(match[2]) in ids)


def download(source, ids, annotations_only):
    files = index(source)

    def path(info):
        return DATA / source / info.filename

    groups = []
    for i in files:
        if not pick(source, i.filename, ids) or (
            annotations_only and not i.filename.endswith(".csv")
        ):
            continue
        p = path(i)
        if (
            p.exists()
            and p.stat().st_size == i.file_size
            and zlib.crc32(p.read_bytes()) == i.CRC
        ):
            continue
        end = i.header_offset + i.compress_size + 256
        if (
            not groups
            or end - groups[-1][0].header_offset > 24_000_000
            or i.header_offset
            - groups[-1][-1].header_offset
            - groups[-1][-1].compress_size
            > 500_000
        ):
            groups.append([])
        groups[-1].append(i)

    def transfer(group):
        start = group[0].header_offset
        end = group[-1].header_offset + group[-1].compress_size + 256
        stream = Window(
            b"".join(
                fetch(source, pos, min(pos + 24_000_000, end))
                for pos in range(start, end, 24_000_000)
            ),
            start,
        )
        # ZipFile validates local names, decompressed sizes and member CRCs.
        _, size, length, _ = SOURCES[source]
        with zipfile.ZipFile(
            Window((DATA / source / "index.bin").read_bytes(), size - length)
        ) as z:
            original = z.fp
            z.fp = stream
            try:
                for info in group:
                    raw = z.read(info.filename)
                    p = path(info)
                    p.parent.mkdir(parents=True, exist_ok=True)
                    tmp = p.with_suffix(".part")
                    tmp.write_bytes(raw)
                    tmp.replace(p)
            finally:
                z.fp = original
        print(
            f"Verified {len(group)} files from {group[0].filename} ({(end - start) / 1e6:.1f} MB)",
            flush=True,
        )

    print(source, sum(map(len, groups)), "remaining files", flush=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(transfer, groups))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source", choices=SOURCES)
    ap.add_argument(
        "--ids", type=int, nargs="+", default=[50, 92, 94, 95, 99, 100, 101]
    )
    ap.add_argument("--annotations-only", action="store_true")
    args = ap.parse_args()
    if args.source == "chickenact" and args.annotations_only:
        ap.error(
            "ChickenAct labels are the directory names. Download the clips instead."
        )
    download(args.source, args.ids, args.annotations_only)
