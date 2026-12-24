"""Real WebAssembly detector with a simulated camera and isolated farm storage."""
import os
import secrets
import socket
import sys
import tempfile
import threading
from pathlib import Path
import uvicorn
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
data = tempfile.TemporaryDirectory()
os.environ.update(ADMIN_TOKEN=secrets.token_hex(32), DEVICE_TOKEN=secrets.token_hex(32),
                  MONGODB_URI="", DATA_DIR=data.name)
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
        page = browser.new_page(viewport={"width":390,"height":844}, is_mobile=True,has_touch=True)
        errors = []
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("console", lambda m: print(m.text[:250]) if m.type=="error" else None)
        page.set_default_timeout(15000)
        page.add_init_script("""navigator.mediaDevices.getUserMedia=async opts=>{
          const img=new Image();
          img.src=window.fixture||'/static/coop.webp';
          await img.decode();
          const canvas=document.createElement('canvas');
          canvas.width=img.width; canvas.height=img.height;
          const draw=()=>canvas.getContext('2d').drawImage(img,0,0);
          draw();
          window.stream=canvas.captureStream(10);
          setInterval(draw,100);
          return window.stream;
        }""")
        page.goto(url+"/dashboard")
        assert page.request.get(url+"/api/mobile/model").status==401
        assert page.request.post(url+"/api/mobile/counts",data={"birds":1,"eggs":2}).status==401
        page.locator("[name=key]").fill(os.environ["ADMIN_TOKEN"])
        page.get_by_text("Sign in").click()
        has_base = app.model_store.local_info()["sha256"] == app.TRIAL_BASE
        if os.environ.get("PRACTICE_PHOTO"):
            page.locator("#photo-file").set_input_files(os.environ["PRACTICE_PHOTO"])
            page.wait_for_function("()=>document.querySelector('#camera-status').textContent.startsWith('Photo ·')",timeout=125000)
            print("Local photo",page.locator("#camera-status").inner_text(),page.locator("#detection-info").inner_text())
            assert ("Combined · Detailed" if has_base else "Standard") in page.locator("#detection-info").inner_text()
            assert page.locator("#sync-counts").is_disabled()
            assert page.locator("#monitor-birds").is_disabled()
            assert page.locator("#watch").is_hidden()
            assert page.locator("#pause-clip").is_hidden()
            assert page.evaluate("""() => {
                const a=document.querySelector(".local-photo").getBoundingClientRect();
                const b=document.querySelector("#preview").getBoundingClientRect();
                return a.width>0 && document.body.scrollWidth<=innerWidth &&
                    ["x","y","width","height"].every(k=>Math.abs(a[k]-b[k])<1)
            }""")
            page.locator("#camera-toggle").click()
            assert page.locator(".local-photo").count()==0
        page.evaluate("""() => {
          const ctx = CanvasRenderingContext2D.prototype;
          const original = ctx.fillText;
          ctx.fillText = function(label, ...args) {
            if (/standing|pecking|walking|uncertain/.test(label)) window.hasAction = true;
            return original.call(this, label, ...args);
          };
        }""")
        if os.environ.get("PRACTICE_VIDEO"):
            page.locator("#clip-file").set_input_files(os.environ["PRACTICE_VIDEO"])
            page.locator("#watch").wait_for()
            assert page.locator("#pause-clip").inner_text() == "Play"
            assert page.locator("#sync-counts").is_disabled()
            assert page.locator("#monitor-birds").is_disabled()
            print(page.locator("#camera-status").inner_text())
            page.locator("#draw-target").select_option("Feeder")
            page.locator("#preview").drag_to(page.locator("#preview"),
                source_position={"x":12,"y":12},target_position={"x":80,"y":80})
            page.get_by_text("Feeder marked",exact=False).wait_for()
            page.evaluate("""() => {
              window.timing = {frames:0, checks:0, top:[], bottom:[]};
              const video=document.querySelector(".feed video");
              const t=window.timing;
              const changes=new MutationObserver(()=>t.checks++);
              changes.observe(document.querySelector("#camera-status"),{childList:true});
              function frame(){
                t.frames++;
                t.top.push(document.querySelector("#preview").getBoundingClientRect().top);
                t.bottom.push(document.querySelector("#sync-note").getBoundingClientRect().top);
                if(t.frames < 180) video.requestVideoFrameCallback(frame);
              }
              video.requestVideoFrameCallback(frame);
            }""")
            page.locator("#pause-clip").click()
            page.wait_for_timeout(4000)
            sample=page.evaluate("""() => {
              const {frames,checks,top,bottom}=window.timing;
              const shift=items=>Math.max(...items)-Math.min(...items);
              return {frames,checks,top:shift(top),bottom:shift(bottom)};
            }""")
            print("Playback measurements",sample, page.locator("#detection-info").inner_text())
            assert sample["frames"]>sample["checks"]>0 and sample["top"]<1 and sample["bottom"]<1
            if has_base:
                assert page.locator("#camera-status").inner_text().endswith("· Combined")
                assert "Combined · Live trial" in page.locator("#detection-info").inner_text()
            page.locator("#pause-clip").click()
            assert page.locator("#pause-clip").inner_text() == "Resume"
            assert page.evaluate("document.body.scrollWidth <= innerWidth")
            print(page.locator("#actions-now").inner_text()[:350])
            with page.expect_download() as dl:
                page.locator("#actions-save").click()
            assert "Isolation" in Path(dl.value.path()).read_text()
            page.locator("#camera-toggle").click()
            assert page.locator("#camera-toggle").inner_text() == "Start camera"
        # Exercise the mobile fallback for browsers that cannot create a bitmap from video.
        page.evaluate("window.createImageBitmap = undefined")
        page.locator("#camera-toggle").click()
        def live():
            page.wait_for_function("""()=>/Live|unavailable|Cannot/.test(document.querySelector('#camera-status').textContent)""")
            status=page.locator("#camera-status").inner_text()
            print(status,page.locator("#detection-info").inner_text())
            assert status.startswith("Live")
        live()
        if has_base:
            assert "Combined · Live trial" in page.locator("#detection-info").inner_text()
        assert page.locator(".feed video").is_visible()
        page.locator(".pair-check summary").click()
        assert "Two boxes in" in page.locator("#pair-tally").inner_text()
        page.locator("#pair-reset").click()
        page.locator(".pair-check summary").click()
        assert page.evaluate("""() => {
            const a = document.querySelector(".feed video").getBoundingClientRect();
            const b = document.querySelector("#preview").getBoundingClientRect();
            return ["x","y","width","height"].every(k=>Math.abs(a[k]-b[k])<1);
        }""")
        if os.environ.get("WATCH_CAPTURE"):
            page.locator("#camera").screenshot(path=os.environ["WATCH_CAPTURE"])
        status = page.locator("#camera-status").inner_text()
        assert "Birds " in status and "Eggs " in status and (" · model" in status or status.endswith(("packaged", "reference", "· Combined")))
        if status.endswith("packaged"):
            assert "Birds 2" in status
        assert page.request.get(url+"/api/mobile/behaviour").status == 401
        page.locator("#behaviour-preview").check()
        page.wait_for_function("""() => farm && document.querySelector('#behaviour-status').textContent.includes('Research preview')""")
        page.wait_for_function("""() => window.hasAction === true""")
        page.locator("#behaviour-preview").uncheck()
        assert page.locator("#behaviour-status").inner_text() == ""
        print("Behaviour classifier returned an on-device label")
        page.wait_for_timeout(300)
        with app.connect() as db:
            assert db.execute("SELECT COUNT(*) FROM events").fetchone()[0]==0
        if os.environ.get("EGG_FRAME"):
            page.route("**/fixture.jpg",lambda route:route.fulfill(path=os.environ["EGG_FRAME"]))
            page.evaluate("window.fixture='/fixture.jpg'")
        page.locator("#flip").click()
        live()
        page.locator("#egg-check").check()
        page.get_by_text("Possible eggs", exact=False).wait_for()
        assert page.locator("#sync-counts").is_disabled()
        page.locator("#egg-check").uncheck()
        page.locator("#sync-counts").check()
        page.get_by_text("Saved to farm",exact=False).wait_for()
        with app.connect() as db:
            assert db.execute("SELECT COUNT(*) FROM events").fetchone()[0]>=2
            if os.environ.get("EGG_FRAME"):
                assert db.execute("SELECT balance FROM nest").fetchone()[0]>0
        page.locator("#camera-toggle").click()
        page.locator("#detector-mode").select_option("standard")
        page.locator("#camera-toggle").click()
        live()
        assert "Standard" in page.locator("#detection-info").inner_text()
        if has_base:
            page.locator("#camera-toggle").click()
            page.route("**/api/mobile/combined/*", lambda r: r.fulfill(status=404))
            page.locator("#detector-mode").select_option("combined")
            page.locator("#camera-toggle").click()
            live()
            assert "Standard · Trial unavailable" in page.locator("#detection-info").inner_text()
        assert not errors,errors
        page.get_by_text("Settings",exact=True).click()
        page.wait_for_function("()=>window.stream.getTracks()[0].readyState==='ended'")
        browser.close()
        print("Mobile camera test passed")
finally:
    server.should_exit=True
    thread.join(timeout=5)
    data.cleanup()
