"""Exercise the cloud API offline. Real Atlas transactions require a replica set."""

import importlib
import sys
import mongomock
import pytest
from mongomock.gridfs import enable_gridfs_integration
from fastapi.testclient import TestClient
from media_samples import movie, training_zip
import mongo_store


@pytest.fixture
def cloud(monkeypatch):
    enable_gridfs_integration()
    monkeypatch.setenv("ADMIN_TOKEN", "a" * 32)
    monkeypatch.setenv("DEVICE_TOKEN", "d" * 32)
    monkeypatch.setenv("MONGODB_URI", "mongodb://localhost")
    monkeypatch.setattr(
        mongo_store, "MongoClient", lambda *a, **kw: mongomock.MongoClient()
    )
    monkeypatch.setattr(mongo_store.Farm, "transaction", lambda self, func: func(None))
    spec = importlib.util.spec_from_file_location("cloud_test_app", "app.py")
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "cloud_test_app", module)
    spec.loader.exec_module(module)
    with TestClient(module.app) as client:
        yield client


admin = {"Authorization": "Bearer " + "a" * 32}
device = {"Authorization": "Bearer " + "d" * 32}


def test_activity_windows_match_across_databases(cloud):
    import sqlite3
    import time

    app = sys.modules["cloud_test_app"]
    now = int(time.time())
    hen = {"tag": "A", "name": "Ruby"}
    events = [
        dict(id=f"M_bird_{d}_{h}_{i}", tag="A", kind="activity",
             t=now - 86400*d - 3600*h - 120 - 30*i, value=20 if h < 4 else 90)
        for d in range(4) for h in range(4 if d == 0 else 6) for i in range(10)
    ]
    events.append(dict(id="future", tag="A", kind="activity", t=now+3600, value=100))
    app.mongo.db.hens.insert_one(hen.copy())
    app.mongo.db.events.insert_many(events)
    remote = cloud.get("/api/state", headers=admin).json()["hens"][0]
    with sqlite3.connect(":memory:") as db:
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE events (id TEXT, tag TEXT, kind TEXT, t INTEGER, value REAL)")
        db.executemany("INSERT INTO events VALUES (:id,:tag,:kind,:t,:value)", events)
        local = app.profile(db, hen, now)
    for field in ("last_seen", "matched_activity", "matched_hours", "baseline", "status", "history"):
        assert local[field] == remote[field]
    assert remote["matched_hours"] == [0,1,2,3]
    assert remote["baseline"] == 20 and remote["status"] == "Normal"
    assert remote["last_seen"] == now - 120


def test_mongo_cloud(cloud):
    assert cloud.get("/health").json()["storage"] == "mongodb"
    assert cloud.get("/api/state").status_code == 401
    assert cloud.post(
        "/api/hens", headers=admin, json={"tag": "A", "name": "Ruby"}
    ).is_success
    assert cloud.post(
        "/api/readings",
        headers=device,
        json={"id": "r", "temp": 29, "feed": 2, "humidity": 30},
    ).is_success
    for i, n in enumerate([0, 1, 0, 1, 2]):
        assert cloud.post(
            "/api/events",
            headers=device,
            json={"id": str(i), "kind": "eggs_visible", "value": n},
        ).is_success
    state = cloud.get("/api/state", headers=admin).json()
    assert state["hens"][0]["name"] == "Ruby" and state["latest"]["temp"] == 29
    assert state["visible"]["eggs_visible"] == 2
    count = cloud.get("/api/production", headers=admin).json()
    assert count["balance"] == 2
    for action in ("undo", "collect"):
        params = {"action": action, "revision": count["revision"]}
        count = cloud.post("/api/production", headers=admin, json=params).json()
        if action == "undo":
            assert count["balance"] == 1
            cloud.post(
                "/api/events",
                headers=device,
                json={"id": "recheck", "kind": "eggs_visible", "value": 1},
            )
            count = cloud.get("/api/production", headers=admin).json()
    assert count["balance"] == 0 and count["days"][-1]["collected"] == 1


def test_mongo_individual_birds(cloud):
    for tag in ("A", "B"):
        assert cloud.post("/api/hens", headers=admin, json={"name":tag, "tag":tag}).is_success
    assert cloud.put("/api/hens/A/marker", headers=admin, json={"marker":0}).is_success
    assert cloud.put("/api/hens/B/marker", headers=admin, json={"marker":0}).status_code == 409
    sample = dict(tag="A", value=52, marker=0, id="M_first_1")
    assert cloud.post("/api/mobile/activity", headers=admin, json=sample).is_success
    assert cloud.post("/api/eggs", headers=admin, json=dict(tag="A", id="zero", kind="no_egg")).is_success
    a,b = cloud.get("/api/state", headers=admin).json()["hens"]
    assert a["laying_checked_24h"] and not b["laying_checked_24h"]
    assert a["signals"][0]["state"] == "Observed" and b["signals"][0]["state"] == "Unknown"
    assert a["marker"] == 0 and a["recent_activity"] == 52 and a["laying"][0]["eggs"] == 0
    assert b["recent_activity"] is None and b["laying"][0]["eggs"] is None
    assert cloud.put("/api/hens/A/marker", headers=admin, json={"marker":None}).is_success
    assert cloud.post("/api/mobile/activity", headers=admin, json=sample).status_code == 409


