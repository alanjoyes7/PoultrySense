"""Select CRC-checked ChickenDet training photos from different recordings."""

import collections
import json
import random
import struct
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from vision.chickenverse_sample import ROOT, SIZE, Window, fetch

SAMPLE_SIZE = 52


def training_entries(root):
    index = (root / "det.index").read_bytes()
    with zipfile.ZipFile(Window(index, SIZE - len(index))) as z:
        return [
            e
            for e in z.infolist()
            if e.filename.startswith("images/Train/") and not e.is_dir()
        ]


def verified_sample(root):
    """Refuse partial samples, accidental substitutions and non-training images."""
    entries = {Path(e.filename).name: e for e in training_entries(root)}
    paths = sorted((root / "farm_sample").glob("*"))
    if len(paths) != SAMPLE_SIZE:
        raise ValueError(
            "Run python -m vision.farm_sample to complete the training sample"
        )
    for path in paths:
        e = entries.get(path.name)
        if (
            e is None
            or path.stat().st_size != e.file_size
            or zlib.crc32(path.read_bytes()) != e.CRC
        ):
            raise ValueError(f"Unverified ChickenDet photo {path.name}")
    return paths


def main():
    dataset = json.loads((ROOT / "annotations/instances_Train.json").read_bytes())
    images = {Path(r["file_name"]).name: r for r in dataset["images"]}
    boxes = collections.defaultdict(list)
    for a in dataset["annotations"]:
        boxes[a["image_id"]].append(a["bbox"])
    entries = training_entries(ROOT)[24:]
    random.Random(423).shuffle(entries)
    selected = {}
    for e in entries:
        name = Path(e.filename).name
        im = images[name]
        b = boxes[im["id"]]
        if not 2 <= len(b) <= 10:
            continue
        area = sum(w * h for _, _, w, h in b) / (im["width"] * im["height"] * len(b))
        if area >= 0.022:
            selected.setdefault(name.rsplit("_", 1)[0], e)
    dest = ROOT / "farm_sample"
    dest.mkdir(exist_ok=True)

    def download(e):
        path = dest / Path(e.filename).name
        if path.exists() and zlib.crc32(path.read_bytes()) == e.CRC:
            return True
        start = e.header_offset
        end = start + 30 + len(e.filename.encode()) + e.file_size + 256
        try:
            for archive in (ROOT / "ChickenDet.zip", ROOT / "ChickenDet.part"):
                if archive.exists() and archive.stat().st_size >= end:
                    with archive.open("rb") as f:
                        f.seek(start)
                        packed = f.read(end - start)
                    break
            else:
                packed = fetch(start, end)
            n, m = struct.unpack_from("<HH", packed, 26)
            raw = packed[30 + n + m : 30 + n + m + e.file_size]
            if (
                e.compress_type
                or packed[:4] != b"PK\x03\x04"
                or zlib.crc32(raw) != e.CRC
            ):
                raise ValueError("CRC check failed")
            path.write_bytes(raw)
            print(path, flush=True)
            return True
        except (OSError, ValueError) as ex:
            print(path.name, str(ex)[:100], flush=True)
            return False

    print(len(selected), "recordings", flush=True)
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(download, list(selected.values())[:SAMPLE_SIZE]))
    print(len(verified_sample(ROOT)), "verified photos")


if __name__ == "__main__":
    main()
