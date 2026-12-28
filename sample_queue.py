"""Private, bounded review inbox for one farm, shared by SQLite and Atlas."""
import json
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


def parse_labels(raw):
    if raw is None:
        return None
    try:
        boxes = json.loads(raw) if len(raw) <= 4096 else None
        if not isinstance(boxes, list) or len(boxes) > 100:
            raise ValueError
        for box in boxes:
            if not isinstance(box, list) or len(box) != 5 or any(type(n) is not int for n in box):
                raise ValueError
            label, x, y, right, bottom = box
            if label not in (0, 1) or not (0 <= x < right <= 10000 and 0 <= y < bottom <= 10000):
                raise ValueError
    except (ValueError, RecursionError):
        raise HTTPException(422, "Invalid reviewed boxes")
    return boxes


def install(app, admin, mongo, connect):
    auth = [Depends(admin)]
    lock = Lock()  # one uvicorn worker
    collection = mongo.db.camera_samples if mongo is not None else None

    def table(db):
        db.execute("CREATE TABLE IF NOT EXISTS camera_samples "
                   "(id TEXT PRIMARY KEY, reason TEXT, photo BLOB, boxes TEXT)")
        if "boxes" not in {x[1] for x in db.execute("PRAGMA table_info(camera_samples)")}:
            db.execute("ALTER TABLE camera_samples ADD COLUMN boxes TEXT")

    @app.get("/api/samples", dependencies=auth)
    def listing():
        if collection is not None:
            return [{"id": x["_id"], "reason": x["reason"], "boxes": x.get("boxes")}
                    for x in collection.find({}, {"reason": 1, "boxes": 1})]
        with connect() as db:
            table(db)
            return [dict(x, boxes=json.loads(x["boxes"] or "null"))
                    for x in db.execute("SELECT id,reason,boxes FROM camera_samples")]

    def save(raw, reason, boxes):
        with lock:
            photo = clean(raw)
            key = sha256(photo).hexdigest()
            items = listing()
            existing = next((x for x in items if x["id"] == key), None)
            if existing and boxes is not None:
                if collection is not None:
                    collection.update_one({"_id": key}, {"$set": {"boxes": boxes, "reason": reason}})
                else:
                    with connect() as db:
                        db.execute("UPDATE camera_samples SET boxes=?,reason=? WHERE id=?",
                                   (json.dumps(boxes), reason, key))
                return {"count": len(items), "duplicate": False}
            if existing:
                return {"count": len(items), "duplicate": True}
            if len(items) >= LIMIT:
                raise HTTPException(409, "Pull samples to your computer first")
            if collection is not None:
                collection.insert_one({"_id": key, "reason": reason, "photo": photo, "boxes": boxes})
            else:
                with connect() as db:
                    db.execute("INSERT INTO camera_samples VALUES (?,?,?,?)", (key, reason, photo, json.dumps(boxes)))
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
        boxes = parse_labels(request.headers.get("x-reviewed-boxes"))
        if reason == "auto" and boxes is not None:
            raise HTTPException(422)
        return await run_in_threadpool(save, raw, reason, boxes)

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
