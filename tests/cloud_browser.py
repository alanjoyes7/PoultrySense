"""Browser test of the hosted experience with no network database or real media."""

import os
import secrets
import socket
import sys
import threading
from pathlib import Path

import mongomock
import uvicorn
from mongomock.gridfs import enable_gridfs_integration
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mongo_store

enable_gridfs_integration()
os.environ.update(
    ADMIN_TOKEN=secrets.token_hex(32),
    DEVICE_TOKEN=secrets.token_hex(32),
    MONGODB_URI="mongodb://localhost",
)
mongo_store.MongoClient = lambda *args, **kwargs: mongomock.MongoClient()
mongo_store.Farm.transaction = lambda self, fn: fn(None)
import app

sock = socket.socket()
sock.bind(("127.0.0.1", 0))
url = "http://127.0.0.1:" + str(sock.getsockname()[1])
sock.listen()
server = uvicorn.Server(uvicorn.Config(app.app, log_level="error"))
thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
thread.start()
try:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        owner = browser.new_page()
        friend = browser.new_page(viewport={"width": 390, "height": 844})
        errors = []
        for page in (owner, friend):
            page.set_default_timeout(6000)
            page.on("pageerror", lambda error: errors.append(str(error)))
        owner.on("dialog", lambda d: d.accept())
        owner.goto(url)
        assert owner.locator("html").get_attribute("data-theme") == "Lagoon"
        owner.get_by_role("button", name="Change theme").click()
        owner.get_by_role("button", name="Glacier glass").click()
        assert owner.locator("html").get_attribute("data-theme") == "Glacier"
        owner.locator(".theme-trigger").click()
        owner.keyboard.press("Escape")
        assert owner.locator("#themes").is_hidden()
        owner.get_by_role("switch").click()
        owner.locator("#expand").click()
        assert owner.locator("#zoom .tracking").count() == 0
        owner.keyboard.press("Escape")
        owner.locator(".steps button").last.click()
        assert owner.locator(".scene.active").inner_text().endswith("20 eggs")
        owner.locator("summary").first.click()
        owner.locator("summary").last.click()
        assert owner.locator("details[open]").count() == 1
        friend.goto(url)
        assert friend.evaluate("document.documentElement.scrollWidth <= innerWidth")
        friend.locator("#menu").click()
        friend.locator("#drawer a[href='/dashboard']").click()
        friend.locator("[name=key]").wait_for()
        assert friend.request.post(url + "/api/demo").status == 404
        assert friend.request.post(url + "/api/guests", data={"name":"Guest"}).status == 404
        owner.locator("header .actions a").click()
        assert owner.locator("html").get_attribute("data-theme") == "Glacier"
        owner.locator("[name=key]").fill(os.environ["ADMIN_TOKEN"])
        owner.get_by_text("Sign in").click()
        owner.locator("#egg-graphs svg").first.wait_for()
        assert owner.evaluate("sessionStorage.getItem('keyFarm') === null")
        assert os.environ["ADMIN_TOKEN"] not in owner.evaluate("JSON.stringify(sessionStorage)")
        assert "ps_session" not in owner.evaluate("document.cookie")
        owner.reload()
        owner.locator("#egg-graphs svg").first.wait_for()
        owner.locator('.chart-choice [data-chart="collected"]').click()
        assert owner.locator("#egg-graphs svg").first.is_hidden()
        assert owner.locator("#egg-graphs svg").last.is_visible()
        for width in [320, 390, 768, 851, 1024, 1366]:
            owner.set_viewport_size({"width":width, "height":940})
            assert owner.evaluate("document.documentElement.scrollWidth <= innerWidth")
            # Sample both cards in the same frame, including during entry.
            camera, production = owner.evaluate("""() => ['camera','production'].map(id => {
                const {y,height} = document.getElementById(id).getBoundingClientRect();
                return {y,height};
            })""")
            if width > 850:
                assert abs(camera["y"] - production["y"]) < 1
            else:
                assert production["y"] >= camera["y"] + camera["height"]
        owner.get_by_text("Settings", exact=True).click()
        assert not errors, errors
        browser.close()
        print("Cloud dashboard and owner access passed")
finally:
    server.should_exit = True
    thread.join(timeout=4)
