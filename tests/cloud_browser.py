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
        friend.locator("#drawer [data-demo]").click()
        friend.locator("#demo button.primary").click()
        assert friend.locator("form:invalid").count() == 1
        friend.locator("[name=name]").fill("Test farmer")
        friend.locator("[name=email]").fill("farmer@example.org")
        friend.locator("#demo button.primary").click()
        friend.get_by_text("Demo request saved").wait_for()
        assert friend.request.get(url + "/api/demo").status == 401
        friend.keyboard.press("Escape")
        owner.locator("header .actions a").click()
        owner.locator("[name=key]").fill(os.environ["ADMIN_TOKEN"])
        owner.get_by_text("Sign in").click()
        owner.get_by_text("Settings", exact=True).click()
        owner.get_by_text("farmer@example.org", exact=False).wait_for()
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
        headers = {"Authorization": "Bearer " + token}
        assert guest.request.get(url+"/api/mobile/model",headers=headers).status == 200
        for endpoint in ("state","demo","production"):
            assert guest.request.get(url+"/api/"+endpoint,headers=headers).status == 401
        assert guest.request.post(url+"/api/mobile/counts",headers=headers,data={"birds":1,"eggs":2}).status == 401
        owner.get_by_text("Revoke access").click()
        owner.get_by_text("Grant camera access").wait_for()
        assert guest.request.get(url+"/api/mobile/model",headers=headers).status == 401
        guest.close()
        owner.get_by_text("Delete request").click()
        owner.get_by_text("No requests yet.").wait_for()
        owner.get_by_text("Start sharing", exact=True).click()
        codes = owner.locator("#share-controls code")
        assert codes.first.inner_text() == url + "/contribute"
        key = codes.nth(1).inner_text()
        friend.goto(url + "/contribute")
        friend.locator("#code").fill(key)
        clip = b"0000ftypisom0000000000"
        friend.locator("#clips").set_input_files(
            {"name": "test.mp4", "mimeType": "video/mp4", "buffer": clip}
        )
        friend.get_by_text("Send videos").click()
        friend.get_by_text("1 received for review.", exact=False).wait_for()
        owner.get_by_text("Refresh inbox").click()
        with owner.expect_download() as d:
            owner.get_by_text("Download clip").click()
        assert d.value.path().read_bytes() == clip
        archive = b"PK\x03\x04" + b"x" * 48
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
