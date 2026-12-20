import pytest
from fastapi.testclient import TestClient
import app

admin = {"Authorization": "Bearer " + "A" * 32}
device = {"Authorization": "Bearer " + "D" * 32}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "DB", tmp_path / "test.db")
    monkeypatch.setattr(app, "ADMIN", "A" * 32)
    monkeypatch.setattr(app, "DEVICE", "D" * 32)
    with TestClient(app.app) as c:
        yield c


def test_roles(client):
    assert client.get("/api/state").status_code == 401
    assert client.get("/api/state", headers=device).status_code == 401
    assert client.post("/api/events", json={}, headers=admin).status_code == 401
    assert client.get("/health").json() == {"ok": True}


def test_events(client):
    hen = dict(tag="AB12", name="Ruby")
    event = dict(id="visit1", tag="AB12", kind="visit")
    assert client.post("/api/events", headers=device, json=event).status_code == 404
    assert client.post("/api/hens", headers=admin, json=hen).is_success
    assert client.post("/api/hens", headers=admin, json=hen).status_code == 409
    for added in (True, False):
        assert (
            client.post("/api/events", headers=device, json=event).json()["added"]
            == added
        )
    assert (
        client.post(
            "/api/events", headers=device, json=dict(event, kind="uncertain")
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/events", headers=device, json=dict(event, kind="activity", value=110)
        ).status_code
        == 422
    )
    assert client.post(
        "/api/eggs", headers=admin, json=dict(event, id="e", kind="egg")
    ).is_success
    row = client.get("/api/state", headers=admin).json()["hens"][0]
    assert (row["eggs"], row["visits"], row["status"]) == (1, 1, "Learning")


def test_limits(client):
    row = dict(id="r", temp=35, humidity=None, feed=0.4)
    assert (
        client.post(
            "/api/readings", headers=device, json=dict(row, feed=-2)
        ).status_code
        == 422
    )
    assert client.post("/api/readings", headers=device, json=row).is_success
    state = lambda: client.get("/api/state", headers=admin).json()
    assert len(state()["alerts"]) == 4
    assert client.put(
        "/api/limits", headers=admin, json=dict(temp=36, humidity=90, feed=0.1)
    ).is_success
    assert len(state()["alerts"]) == 2
    with app.connect() as db:
        db.execute("UPDATE readings SET t=t-190")
    assert state()["stale"]


def test_fail_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "ADMIN", "")
    with pytest.raises(RuntimeError), TestClient(app.app):
        pass


def test_camera_counts(client):
    def post(value, **extra):
        return client.post(
            "/api/events",
            headers=device,
            json=dict(id="sample", kind="eggs_visible", value=value, **extra),
        )

    assert post(1.5).status_code == 422
    assert post(3, tag="H01").status_code == 422
    assert post(3).is_success
    assert post(3).json()["added"] is False
    state = lambda: client.get("/api/state", headers=admin).json()
    assert state()["visible"] == {"eggs_visible": 3, "birds_visible": None}
    with app.connect() as db:
        db.execute("UPDATE events SET t=t-61")
    assert state()["visible"]["eggs_visible"] is None


def test_production(client):
    def observe(i, n):
        return client.post(
            "/api/events",
            headers=device,
            json=dict(id=str(i), kind="eggs_visible", value=n),
        ).json()

    def current():
        return client.get("/api/production", headers=admin).json()

    assert client.get("/api/production", headers=device).status_code == 401
    for i, n in enumerate([0, 1, 1, 0, 0, 1, 2, 1, 2]):
        observe(i, n)
    state = current()
    assert state["balance"] == state["days"][-1]["seen"] == 2
    collect = dict(action="collect", revision=state["revision"])
    assert (
        client.post("/api/production", headers=device, json=collect).status_code == 401
    )
    assert client.post("/api/production", headers=admin, json=collect).json()["paused"]
    assert (
        client.post("/api/production", headers=admin, json=collect).status_code == 409
    )
    observe(9, 2)
    assert current()["balance"] == 0
    observe(10, 0)
    assert not observe(8, 2)["added"]
    assert current()["balance"] == 0
    observe(11, 1)
    state = current()
    assert state["days"][-1]["collected"] == 2 and state["days"][-1]["seen"] == 3
    state = client.post(
        "/api/production",
        headers=admin,
        json=dict(action="undo", revision=state["revision"]),
    ).json()
    assert state["balance"] == 0 and state["days"][-1]["seen"] == 2
    assert state["days"][-1]["collected"] == 2
    observe(12, 1)
    assert current()["balance"] == 0


def test_ist_rollover(client):
    now = int(app.datetime(2026, 12, 20, tzinfo=app.FARM_TZ).timestamp())
    with app.connect() as db:
        app.observe_eggs(db, now - 1, 3)
        app.observe_eggs(db, now, 3)
        app.observe_eggs(db, now + 1, 4)
    with app.connect() as db:
        totals = app.egg_summary(db, now + 1)
        assert totals["balance"] == 4
        assert [d["seen"] for d in totals["days"][-2:]] == [3, 1]


def test_remove_hen(client):
    for tag in ["H01", "H02"]:
        assert client.post(
            "/api/hens", headers=admin, json=dict(tag=tag, name=tag)
        ).is_success
        assert client.post(
            "/api/eggs", headers=admin, json=dict(kind="egg", id=tag, tag=tag)
        ).is_success
    client.post(
        "/api/events",
        headers=device,
        json=dict(id="nest", kind="eggs_visible", value=2),
    )
    assert client.delete("/api/hens/H01", headers=device).status_code == 401
    assert client.delete("/api/hens/H01", headers=admin).is_success
    assert client.delete("/api/hens/H01", headers=admin).status_code == 404
    state = client.get("/api/state", headers=admin).json()
    assert [h["tag"] for h in state["hens"]] == ["H02"]
    assert all(e["tag"] != "H01" for e in state["events"])
    assert client.get("/api/production", headers=admin).json()["balance"] == 2
    assert client.post(
        "/api/hens", headers=admin, json=dict(tag="H01", name="New")
    ).is_success
    assert client.get("/api/state", headers=admin).json()["hens"][0]["eggs"] == 0


def test_persistent_restart_and_reset(monkeypatch, tmp_path):
    monkeypatch.setattr(app, "ADMIN", "A" * 32)
    monkeypatch.setattr(app, "DEVICE", "D" * 32)
    monkeypatch.setattr(app, "DB", tmp_path / "test.db")
    with TestClient(app.app) as c:
        c.post("/api/hens", headers=admin, json=dict(tag="H01", name="Test"))
        c.post(
            "/api/events",
            headers=device,
            json=dict(id="nest", kind="eggs_visible", value=3),
        )
    with TestClient(app.app) as c:
        assert c.get("/api/state", headers=admin).json()["hens"][0]["tag"] == "H01"
        assert c.get("/api/production", headers=admin).json()["balance"] == 3
        reset = {"confirmation": "RESET"}
        assert c.post("/api/reset", headers=device, json=reset).status_code == 401
        assert c.post("/api/reset", headers=admin, json={}).status_code == 422
        assert (
            c.post(
                "/api/reset", headers=admin, json={"confirmation": "wrong"}
            ).status_code
            == 422
        )
        assert c.get("/api/production", headers=admin).json()["balance"] == 3
        assert c.post("/api/reset", headers=admin, json=reset).is_success
    with TestClient(app.app) as c:
        state = c.get("/api/state", headers=admin).json()
        assert state["hens"] == [] and state["events"] == [] and not state["latest"]
        assert c.get("/api/production", headers=admin).json()["history"] == []
    assert app.DB.is_file()
