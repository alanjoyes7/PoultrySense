"""Start a disposable authenticated farm and exercise it via Chrome and HTTP."""

import os
import secrets
import subprocess
import sys
import tempfile
import time
import httpx
from playwright.sync_api import sync_playwright

url = "http://127.0.0.1:18761"
admin = secrets.token_hex(32)
device = secrets.token_hex(32)
with tempfile.TemporaryDirectory() as data:
    env = dict(
        os.environ,
        DATA_DIR=data,
        ADMIN_TOKEN=admin,
        DEVICE_TOKEN=device,
    )
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app:app", "--port", "18761"], env=env
    )
    try:
        with httpx.Client(base_url=url, trust_env=False) as http:
            for _ in range(100):
                try:
                    if http.get("/health").is_success:
                        break
                except httpx.ConnectError:
                    time.sleep(0.1)
            assert proc.poll() is None
            assert http.get("/api/state").status_code == 401
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="chrome")
                page = browser.new_page()
                page.set_default_timeout(6000)
                page.goto(url + "/dashboard")
                page.locator("[name=key]").fill(admin)
                page.get_by_text("Sign in").click()
                page.get_by_text("Farm overview").wait_for()
                headers = {"Authorization": "Bearer " + device}

                def observation(i, n):
                    http.post(
                        "/api/events",
                        headers=headers,
                        json=dict(id=str(i), kind="eggs_visible", value=n),
                    ).raise_for_status()

                for i, n in enumerate([1, 0, 1, 2]):
                    observation(i, n)
                page.get_by_text("Collect 2 eggs", exact=True).wait_for()
                assert page.locator("#egg-today").inner_text() == "2"
                page.locator("#egg-days").select_option("30")
                assert page.locator("#egg-graphs rect").count() == 60
                page.on(
                    "dialog",
                    lambda dialog: (
                        dialog.accept("RESET")
                        if dialog.type == "prompt"
                        else dialog.accept()
                    ),
                )
                page.locator("#collect").click()
                page.get_by_text("Waiting for an empty view.", exact=False).wait_for()
                assert page.locator("#egg-picked").inner_text() == "2"
                observation(4, 0)
                observation(5, 1)
                page.get_by_text("Collect 1 egg", exact=True).wait_for()
                page.locator("#undo-egg").click()
                page.get_by_text("Waiting for an empty view.", exact=False).wait_for()
                assert page.locator("#egg-today").inner_text() == "2"
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.body.scrollWidth <= innerWidth")
                page.set_viewport_size({"width": 1280, "height": 900})
                r = http.post(
                    "/api/readings",
                    headers=headers,
                    json=dict(id="one", temp=35, humidity=60, feed=7),
                )
                assert r.is_success
                page.locator("[data-refresh]").click()
                page.get_by_text("Temperature at", exact=False).wait_for()
                page.locator("[data-add]").click()
                page.locator("[name=name]").fill("Daisy")
                page.locator("[name=tag]").fill("H01")
                page.locator("#modal .primary").click()
                page.locator("[data-remove=H01]").click()
                page.get_by_text("Register your first RFID tag", exact=False).wait_for()
                page.get_by_text("Settings", exact=True).click()
                page.locator("[data-reset]").click()
                page.wait_for_function(
                    "document.querySelector('#egg-today')?.textContent === '0'"
                )
                page.get_by_text("Settings", exact=True).click()
                page.get_by_text("Sign out").click()
                page.get_by_text("Sign in").wait_for()
                browser.close()
                print("Authenticated dashboard and hardware API passed")
    finally:
        proc.terminate()
        proc.wait()
