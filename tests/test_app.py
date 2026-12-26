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


def test_combined_trial_access(client, monkeypatch):
    import hashlib

    monkeypatch.delenv("DISABLE_COMBINED", raising=False)
    monkeypatch.setattr(app.model_store, "local_info", lambda: {"sha256": app.TRIAL_PARENT})
    prefix = "/api/mobile/combined/"
    assert client.get(prefix + "unknown", headers=admin).status_code == 404
    for name, sha in app.COMBINED.items():
        url = prefix + name
        assert client.get(url).status_code == 401
        res = client.get(url, headers=admin)
        assert res.status_code == 200
        assert hashlib.sha256(res.content).hexdigest() == sha
        assert "private" in res.headers["cache-control"]
        cached = {"If-None-Match": res.headers["etag"]}
        assert client.get(url, headers=cached).status_code == 401
        assert client.get(url, headers=admin | cached).status_code == 304
    monkeypatch.setattr(app.model_store, "local_info", lambda: {"sha256": "changed"})
    assert client.get(prefix + "balanced", headers=admin).status_code == 404
    assert client.get(prefix + "model5", headers=admin).status_code == 404
    monkeypatch.setenv("DISABLE_COMBINED", "1")
    assert client.get(prefix + "check", headers=admin).status_code == 404


def test_active_camera_detector(client):
    assert client.get("/api/mobile/model").status_code == 401
    assert client.get("/api/mobile/model", headers=admin).status_code == 200
    for asset in ("behaviour", "scene14"):
        assert client.get("/api/mobile/" + asset, headers=admin).status_code == 404


def test_individual_monitoring(client):
    for tag in ("A", "B"):
        assert client.post("/api/hens", headers=admin, json={"name": tag, "tag": tag}).is_success
    assert client.put("/api/hens/A/marker", headers=admin, json={"marker": 0}).is_success
    assert client.put("/api/hens/B/marker", headers=admin, json={"marker": 0}).status_code == 409
    sample = dict(tag="A", marker=0, value=0, id="M_alpha_a")
    url = "/api/mobile/activity"
    assert client.post(url, headers=device, json=sample).status_code == 401
    assert client.post(url, headers=admin, json=dict(sample, marker=1)).status_code == 409
    assert client.post(url, headers=admin, json=sample).json()["added"]
    assert not client.post(url, headers=admin, json=sample).json()["added"]
    assert client.post(url, headers=admin, json=dict(sample, value=101)).status_code == 422
    assert client.post("/api/eggs", headers=admin,
                       json=dict(tag="A", kind="no_egg", id="none")).is_success
    a,b = client.get("/api/state", headers=admin).json()["hens"]
    assert a["recent_activity"] == 0 and b["recent_activity"] is None
    assert a["laying"][0]["eggs"] == 0 and b["laying"][0]["eggs"] is None
    assert client.post("/api/eggs", headers=admin,
                       json=dict(tag="A", kind="egg", id="one")).is_success
    assert client.get("/api/state", headers=admin).json()["hens"][0]["laying"][0]["eggs"] == 1
    assert client.get("/api/production", headers=admin).json()["balance"] == 0


def test_stillness_missing_data_and_laying_change():
    now = 1800000000
    def describe(motion, laying=()):
        samples = [dict(id=f"M_run_{i}", kind="activity", t=now-i*30, value=0)
                   for i in motion]
        checks = [dict(kind=kind, t=now-day*app.DAY) for day, kind in laying]
        return app.describe({"tag": "A"}, now, [], samples[0]["t"] if samples else None, samples + checks)
    quiet = describe(range(11))
    assert quiet["signals"][0]["state"] == "Inspect"
    assert describe(range(5, 17))["signals"][0]["state"] == "Unknown"
    assert not quiet["laying_checked_24h"]
    assert describe([], [(0, "no_egg")])["laying_checked_24h"]
    assert quiet["still_seconds"] == 300 and quiet["status"] == "Inspect"
    assert describe([0, 1, 2, 8, 9, 10])["still_seconds"] == 60
    assert describe(range(40, 55))["status"] == "Unseen"
    usual = [(day, "egg") for day in (3, 5, 6)]
    assert describe([], usual)["status"] == "Learning"
    missing = describe([], usual + [(1, "no_egg"), (2, "no_egg")])
    assert missing["status"] == "Inspect" and "without an egg" in missing["reason"]
    hours = [dict(d=d, h=h, activity=20 if d == 0 else 70, visits=1)
             for d in range(4) for h in range(4)]
    assert app.describe({"tag":"A"}, now, hours, now, [])["status"] == "Watch"


