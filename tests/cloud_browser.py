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
from media_samples import movie, training_zip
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
        assert friend.request.post(url + "/api/guests", data={"name":"Guest"}).status == 401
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
        owner.locator("#new-guest input").fill("Test farmer")
        owner.get_by_text("Add guest").click()
        owner.get_by_text("Grant camera access").click()
        invitation = owner.locator("#inbox textarea").input_value()
        token = invitation.split("Camera pass: ")[1]
        guest = browser.new_page(viewport={"width":390, "height":844})
        guest.goto(url+"/dashboard")
        guest.locator("[name=key]").fill(token)
        guest.get_by_text("Sign in").click()
        guest.get_by_text("Start camera", exact=True).wait_for()
        assert not guest.locator("#production").is_visible()
        assert not guest.locator("#sync-counts").is_visible()
        guest.evaluate(Path(__file__).with_name("practice_camera.js").read_text(encoding="utf8"))
        guest.locator("#camera-toggle").click()
        guest.locator("#watch summary").click(timeout=15000)
        assert guest.locator('button[data-tool="save"]').is_hidden()
        assert guest.locator("#activity-options").is_visible()
        assert guest.locator("#monitor-birds").is_disabled()
        guest.locator("#camera-toggle").click()
        headers = {"Authorization": "Bearer " + token}
        assert guest.request.get(url+"/api/mobile/model",headers=headers).status == 200
        for endpoint in ("state","guests","production"):
            assert guest.request.get(url+"/api/"+endpoint,headers=headers).status == 401
        assert guest.request.post(url+"/api/mobile/counts",headers=headers,data={"birds":1,"eggs":2}).status == 401
        owner.get_by_text("Revoke access").click()
        owner.get_by_text("Grant camera access").wait_for()
        assert guest.request.get(url+"/api/mobile/model",headers=headers).status == 401
        guest.close()
        owner.get_by_text("Remove guest").click()
        owner.get_by_text("No guests yet.").wait_for()
        owner.get_by_text("Start sharing", exact=True).click()
        codes = owner.locator("#share-controls code")
        assert codes.first.inner_text() == url + "/contribute"
        key = codes.nth(1).inner_text()
        friend.goto(url + "/contribute")
        friend.locator(".theme-trigger").click()
        friend.get_by_role("button", name="Amber glass").click()
        assert friend.locator("html").get_attribute("data-theme") == "Amber"
        friend.locator("#code").fill(key)
        clip = movie()
        friend.locator("#clips").set_input_files(
            {"name": "test.mp4", "mimeType": "video/mp4", "buffer": clip}
        )
        friend.get_by_text("Send files").click()
        friend.get_by_text("1 received for review.", exact=False).wait_for()
        owner.get_by_text("Refresh inbox").click()
        with owner.expect_download() as d:
            owner.get_by_text("Download clip").click()
        assert d.value.path().read_bytes() == clip
        friend.locator("#clips").set_input_files("static/coop.webp")
        friend.get_by_text("Send files").click()
        friend.get_by_text("1 received for review.", exact=False).wait_for()
        owner.get_by_text("Refresh inbox").click()
        with owner.expect_download() as photo:
            owner.get_by_text("Download photo").click()
        assert photo.value.path().read_bytes().startswith(b"\xff\xd8\xff")
        archive = training_zip()
        owner.locator("#share-controls input").set_input_files(
            {
                "name": "PoultrySense-Shed.zip",
                "mimeType": "application/zip",
                "buffer": archive,
            }
        )
        owner.get_by_text("Replace the reviewed", exact=False).wait_for()
        owner.get_by_text("Enable training downloads").click()
        owner.get_by_text("Disable training downloads").wait_for()
        friend.locator("#trainer").fill(codes.nth(2).inner_text())
        with friend.expect_download() as d:
            friend.get_by_text("Get dataset").click()
        assert d.value.path().read_bytes() == archive
        owner.get_by_text("Stop sharing").click()
        owner.get_by_text("Start sharing", exact=True).wait_for()
        friend.get_by_text("Get dataset").click()
        friend.get_by_text("Check your invitation code.").wait_for()
        assert not errors, errors
        browser.close()
        print("Cloud dashboard and mobile contributor round trip passed")
finally:
    server.should_exit = True
    thread.join(timeout=4)
