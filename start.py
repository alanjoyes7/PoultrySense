"""Local launcher. Only binds to loopback."""

import argparse
import os
import secrets
from pathlib import Path


def keys():
    file = Path(".env")
    if not file.exists():
        with file.open("x", encoding="ascii") as out:
            for name in ["ADMIN_TOKEN", "DEVICE_TOKEN"]:
                out.write(f"{name}={secrets.token_hex(32)}\n")
        file.chmod(0o600)
        print("Created .env. Keep this file private.", flush=True)
    for line in file.read_text(encoding="utf-8-sig").splitlines():
        name, _, token = line.partition("=")
        if name in ("ADMIN_TOKEN", "DEVICE_TOKEN", "MONGODB_URI"):
            os.environ.setdefault(name, token.strip())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--camera", action="store_true", help="Enable local dashboard webcam controls"
    )
    parser.add_argument("--keys-only", action="store_true")
    parser.add_argument(
        "--weights",
        type=Path,
        help="Trusted local two-class YOLO .pt file for --camera",
    )
    parser.add_argument("--port", type=int)
    args = parser.parse_args()
    if args.weights and (
        not args.camera
        or args.weights.suffix.lower() != ".pt"
        or not args.weights.is_file()
    ):
        parser.error("--weights requires --camera and an existing .pt file")
    if args.keys_only:
        keys()
    else:
        keys()
        import uvicorn
        from app import app, admin, Event, add_event

        from sharing import install_sharing

        if not os.getenv("MONGODB_URI"):
            install_sharing(app, admin)
        if args.camera:
            from vision.live import install

            install(app, admin, Event, add_event, weights=args.weights)

        uvicorn.run(
            app,
            host="127.0.0.1",
            port=args.port or 8000,
            access_log=not args.camera,
        )
