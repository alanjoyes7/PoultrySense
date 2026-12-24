"""Temporary collaboration link. Only the isolated contribution app is tunneled."""

import asyncio
import re
import secrets
import shutil
import socket
import subprocess
import threading
from pathlib import Path

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse

from media_types import media_suffix

MAX_FILE = 80 * 1024**2
MAX_INBOX = 2 * 1024**3
INBOX = Path("data/inbox")
ARCHIVE = Path("dataset/sources/shed/reviewed.zip")
NOTEBOOK = Path("PoultrySense_Colab.ipynb")


def require_key(header, key):
    if not key or not secrets.compare_digest(
        header.encode(), ("Bearer " + key).encode()
    ):
        raise HTTPException(401, "Check your invitation code.")


def contribution_app(upload_key, training_key, inbox, archive):
    portal = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    portal.state.training_key = training_key
    lock = asyncio.Lock()

    @portal.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
        )
        return response

    @portal.get("/")
    def form():
        return FileResponse("static/contribute.html")

    @portal.get("/contribute.js")
    def script():
        return FileResponse("static/contribute.js")

    @portal.get("/style.css")
    def style():
        return FileResponse("static/style.css")

    @portal.get("/static/{asset:path}")
    def appearance(asset: str):
        # Keep the standalone contribution server limited to public design assets.
        if asset not in {
            "theme.css", "theme.js", "tides.svg",
            "fonts/inter.woff2", "fonts/jetbrains-mono.woff2",
        }:
            raise HTTPException(404)
        return FileResponse(Path("static") / asset)

    @portal.get("/training/{item}")
    def download(item: str, authorization: str = Header("")):
        require_key(authorization, portal.state.training_key)
        file = {"dataset": archive, "notebook": NOTEBOOK}.get(item)
        if not file or not file.is_file():
            raise HTTPException(404, "File unavailable.")
        return FileResponse(
            file, filename=file.name, media_type="application/octet-stream"
        )

    @portal.post("/upload")
    async def upload(request: Request, authorization: str = Header("")):
        require_key(authorization, upload_key)
        raw = request.headers.get("content-length", "")
        if not raw.isdecimal() or len(raw) > 10 or not 16 <= int(raw) <= MAX_FILE:
            raise HTTPException(413, "Use a photo or video up to 80 MiB.")
        size = int(raw)
        if lock.locked():
            raise HTTPException(429, "A friend is uploading. Try again in a moment.")
        async with lock:
            inbox.mkdir(parents=True, exist_ok=True)
            if (
                sum(f.stat().st_size for f in inbox.glob("*")) + size > MAX_INBOX
                or shutil.disk_usage(inbox).free < size + 1024**3
            ):
                raise HTTPException(507, "Inbox full. Ask the owner to make room.")
            tmp = inbox / (secrets.token_hex(16) + ".part")
            received = 0
            prefix = b""
            try:
                with tmp.open("xb") as out:
                    async with asyncio.timeout(240):
                        async for chunk in request.stream():
                            received += len(chunk)
                            if received > size:
                                raise HTTPException(413, "Invalid upload length.")
                            if len(prefix) < 16:
                                prefix += chunk[: 16 - len(prefix)]
                            out.write(chunk)
                ext = media_suffix(prefix)
                if received != size or not ext:
                    raise HTTPException(415, "Choose JPG, PNG, WebP, MP4 or MOV.")
                tmp.replace(tmp.with_suffix(ext))
            except TimeoutError:
                raise HTTPException(
                    408, "Upload timed out. Try a shorter video."
                ) from None
            finally:
                tmp.unlink(missing_ok=True)
        return {"ok": True}

    return portal


class Sharing:
    def __init__(self):
        self.lock = threading.RLock()
        self.process = self.server = self.thread = None
        self.url = self.training_key = self.upload_key = None

    def start(self):
        with self.lock:
            if self.process and self.process.poll() is None:
                return
            self.stop()
            binary = shutil.which("cloudflared") or str(
                Path(".local/cloudflared.exe").resolve()
            )
            if not Path(binary).is_file():
                raise HTTPException(503, "Install cloudflared first. See README.")
            self.upload_key = secrets.token_urlsafe(20)
            self.training_key = None
            self.portal = contribution_app(self.upload_key, None, INBOX, ARCHIVE)
            # Bind before starting the tunnel. Never forward to the farm's port.
            sock = socket.socket()
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            sock.listen(16)
            self.server = uvicorn.Server(
                uvicorn.Config(
                    self.portal,
                    log_level="error",
                    access_log=False,
                    timeout_graceful_shutdown=2,
                    limit_concurrency=20,
                )
            )
            self.thread = threading.Thread(
                target=self.server.run, kwargs={"sockets": [sock]}, daemon=True
            )
            self.thread.start()
            try:
                process = subprocess.Popen(
                    [
                        binary,
                        "tunnel",
                        "--no-autoupdate",
                        "--protocol",
                        "http2",
                        "--url",
                        f"http://127.0.0.1:{port}",
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    errors="replace",
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except OSError:
                self.stop()
                raise HTTPException(503, "Could not launch cloudflared.") from None
            self.process = process
            threading.Thread(target=self.read_url, args=(process,), daemon=True).start()

    def read_url(self, process):
        for line in process.stdout:
            match = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com\b", line)
            if match:
                with self.lock:
                    if self.process is process:
                        self.url = match[0]

    def stop(self):
        with self.lock:
            if self.process and self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
            if self.server:
                self.server.should_exit = True
                self.thread.join(timeout=4)
            self.process = self.server = self.thread = None
            self.url = self.upload_key = self.training_key = None

    def status(self):
        with self.lock:
            active = self.process is not None and self.process.poll() is None
            return {
                "active": active,
                "failed": self.process is not None and not active,
                "url": self.url if active else None,
                "upload": self.upload_key if active else None,
                "training": self.training_key if active else None,
                "inbox": sorted(p.name for p in INBOX.glob("*") if valid_clip(p.name)),
            }


def valid_clip(name):
    return re.fullmatch(r"[a-f0-9]{32}\.(mp4|mov|jpg|png|webp)", name)


def install_sharing(app, admin):
    sharing = Sharing()
    app.state.sharing = sharing
    auth = [Depends(admin)]

    @app.get("/api/sharing", dependencies=auth)
    def status():
        return sharing.status()

    @app.post("/api/sharing/{action}", dependencies=auth)
    def control(action: str):
        if action == "start":
            sharing.start()
        elif action == "stop":
            sharing.stop()
        elif action in ("enable", "disable"):
            with sharing.lock:
                if not sharing.status()["active"]:
                    raise HTTPException(409, "Start sharing first.")
                if action == "enable" and not ARCHIVE.is_file():
                    raise HTTPException(409, "Export a reviewed dataset first.")
                sharing.training_key = (
                    secrets.token_urlsafe(20) if action == "enable" else None
                )
                sharing.portal.state.training_key = sharing.training_key
        else:
            raise HTTPException(404)
        return sharing.status()

    @app.post("/api/inbox/{name}", dependencies=auth)
    def accept(name: str):
        if not valid_clip(name) or not (INBOX / name).is_file():
            raise HTTPException(404, "Contribution unavailable.")
        dest = Path("videos") / name
        dest.parent.mkdir(exist_ok=True)
        if dest.exists():
            raise HTTPException(409, "Clip already accepted.")
        (INBOX / name).rename(dest)
        return sharing.status()
