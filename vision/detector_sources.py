"""Download selected public images and annotations for local research only."""

import argparse
import hashlib
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

import requests

DATA = Path(__file__).resolve().parents[1] / "dataset/sources" / "detection"
SETS = {
    "quail_egg": (
        "jan-martens0124/quail_egg",
        "f292e304fad6909c226712091f52099907c9d1c3",
    ),
    "eggs": ("industoai/Egg-Detection", "6d333c5b087fd091c6089300f2e531ad3f37a16f"),
    "cage": ("Fish916/CageAwareEggDataset", "0f22b859e6a73fa129f2e6c0896e04a4b334f123"),
}
ARCHIVES = {
    "chicken-detection.zip": (
        "https://www.kaggle.com/api/v1/datasets/download/hayriyigit/chicken-detection",
        "e4ae17d682fd0a51cb22c66ba52f4fe06ee6efca6763e099397c367184bfd7e3",
    ),
    "chicken-nests-eggs-and-hens.zip": (
        "https://www.kaggle.com/api/v1/datasets/download/laaaliiiii/chicken-nests-eggs-and-hens",
        "8d6f382f61b3e8f8242d47eab8e6099804319bbb2f4cf32c967a77cd97cf25c3",
    ),
    "PennFudanPed.zip": (
        "https://www.cis.upenn.edu/~jshi/ped_html/PennFudanPed.zip",
        "9095a9613c95586f1c7f2a327d454833d16e0f5e17e5f83d35027ffd315b48e2",
    ),
    "faces.zip": (
        "https://www.cl.cam.ac.uk/Research/DTG/attarchive/pub/data/att_faces.zip",
        "509d763bd2276aa054d260d7f1000e8be212738134f2f83d8ff13bc2adf1c8ec",
    ),
}
local = threading.local()


def archives():
    DATA.mkdir(parents=True, exist_ok=True)
    for filename, (url, digest) in ARCHIVES.items():
        path = DATA / filename
        if path.exists():
            with path.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() == digest:
                    print("Verified", filename)
                    continue
            raise ValueError("Unexpected file at " + str(path))
        tmp = path.with_suffix(".part")
        with requests.get(url, stream=True, timeout=(15, 90)) as res:
            res.raise_for_status()
            h = hashlib.sha256()
            with tmp.open("wb") as f:
                for block in res.iter_content(512 * 1024):
                    f.write(block)
                    h.update(block)
        if h.hexdigest() != digest:
            raise ValueError("Archive changed: " + filename)
        tmp.replace(path)
        print("Downloaded", filename)


def download(name):
    repo, revision = SETS[name]
    res = requests.get(
        "https://huggingface.co/api/datasets/"
        + repo
        + "/revision/"
        + revision
        + "?blobs=true",
        timeout=45,
    )
    res.raise_for_status()
    files = res.json()["siblings"]
    chosen = []
    for row in files:
        p = row["rfilename"]
        if not re.fullmatch(r"[\w .()/\-]+", p) or ".." in p or p.startswith("/"):
            continue
        if name == "cage":
            if p not in (
                "README.md",
                "labels.zip",
                "metadata.zip",
                "splits.zip",
                "CageAwareEggDataset_v1.0_images_part01.zip",
            ):
                continue
        elif not p.endswith((".jpg", ".txt", ".png", ".yaml", "README.md", "LICENSE")):
            continue
        chosen.append(row)
    print(
        name,
        len(chosen),
        "files",
        sum(row["size"] for row in chosen) // 10**6,
        "MB",
        flush=True,
    )

    def get(row):
        if not hasattr(local, "session"):
            local.session = requests.Session()
        p = row["rfilename"]
        dst = DATA / name / p

        def correct(data):
            if len(data) != row["size"]:
                return False
            if "lfs" in row:
                return hashlib.sha256(data).hexdigest() == row["lfs"]["sha256"]
            return (
                hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
                == row["blobId"]
            )

        if dst.is_file() and correct(dst.read_bytes()):
            return
        url = f"https://huggingface.co/datasets/{repo}/resolve/{revision}/" + quote(p)
        for n in range(5):
            try:
                r = local.session.get(url, timeout=(10, 85))
                if r.status_code == 200 and correct(r.content):
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(r.content)
                    return
            except requests.RequestException:
                pass
            time.sleep(2**n)
        raise RuntimeError("Could not verify " + p)

    with ThreadPoolExecutor(6) as pool:
        for n, _ in enumerate(pool.map(get, chosen), 1):
            if n % 100 == 0:
                print(name, n, flush=True)
    print(name, "verified", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset", choices=[*SETS, "all", "archives"])
    name = p.parse_args().dataset
    if name in ("all", "archives"):
        archives()
    if name == "all":
        for subset in ("eggs", "quail_egg"):
            download(subset)
    elif name != "archives":
        download(name)