def test_observation_gaps_preserve_earlier_warnings():
    now = 1800000000
    for visits, expected in [(2, "Watch"), (1, "Inspect"), (0, "Watch")]:
        hours = [dict(d=d, h=h, activity=25 if d == 0 else 70, visits=visits if d == 0 else 2)
                 for d in range(4) for h in range(4)]
        bird = app.describe({"tag": "Q1"}, now, hours, now - 1000, [])
        assert bird["status"] == expected
        assert "15 minutes" in bird["reason"] and "Activity" in bird["reason"]
        assert bird["recent_activity"] is None and bird["still_seconds"] == 0
        if not visits:
            assert "Check station coverage" in bird["reason"]
    # Missing one 30-second browser report must break a continuous stillness alert.
    records = [dict(id=f"M_run_{i}", kind="activity", t=now-i*30, value=0)
               for i in range(12) if i != 2]
    bird = app.describe({"tag": "Q1"}, now, [], now, records)
    assert bird["still_seconds"] == 30 and bird["status"] == "Learning"
    records[1]["id"] = "M_other_1"
    assert app.describe({"tag": "Q1"}, now, [], now, records)["still_seconds"] == 0


def test_compare_same_hours_only():
    now = 1800000000
    def check(rows):
        return app.describe({"tag": "Q1"}, now, rows, now, [])
    today = [dict(d=0,h=h,activity=20,visits=0) for h in range(4)]
    # Ten observations in four hours each day still give only two
    # comparable hours. An afternoon gap must not create a warning.
    partial = [dict(d=d,h=h,activity=80,visits=3) for d in range(1,5) for h in range(2,6)]
    insufficient = check(today + partial)
    assert insufficient["status"] == "Learning" and insufficient["baseline"] is None
    # The two extra active hours on previous days must not inflate the baseline.
    reference = [dict(d=d,h=h,activity=100 if h>3 else 20,visits=1)
                 for d in range(1,5) for h in range(6)]
    result = check(list(reversed(today + reference)))
    assert result["status"] == "Normal" and result["baseline"] == 20
    assert result["matched_hours"] == [0,1,2,3] and result["baseline_days"] == 4
    assert result["history"][1]["matched_activity"] == 20
    assert result["history"][5]["matched_activity"] is None
    assert check(today + reference + [dict(d=0,h=4,activity=20,visits=0)])["baseline"] == 36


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


def test_weighed_visits(client):
    for tag in ("A", "B"):
        client.post("/api/hens", headers=admin, json={"tag": tag, "name": tag}).raise_for_status()
    meal = dict(id="weigh1", tag="A", before_g=250, after_g=238.5, spill_g=1.5,
                confirmed_single_stable=True)
    def save(headers=admin, route="/api/intake", **changes):
        return client.post(route, headers=headers, json=meal | changes)
    assert save(headers=device).status_code == 401
    assert save(route="/api/device/intake").status_code == 401
    assert save(tag="X").status_code == 404
    for invalid in (dict(before_g=230), dict(spill_g=-1), dict(spill_g=15),
                    dict(after_g=20), dict(confirmed_single_stable=False), dict(value=100)):
        assert save(**invalid).status_code == 422
    assert save().json()["added"]
    assert not save().json()["added"]
    assert save(device, "/api/device/intake", id="weigh2", after_g=248.5).json()["added"]
    state = client.get("/api/state", headers=admin).json()
    a, b = state["hens"]
    assert a["weighed_visits"] == a["visits"] == 2
    assert a["intake_g"] == a["laying"][0]["intake_g"] == 10
    assert b["intake_g"] is None and b["weighed_visits"] == 0
    assert a["laying"][0]["eggs"] is None and a["eggs"] == 0
    assert {e["source"] for e in state["events"]} == {"manual", "scale"}
    assert client.post("/api/events", headers=device,
                       json=dict(kind="intake", tag="A", id="fake", value=30)).status_code == 422
    assert client.delete("/api/hens/A", headers=admin).is_success
    assert client.get("/api/state", headers=admin).json()["events"] == []


