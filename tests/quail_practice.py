"""Run the actual dashboard in a throwaway Chrome session with simulated observations."""

import csv
import json
import os
import secrets
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def seed(app):
    now = int(time.time())
    events = []
    behaviour = []

    def log(tag, age, kind, value):
        events.append((f"seed_{tag}_{len(events)}", now - age, kind, tag, value))

    with app.connect() as db:
        db.executemany(
            "INSERT INTO hens(tag,name,marker) VALUES(?,?,?)",
            [("Q01", "Pip", 0), ("Q02", "Fern", None), ("Q03", "Ash", None)],
        )
        for tag in ("Q01", "Q02"):
            for day in range(6):
                low = tag == "Q01" and day == 0
                for i in range(24):
                    log(tag, day * app.DAY + i * 30, "activity", 0 if low else 60)
                    values = dict(walking=1, resting=26, eating=0, drinking=0, uncertain=3,
                                  peers=30, apart=23) if low else dict(
                        walking=12, resting=8, eating=4, drinking=2, uncertain=4, peers=30, apart=1)
                    behaviour.append((json.dumps(values), events[-1][0]))
                for hour in range(1, 6):
                    for i in range(12):
                        log(
                            tag,
                            day * app.DAY + hour * 3600 + 300 + 30 * i,
                            "activity",
                            15 if low else 60,
                        )
                for hour in (2, 11):
                    log(tag, day * app.DAY + hour * 3600, "intake", 3 if low else 10)
            for day in range(1, 8):
                skipped = tag == "Q01" and day <= 2
                log(
                    tag, day * app.DAY, "no_egg" if skipped else "egg", int(not skipped)
                )
        db.executemany(
            "INSERT INTO events(id,t,kind,tag,value) VALUES(?,?,?,?,?)", events
        )
        db.executemany("UPDATE events SET behaviour=? WHERE id=?", behaviour)


