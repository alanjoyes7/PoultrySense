from bird_health import DAY, behaviour_report, routine


def window(day, i, changed=False):
    values = (
        {
            "walking": 2,
            "resting": 24,
            "eating": 1,
            "drinking": 0,
            "uncertain": 3,
            "peers": 30,
            "apart": 24,
        }
        if changed
        else {
            "walking": 12,
            "resting": 7,
            "eating": 5,
            "drinking": 3,
            "uncertain": 3,
            "peers": 30,
            "apart": 0,
        }
    )
    return 10 * DAY - day * DAY - i * 30, values


def test_five_signals_and_concurrent_devices():
    samples = [window(d, i, d == 0) for d in range(4) for i in range(20)]
    rows = behaviour_report(samples * 2, 10 * DAY)
    assert all(row["flag"] for row in rows)
    assert all(row["history"][0]["observed"] == 600 for row in rows)
    review = routine(rows, True, True, True, True, True, True, False)
    assert review["score"] == 20
    assert len(review["changed"]) == 4


def test_missing_peers_and_zones_are_unknown():
    samples = [window(d, i) for d in range(4) for i in range(20)]
    for _, values in samples:
        values.update(peers=0, eating=None, drinking=None, uncertain=11)
    rows = behaviour_report(samples, 10 * DAY)
    assert all(row["current"] is None for row in rows[2:])
    assert not any(row["flag"] for row in rows)
    assert (
        routine(rows, False, False, False, False, False, False, False)["score"] is None
    )
    assert not any(row["flag"] for row in behaviour_report(samples[1:], 10 * DAY))


def check_sensor_packets(client, admin, device):
    client.post(
        "/api/hens", headers=admin, json={"tag": "Q1", "name": "Fern"}
    ).raise_for_status()
    client.post(
        "/api/readings",
        headers=device,
        json={"id": "shed", "temp": 37, "humidity": 81, "feed": 0.5},
    ).raise_for_status()
    for _ in range(2):
        client.post(
            "/api/device/intake",
            headers=device,
            json={
                "id": "weigh",
                "tag": "Q1",
                "before_g": 120,
                "after_g": 109,
                "spill_g": 1,
                "confirmed_single_stable": True,
            },
        ).raise_for_status()
    sample = {"tag": "Q1", "id": "M_mock_1", "value": 35, "behaviour": window(0, 0)[1]}
    for _ in range(2):
        client.post(
            "/api/mobile/activity", headers=admin, json=sample
        ).raise_for_status()
    state = client.get("/api/state", headers=admin).json()
    bird = state["hens"][0]
    assert (
        bird["intake_g"] == 10 and bird["behaviour"][0]["history"][0]["observed"] == 30
    )
    assert bird["routine"]["score"] is None and bird["status"] == "Learning"
    assert any("Temperature" in msg for msg in state["alerts"])
    sample["behaviour"]["apart"] = 32
    assert (
        client.post("/api/mobile/activity", headers=admin, json=sample).status_code
        == 422
    )


def test_uncertain_frames_cannot_imply_a_drop():
    samples = [window(d, i) for d in range(4) for i in range(20)]
    for _, values in samples[:20]:
        values.update(walking=0, resting=0, eating=0, drinking=0, uncertain=30)
    rows = behaviour_report(samples, 10 * DAY)
    assert rows[0]["current"] is None and rows[2]["current"] is None
    assert not any(row["flag"] for row in rows)
