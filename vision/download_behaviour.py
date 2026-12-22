"""Download just the six clean 400-frame clips and their NESTLER labels (CC BY 4.0).

RINISOFT and NESTLER Horizon Project, https://doi.org/10.5281/zenodo.20924893
"""

import struct
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1] / "dataset/sources" / "nestler"
URL = "https://zenodo.org/api/records/20924893/files/poultry_behaviour_dataset.zip/content"
# Offsets, compressed lengths and CRC32 from the central directory of the
# immutable release e640d9874bdaff40bc729330e4cda8c1. Avoid 900 MB of unused footage.
MEMBERS = {
    4: ((20333908, 2859972, 547426619), (284833032, 52890320, 732216558)),
    7: ((356262020, 1803700, 3779428704), (618706474, 53012540, 2584816593)),
    8: ((714431742, 361808, 203444641), (976560122, 45068135, 3235542694)),
    9: ((1028018346, 836522, 2982388175), (1033723321, 26164515, 1024322353)),
    10: ((1070242888, 1333366, 4275175068), (1082791666, 38842699, 4252827413)),
    11: ((1132463056, 1744488, 2445655100), (1144700069, 37584078, 2304203999)),
}


def fetch(item):
    name, (start, size, expected) = item
    target = ROOT / name
    if target.exists() and zlib.crc32(target.read_bytes()) == expected:
        return
    part = target.with_suffix(".partial")
    with requests.Session() as session:
        for attempt in range(6):
            offset = part.stat().st_size if part.exists() else 0
            try:
                if offset < size + 256:
                    end = start + size + 255
                    first = start + offset
                    with session.get(
                        URL,
                        headers={"Range": f"bytes={first}-{end}"},
                        timeout=(20, 90),
                        stream=True,
                    ) as response:
                        response.raise_for_status()
                        if response.status_code != 206 or not response.headers.get(
                            "Content-Range", ""
                        ).startswith(f"bytes {first}-{end}/"):
                            raise ValueError("Expected a partial ZIP response")
                        with part.open("ab") as out:
                            for chunk in response.iter_content(131072):
                                out.write(chunk)
                compressed = part.read_bytes()
                header = struct.unpack("<4s5H3L2H", compressed[:30])
                offset = 30 + header[-1] + header[-2]
                if (
                    header[0] != b"PK\x03\x04"
                    or header[3] != 8
                    or not compressed[30 : 30 + header[-2]].endswith(name.encode())
                ):
                    raise ValueError("Incorrect ZIP member")
                data = zlib.decompress(compressed[offset : offset + size], -15)
                if zlib.crc32(data) != expected:
                    raise ValueError("Incorrect member checksum")
                target.write_bytes(data)
                part.unlink()
                print("Verified", name, len(data), flush=True)
                return
            except (ValueError, zlib.error, requests.RequestException) as exc:
                if isinstance(exc, (ValueError, zlib.error)):
                    part.unlink(missing_ok=True)
                print(name, str(exc)[:140], flush=True)
                if attempt == 5:
                    raise
                time.sleep(5 * (attempt + 1))


if __name__ == "__main__":
    ROOT.mkdir(parents=True, exist_ok=True)
    items = [(f"annotations_{n:06d}.json", MEMBERS[n][0]) for n in MEMBERS]
    items += [
        (f"job_{n:06d}_400frames.mp4", MEMBERS[n][1]) for n in (9, 4, 10, 7, 8, 11)
    ]
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(fetch, items))