def practice(app, check):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app.app, log_level="error"))
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(0.05)
            if not server.started:
                raise RuntimeError("Practice server failed to start")
            seed(app)
            camera = (
                Path(__file__)
                .with_name("practice_camera.js")
                .read_text(encoding="utf8")
            )
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    channel="chrome", headless=check, args=["--deny-permission-prompts"]
                )
                page = browser.new_page(no_viewport=True)
                page.set_default_timeout(10000)
                page.route("**/api/mobile/combined/*", lambda r: r.fulfill(status=404))
                page.route(
                    url + "/api/mobile/model",
                    lambda r: r.fulfill(
                        body="practice", headers={"X-Model-Version": "Simulated"}
                    ),
                )
                page.add_init_script(f"""if(location.origin==='{url}' && location.pathname==='/dashboard'){{
                    document.addEventListener('DOMContentLoaded',()=>({camera})());
                }}""")
                page.goto(url + "/dashboard")
                page.locator("[name=key]").fill(app.ADMIN)
                page.get_by_text("Sign in").click()
                page.locator("#camera-toggle").click()
                page.locator("#watch summary").click()
                page.locator("#monitor-birds").check()
                results = page.locator("#track-results")
                results.get_by_text("Q01", exact=False).wait_for()
                print(
                    "Practice running. Link Track 2 to Fern (Q02). Close Chrome to discard data."
                )
                if check:
                    page.locator("#track-number").select_option(label="Track 2")
                    page.locator("#track-bird").select_option("Q02")
                    page.locator("#link-bird").click()
                    results.get_by_text("2 of 2 linked").wait_for()
                    heading = page.locator("#watch summary")
                    assert "2 linked" in heading.inner_text()
                    heading.click()
                    page.get_by_role("button", name="Overlap", exact=True).click()
                    page.get_by_text("Camera tools · No birds linked", exact=True).wait_for()
                    heading.click()
                    results.get_by_text("0 of 2 linked", exact=False).wait_for()
                    page.get_by_role("button", name="Separate", exact=True).click()
                    results.get_by_text("Q01", exact=False).wait_for()
                    assert "Q02" not in results.inner_text()
                    page.get_by_role("button", name="Hide marker", exact=True).click()
                    results.get_by_text("0 of 2 linked", exact=False).wait_for()
                    page.get_by_role("button", name="Empty", exact=True).click()
                    results.get_by_text("0 of 0 linked", exact=False).wait_for()
                    page.locator("[data-page=Flock]").click()
                    page.locator("[data-filter=check]").click()
                    assert page.locator(".daily-review [data-hen]").count() == 1
                    assert page.locator("[data-hen=Q01]").is_visible()
                    with page.expect_download() as saved:
                        page.locator("[data-download-review]").click()
                    with saved.value.path().open(encoding="utf-8-sig", newline="") as raw:
                        rows = {row["bird_tag"]: row for row in csv.DictReader(raw)}
                    assert set(rows) == {"Q01", "Q02", "Q03"}
                    assert rows["Q01"]["review"] == "Inspect"
                    assert rows["Q01"]["recent_movement_pct"] in ("0", "0.0")
                    assert rows["Q02"]["matched_hours"] == "6"
                    assert rows["Q03"]["recent_movement_pct"] == ""
                    assert rows["Q03"]["confirmed_eggs_24h"] == ""
                    assert rows["Q03"]["feed_removed_g_24h"] == ""
                    assert rows["Q03"]["laying_days_previous_7"] == ""
                    assert all(r["keeper_findings"] == "" for r in rows.values())
                    page.locator("[data-filter=gaps]").click()
                    assert page.locator("[data-hen=Q03]").is_visible()
                    page.locator("[data-filter=all]").click()
                    for tag, expected in [
                        ("Q01", "Inspect"),
                        ("Q02", "In range"),
                        ("Q03", "Unknown"),
                    ]:
                        page.locator(f"[data-hen={tag}]").click()
                        review = page.locator(".health-review")
                        assert expected in review.inner_text(), review.inner_text()
                        assert review.locator(".health-check").count() == 4
                        assert review.locator(".pattern").count() == 5
                        review.locator(".routine-graphs summary").click()
                        assert review.locator(".routine-trend").count() == 8
                        if tag == "Q01":
                            page.evaluate("""() => {
                                window.print=()=>window.printed=document.querySelectorAll("#bird-print meter").length;
                            }""")
                            review.locator("[data-print-bird]").click()
                            assert page.evaluate("window.printed > 0 && !document.querySelector('#bird-print')")
                            page.emulate_media(media="print")
                            page.evaluate("""() => {
                                window.print = () => {
                                    window.reportCopy = document.querySelector("#bird-print").cloneNode(true);
                                };
                                document.querySelector("[data-print-bird]").click();
                                document.body.append(window.reportCopy);
                            }""")
                            assert page.locator("#bird-print").is_visible()
                            assert page.locator("#bird-print .routine-trend").count() == 8
                            assert page.pdf(format="A4").startswith(b"%PDF")
                            page.evaluate("document.querySelector('#bird-print').remove()")
                            page.emulate_media(media="screen")
                            assert "Routine match 0/100" in review.inner_text()
                            assert "Check · 76.7%" in review.inner_text()
                        if tag == "Q02":
                            assert "Routine match 100/100" in review.inner_text()
                        if tag == "Q03":
                            assert "Building baseline" in review.inner_text()
                        page.keyboard.press("Escape")
                    page.locator("[data-page=Settings]").click()
                    page.evaluate("""() => {
                        window.alertCount = 0;
                        Notification.requestPermission = async () => "granted";
                        ServiceWorkerRegistration.prototype.showNotification = async function(){
                          window.alertCount++;
                        };
                    }""")
                    page.locator("[data-notify-bird]").click()
                    page.get_by_text("Turn off tab alerts").wait_for()
                    assert page.evaluate("""() => {
                        for (const status of ["Normal","Watch","Watch","Inspect","Inspect"])
                          notifyChanges([{tag:"Q02",status}]);
                        return window.alertCount;
                    }""")==2
                    page.locator("[data-notify-bird]").click()
                    print("Practice identity, profiles, print preparation and simulated notifications passed")
                    browser.close()
                else:
                    page.wait_for_event("close", timeout=0)
        finally:
            server.should_exit = True
            thread.join(timeout=5)


if __name__ == "__main__":
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    with tempfile.TemporaryDirectory(prefix="quail-practice-") as folder:
        os.environ.update(
            ADMIN_TOKEN=secrets.token_hex(32),
            DEVICE_TOKEN=secrets.token_hex(32),
            MONGODB_URI="",
            REQUIRE_MONGO="",
            RENDER="",
            DATA_DIR=folder,
        )
        import app

        if app.mongo is not None or app.DB.parent != Path(folder):
            raise RuntimeError("Practice requires a temporary database")
        practice(app, "--check" in sys.argv)
