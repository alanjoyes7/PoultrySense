"""Private, bounded review inbox for one farm, shared by SQLite and Atlas."""
from hashlib import sha256
from io import BytesIO
from threading import Lock
from typing import Literal

from fastapi import Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from PIL import Image, ImageOps

LIMIT = 80
SIZE = 400 * 1024


def clean(raw):
    out = BytesIO()
    try:
        with Image.open(BytesIO(raw), formats=["JPEG"]) as photo:
            if max(photo.size) > 1280 or min(photo.size) < 32:
                raise ValueError
            image = ImageOps.exif_transpose(photo).convert("RGB")
            image.info.clear()
            image.save(out, "JPEG", quality=92)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise HTTPException(422, "Expected a small camera JPEG")
    if out.tell() > SIZE:
        raise HTTPException(413, "Photo too large")
    return out.getvalue()


def install(app, admin, mongo, connect):
    auth = [Depends(admin)]
    lock = Lock()  # one uvicorn worker
    collection = mongo.db.camera_samples if mongo is not None else None

    def table(db):
        db.execute("CREATE TABLE IF NOT EXISTS camera_samples "
                   "(id TEXT PRIMARY KEY, reason TEXT, photo BLOB)")

    @app.get("/api/samples", dependencies=auth)
    def listing():
        if collection is not None:
            return [{"id": x["_id"], "reason": x["reason"]}
                    for x in collection.find({}, {"reason": 1})]
        with connect() as db:
            table(db)
            return [dict(x) for x in db.execute("SELECT id,reason FROM camera_samples")]

    def save(raw, reason):
        with lock:
            photo = clean(raw)
            key = sha256(photo).hexdigest()
            items = listing()
            if any(x["id"] == key for x in items):
                return {"count": len(items), "duplicate": True}
            if len(items) >= LIMIT:
                raise HTTPException(409, "Pull samples to your computer first")
            if collection is not None:
                collection.insert_one({"_id": key, "reason": reason, "photo": photo})
            else:
                with connect() as db:
                    db.execute("INSERT INTO camera_samples VALUES (?,?,?)", (key, reason, photo))
            return {"count": len(items) + 1, "duplicate": False}

    @app.post("/api/samples", dependencies=auth)
    async def upload(request: Request, reason: Literal["auto", "missed", "wrong"]):
        if request.headers.get("content-type") != "image/jpeg":
            raise HTTPException(415)
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > SIZE:
                raise HTTPException(413)
            raw.extend(chunk)
        return await run_in_threadpool(save, raw, reason)

    @app.get("/api/samples/{key}", dependencies=auth)
    def download(key: str):
        if collection is not None:
            item = collection.find_one({"_id": key})
        else:
            with connect() as db:
                table(db)
                item = db.execute("SELECT photo FROM camera_samples WHERE id=?", (key,)).fetchone()
        if not item:
            raise HTTPException(404)
        return Response(bytes(item["photo"]), media_type="image/jpeg")

    @app.delete("/api/samples/{key}", dependencies=auth)
    def remove(key: str):
        with lock:
            if collection is not None:
                collection.delete_one({"_id": key})
            else:
                with connect() as db:
                    table(db)
                    db.execute("DELETE FROM camera_samples WHERE id=?", (key,))
        return {"ok": True}
