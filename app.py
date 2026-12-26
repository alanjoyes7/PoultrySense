import hashlib
import mimetypes
import os
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from datetime import datetime, timedelta, timezone
from itertools import combinations
from statistics import mean
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

import model_store
from web_access import Attempts, Sessions

sessions = Sessions()
attempts = Attempts()

ADMIN = os.getenv("ADMIN_TOKEN", "")
DEVICE = os.getenv("DEVICE_TOKEN", "")
DB = Path(os.getenv("DATA_DIR", "data")) / "farm.db"
hosted = bool(os.getenv("RENDER") or os.getenv("REQUIRE_MONGO"))
mongo = None
if os.getenv("MONGODB_URI"):
    from mongo_store import Farm

    mongo = Farm(os.environ["MONGODB_URI"])

DAY = 86400
FARM_TZ = timezone(timedelta(hours=5, minutes=30))


@contextmanager
def connect():
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        with db:
            yield db
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app):
    if (
        min(len(ADMIN), len(DEVICE)) < 32
        or ADMIN == DEVICE
        or not all(k.isascii() and k.isalnum() for k in [ADMIN, DEVICE])
    ):
        raise RuntimeError(
            "Set two distinct alphanumeric tokens of at least 32 characters"
        )
    if mongo is not None:
        mongo.initialize()
    elif not hosted:
        DB.parent.mkdir(parents=True, exist_ok=True)
        with connect() as db:
            db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS camera_passes(
                request_id TEXT PRIMARY KEY REFERENCES demo_requests(id) ON DELETE CASCADE,
                digest TEXT UNIQUE, expires INTEGER);
            CREATE TABLE IF NOT EXISTS demo_requests(
                id TEXT PRIMARY KEY, name TEXT, email TEXT, t INTEGER);
            CREATE TABLE IF NOT EXISTS hens(tag TEXT PRIMARY KEY,name TEXT);
            CREATE TABLE IF NOT EXISTS readings(id TEXT PRIMARY KEY,t INTEGER,temp REAL,humidity REAL,feed REAL,gas REAL);
            CREATE INDEX IF NOT EXISTS rt ON readings(t);
            CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,t INTEGER,kind TEXT,tag TEXT,value REAL);
            CREATE INDEX IF NOT EXISTS et ON events(tag,t);
            CREATE INDEX IF NOT EXISTS event_time ON events(t);
            CREATE TABLE IF NOT EXISTS nest(
                id INTEGER PRIMARY KEY CHECK(id=1), balance INTEGER NOT NULL,
                paused INTEGER NOT NULL, revision INTEGER NOT NULL);
            INSERT OR IGNORE INTO nest VALUES(1,0,0,0);
            CREATE TABLE IF NOT EXISTS egg_log(
                id INTEGER PRIMARY KEY, t INTEGER NOT NULL, kind TEXT NOT NULL,
                qty INTEGER NOT NULL, voided INTEGER DEFAULT 0);
            CREATE INDEX IF NOT EXISTS egg_time ON egg_log(t);
            CREATE TABLE IF NOT EXISTS limits(id INTEGER PRIMARY KEY,temp REAL,humidity REAL,feed REAL,gas REAL);
            INSERT OR IGNORE INTO limits VALUES(1,32,80,1,NULL);
            """)
            if "marker" not in {r["name"] for r in db.execute("PRAGMA table_info(hens)")}:
                db.execute("ALTER TABLE hens ADD COLUMN marker INTEGER")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS unique_marker ON hens(marker)")
            columns = {r["name"] for r in db.execute("PRAGMA table_info(events)")}
            for column in ("before_g REAL", "after_g REAL", "spill_g REAL", "source TEXT"):
                if column.split()[0] not in columns:
                    db.execute(f"ALTER TABLE events ADD COLUMN {column}")
    try:
        yield
    finally:
        if mongo is not None:
            mongo.client.close()
        if hasattr(app.state, "camera"):
            app.state.camera.close()
        if hasattr(app.state, "sharing"):
            app.state.sharing.stop()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
mimetypes.add_type("application/wasm", ".wasm")
mimetypes.add_type("text/javascript", ".mjs")
app.mount("/static", StaticFiles(directory="static"))


def small_request(request):
    # Normal farm records are short JSON messages. Binary routes limit their own streams.
    size = request.headers.get("content-length", "0")
    return ("transfer-encoding" not in request.headers and len(size) <= 5
            and size.isascii() and size.isdecimal() and int(size) <= 65536)


@app.middleware("http")
async def headers(request, call_next):
    path = request.url.path
    if hosted and mongo is None and path.startswith("/api/"):
        response = JSONResponse({"detail": "Cloud database setup is pending. Please try again later."}, status_code=503)
    elif (path.startswith("/api/") and request.method in ("POST", "PUT", "PATCH")
          and path not in ("/api/dataset", "/api/mobile/model")
          and not small_request(request)):
        response = JSONResponse({"detail": "Use a small request with a known length."}, status_code=413)
    else:
        response = await attempts.check(request, call_next)
    response.headers["Cache-Control"] = "no-store"
    if request.url.path.startswith("/api/mobile/combined/") and response.status_code in (200, 304):
        response.headers["Cache-Control"] = "private, no-cache, must-revalidate"
        response.headers["Vary"] = "Authorization, Cookie, X-Farm-Tab"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self'"
    )
    if request.url.path in ("/dashboard", "/static/index.html"):
        response.headers["Content-Security-Policy"] += "; media-src 'self' blob:; img-src 'self' blob:"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    if path in ("/dashboard", "/static/index.html") or path.endswith(".mjs"):
        # Camera workers can share WASM memory only in an isolated context.
        response.headers["Cross-Origin-Embedder-Policy"] = "require-corp"
    if path in ("/static/detector.mjs", "/static/combined.mjs", "/static/balanced.mjs",
                "/static/ort/ort-wasm-simd-threaded.mjs"):
        response.headers["Content-Security-Policy"] += "; script-src 'self' 'wasm-unsafe-eval'"
    if request.url.path.startswith("/static/ort/"):
        response.headers["Cache-Control"] = "public, max-age=86400"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def admin(request: Request, authorization: str = Header("")):
    if not authorization:
        if sessions.get(request).guest_digest is not None:
            raise HTTPException(403, "Owner access required")
    elif not secrets.compare_digest(authorization.encode(), ("Bearer " + ADMIN).encode()):
        raise HTTPException(401, "Enter a valid farm access key")


def device(authorization: str = Header("")):
    if not secrets.compare_digest(
        authorization.encode(), ("Bearer " + DEVICE).encode()
    ):
        raise HTTPException(401, "Device access denied")


class Model(BaseModel):
    model_config = ConfigDict(
        extra="forbid", allow_inf_nan=False, str_strip_whitespace=True
    )


class Marker(Model):
    marker: int | None = Field(default=None, ge=0, le=49, strict=True)


class Hen(Marker):
    tag: str = Field(pattern=r"^[A-Z0-9_-]{1,32}$")
    name: str = Field(min_length=1, max_length=40)


class Limits(Model):
    temp: float = Field(ge=-40, le=85)
    humidity: float = Field(ge=0, le=100)
    feed: float = Field(ge=0, le=10000)
    gas: float | None = Field(None, ge=0, le=4095)


class Packet(Model):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")


class Reading(Packet):
    temp: float | None = Field(ge=-40, le=85)
    humidity: float | None = Field(ge=0, le=100)
    feed: float | None = Field(ge=0, le=10000)
    gas: float | None = Field(None, ge=0, le=4095)


class Weighing(Packet):
    tag: str = Field(pattern=r"^[A-Z0-9_-]{1,32}$")
    before_g: float = Field(gt=0, le=10000, strict=True)
    after_g: float = Field(ge=0, le=10000, strict=True)
    spill_g: float = Field(ge=0, le=10000, strict=True)
    confirmed_single_stable: Literal[True]


class Intake(Weighing):
    kind: Literal["intake"] = "intake"
    value: float
    source: Literal["manual", "scale"]


class Event(Packet):
    kind: Literal[
        "activity",
        "visit",
        "egg",
        "no_egg",
        "cycle",
        "uncertain",
        "birds_visible",
        "eggs_visible",
    ]
    tag: str | None = Field(None, pattern=r"^[A-Z0-9_-]{1,32}$")
    value: float | None = Field(None, ge=0, le=10000)


@app.get("/")
def home():
    return FileResponse("static/landing.html")


class CameraGuest(Model):
    name: str = Field(min_length=1, max_length=80, pattern=r"^[^\x00-\x1f]+$")


@app.post("/api/guests", status_code=201, dependencies=[Depends(admin)])
def create_guest(contact: CameraGuest):
    # Preserve existing passes and storage without accepting public submissions.
    item = dict(id=secrets.token_hex(16), t=int(time.time()), name=contact.name, email="")
    if mongo is not None:
        mongo.db.demo_requests.insert_one(item)
    else:
        with connect() as db:
            db.execute("INSERT INTO demo_requests VALUES(:id,:name,:email,:t)", item)
    return {"saved": True}


@app.get("/api/guests", dependencies=[Depends(admin)])
def list_guests():
    if mongo is not None:
        return list(mongo.db.demo_requests.find({}, {"_id": 0, "digest": 0}).sort("t", -1))
    with connect() as db:
        return [dict(row) for row in db.execute("SELECT d.*,p.expires FROM demo_requests d LEFT JOIN camera_passes p ON d.id=p.request_id ORDER BY d.t DESC")]


@app.post("/api/guests/{item_id}/pass", dependencies=[Depends(admin)])
def issue_pass(item_id: str):
    key = "cam_" + secrets.token_urlsafe(24)
    digest = hashlib.sha256(key.encode()).hexdigest()
    expires = int(time.time()) + 7 * DAY
    if mongo is not None:
        result = mongo.db.demo_requests.update_one(
            {"id": item_id}, {"$set": {"digest": digest, "expires": expires}}
        )
        if not result.matched_count:
            raise HTTPException(404, "Guest no longer exists")
    else:
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM demo_requests WHERE id=?", (item_id,)).fetchone():
                raise HTTPException(404, "Guest no longer exists")
            db.execute("INSERT OR REPLACE INTO camera_passes VALUES(?,?,?)", (item_id, digest, expires))
    return {"key": key, "expires": expires}


@app.delete("/api/guests/{item_id}/pass", dependencies=[Depends(admin)])
def revoke_pass(item_id: str):
    if mongo is not None:
        mongo.db.demo_requests.update_one(
            {"id": item_id}, {"$unset": {"digest": "", "expires": ""}}
        )
    else:
        with connect() as db:
            db.execute("DELETE FROM camera_passes WHERE request_id=?", (item_id,))
    return {"ok": True}


def camera_access(request: Request, authorization: str = Header("")):
    if not authorization:
        digest = sessions.get(request).guest_digest
        if digest is None:
            return None
    elif authorization.startswith("Bearer cam_"):
        digest = hashlib.sha256(authorization[7:].encode()).hexdigest()
    else:
        admin(request, authorization)
        return None
    now = int(time.time())
    if mongo is not None:
        valid = mongo.db.demo_requests.find_one({"digest": digest, "expires": {"$gt": now}})
    else:
        with connect() as db:
            valid = db.execute("SELECT 1 FROM camera_passes WHERE digest=? AND expires>?", (digest, now)).fetchone()
    if not valid:
        raise HTTPException(401, "Camera pass expired or revoked")
    return digest


@app.post("/api/session")
def sign_in(request: Request, response: Response, authorization: str = Header("")):
    if not authorization or request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
        raise HTTPException(401, "Enter a valid farm access key or camera pass")
    digest = camera_access(request, authorization)
    return sessions.start(request, response, digest, secure=hosted or request.url.scheme == "https")


@app.delete("/api/session")
def sign_out(request: Request, response: Response):
    sessions.end(request, response)
    return {"ok": True}


@app.get("/api/mobile/session", dependencies=[Depends(camera_access)])
def camera_session():
    return {"ok": True}


@app.delete("/api/guests/{item_id}", dependencies=[Depends(admin)])
def delete_guest(item_id: str):
    if mongo is not None:
        mongo.db.demo_requests.delete_one({"id": item_id})
    else:
        with connect() as db:
            db.execute("DELETE FROM demo_requests WHERE id=?", (item_id,))
    return {"ok": True}


@app.get("/dashboard")
def dashboard():
    return FileResponse("static/index.html")


@app.get("/live")
def live():
    return {"running":True}


@app.get("/health")
def health():
    if hosted and mongo is None:
        raise HTTPException(503,"Database setup pending")
    if mongo is not None:
        mongo.client.admin.command("ping")
        return {"ok": True, "storage": "mongodb"}
    with connect() as db:
        db.execute("SELECT 1 FROM hens").fetchone()
    return {"ok": True}


@app.post("/api/hens", dependencies=[Depends(admin)])
def register(hen: Hen):
    if mongo is not None:
        return mongo.register(hen)
    with connect() as db:
        if not db.execute(
            "INSERT OR IGNORE INTO hens(tag,name,marker) VALUES(?,?,?)",
            (hen.tag, hen.name, hen.marker),
        ).rowcount:
            raise HTTPException(409, "Tag or visual marker already registered")
    return {"ok": True}


@app.put("/api/hens/{tag}/marker", dependencies=[Depends(admin)])
def assign_marker(tag: str, data: Marker):
    if "marker" not in data.model_fields_set:
        raise HTTPException(422, "Specify a marker or clear it with null")
    if mongo is not None:
        return mongo.assign_marker(tag, data.marker)
    with connect() as db:
        try:
            changed = db.execute(
                "UPDATE hens SET marker=? WHERE tag=?", (data.marker, tag)
            ).rowcount
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "Marker already assigned") from exc
        if not changed:
            raise HTTPException(404, "Bird not found")
    return {"ok": True}


@app.put("/api/limits", dependencies=[Depends(admin)])
def configure(data: Limits):
    if mongo is not None:
        mongo.db.settings.update_one({"_id": "limits"}, {"$set": data.model_dump()})
        return {"ok": True}
    with connect() as db:
        db.execute(
            "UPDATE limits SET temp=?,humidity=?,feed=?,gas=? WHERE id=1",
            (data.temp, data.humidity, data.feed, data.gas),
        )
    return {"ok": True}


@app.delete("/api/hens/{tag}", dependencies=[Depends(admin)])
def remove_hen(tag: str):
    if mongo is not None:
        return mongo.remove(tag)
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("DELETE FROM hens WHERE tag=?", (tag,)).rowcount:
            raise HTTPException(404, "Hen no longer registered")
        db.execute("DELETE FROM events WHERE tag=?", (tag,))
    return {"ok": True}


class FarmReset(Model):
    confirmation: Literal["RESET"]


@app.post("/api/reset", dependencies=[Depends(admin)])
def reset_farm(data: FarmReset):
    if hasattr(app.state, "camera"):
        app.state.camera.close()
        app.state.camera.region = None
    if mongo is not None:
        return mongo.reset()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM hens")
        db.execute("DELETE FROM events")
        db.execute("DELETE FROM readings")
        db.execute("DELETE FROM egg_log")
        db.execute("UPDATE nest SET balance=0,paused=0,revision=revision+1")
        db.execute("UPDATE limits SET temp=32,humidity=80,feed=1,gas=NULL")
    return {"ok": True}


@app.post("/api/readings", dependencies=[Depends(device)])
def reading(data: Reading):
    if mongo is not None:
        return mongo.record(data, reading=True)
    with connect() as db:
        now = int(time.time())
        added = db.execute(
            "INSERT OR IGNORE INTO readings VALUES(?,?,?,?,?,?)",
            (data.id, now, data.temp, data.humidity, data.feed, data.gas),
        ).rowcount
        db.execute("DELETE FROM readings WHERE t<?", (now - 90 * DAY,))
    return {"added": bool(added)}


def add_event(data, *, expected_marker=...):
    if data.kind in ("activity", "visit", "egg", "no_egg") and not data.tag:
        raise HTTPException(422, "Tag required")
    if data.kind.endswith("_visible"):
        if data.tag or data.value is None or not data.value.is_integer():
            raise HTTPException(422, "Camera counts require an unassigned integer")
    elif data.kind == "activity":
        if data.value is None or data.value > 100:
            raise HTTPException(422, "Activity requires a percentage")
    elif data.kind != "intake" and data.value is not None:
        raise HTTPException(422, "Unexpected value")
    if data.kind in ("cycle", "uncertain") and data.tag:
        raise HTTPException(422, "Unassigned event required")
    if mongo is not None:
        return mongo.record(data, expected_marker=expected_marker)
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if data.tag:
            bird = db.execute("SELECT marker FROM hens WHERE tag=?", (data.tag,)).fetchone()
            if not bird:
                raise HTTPException(404, "Register this tag first")
            if expected_marker is not ... and expected_marker != bird["marker"]:
                raise HTTPException(409, "Marker changed. Refresh the flock.")
        now = int(time.time())
        added = db.execute(
            """INSERT OR IGNORE INTO events
            (id,t,kind,tag,value,before_g,after_g,spill_g,source) VALUES(?,?,?,?,?,?,?,?,?)""",
            (data.id, now, data.kind, data.tag, data.value,
             *(getattr(data, k, None) for k in ("before_g", "after_g", "spill_g", "source"))),
        ).rowcount
        if added and data.kind == "eggs_visible":
            observe_eggs(db, now, int(data.value))
        db.execute("DELETE FROM events WHERE t<?", (now - 90 * DAY,))
    return {"added": bool(added)}


def record_intake(meal, source):
    net = round(meal.before_g - meal.after_g - meal.spill_g, 6)
    if net < 0 or meal.before_g - meal.after_g > 100.000001:
        raise HTTPException(422, "Check for refilling, spills or a change over 100 g")
    grams = round(net, 2)
    return add_event(Intake(**meal.model_dump(), value=grams, source=source))


@app.post("/api/intake", dependencies=[Depends(admin)])
def manual_intake(meal: Weighing):
    return record_intake(meal, "manual")


@app.post("/api/device/intake", dependencies=[Depends(device)])
def scale_intake(meal: Weighing):
    return record_intake(meal, "scale")


# Separate, read-only research files. The numbered detector and rollback
# pointer are unchanged. Every download and cache revalidation requires access.
TRIAL_PARENT = model_store.TRIAL_PARENT
COMBINED = {
    "balanced": "2da20dc542c8fd55dd799ea8ed632726dd712958b98b8c6056803d22c0a98c55",
    "verify": "6fce4d386ed95613504dd55ef704054f38f39373cddaa8cbc784aa9518e2c62f",
    "model3": "2554c1c8428c0263d09a7197bd6c8abd6c42112951afeb64a707bdd99df76802",
    "model5": "d4aa2f9d37d3c055e9472b53c36a6fc5d649533572eb272978f4e80fce5429f9",
    "cage": "165729d636ad3b2c7746dcecded62fa6798715b6041c691566dd4a27dc2e85e5",
    "check": "d4a8766cc9bac9c44c59f889c703c9992d86447610e214f4a602c7dea8e245d0",
}


@app.get("/api/mobile/combined/{asset}", dependencies=[Depends(camera_access)])
def combined_asset(asset: str, request: Request):
    sha = COMBINED.get(asset)
    if not sha or os.getenv("DISABLE_COMBINED") == "1":
        raise HTTPException(404, "Combined trial unavailable")
    if asset in {"balanced", "model5"}:
        active = model_store.cloud_info(mongo.db) if mongo else model_store.local_info()
        if active["sha256"] != TRIAL_PARENT:
            raise HTTPException(404, "Active detector changed")
    path = model_store.MODELS / "trial" / (asset + ".onnx")
    if not path.is_file():
        raise HTTPException(404, "Missing trial file")
    headers = {"ETag": f'"{sha}"', "X-Model-SHA256": sha}
    if request.headers.get("if-none-match") == headers["ETag"]:
        return Response(status_code=304, headers=headers)
    return FileResponse(path, headers=headers, media_type="application/octet-stream")


@app.get("/api/mobile/model", dependencies=[Depends(camera_access)])
def mobile_model():
    stored = mongo.db.detectors.find_one({"_id": "active"}) if mongo else None
    info = stored or (model_store.packaged() if mongo else model_store.local_info())
    headers = {"X-Model-Version": info["version"], "X-Model-SHA256": info["sha256"]}
    if stored:
        return Response(
            stored["weights"], media_type="application/octet-stream", headers=headers
        )
    return FileResponse(
        model_store.model_path(info["version"]),
        media_type="application/octet-stream",
        headers=headers,
    )


@app.get("/api/mobile/model/info", dependencies=[Depends(admin)])
def model_info():
    return model_store.cloud_info(mongo.db) if mongo else model_store.local_info()


@app.put("/api/mobile/model", dependencies=[Depends(admin)])
async def update_model(
    request: Request,
    x_model_version: str = Header(pattern=f"^(?:{model_store.VERSION}|{model_store.DEFAULT}|{model_store.REFERENCE})$"),
    x_model_sha256: str = Header(pattern="^[a-f0-9]{64}$"),
    if_match: str = Header(pattern="^[a-f0-9]{64}$"),
):
    if mongo is None:
        raise HTTPException(409, "Use the local model updater.")
    size = request.headers.get("content-length", "")
    if not size.isdecimal() or not 0 < int(size) <= model_store.MAX_BYTES:
        raise HTTPException(413, "Expected an ONNX detector up to 14 MiB")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > int(size):
            raise HTTPException(413, "Invalid detector size")
        data.extend(chunk)
    if len(data) != int(size) or model_store.digest(data) != x_model_sha256:
        raise HTTPException(422, "Incomplete detector upload")
    return await run_in_threadpool(
        model_store.publish, mongo.db, if_match, x_model_version, bytes(data)
    )


class CameraObservation(Model):
    birds: int = Field(ge=0, le=100, strict=True)
    eggs: int = Field(ge=0, le=100, strict=True)


@app.post("/api/mobile/counts", dependencies=[Depends(admin)])
def mobile_counts(counts: CameraObservation):
    for kind, value in (("birds_visible", counts.birds), ("eggs_visible", counts.eggs)):
        add_event(Event(id=secrets.token_hex(16), kind=kind, value=value))
    return {"saved": True}


def observe_eggs(db, now, count):
    """A disappearance never removes inventory. Only confirmed collections do."""
    nest = db.execute("SELECT * FROM nest").fetchone()
    if nest["paused"]:
        if count <= nest["balance"]:
            db.execute("UPDATE nest SET paused=0,revision=revision+1")
        return
    increase = count - nest["balance"]
    if increase > 0:
        db.execute(
            "INSERT INTO egg_log(t,kind,qty) VALUES(?,'seen',?)", (now, increase)
        )
        db.execute("UPDATE nest SET balance=?,revision=revision+1", (count,))


class NestAction(Model):
    revision: int = Field(ge=0)
    action: Literal["collect", "undo"]


def egg_summary(db, now):
    today = datetime.fromtimestamp(now, FARM_TZ).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    days = [
        dict(date=(today - timedelta(days=i)).strftime("%d %b"), seen=0, collected=0)
        for i in reversed(range(30))
    ]
    midnight = int(today.timestamp())
    for row in db.execute(
        "SELECT (t-?)/86400 AS idx,kind,sum(qty) AS total FROM egg_log WHERE t>=? AND t<=? AND voided=0 AND kind IN ('seen','collected') GROUP BY idx,kind",
        (midnight - 29 * DAY, midnight - 29 * DAY, now),
    ):
        days[row["idx"]][row["kind"]] = row["total"]
    nest = dict(db.execute("SELECT * FROM nest").fetchone())
    history = [
        dict(r) for r in db.execute("SELECT * FROM egg_log ORDER BY id DESC LIMIT 12")
    ]
    last = db.execute(
        "SELECT qty FROM egg_log WHERE kind='seen' AND voided=0 ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return dict(
        **nest,
        days=days,
        history=history,
        undo=last["qty"] if last and nest["balance"] else 0,
    )


@app.get("/api/production", dependencies=[Depends(admin)])
def production():
    if mongo is not None:
        return mongo.production(FARM_TZ)
    with connect() as db:
        db.execute("BEGIN")
        return egg_summary(db, int(time.time()))


@app.post("/api/production", dependencies=[Depends(admin)])
def change_nest(data: NestAction):
    if mongo is not None:
        return mongo.production(FARM_TZ, data)
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        nest = db.execute("SELECT * FROM nest").fetchone()
        if data.revision != nest["revision"] or not nest["balance"] or nest["paused"]:
            raise HTTPException(
                409, "Nest changed. Check the latest count and try again."
            )
        now = int(time.time())
        qty = nest["balance"]
        kind = "collected"
        if data.action == "undo":
            last = db.execute(
                "SELECT id,qty FROM egg_log WHERE kind='seen' AND voided=0 ORDER BY id DESC LIMIT 1"
            ).fetchone()
            qty = last["qty"]
            db.execute("UPDATE egg_log SET voided=1 WHERE id=?", (last["id"],))
            kind = "undo"
        db.execute("INSERT INTO egg_log(t,kind,qty) VALUES(?,?,?)", (now, kind, qty))
        db.execute(
            "UPDATE nest SET balance=balance-?, paused=1,revision=revision+1", (qty,)
        )
        if hasattr(app.state, "camera"):
            app.state.camera.recheck.set()
        return egg_summary(db, now)


@app.post("/api/events", dependencies=[Depends(device)])
def event(data: Event):
    if data.kind == "no_egg":
        raise HTTPException(422, "Confirm laying checks in the dashboard")
    return add_event(data)


class ActivitySample(Packet, Marker):
    tag: str = Field(pattern=r"^[A-Z0-9_-]{1,32}$")
    value: float = Field(ge=0, le=100)


@app.post("/api/mobile/activity", dependencies=[Depends(admin)])
def save_activity(sample: ActivitySample):
    return add_event(
        Event(id=sample.id, kind="activity", tag=sample.tag, value=sample.value),
        expected_marker=sample.marker,
    )


@app.post("/api/eggs", dependencies=[Depends(admin)])
def egg(data: Event):
    if data.kind not in ("egg", "no_egg"):
        raise HTTPException(422, "Only confirmed laying records")
    return add_event(data)


def profile(db, hen, now):
    hours = db.execute(
        """SELECT (? - t)/86400 AS d, ((? - t)%86400)/3600 AS h,
        CASE WHEN sum(kind='activity')>=10 THEN avg(CASE WHEN kind='activity' THEN value END)
        END AS activity, sum(kind IN ('visit','intake')) AS visits FROM events
        WHERE tag=? AND t>? AND t<=? AND (? - t)%86400 < 21600 GROUP BY d,h""",
        (now, now, hen["tag"], now - 6 * DAY, now, now),
    ).fetchall()
    last_seen = db.execute(
        "SELECT max(t) FROM events WHERE tag=? AND kind='activity' AND t<=?", (hen["tag"], now)
    ).fetchone()[0]
    observations = db.execute(
        """SELECT id,kind,t,value FROM events WHERE tag=? AND t>? AND t<=?
        AND (kind IN ('egg','no_egg','intake') OR (kind='activity' AND t>?))
        ORDER BY t DESC,rowid DESC""",
        (hen["tag"], now - 8 * DAY, now, now - 3600),
    ).fetchall()
    return describe(hen, now, hours, last_seen, observations)


def comparable_hours(windows):
    """Choose by coverage alone. Never select hours based on movement values."""
    # Each index is an hour before the end of the same daily window. Prefer
    # more matched hours, then more days, then the most recent hours on ties.
    current = sorted(windows[0])
    for n in range(len(current), 3, -1):
        best = (), []
        for slots in combinations(current, n):
            days = [d for d in range(1, len(windows)) if all(h in windows[d] for h in slots)]
            if len(days) >= 3 and len(days) > len(best[1]):
                best = slots, days
        if best[1]:
            return best
    return (), []


def describe(hen, now, hours, last_seen, observations):
    # A day with no observation is unknown. Only an explicit check can set zero.
    today = datetime.fromtimestamp(now, FARM_TZ).date()
    days = [
        {"date": (today - timedelta(days=n)).isoformat(), "eggs": None, "intake_g": None}
        for n in range(8)
    ]
    activity = []
    eggs = 0
    meals = [[] for _ in range(8)]
    for event in observations:
        if event["kind"] == "activity":
            activity.append(event)
            continue
        if event["kind"] == "intake":
            age = (now - event["t"]) // DAY
            if 0 <= age < 8:
                meals[age].append(event)
            index = (today - datetime.fromtimestamp(event["t"], FARM_TZ).date()).days
            if 0 <= index < len(days):
                day = days[index]
                day["intake_g"] = round((day["intake_g"] or 0) + event["value"], 2)
            continue
        laid = int(event["kind"] == "egg")
        eggs += laid if now - event["t"] < DAY else 0
        index = (today - datetime.fromtimestamp(event["t"], FARM_TZ).date()).days
        if 0 <= index < len(days):
            days[index]["eggs"] = (days[index]["eggs"] or 0) + laid
    laying_drop = (
        all(d["eggs"] == 0 for d in days[1:3])
        and sum(bool(d["eggs"]) for d in days[3:]) >= 3
    )
    # Count only consecutive observed stationary intervals, never camera downtime.
    still = 0
    recent = None
    if activity and now - activity[0]["t"] <= 90:
        recent = activity[0]["value"]
        previous = activity[0]["t"]
        session = activity[0]["id"].rpartition("_")[0]
        # Browser sessions report every 30s. Allow modest delivery jitter,
        # but a missing report cannot count towards five continuous minutes.
        max_gap = 45 if session.startswith("M_") else 75
        for point in activity:
            if point["id"].rpartition("_")[0] != session:
                break
            if point["value"] != 0 or previous - point["t"] > max_gap:
                break
            previous = point["t"]
            still = activity[0]["t"] - previous
    samples, windows = [], []
    for day in range(6):
        rows = [r for r in hours if r["d"] == day]
        window = {r["h"]: r for r in rows if r["activity"] is not None}
        windows.append(window)
        moving = [r["activity"] for r in window.values()]
        samples.append(
            dict(
                covered_hours=len(moving),
                activity=round(mean(moving), 1) if len(moving) >= 4 else None,
                visits=sum(r["visits"] for r in rows),
            )
        )
    current = samples[0]
    slots, prior = comparable_hours(windows)
    matched = None
    for d, sample in enumerate(samples):
        sample["matched"] = bool(slots) and (d == 0 or d in prior)
        sample["matched_activity"] = (
            round(mean(windows[d][h]["activity"] for h in slots), 1)
            if sample["matched"] else None
        )
    status, reason, baseline = (
        "Learning",
        "Learning this bird’s routine. We need 10 samples in each of four matching hours today and on three earlier days.",
        None,
    )
    if slots:
        matched = current["matched_activity"]
        baseline = round(mean(windows[d][h]["activity"] for d in prior for h in slots), 1)
        low = matched < baseline * 0.6
        # No station contact could mean an offline reader. Preserve the
        # activity warning, but do not use missing reads to escalate it.
        visits = sum(windows[0][h]["visits"] for h in slots)
        historical = [sum(windows[d][h]["visits"] for h in slots) for d in prior]
        observed = [n for n in historical if n > 0]
        fewer = len(observed) >= 3 and 0 < visits < mean(observed) * 0.6
        status = ("Inspect" if fewer else "Watch") if low else "Normal"
        reason = f"Activity {matched}% vs usual {baseline}% · {len(slots)} matching hours on {len(prior)} prior days"
        if low and fewer:
            reason += f" · {visits} feeder reads vs usual {mean(observed):.1f}"
        elif low and not visits:
            reason += " · No feeder records in these hours. Check station coverage."
    movement_status = status
    movement_reason = reason
    if last_seen and now - last_seen > 900:
        gap = "No confirmed activity samples in the last 15 minutes"
        if status in ("Watch", "Inspect"):
            reason += " · " + gap
        else:
            status, reason = "Unseen", gap
    # Compare rolling 24h windows only with observations spanning at least six hours.
    def covered(group):
        return len(group) >= 2 and group[0]["t"] - group[-1]["t"] >= 6 * 3600

    totals = [round(sum(m["value"] for m in group), 2) if group else None for group in meals]
    earlier = [n for n, group in zip(totals[1:], meals[1:]) if covered(group)]
    usual = round(mean(earlier), 2) if len(earlier) >= 3 else None
    checks = []
    comparable = covered(meals[0]) and bool(usual)
    feed_drop = comparable and totals[0] < 0.6 * usual
    if feed_drop:
        checks.append(f"Measured feed {totals[0]:g} g vs usual {usual:g} g. Check coverage and bird")
    if still >= 300:
        checks.append(f"No detected movement for {still // 60} min of observations")
    if laying_drop:
        checks.append("Two checked days without an egg after laying on at least 3 of 5 days")
    if checks:
        if status in ("Watch", "Inspect", "Unseen"):
            checks.append(reason)
        status, reason = "Inspect", " · ".join(checks)
    # Keep each comparison visible even when a different signal drives the summary.
    checked = sum(day["eggs"] is not None for day in days[1:])
    laid_days = sum(bool(day["eggs"]) for day in days[1:])
    signals = [
        dict(label="Recent movement",
             state="Inspect" if still >= 300 else "Observed" if recent is not None else "Unknown",
             detail=(f"{recent:g}% moving in latest sample · {still // 60}m {still % 60}s still"
                     if recent is not None else "No identified sample in the last 90 seconds.")),
        dict(label="Activity over 6 hours",
             state="In range" if movement_status == "Normal" else movement_status,
             detail=(movement_reason if baseline is not None else
                     f"{current['covered_hours']} sampled hours. Need 4 matching hours with 10 samples each "
                     "on this day and 3 prior days.")),
        dict(label="Measured feed",
             state="Inspect" if feed_drop else "In range" if comparable else "Learning",
             detail=(f"{totals[0]:g} g in 24h vs usual {usual:g} g" if comparable else
                     f"{len(meals[0])} visits in 24h · {len(earlier)} prior windows. "
                     "Need visits 6h apart today and in 3 prior windows.")),
        dict(label="Confirmed laying",
             state="Inspect" if laying_drop else "Observed" if checked == 7 else "Incomplete",
             detail=f"Laid on {laid_days} of {checked} checked days in the past 7 complete days."
                    + (" No eggs on both latest checked days." if laying_drop else "")),
    ]
    return dict(
        hen,
        signals=signals,
        laying_checked_24h=any(e["kind"] in ("egg", "no_egg") and now - e["t"] < DAY
                              for e in observations),
        **current,
        eggs=eggs,
        laying=days,
        intake_g=totals[0],
        usual_g=usual,
        weighed_visits=len(meals[0]),
        last_weighed=next((g[0]["t"] for g in meals if g), None),
        last_seen=last_seen,
        recent_activity=recent,
        still_seconds=still,
        baseline=baseline,
        matched_hours=list(slots),
        baseline_days=len(prior),
        status=status,
        reason=reason,
        history=samples,
    )


@app.get("/api/state", dependencies=[Depends(admin)])
def state():
    now = int(time.time())
    if mongo is not None:
        limits, hens, last, chart, events, visible, confirmed, camera = mongo.state(
            now, describe
        )
    else:
        with connect() as db:
            db.execute("BEGIN")
            limits = dict(db.execute("SELECT * FROM limits").fetchone())
            hens = [
                profile(db, h, now)
                for h in db.execute("SELECT * FROM hens ORDER BY tag")
            ]
            last = db.execute(
                "SELECT * FROM readings ORDER BY t DESC,rowid DESC LIMIT 1"
            ).fetchone()
            chart = db.execute(
                """SELECT max(t) t,round(avg(temp),1) temp,round(avg(humidity),1) humidity,
                                round(avg(feed),2) feed FROM readings WHERE t>? GROUP BY t/3600 ORDER BY t""",
                (now - DAY,),
            ).fetchall()
            events = db.execute(
                "SELECT * FROM events ORDER BY t DESC,rowid DESC LIMIT 60"
            ).fetchall()
            visible = {}
            for kind in ("birds_visible", "eggs_visible"):
                row = db.execute(
                    "SELECT value FROM events WHERE kind=? AND t>? ORDER BY t DESC,rowid DESC LIMIT 1",
                    (kind, now - 60),
                ).fetchone()
                visible[kind] = int(row[0]) if row else None
            confirmed = db.execute(
                "SELECT max(t) FROM events WHERE kind='activity'"
            ).fetchone()[0]
            camera = db.execute(
                "SELECT max(t) FROM events WHERE kind IN ('activity','uncertain','birds_visible')"
            ).fetchone()[0]
    alerts = []
    stale = not last or now - last["t"] > 180
    if stale:
        alerts.append("Shed monitor offline · check power and network")
    elif last:
        for key, label in [
            ("temp", "Temperature"),
            ("humidity", "Humidity"),
            ("feed", "Feed"),
            ("gas", "Gas sensor"),
        ]:
            if limits[key] is None:
                continue
            if last[key] is None:
                alerts.append(label + " reading missing")
            elif (
                last[key] <= limits[key] if key == "feed" else last[key] >= limits[key]
            ):
                alerts.append(f"{label} at {last[key]} · limit {limits[key]}")
    if not camera or now - camera > 180:
        alerts.append("No recent camera observations")
    elif not confirmed or now - confirmed > 180:
        alerts.append("Camera reporting without confirmed identities")
    unseen = sum(h["status"] == "Unseen" for h in hens)
    if unseen:
        alerts.append(
            f"Missing recent observations for {unseen} birds. Check marker visibility."
        )
    alerts.extend(
        h["name"] + " · " + h["reason"]
        for h in hens
        if h["status"] in ("Inspect", "Watch")
    )
    return dict(
        observed_at=now,
        sharing_available=hasattr(app.state, "sharing") or mongo is not None,
        cloud=mongo is not None,
        local_camera=hasattr(app.state, "camera"),
        camera_model=getattr(getattr(app.state, "camera", None), "model_name", None),
        stale=stale,
        hens=hens,
        latest=dict(last) if last else {},
        chart=list(map(dict, chart)),
        events=list(map(dict, events)),
        visible=visible,
        alerts=alerts,
        limits=limits,
    )


if mongo is not None:
    from cloud_media import install

    install(app, admin, mongo)
