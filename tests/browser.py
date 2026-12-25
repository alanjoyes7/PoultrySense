"""Exercise the isolated contributor form in Chrome with a disposable inbox."""

import socket
import tempfile
import threading
import time
import sys
from pathlib import Path

import uvicorn
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from media_samples import movie
from sharing import contribution_app

with tempfile.TemporaryDirectory() as td:
    base = Path(td)
    archive = base / "test.zip"
    archive.write_bytes(b"test data")
    portal = contribution_app("upload", "train", base / "inbox", archive)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.listen()
    server = uvicorn.Server(uvicorn.Config(portal, log_level="error"))
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [sock]}, daemon=True
    )
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.02)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome")
            for width in [1366, 390]:
                page = browser.new_page(viewport={"width": width, "height": 900})
                page.set_default_timeout(5000)
                page.goto(f"http://127.0.0.1:{port}")
                assert page.evaluate("document.body.scrollWidth<=innerWidth")
                page.locator("#code").fill("upload")
                page.locator("#clips").set_input_files(
                    {
                        "name": "test.mp4",
                        "mimeType": "video/mp4",
                        "buffer": movie(),
                    }
                )
                page.get_by_text("Send files").click()
                page.get_by_text("1 received for review.", exact=False).wait_for()
                page.locator("#trainer").fill("train")
                with page.expect_download() as download:
                    page.get_by_text("Get dataset").click()
                assert download.value.path().read_bytes() == archive.read_bytes()
                page.close()
            browser.close()
        assert len(list((base / "inbox").glob("*.mp4"))) == 2
        print("Desktop and mobile contributor checks passed")
    finally:
        server.should_exit = True
        thread.join(timeout=3)
