"""Move owner-selected stills to the training split, then propose labels."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile

import requests

ROOT = Path(__file__).resolve().parents[1]


def pull(call, folder):
    records = call("GET").json()
    for item in records:
        key, reason = item["id"], item["reason"]
        if not re.fullmatch("[0-9a-f]{64}", key) or reason not in ("missed", "wrong", "auto"):
            raise ValueError("Unexpected sample metadata")
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"phone_{reason}_{key}.jpg"
        if not target.exists():
            photo = call("GET", "/" + key).content
            if hashlib.sha256(photo).hexdigest() != key:
                raise ValueError("Download mismatch. Remote copy retained.")
            with NamedTemporaryFile(dir=folder, delete=False) as tmp:
                tmp.write(photo)
                tmp.flush()
                os.fsync(tmp.fileno())
            Path(tmp.name).replace(target)
        if hashlib.sha256(target.read_bytes()).hexdigest() != key:
            raise ValueError(f"Check {target}. Remote copy retained.")
        call("DELETE", "/" + key)
    return len(records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true", help="Use localhost port 8000")
    args = parser.parse_args()
    base = "http://127.0.0.1:8000" if args.local else "https://poultrysense.onrender.com"
    token = os.getenv("ADMIN_TOKEN")
    if not token and (ROOT / ".env").exists():
        for line in (ROOT / ".env").read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "ADMIN_TOKEN":
                token = value.strip().strip(chr(34)).strip("'")
    if not token:
        sys.exit("Set ADMIN_TOKEN in the private project .env first.")
    with requests.Session() as session:
        session.trust_env = False
        session.headers["Authorization"] = "Bearer " + token

        def call(method, suffix=""):
            result = session.request(method, base + "/api/samples" + suffix,
                                     allow_redirects=False, timeout=90)
            if result.status_code != 200:
                sys.exit(f"Sample sync stopped (HTTP {result.status_code}). Retry after checking sign-in and server.")
            return result

        count = pull(call, ROOT / "videos/train")
    print("Verified photos moved to videos/train:", count, flush=True)
    if count or any((ROOT / "videos/train").glob("phone_*.jpg")):
        subprocess.run([sys.executable, "-B", "vision/update_dataset.py", "--prepare-only"],
                       cwd=ROOT, check=True)
        print("Review with: python vision/annotate.py --dataset dataset/sources/shed")


if __name__ == "__main__":
    main()
