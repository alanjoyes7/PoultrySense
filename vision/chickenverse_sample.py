"""Download only official ChickenDet Train annotations and a sample of training images."""

import concurrent.futures as cf
import itertools
import struct
import zipfile
import zlib
from pathlib import Path

import requests

from vision.download_actions import Window

ROOT = Path("dataset/sources/ChickenVerse")
URL = "https://zenodo.org/api/records/20672799/files/ChickenDet.zip/content"
SIZE = 3974629604


def fetch(start, stop):
    for attempt in range(3):
        try:
            with requests.get(
                URL,
                headers={"Range": f"bytes={start}-{stop - 1}"},
                timeout=90,
                stream=True,
            ) as r:
                if (
                    r.status_code != 206
                    or r.headers["Content-Range"] != f"bytes {start}-{stop - 1}/{SIZE}"
                ):
                    raise ValueError("Wrong byte range")
                data = r.content
                if len(data) != stop - start:
                    raise ValueError("Incomplete range")
                return data
        except Exception:
            if attempt == 2:
                raise


def main():
    ROOT.mkdir(exist_ok=True, parents=True)
    index = ROOT / "det.index"
    if not index.exists():
        index.write_bytes(fetch(SIZE - 1200000, SIZE))
    with zipfile.ZipFile(Window(index.read_bytes(), SIZE - 1200000)) as z:
        entries = z.infolist()
        images = [e for e in entries if e.filename.startswith("images/Train/")][:24]
        targets = [z.getinfo("annotations/instances_Train.json")] + images
        offsets = {
            a.header_offset: b.header_offset for a, b in itertools.pairwise(entries)
        }
        with cf.ThreadPoolExecutor(8) as pool:

            def part(pair):
                a, b = pair
                p = ROOT / f"range-{a}.bin"
                if not p.exists() or p.stat().st_size != b - a:
                    p.write_bytes(fetch(a, b))
                return p

            for entry in targets:
                dest = ROOT / entry.filename
                if dest.exists() and zlib.crc32(dest.read_bytes()) == entry.CRC:
                    continue
                start = entry.header_offset
                end = offsets[start]
                regions = [
                    (a, min(a + 5_000_000, end)) for a in range(start, end, 5_000_000)
                ]
                pieces = list(pool.map(part, regions))
                packed = b"".join(p.read_bytes() for p in pieces)
                n, m = struct.unpack_from("<HH", packed, 26)
                if entry.compress_type != 0 or packed[:4] != b"PK\x03\x04":
                    raise ValueError("Unexpected archive layout")
                raw = packed[30 + n + m : 30 + n + m + entry.file_size]
                if zlib.crc32(raw) != entry.CRC:
                    raise ValueError("CRC failed")
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(raw)
                for p in pieces:
                    p.unlink()
                print(dest, flush=True)


if __name__ == "__main__":
    main()
