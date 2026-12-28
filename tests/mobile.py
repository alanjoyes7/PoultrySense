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
        assert page.evaluate("self.crossOriginIsolated && typeof SharedArrayBuffer==='function'")
        automatic = os.environ.get("TEST_WEBGPU") == "1"
        if not automatic:
            page.evaluate("Object.defineProperty(navigator,'gpu',{value:undefined,configurable:true})")
        # No configuration or warm-up media should reach the farm.
        page.evaluate("""() => {
          window.benchmarks=[];
          window.Worker=class extends Worker {
            postMessage(data,...rest){
              if(data.sample) benchmarks.push(data.gpu ? 'gpu':'cpu');
              return super.postMessage(data,...rest);
            }
          };
        }""")
        runtime_requests = []
        page.on("request", lambda r: runtime_requests.append(r.url) if "/static/ort/" in r.url else None)
        assert page.request.get(url+"/api/mobile/model").status==401
        assert page.request.post(url+"/api/mobile/counts",data={"birds":1,"eggs":2}).status==401
        page.locator("[name=key]").fill(os.environ["ADMIN_TOKEN"])
        page.get_by_text("Sign in").click()
        page.locator("#open-clip").wait_for()
        assert page.locator("#detector-mode, #pair-tally, #egg-check, #behaviour-preview").count()==0
        assert page.locator("#camera button:visible").count()==2
        assets = []
        page.on("request", lambda r: assets.append(r.url) if "/api/mobile/" in r.url else None)
        if os.environ.get("PRACTICE_PHOTO"):
            page.locator("#clip-file").set_input_files(os.environ["PRACTICE_PHOTO"])
            page.wait_for_function("()=>document.querySelector('#camera-status').textContent.startsWith('Photo ·')",timeout=125000)
            print("Local photo",page.locator("#camera-status").inner_text())
            if os.environ.get("EXPECTED_PHOTO"):
                assert os.environ["EXPECTED_PHOTO"] in page.locator("#camera-status").inner_text()
            assert page.locator("#camera button:visible").count()==1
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
        if os.environ.get("HEALTH_REPLAY"):
            if os.environ.get("TRACK_LOG"):
                import json
                # No images. Replay identical final detections against two local trackers.
                page.evaluate("""() => {
                  const update = BirdTracker.prototype.update;
                  BirdTracker.prototype.update = function(boxes, now, ...rest) {
                    const result = update.call(this, boxes, now, ...rest);
                    if(this !== window.lastTracker) window.batch++;
                    window.lastTracker = this;
                    window.framesLog.push({segment:window.batch, now, boxes:structuredClone(boxes)});
                    return result;
                  };
                }""")
            for clip in os.environ["HEALTH_REPLAY"].split(os.pathsep):
                page.evaluate("window.framesLog=[];window.batch=0")
                page.locator("#clip-file").set_input_files(clip)
                page.locator("#watch").wait_for(timeout=60000)
                page.locator("#watch summary").click()
                assert page.locator("#monitor-birds").is_disabled()
                page.locator('button[data-tool="setup"]').click()
                page.locator("#step-review").check()
                page.evaluate("""() => {
                  window.checked=[];
                  const status=document.querySelector("#camera-status");
                  window.observer=new MutationObserver(()=>{
                    if(status.textContent.startsWith("Video")) checked.push(status.textContent);
                  });
                  observer.observe(status,{childList:true});
                }""")
                page.locator("#pause-clip").click()
                page.wait_for_function("""()=>checked.length>=32 ||
                    document.querySelector("#pause-clip").textContent==="Replay" """,timeout=180000)
                if page.locator("#pause-clip").inner_text()=="Pause":
                    page.locator("#pause-clip").click()
                page.evaluate("observer.disconnect()")
                if os.environ.get("TRACK_LOG"):
                    folder = Path("runs/tracking") / os.environ["TRACK_LOG"]
                    folder.mkdir(parents=True, exist_ok=True)
                    (folder / (Path(clip).stem + ".json")).write_text(
                        json.dumps(page.evaluate("framesLog")),encoding="utf8")
                print(Path(clip).name, page.evaluate("checked.length"),"checks",flush=True)
                if page.locator("#actions-save").is_enabled():
                    page.locator('button[data-tool="activity"]').click()
                    with page.expect_download() as result:
                        page.locator("#actions-save").click()
                    import csv
                    with open(result.value.path(),encoding="utf-8-sig") as stream:
                        rows=list(csv.DictReader(stream))
                    print(len(rows),"track segments",
                          {k:round(sum(float(r[k]) for r in rows),1) for k in
                           ["Walking","Resting","Uncertain","Isolation"]},flush=True)
                else:
                    print("No clear tracks",flush=True)
                page.locator("#camera-toggle").click()
                with app.connect() as db:
                    assert not db.execute("SELECT count(*) FROM events").fetchone()[0]
            assert not errors, errors
            browser.close()
            print("Private replay passed")
            sys.exit(0)
        if os.environ.get("PRACTICE_VIDEO"):
            page.locator("#clip-file").set_input_files(os.environ["PRACTICE_VIDEO"])
            page.locator("#watch").wait_for()
            assert page.locator("#pause-clip").inner_text() == "Play"
            assert page.locator("#sync-counts").is_disabled()
            assert page.locator("#monitor-birds").is_disabled()
            print(page.locator("#camera-status").inner_text())
            page.locator("#watch summary").click()
            assert page.locator("#check-time").inner_text().startswith("Last check took ")
            assert page.locator("#outline-help").is_visible()
            assert page.locator('button[data-tool="save"]').is_hidden()
            page.locator('button[data-tool="areas"]').click()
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
            print("Playback measurements",sample)
            assert sample["frames"]>sample["checks"]>0 and sample["top"]<1 and sample["bottom"]<1
            page.locator("#pause-clip").click()
            assert page.locator("#pause-clip").inner_text() == "Resume"
            page.wait_for_function("""() => document.querySelector('#camera-status')
                .textContent.startsWith('Video ·')""")
            paused_checks = page.evaluate("window.timing.checks")
            page.wait_for_timeout(650)
            assert page.evaluate("window.timing.checks") == paused_checks
            page.locator('button[data-tool="setup"]').click()
            page.locator("#step-review").check()
            page.evaluate("""() => {
              const video=document.querySelector(".feed video");
              window.observations=[video.currentTime];
              window.observeStatus=new MutationObserver(()=>{
                if(document.querySelector("#camera-status").textContent.startsWith("Video ·"))
                  observations.push(video.currentTime);
              });
              observeStatus.observe(document.querySelector("#camera-status"),{childList:true});
            }""")
            page.locator("#pause-clip").click()
            assert page.locator("#step-review").is_disabled()
            page.wait_for_function("()=>observations.length>=4",timeout=40000)
            page.locator("#pause-clip").click()
            times=page.evaluate("observations.slice()")
            print("Clip seconds checked",times)
            assert all(abs(b-a-.5)<.01 for a,b in zip(times,times[1:]))
            assert page.locator("#step-review").is_enabled()
            page.evaluate("observeStatus.disconnect()")
            page.locator("#step-review").uncheck()
            page.locator("#pause-clip").click()
            page.wait_for_function("()=>!document.querySelector('.feed video').paused")
            page.evaluate("""() => {
              Object.defineProperty(document,'hidden',{configurable:true,value:true});
              document.dispatchEvent(new Event('visibilitychange'));
              delete document.hidden;
              document.dispatchEvent(new Event('visibilitychange'));
            }""")
            assert page.locator("#pause-clip").inner_text() == "Resume"
            assert page.evaluate("document.querySelector('.feed video').paused")
            assert page.evaluate("document.body.scrollWidth <= innerWidth")
            page.locator('button[data-tool="activity"]').click()
            print(page.locator("#actions-now").inner_text()[:350])
            with page.expect_download() as dl:
                page.locator("#actions-save").click()
            assert "Isolation" in Path(dl.value.path()).read_text()
            # Check the last half-second, finish and replay from the beginning.
            page.evaluate("""async () => {
              const video=document.querySelector('.feed video');
              await new Promise(done=>{
                video.addEventListener('seeked',done,{once:true});
                video.currentTime=video.duration-.65;
              });
            }""")
            page.locator("#pause-clip").click()
            page.wait_for_function("()=>document.querySelector('#pause-clip').textContent==='Replay'")
            page.wait_for_function("()=>document.querySelector('#camera-status').textContent.startsWith('Video ·')")
            page.locator('button[data-tool="setup"]').click()
            page.locator("#step-review").check()
            page.locator("#pause-clip").click()
            page.wait_for_function("""()=>document.querySelector('.feed video').currentTime<1 &&
              document.querySelector('#clip-time').textContent.startsWith('0.0 /')""")
            page.locator("#pause-clip").click()
            page.locator("#camera-toggle").click()
            assert page.locator("#camera-toggle").inner_text() == "Start camera"
        page.locator("#camera-toggle").click()
        def live():
            page.wait_for_function("""()=>/^(Live|Detector unavailable|Cannot)/.test(document.querySelector('#camera-status').textContent)""",timeout=60000)
            status=page.locator("#camera-status").inner_text()
            print(status)
            assert status.startswith("Live")
        live()
        page.locator("#training-samples summary").click()
        assert not page.locator("#auto-samples").is_checked()
        page.locator("[data-sample=missed]").click()
        editor = page.locator("#label-editor")
        assert editor.locator("#save-labels").is_disabled()
        editor.locator("[data-mode='1']").click()
        rect = editor.locator("canvas").bounding_box()
        page.mouse.move(rect["x"]+10, rect["y"]+10)
        page.mouse.down()
        page.mouse.move(rect["x"]+40, rect["y"]+45)
        page.mouse.up()
        assert "1 eggs" in editor.locator("#editor-count").text_content()
        editor.locator("[data-mode='2']").click()
        page.mouse.click(rect["x"]+20, rect["y"]+22)
        assert "0 eggs" in editor.locator("#editor-count").text_content()
        editor.locator("#undo-box").click()
        editor.locator("input").check()
        editor.locator("#save-labels").click()
        page.wait_for_function("()=>!document.querySelector('[data-sample=missed]').disabled")
        assert "Saved with labels" in page.locator("#sample-status").text_content(), page.locator("#sample-status").text_content()
        page.locator("#auto-samples").check()
        page.wait_for_function("()=>/skipped|Already saved|2\\/80/.test(document.querySelector('#sample-status').textContent)", timeout=20000)
        page.locator("#auto-samples").uncheck()
        page.locator("#training-samples summary").click()
        assert page.locator(".feed video").is_visible()
        assert page.locator("#monitor-birds").is_hidden()
        assert page.locator("#review-options").is_hidden()
        assert page.locator("#open-clip").is_hidden()
        assert page.locator("#camera button:visible").count()==2
        assert page.evaluate("""() => {
            const a = document.querySelector(".feed video").getBoundingClientRect();
            const b = document.querySelector("#preview").getBoundingClientRect();
            return ["x","y","width","height"].every(k=>Math.abs(a[k]-b[k])<1);
        }""")
        if os.environ.get("WATCH_CAPTURE"):
            page.locator("#camera").screenshot(path=os.environ["WATCH_CAPTURE"])
        status = page.locator("#camera-status").inner_text()
        assert "Birds " in status and "Eggs " in status
        balanced = page.locator("#camera").get_attribute("data-engine") == "balanced"
        expected = {"combined/balanced"}
        if app.model_store.local_info()["sha256"] == "16406c1c3f6bae0c235048c9e584c70dfd38165ca37c2b1d1c0c5fdb310a81db":
            expected.update({"combined/verify", "combined/cage", "combined/model3"})
            assert balanced and "fallback" not in status
        else:
            expected.add("model")
            assert "Basic fallback" in status
        fetched = {url.split("/api/mobile/")[1] for url in assets}
        if balanced:
            assert expected <= fetched <= expected | {"combined/model5"}
        else:
            assert fetched == expected
        with app.connect() as db:
            assert db.execute("SELECT COUNT(*) FROM events").fetchone()[0]==0
        if os.environ.get("EGG_FRAME"):
            page.route("**/fixture.jpg",lambda route:route.fulfill(path=os.environ["EGG_FRAME"]))
            page.evaluate("window.fixture='/fixture.jpg'")
        page.locator("#flip").click()
        live()
        if os.environ.get("EXPECTED_EGGS"):
            assert "Eggs " + os.environ["EXPECTED_EGGS"] in page.locator("#camera-status").inner_text()
        page.locator("#watch summary").click()
        assert page.locator("#sync-counts").is_visible()
        assert not page.locator("#sync-counts").is_checked()
        assert page.locator("#draw-target").is_hidden()
        page.locator("#preview").drag_to(page.locator("#preview"),
            source_position={"x":12,"y":12},target_position={"x":90,"y":90})
        page.locator('button[data-tool="setup"]').click()
        assert page.locator("#fixed-view").is_checked()
        assert page.locator("#outline-help").is_hidden()
        if balanced:
            page.wait_for_function("()=>document.querySelector('#scan-summary').textContent.includes('checks/s')")
            assert "Slowest" in page.locator("#scan-summary").text_content()
            if automatic:
                result=page.evaluate("JSON.parse(localStorage.getItem('poultrysense.camera.speed.v1'))")
                assert result and not result["failed"],result
                assert result["gpu"] == (result["gpuMs"] <= result["cpuMs"]*.9)
                print("Device speed decision",result)
                assert page.evaluate("benchmarks") == ["cpu","gpu"]
                assert ("GPU" if result["gpu"] else "CPU") in page.locator("#check-time").inner_text()
                assert page.locator("#use-gpu").count()==0
            else:
                assert "CPU" in page.locator("#check-time").inner_text()
                assert "WebGPU is unavailable" in page.locator("#processor-note").inner_text()
                assert page.evaluate("benchmarks") == []
                assert not any("jsep" in url for url in runtime_requests)
            # A rotated detector must still return the unrotated camera frame.
            if not os.environ.get("EGG_FRAME"):
                for turn in ("1","0"):
                    page.locator("#detection-turn").select_option(turn)
                    page.wait_for_function("""() => {
                      const c=document.querySelector('#preview');
                      return document.querySelector("#camera-status").textContent.startsWith("Live") &&
                        c.width===960 && c.height===720 &&
                        c.getContext("2d").getImageData(20,20,1,1).data[3]===255;
                    }""")
                page.locator("#fixed-view").uncheck()
                assert page.locator("#outline-help").is_visible()
                page.locator("#fixed-view").check()
                page.wait_for_function("()=>document.querySelector('#preview').width===960")
        page.locator('button[data-tool="areas"]').click()
        assert page.locator("#full-frame").is_hidden()
        page.locator("#preview").drag_to(page.locator("#preview"),
            source_position={"x":12,"y":12},target_position={"x":90,"y":90})
        page.locator('button[data-tool="save"]').click()
        page.locator("#sync-counts").check()
        page.locator('button[data-tool="areas"]').click()
        page.locator("#full-frame").click()
        assert not page.locator("#sync-counts").is_checked()
        page.locator('button[data-tool="save"]').click()
        assert page.locator("#full-frame").is_hidden()
        page.locator("#sync-counts").check()
        page.get_by_text("Saved to farm",exact=False).wait_for()
        with app.connect() as db:
            assert db.execute("SELECT COUNT(*) FROM events").fetchone()[0]>=2
            if os.environ.get("EGG_FRAME"):
                assert db.execute("SELECT balance FROM nest").fetchone()[0]>0
        if balanced and automatic:
            # Force a known prior GPU success, then simulate runtime loss.
            page.locator("#camera-toggle").click()
            page.evaluate("""() => {
              const boxes=[{egg:false,x:.1,y:.1,w:.2,h:.2,score:.8}];
              if(cameraProcessor.compare({boxes,ms:200},{boxes,ms:250}).gpu) throw Error("slower GPU");
              if(cameraProcessor.compare({boxes,ms:200},{boxes,ms:195}).gpu) throw Error("timing noise");
              if(cameraProcessor.compare({boxes,ms:200},{boxes:[],ms:90}).gpu) throw Error("bad result");
              if(!cameraProcessor.compare({boxes,ms:200},{boxes,ms:90}).gpu) throw Error("faster GPU");
            }""")
            page.route("**/ort.webgpu.min.mjs",lambda r:r.abort())
            page.locator("#camera-toggle").click()
            live()
            assert page.locator("#camera").get_attribute("data-engine") == "balanced"
            page.locator("#watch summary").click()
            page.locator('button[data-tool="setup"]').click()
            assert "CPU" in page.locator("#check-time").inner_text()
            assert "GPU check failed" in page.locator("#processor-note").inner_text()
            assert not page.locator("#sync-counts").is_checked()
            assert page.evaluate("JSON.parse(localStorage.getItem('poultrysense.camera.speed.v1')).failed")
            page.unroute("**/ort.webgpu.min.mjs")
        page.locator("#camera-toggle").click()
        # A device can expose shared memory but fail to start a thread.
        # Retry the same combined models once on a single thread.
        if balanced:
            page.evaluate("""() => {
              window.attempts=[];
              Object.defineProperty(navigator,'hardwareConcurrency',{value:8,configurable:true});
              Object.defineProperty(navigator,'deviceMemory',{value:8,configurable:true});
              Object.defineProperty(navigator,'gpu',{value:undefined,configurable:true});
              window.savedWorker=Worker;
              window.Worker=class extends Worker {
                postMessage(data,...rest) {
                  if(data.model3) attempts.push(data.threads);
                  if(data.threads===2) {
                    queueMicrotask(()=>this.onmessage({data:{error:true}}));
                    return;
                  }
                  return super.postMessage(data,...rest);
                }
              };
            }""")
            page.locator("#camera-toggle").click()
            live()
            assert page.evaluate("attempts")==[2,1]
            assert page.locator("#camera").get_attribute("data-engine")=="balanced"
            page.locator("#camera-toggle").click()
            page.evaluate("() => {window.Worker=savedWorker;}")
        # A low-memory/low-core phone must keep the same model in serial mode.
        page.evaluate("""Object.defineProperty(navigator,'hardwareConcurrency',
            {value:2,configurable:true})""")
        page.locator("#camera-toggle").click()
        live()
        assert not page.locator("#sync-counts").is_checked()
        page.locator("#camera-toggle").click()
        # Hold a real video stream on an early outline, then cut to a blank
        # scene. Simulate a late result even after the cancellation request.
        page.evaluate("""() => {
          window.oldWorker=Worker;
          window.oldMedia=navigator.mediaDevices.getUserMedia;
          window.testFeed=document.createElement('canvas');
          testFeed.width=320; testFeed.height=240;
          const ctx=testFeed.getContext('2d');
          window.shade='black';
          function draw() {
            ctx.fillStyle=shade; ctx.fillRect(0,0,320,240);
            if(window.corner){ctx.fillStyle="white";ctx.fillRect(293,218,25,20);}
          }
          draw();
          window.drawTimer=setInterval(draw,60);
          navigator.mediaDevices.getUserMedia=async()=>testFeed.captureStream(15);
          window.Worker=class {
            postMessage(packet) {
              packet.bitmap?.close();
              const send=data=>this.onmessage({data});
              if(packet.model) {
                window.parallel=packet.parallel;
                return send({ready:true});
              }
              const egg={x:.1,y:.1,cx:.2,cy:.2,w:.2,h:.2,score:.99,egg:true};
              if(packet.cancel) {
                window.cut=packet.cancel;
                setTimeout(()=>send({boxes:[egg]}),50);
              } else if(packet.frame===1) {
                send({preview:[egg],frame:packet.frame});
              } else {
                window.nextFrame=packet.frame;
                window.finishFrame=()=>send({boxes:[]});
              }
            }
            terminate() {}
          };
        }""")
        # A delayed confirmation must be painted over its captured pixels.
        # The live feed changes during inference and the next scan starts.
        page.evaluate("""() => {
          window.hintWorker=Worker;
          window.corner=true;
          window.Worker=class {
            postMessage(packet) {
              const send=data=>this.onmessage({data});
              if(packet.model) return send({ready:true,returnsFrame:true});
              if(!packet.returnFrame) throw Error('missing checked pixels');
              if(packet.fastHints || packet.foreground) throw Error('unused preview work');
              if(packet.frame===1) window.accept=()=>send({checkedFrame:packet.bitmap,boxes:[
                {x:.916,y:.91,w:.078,h:.08,cx:.955,cy:.95,score:.99,egg:true}
              ]});
              else {packet.bitmap.close(); window.checkingAgain=true;}
            }
            terminate() {}
          };
        }""")
        page.wait_for_function("()=>testFeed.getContext('2d').getImageData(305,228,1,1).data[0]>240")
        page.locator("#camera-toggle").click()
        page.wait_for_function("()=>!!window.accept")
        page.evaluate("window.corner=false")
        page.wait_for_function("()=>testFeed.getContext('2d').getImageData(305,228,1,1).data[0]<10")
        page.wait_for_timeout(180)
        page.evaluate("accept()")
        page.wait_for_function("()=>window.checkingAgain")
        assert page.evaluate("""() => {
          const c=document.querySelector('#preview'),ctx=c.getContext('2d');
          const pixel=(x,y)=>ctx.getImageData(x,y,1,1).data;
          return c.width===320 && c.height===240 && pixel(305,228)[0]>230 &&
            pixel(293,228)[0]>200 && pixel(293,228)[2]<175 && pixel(270,228)[0]<20;
        }""")
        print("Delayed detection matched captured frame during next check")
        page.locator("#camera-toggle").click()
        page.evaluate("window.Worker=hintWorker; document.querySelector('#fixed-view').checked=false")
        page.locator("#camera-toggle").click()
        page.get_by_text("Checking outlines…",exact=True).wait_for()
        assert page.evaluate("window.parallel===false")
        assert page.locator("#preview").is_visible()
        assert page.locator("#watch").is_hidden()
        page.evaluate("window.shade='white'")
        page.wait_for_function("()=>window.cut===1 && window.nextFrame===2")
        assert page.locator("#watch").is_hidden()
        assert "Eggs 1" not in page.locator("#camera-status").inner_text()
        page.evaluate("window.finishFrame()")
        live()
        assert "Eggs 0" in page.locator("#camera-status").inner_text()
        assert "Last 2 · Median" in page.locator("#scan-summary").text_content()
        assert "1 discarded" in page.locator("#scan-summary").text_content()
        page.locator("#camera-toggle").click()
        assert page.locator("#scan-summary").text_content() == ""
        # Force a slow scan on a moving view. A secondary preview must have
        # at most one request pending, and must never update confirmed state.
        page.evaluate("""() => {
          Object.defineProperty(navigator,'hardwareConcurrency',{value:8,configurable:true});
          Object.defineProperty(navigator,'deviceMemory',{value:8,configurable:true});
          window.shade='black';
          window.requests=0;
          window.Worker=class {
            postMessage(packet) {
              packet.bitmap?.close();
              const send=data=>this.onmessage({data});
              if(packet.model) {
                if(!packet.allowPreview) throw Error('preview unavailable');
                return send({ready:true,buffers:{model:new ArrayBuffer(4),check:new ArrayBuffer(4)}});
              }
              if(packet.previewModel) {
                this.quick=true;
                return send({previewReady:true});
              }
              if(packet.quick) {
                window.requests++;
                window.requestTime=performance.now();
                window.outline=()=>send({outlines:[
                  {x:.9,y:.9,cx:.94,cy:.94,w:.08,h:.08,score:.55,egg:true}]});
              } else if(packet.frame===1) {
                window.firstDone=()=>send({boxes:[]});
              } else if(packet.frame===2) {
                window.secondDone=()=>send({boxes:[]});
              } else if(packet.frame===3) {
                window.nextStarted=true;
                window.lateBird=()=>send({boxes:[
                  {x:.1,y:.1,cx:.2,cy:.2,w:.2,h:.2,score:.99,egg:false}]});
              } else window.fastFrame=packet.quickCrowd;
            }
            terminate(){if(this.quick) window.quickStopped=true;}
          };
        }""")
        page.locator("#camera-toggle").click()
        page.wait_for_function("()=>!!window.firstDone")
        page.evaluate("firstDone()")
        live()
        assert "Last 1 · Median" in page.locator("#scan-summary").text_content()
        page.wait_for_function("()=>!!window.secondDone")
        # A change under 1% of the camera view must wake the preview.
        page.evaluate("window.changedAt=performance.now();window.corner=true")
        page.wait_for_function("()=>window.requests===1")
        print("Corner to preview dispatch (ms)",page.evaluate("requestTime-changedAt"))
        page.wait_for_timeout(335)
        assert page.evaluate("window.requests===1")
        page.evaluate("outline()")
        assert page.evaluate("""() => {
          const ctx=document.querySelector('#preview').getContext('2d');
          return ctx.getImageData(370,273,46,39).data.some(v=>v!==0);
        }""")
        assert "Eggs 0" in page.locator("#camera-status").inner_text()
        page.evaluate("window.corner=false;window.shade='rgb(24,24,24)'")
        page.wait_for_function("()=>window.requests===2")
        page.evaluate("window.shade='rgb(45,45,45)';secondDone()")
        page.wait_for_function("()=>window.nextStarted")
        # Count actual paint calls to ensure a late preview was discarded.
        assert page.evaluate("""() => {
          let lateDraws=0;
          const ctx=document.querySelector('#preview').getContext('2d');
          ctx.strokeRect=()=>{ lateDraws++; };
          outline();
          delete ctx.strokeRect;
          return lateDraws===0;
        }""")
        assert "Eggs 0" in page.locator("#camera-status").inner_text()
        # A delayed result can report the historical count, but must never
        # paint a solid bird on changed pixels or block the next frame.
        page.evaluate("window.shade='rgb(55,55,55)'")
        page.wait_for_timeout(1450)
        assert page.evaluate("""() => {
          const ctx=document.querySelector('#preview').getContext('2d');
          let draws=0;
          ctx.strokeRect=()=>draws++;
          lateBird();
          delete ctx.strokeRect;
          return draws===0;
        }""")
        last = page.locator("#camera-status").inner_text()
        assert "Last check · Birds 1" in last, last
        page.wait_for_function("()=>window.fastFrame===true")
        page.locator("#camera-toggle").click()
        assert page.evaluate("window.quickStopped===true")
        # Camera zones remain fixed when only detector input is rotated.
        # Dense egg markers must not obscure the picture with repeated text.
        page.evaluate("""() => {
          const ctx=document.querySelector('#preview').getContext('2d');
          window.dots=[]; window.labels=[];
          ctx.arc=(x,y)=>dots.push([x/ctx.canvas.width,y/ctx.canvas.height]);
          ctx.fillText=label=>labels.push(label);
          window.Worker=class {
            postMessage(packet) {
              packet.bitmap?.close();
              const send=data=>this.onmessage({data});
              if(packet.model) return send({ready:true});
              if(packet.cancel) return send({skipped:true});
              if(packet.frame===1) return send({boxes:[]});
              if(window.angleSeen===packet.turn || (!packet.turn && !window.mixedTest)) return;
              window.angleSeen=packet.turn;
              const eggs=Array.from({length:12},(_,i)=>{
                const cx=.2+.16*(i%4), cy=.3+.16*Math.floor(i/4);
                return {x:cx-.05,y:cy-.04,cx,cy,w:.1,h:.08,egg:true,score:.93};
              });
              window.dots=[];
              if(window.mixedTest) {
                const bird={x:.3,y:.65,cx:.5,cy:.8,w:.4,h:.3,egg:false,score:.9};
                const boxes=[bird,...eggs.slice(0,6)];
                send({preview:boxes,mixed:true,frame:packet.frame});
                return send({boxes});
              }
              send({preview:eggs,dense:true,frame:packet.frame});
              window.completeTray=()=>send({boxes:eggs});
            }
            terminate(){}
          };
        }""")
        page.locator("#camera-toggle").click()
        live()
        page.locator("#watch summary").click()
        page.locator("#sync-counts").check()
        page.locator('button[data-tool="setup"]').click()
        for direction,x,y in [("-1",.7,.2),("1",.3,.8)]:
            page.locator("#detection-turn").select_option(direction)
            page.wait_for_function("()=>document.querySelector('#scan-state').textContent.includes('12 possible eggs')")
            assert page.locator("#scan-summary").is_hidden()
            assert not page.locator("#sync-counts").is_checked()
            assert "Eggs 12" not in page.locator("#camera-status").inner_text()
            px,py=page.evaluate("dots[0]")
            assert abs(x-px)<.01 and abs(y-py)<.01
            page.evaluate("completeTray()")
            assert "0 discarded" in page.locator("#scan-summary").inner_text()
            assert "Eggs 12" in page.locator("#camera-status").inner_text()
            assert page.evaluate("labels.length===0")
        # A moving highlight on one egg must not drag its dot toward a bird.
        page.evaluate("window.mixedTest=true")
        page.locator("#detection-turn").select_option("0")
        page.wait_for_function("()=>document.querySelector('#camera-status').textContent.includes('Birds 1 · Eggs 6')")
        page.evaluate("""() => {
          clearInterval(drawTimer);
          const ctx=testFeed.getContext('2d');
          window.dots=[];
          window.drawTimer=setInterval(()=>{
            ctx.fillStyle='white';
            ctx.fillRect(60,64,18,16);
            ctx.fillRect(116,150,88,80);
          },60);
        }""")
        page.wait_for_function("()=>dots.length>=6")
        assert page.evaluate("""() => dots.slice(-6).every(([x,y],i)=>
          Math.abs(x-(.2+.16*(i%4)))<.005 && Math.abs(y-(.3+.16*Math.floor(i/4)))<.005)""")
        page.wait_for_function("()=>document.querySelector('#scan-state').textContent.includes('Updating last count')")
        page.evaluate("""() => {
          const ctx=document.querySelector('#preview').getContext('2d');
          delete ctx.arc; delete ctx.fillText;
        }""")
        page.locator("#camera-toggle").click()
        page.evaluate("""() => {
          clearInterval(drawTimer);
          window.Worker=oldWorker;
          navigator.mediaDevices.getUserMedia=oldMedia;
        }""")
        page.route("**/api/mobile/combined/*",lambda r:r.fulfill(status=404))
        page.locator("#camera-toggle").click()
        live()
        assert "Basic fallback" in page.locator("#camera-status").inner_text()
        assert page.locator("#outline-help").get_attribute("hidden") is not None
        assert not errors,errors
        page.get_by_text("Settings",exact=True).click()
        page.wait_for_function("()=>window.stream.getTracks()[0].readyState==='ended'")
        browser.close()
        print("Mobile camera test passed")
finally:
    server.should_exit=True
    thread.join(timeout=5)
    data.cleanup()
