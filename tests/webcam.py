"""Opt-in test using the real local webcam and a temporary database."""

from pathlib import Path
import secrets, os, subprocess, tempfile, time
import httpx
from playwright.sync_api import sync_playwright

url = "http://127.0.0.1:18765"
key = secrets.token_hex(32)
with tempfile.TemporaryDirectory() as tmp:
    env = dict(
        os.environ, ADMIN_TOKEN=key, DEVICE_TOKEN=secrets.token_hex(32), DATA_DIR=tmp
    )
    proc = subprocess.Popen(
        [
            str(Path(".edge/Scripts/python.exe").resolve()),
            "start.py",
            "--camera",
            "--port",
            "18765",
        ],
        env=env,
    )
    try:
        with httpx.Client(base_url=url, trust_env=False) as client:
            for _ in range(80):
                try:
                    if client.get("/health").is_success:
                        break
                except httpx.ConnectError:
                    time.sleep(0.2)
            assert proc.poll() is None
            assert client.get("/api/camera/frame").status_code == 401
            assert client.post("/api/camera/start").status_code == 401
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="chrome")
                page = browser.new_page()
                page.on("pageerror", lambda err: print(err))
                page.goto(url + "/dashboard")
                page.locator("[name=key]").fill(key)
                page.get_by_text("Sign in").click()
                page.get_by_text("Start camera", exact=True).click()
                page.locator("#preview").wait_for(state="visible", timeout=35000)
                print(page.locator("#camera-status").inner_text())
                auth = {"Authorization": "Bearer " + key}
                for _ in range(35):
                    if (
                        client.get("/api/state", headers=auth).json()["visible"][
                            "eggs_visible"
                        ]
                        is not None
                    ):
                        break
                    time.sleep(0.3)
                else:
                    raise RuntimeError("No stable count from webcam")
                page.get_by_text("Stop camera", exact=True).click()
                page.locator("#preview").wait_for(state="hidden")
                time.sleep(1)
                assert client.get("/api/camera/frame", headers=auth).status_code == 409
                browser.close()
                print("Live camera authentication, video, count and stop checks passed")
    finally:
        proc.terminate()
        proc.wait()