def test_media(cloud):
    assert cloud.get("/contribute").is_success
    assert cloud.get("/api/sharing").status_code == 401
    video = movie()
    share = cloud.post("/api/sharing/start", headers=admin).json()
    code = {"Authorization": "Bearer " + share["upload"]}
    assert cloud.post("/upload", content=video).status_code == 401
    assert cloud.post("/upload", headers=code, content=video[:24]).status_code == 415
    assert cloud.post("/api/dataset", headers=admin, content=training_zip()[:24]).status_code == 415
    assert cloud.get("/api/sharing", headers=admin).json()["used"] == 0
    assert cloud.post("/upload", headers=code, content=video).is_success
    file = cloud.get("/api/sharing", headers=admin).json()["inbox"][0]
    assert cloud.get("/api/inbox/" + file, headers=admin).content == video
    assert cloud.get("/api/inbox/" + file, headers=code).status_code == 401
    archive = training_zip()
    assert cloud.post("/api/dataset", headers=admin, content=archive).is_success
    access = cloud.post("/api/sharing/enable", headers=admin).json()
    training = {"Authorization": "Bearer " + access["training"]}
    assert cloud.get("/training/dataset", headers=code).status_code == 401
    assert cloud.get("/training/dataset", headers=training).content == archive
    assert cloud.post(
        "/api/reset", headers=admin, json={"confirmation": "RESET"}
    ).is_success
    assert cloud.get("/api/inbox/" + file, headers=admin).content == video
    assert cloud.delete("/api/inbox/" + file, headers=admin).is_success
    assert cloud.post("/api/sharing/stop", headers=admin).is_success
    assert cloud.post("/upload", headers=code, content=video).status_code == 401
    assert cloud.get("/training/dataset", headers=training).status_code == 401


def test_live_detector(cloud, tmp_path, monkeypatch):
    import onnx
    import requests
    import model_store as store
    from vision import update_model
    from vision.update_model import SITE, hosted_upload

    monkeypatch.setattr(update_model, "RUNS", tmp_path / "runs")

    endpoint = "/api/mobile/model"
    base = store.packaged()
    assert cloud.get(endpoint + "/info", headers=admin).json() == base
    assert cloud.put(endpoint, headers=device).status_code == 401
    payload = store.model_path(base["version"]).read_bytes()
    model = onnx.load_model_from_string(payload)
    first = model.graph.initializer[0]
    first.raw_data = bytes(len(first.raw_data))
    candidate = model.SerializeToString()
    target = {"version": "model4", "sha256": store.digest(candidate)}
    assert target["sha256"] != base["sha256"]
    headers = {**admin, "If-Match": base["sha256"], "X-Model-Version": "model4",
               "X-Model-SHA256": target["sha256"]}
    assert cloud.put(endpoint, headers=headers, content=b"bad").status_code == 422
    wrong = {**headers, "X-Model-SHA256": store.digest(b"bad")}
    assert cloud.put(endpoint, headers=wrong, content=b"bad").status_code == 422
    assert cloud.get(endpoint, headers=admin).content == payload

    def request(method, url, headers, allow_redirects, timeout, data=None):
        assert url.startswith(SITE + "/") and not allow_redirects
        return cloud.request(method, url.removeprefix(SITE), headers=headers, content=data)

    monkeypatch.setattr(requests, "request", request)
    monkeypatch.setattr(store, "ROOT", tmp_path)
    (tmp_path / ".env").write_text(f"MODEL_SITE={SITE}\nADMIN_TOKEN={'a'*32}\n")
    hosted_upload(base, target, candidate)
    hosted_upload(base, target, candidate)  # recovery after interrupted verification
    assert cloud.get(endpoint + "/info", headers=admin).json() == target
    assert cloud.put(endpoint, headers=headers, content=candidate).status_code == 409
    assert cloud.post("/api/reset", headers=admin, json={"confirmation": "RESET"}).is_success
    assert cloud.get(endpoint, headers=admin).content == candidate
    # Renaming identical normalized weights changes only the identifier.
    renamed = dict(target, version="model1")
    hosted_upload(target, renamed, candidate)
    assert cloud.get(endpoint + "/info", headers=admin).json() == renamed
    assert cloud.get(endpoint, headers=admin).headers["X-Model-Version"] == "model1"
    assert cloud.get(endpoint, headers=admin).content == candidate
    reserved = {**headers, "If-Match": renamed["sha256"], "X-Model-Version": "reference"}
    assert cloud.put(endpoint, headers=reserved, content=candidate).status_code == 409
    next_model = dict(base, version="model2")
    hosted_upload(renamed, next_model, payload)
    assert cloud.get(endpoint + "/info", headers=admin).json() == next_model
    hosted_upload(next_model, base, payload)
    assert cloud.get(endpoint, headers=admin).content == payload


def test_cloud_intake(cloud):
    cloud.post("/api/hens", headers=admin, json={"name": "A", "tag": "A"}).raise_for_status()
    for i in range(10):
        meal = dict(id=f"visit{i}", tag="A", before_g=99, after_g=95.5,
                    spill_g=0, confirmed_single_stable=True)
        for added in (True, False):
            response = cloud.post("/api/device/intake", headers=device, json=meal)
            assert response.json()["added"] == added
    state = cloud.get("/api/state", headers=admin).json()
    hen = state["hens"][0]
    assert hen["intake_g"] == hen["laying"][0]["intake_g"] == 35
    assert hen["laying"][0]["eggs"] is None
    assert hen["visits"] == 10 and hen["recent_activity"] is None
    assert state["events"][0]["before_g"] == 99


def test_retired_scene_cannot_change_the_active_detector(cloud):
    endpoint = "/api/mobile/scene14"
    active = cloud.get("/api/mobile/model/info", headers=admin).json()
    assert cloud.put(endpoint, headers=admin, content=b"bin").status_code == 404
    assert cloud.get(endpoint, headers=admin).status_code == 404
    assert cloud.get("/api/mobile/model/info", headers=admin).json() == active
