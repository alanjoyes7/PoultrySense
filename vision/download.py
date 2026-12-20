"""Restore pinned pretrained checkpoints on a new machine."""

from pathlib import Path
import hashlib
import requests

files = [
    (
        "poultry.pt",
        "https://huggingface.co/Williamsanderson/PoultryVision/resolve/345029f92876389af7c7da2aaef96df074a7531a/best.pt",
        "f68d3a009631b2d42f3d7cccd0dc315568b75a2c33b05a9443f599350ade329d",
    ),
    (
        "yolo11n.pt",
        "https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo11n.pt",
        "0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1",
    ),
]
Path("models").mkdir(exist_ok=True)
for name, url, digest in files:
    target = Path("models") / name
    if target.exists():
        data = target.read_bytes()
    else:
        response = requests.get(url, timeout=90)
        response.raise_for_status()
        data = response.content
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected checksum for {name}")
    if not target.exists():
        target.write_bytes(data)
    print("Verified", target)
