"""Cloud sharing with private MongoDB GridFS files. No tunnel or public file listing."""

import asyncio
import os
import secrets
import tempfile
import threading
from pathlib import Path

import gridfs
from bson import ObjectId
from fastapi import Depends, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, StreamingResponse

from media_types import UPLOAD_TYPES, media_suffix

MIB = 1024**2
MAX_VIDEO = 24 * MIB
MAX_ARCHIVE = 48 * MIB
MEDIA_LIMIT = 200 * MIB


def install(app, admin, farm):
    db = farm.db
    bucket = gridfs.GridFS(db, collection="media")
    auth = [Depends(admin)]
    guard = threading.Lock()
    queue = asyncio.Lock()

    def status():
        return db.settings.find_one({"_id": "sharing"}) or {}

    def require(role, header):
        key = status().get(role)
        if not key or not secrets.compare_digest(
            header.encode(), ("Bearer " + key).encode()
        ):
            raise HTTPException(401, "Check your invitation code.")

    def current():
        record = status()
        files = list(
            db["media.files"].find({}, {"length": 1, "filename": 1}).sort("_id", -1)
        )
        return dict(
            cloud=True,
            active=bool(record.get("upload")),
            url="/contribute",
            upload=record.get("upload"),
            training=record.get("training"),
            archive=any(f["filename"] == "dataset.zip" for f in files),
            used=sum(f["length"] for f in files),
            inbox=[
                str(f["_id"]) + Path(f["filename"]).suffix
                for f in files
                if f["filename"] != "dataset.zip"
            ],
        )

    @app.get("/api/sharing", dependencies=auth)
    def sharing():
        return current()

    @app.post("/api/sharing/{action}", dependencies=auth)
    def change(action: str):
        with guard:
            state = status()
            if action == "start":
                if not state.get("upload"):
                    state["upload"] = secrets.token_urlsafe(24)
            elif action == "stop":
                state = {"upload": None, "training": None}
            elif action == "enable":
                if not state.get("upload") or not bucket.exists(filename="dataset.zip"):
                    raise HTTPException(
                        409, "Start sharing and publish a reviewed ZIP first."
                    )
                state["training"] = secrets.token_urlsafe(24)
            elif action == "disable":
                state["training"] = None
            else:
                raise HTTPException(404)
            db.settings.replace_one({"_id": "sharing"}, state, upsert=True)
            return current()

    @app.get("/style.css")
    def style():
        return FileResponse("static/style.css")

    @app.get("/contribute.js")
    def script():
        return FileResponse("static/contribute.js")

    @app.get("/contribute")
    def home():
        return FileResponse("static/contribute.html")

    def save(file, size, archive, header):
        with guard:
            if not archive:
                require("upload", header)
            if current()["used"] + size > MEDIA_LIMIT:
                raise HTTPException(
                    507,
                    "Cloud file space is full. Ask the owner to archive older clips.",
                )
            head = file.read(16)
            file.seek(0)
            if archive:
                if not head.startswith(b"PK\x03\x04"):
                    raise HTTPException(415, "Choose the reviewed training ZIP.")
                name = "dataset.zip"
            else:
                extension = media_suffix(head)
                if not extension:
                    raise HTTPException(415, "Choose JPG, PNG, WebP, MP4 or MOV.")
                name = "clip" + extension
            new_id = bucket.put(file, filename=name, chunk_size=512 * 1024)
            if archive:
                for previous in db["media.files"].find(
                    {"filename": name, "_id": {"$ne": new_id}}, {"_id": 1}
                ):
                    bucket.delete(previous["_id"])
            return {"ok": True}

    async def receive(request, archive, header):
        limit = MAX_ARCHIVE if archive else MAX_VIDEO
        raw = request.headers.get("content-length", "")
        if not raw.isdecimal() or len(raw) > 10 or not 16 <= int(raw) <= limit:
            raise HTTPException(413, f"Choose a file up to {limit // MIB} MiB.")
        if queue.locked():
            raise HTTPException(429, "An upload is in progress. Try again shortly.")
        async with queue:
            with tempfile.TemporaryFile() as f:
                try:
                    async with asyncio.timeout(180):
                        async for piece in request.stream():
                            if f.tell() + len(piece) > int(raw):
                                raise HTTPException(413, "Upload too large.")
                            f.write(piece)
                except TimeoutError:
                    raise HTTPException(408, "Upload timed out.") from None
                if f.tell() != int(raw):
                    raise HTTPException(400, "Incomplete file.")
                f.seek(0)
                return await run_in_threadpool(save, f, int(raw), archive, header)

    @app.post("/upload")
    async def upload(request: Request, authorization: str = Header("")):
        await run_in_threadpool(require, "upload", authorization)
        return await receive(request, False, authorization)

    @app.post("/api/dataset", dependencies=auth)
    async def publish(request: Request):
        return await receive(request, True, None)

    def stream(file, name):
        def chunks():
            with file:
                while block := file.read(512 * 1024):
                    yield block

        return StreamingResponse(
            chunks(),
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f'attachment; filename="{name}"',
                "Content-Length": str(file.length),
            },
        )

    @app.get("/training/{item}")
    def training(item: str, authorization: str = Header("")):
        require("training", authorization)
        if item == "notebook":
            return FileResponse(
                "PoultrySense_Colab.ipynb", filename="PoultrySense_Colab.ipynb"
            )
        if item == "dataset":
            try:
                return stream(
                    bucket.get_last_version(filename="dataset.zip"),
                    "PoultrySense-Shed.zip",
                )
            except gridfs.NoFile:
                pass
        raise HTTPException(404)

    def clip(name):
        identifier, extension = os.path.splitext(name)
        if extension in UPLOAD_TYPES and ObjectId.is_valid(identifier):
            row = db["media.files"].find_one(
                {"_id": ObjectId(identifier), "filename": "clip" + extension}
            )
            if row:
                return row["_id"]
        raise HTTPException(404)

    @app.get("/api/inbox/{name}", dependencies=auth)
    def fetch(name: str):
        return stream(bucket.get(clip(name)), name)

    @app.delete("/api/inbox/{name}", dependencies=auth)
    def remove(name: str):
        with guard:
            bucket.delete(clip(name))
        return current()
