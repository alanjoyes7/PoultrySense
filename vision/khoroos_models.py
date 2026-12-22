"""Fetch pinned pretrained Khoroos exports for non-commercial experiments only."""

import hashlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

REVISIONS = {
    "dfine_n": ("detector_dfine_n", "a7dc681f05f592cebbc15d59ec0475ca4b72113a"),
    "dfine_l": ("detector_dfine_l", "c595702f7ba7efa7d4750d8aa5fd169841764eed"),
    "videomae": ("action_videomae_small", "8b030618b6045ffb00baf4dad4a40272e747e71f"),
}


def fetch(name, root=Path(".local/khoroos-models")):
    model, revision = REVISIONS[name]
    repo = f"amirivojdan/khoroos_{model}"
    directory = root / name
    paths = ["config.json", "onnx/model.onnx", "README.md"]
    paths.append(
        "video_preprocessor_config.json" if name == "videomae" else "export.json"
    )
    directory.mkdir(parents=True, exist_ok=True)
    if (
        all((directory / p).is_file() for p in paths)
        and (directory / "verified.txt").exists()
    ):
        digest = (directory / "verified.txt").read_text().split()
        with (directory / "onnx/model.onnx").open("rb") as f:
            if digest == [revision, hashlib.file_digest(f, "sha256").hexdigest()]:
                return directory
    meta = requests.get(
        f"https://huggingface.co/api/models/{repo}/revision/{revision}?blobs=true",
        timeout=45,
    )
    meta.raise_for_status()
    files = {r["rfilename"]: r for r in meta.json()["siblings"]}
    for p in paths:
        record = files[p]
        dst = directory / p
        dst.parent.mkdir(exist_ok=True, parents=True)
        url = f"https://huggingface.co/{repo}/resolve/{revision}/{p}"
        for attempt in range(3):
            try:
                resp = requests.get(url, timeout=(15, 120))
                resp.raise_for_status()
                raw = resp.content
                if len(raw) != record["size"]:
                    raise ValueError("Size mismatch")
                if "lfs" in record:
                    valid = hashlib.sha256(raw).hexdigest() == record["lfs"]["sha256"]
                else:
                    valid = (
                        hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
                        == record["blobId"]
                    )
                if not valid:
                    raise ValueError("Digest mismatch")
                dst.write_bytes(raw)
                print(name, p, len(raw), flush=True)
                break
            except (requests.RequestException, ValueError) as exc:
                if attempt == 2:
                    raise RuntimeError(
                        f"Could not verify {repo} {p} ({type(exc).__name__})"
                    ) from None
    (directory / "verified.txt").write_text(
        revision + " " + files["onnx/model.onnx"]["lfs"]["sha256"]
    )
    return directory


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(fetch, REVISIONS))