def test_intake_change_requires_measured_windows():
    now = 1800000000
    def inspect(days):
        points = [dict(t=now-day*app.DAY-hour*3600, kind="intake", value=grams)
                  for day, values in enumerate(days) for hour, grams in values]
        return app.describe({"tag":"A"}, now, [], None, points)
    prior = [[(0, 30), (7, 20)]] * 3
    drop = inspect([[(0, 5), (7, 10)]] + prior)
    assert drop["usual_g"] == 50 and drop["status"] == "Inspect"
    assert "Measured feed" in drop["reason"]
    assert drop["signals"][2]["state"] == "Inspect"
    assert inspect([[(0, 5)]] + prior)["signals"][2]["state"] == "Learning"
    for day in ([], [(1, 1)], [(0, 1), (3, 1)], [(0, 15), (7, 15)]):
        assert inspect([day] + prior)["status"] == "Learning"


def test_station_probe_does_not_insert(client):
    assert client.post("/api/readings", headers=device, json={}).status_code == 422
    assert client.post("/api/readings", headers=admin, json={}).status_code == 401
    with app.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM readings").fetchone()[0] == 0

def test_session_lifecycle_and_credential_separation(client, monkeypatch):
    import web_access
    now = [100.0]
    monkeypatch.setattr(web_access, "monotonic", lambda: now[0])
    monkeypatch.setattr(app, "sessions", web_access.Sessions())
    assert client.post("/api/session", headers=device).status_code == 401
    login = client.post("/api/session", headers=admin)
    assert login.is_success and login.json()["guest"] is False
    assert "HttpOnly" in login.headers["set-cookie"] and "SameSite=strict" in login.headers["set-cookie"]
    assert app.ADMIN not in login.text and app.ADMIN not in login.headers["set-cookie"]
    tab = {"X-Farm-Tab": login.json()["tab"]}
    assert client.get("/api/state").status_code == 401
    assert client.get("/api/state", headers=tab).is_success
    assert client.delete("/api/session", headers=tab).is_success
    assert client.get("/api/state", headers=tab).status_code == 401
    tab = {"X-Farm-Tab": client.post("/api/session", headers=admin).json()["tab"]}
    now[0] += web_access.LIFETIME
    assert client.get("/api/state", headers=tab).status_code == 401


def test_guest_session_revocation(client):
    assert client.post("/api/guests", headers=admin, json={"name": "Camera tester"}).is_success
    guest = client.get("/api/guests", headers=admin).json()[0]
    path = "/api/guests/" + guest["id"] + "/pass"
    invite = client.post(path, headers=admin).json()
    session = client.post("/api/session", headers={"Authorization": "Bearer " + invite["key"]}).json()
    assert session["guest"] is True
    tab = {"X-Farm-Tab": session["tab"]}
    assert client.get("/api/mobile/session", headers=tab).is_success
    assert client.get("/api/state", headers=tab).status_code == 403
    assert client.post("/api/mobile/counts", headers=tab, json={"birds": 1, "eggs": 0}).status_code == 403
    assert client.delete(path, headers=admin).is_success
    assert client.get("/api/mobile/session", headers=tab).status_code == 401


def test_throttle_window_and_secure_cookie(client, monkeypatch):
    import web_access
    attempts = web_access.Attempts()
    monkeypatch.setattr(app, "attempts", attempts)
    monkeypatch.setattr(web_access, "monotonic", lambda: 100)
    attempts.recent[("testclient", "farm")] = dict.fromkeys(range(12), 90)
    assert client.post("/api/session", headers=admin).status_code == 429
    monkeypatch.setattr(web_access, "monotonic", lambda: 151)
    assert client.post("/api/session", headers=admin).is_success
    with TestClient(app.app, base_url="https://testserver") as secure:
        assert "Secure" in secure.post("/api/session", headers=admin).headers["set-cookie"]


def test_nonnegative_camera_counts_and_strict_fields(client):
    assert client.post("/api/mobile/counts", headers=admin, json={"birds": 1, "eggs": -1}).status_code == 422
    assert client.post("/api/guests", headers=admin, json={"name": "Sam", "role": "owner"}).status_code == 422
    assert client.get("/api/guests", headers=admin).json() == []



def test_small_farm_requests(client):
    assert client.post("/api/guests", content=b" " * 65537, headers=admin).status_code == 413
    assert client.get("/api/guests", headers=admin).json() == []
