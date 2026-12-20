"""Exercise the cloud API offline. Real Atlas transactions require a replica set."""

import importlib
import sys
import mongomock
import pytest
from mongomock.gridfs import enable_gridfs_integration
from fastapi.testclient import TestClient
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


def test_media(cloud):
    assert cloud.get("/contribute").is_success
    assert cloud.get("/api/sharing").status_code == 401
    video = b"0000ftypisom0000000000"
    share = cloud.post("/api/sharing/start", headers=admin).json()
    code = {"Authorization": "Bearer " + share["upload"]}
    assert cloud.post("/upload", content=video).status_code == 401
    assert cloud.post("/upload", headers=code, content=video).is_success
    file = cloud.get("/api/sharing", headers=admin).json()["inbox"][0]
    assert cloud.get("/api/inbox/" + file, headers=admin).content == video
    assert cloud.get("/api/inbox/" + file, headers=code).status_code == 401
    archive = b"PK\x03\x04" + b"0" * 50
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
