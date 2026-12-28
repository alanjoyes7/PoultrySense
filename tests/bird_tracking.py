"""Browser integration with a controlled camera, known detections and real ArUco reads."""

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
os.environ.update(
    ADMIN_TOKEN=secrets.token_hex(32), DEVICE_TOKEN=secrets.token_hex(32),
    MONGODB_URI="", DATA_DIR=data.name,
)
import app

CAMERA = Path(__file__).with_name("practice_camera.js").read_text(encoding="utf8")

SCENARIOS = """() => {
  const box = cx => ({x:cx-.1,y:.3,w:.2,h:.4,cx,cy:.5});
  const a={tag:'A'}, b={tag:'B',marker:0}, hens=[a,b];
  const tracker=new BirdTracker();
  tracker.update([box(.2),box(.7)],0,hens);
  if (!tracker.link(1,a) || tracker.link(2,a)) throw Error("duplicate identity");
  const merge = new BirdTracker();
  merge.update([box(.3),box(.55)],0,hens);
  merge.link(1,a);
  merge.update([{...box(.36),x:.14,w:.44}],500,hens);
  if (!merge.tracks[0].blocked || merge.tracks[0].tag) throw Error("merged boxes retained identity");
  const split = new BirdTracker();
  split.update([box(.5)],0,hens);
  split.link(1,a);
  split.update([box(.42),box(.58)],100,hens);
  if (split.tracks.some(t=>!t.blocked || t.tag)) throw Error("split boxes retained identity");
  const tie = new BirdTracker();
  tie.update([box(.38),box(.62)],0,hens);
  tie.link(1,a);
  tie.update([box(.5)],100,hens);
  if (tie.tracks[0].id<=2 || tie.tracks[0].tag) throw Error("tied detection inherited identity");
  // A crossing between frames can leave two boxes at the same positions.
  // Approaching birds could have stopped or exchanged places. Neither is safe to infer.
  const pair = new BirdTracker(), c={tag:"C"};
  pair.update([box(.32),box(.68)],0,[a,c]);
  pair.link(1,a); pair.link(2,c);
  pair.update([box(.44),box(.56)],500,[a,c]);
  if(pair.tracks.some(t=>!t.tag)) throw Error("clear approach lost identity");
  pair.update([box(.56),box(.44)],1000,[a,c]);
  if(pair.tracks.some(t=>t.tag || !t.blocked)) throw Error("skipped crossing retained identity");
  pair.update([box(.3),box(.7)],1500,[a,c]);
  if(pair.tracks.some(t=>t.tag)) throw Error("unverified tag after separation");
  const parallel = new BirdTracker();
  parallel.update([box(.2),box(.4)],0,[a,c]);
  parallel.link(1,a); parallel.link(2,c);
  parallel.update([box(.26),box(.46)],500,[a,c]);
  parallel.update([box(.52),box(.32)],1000,[a,c]);
  if(parallel.tracks.map(t=>t.tag).join()!=="C,A") throw Error("parallel birds lost identity");
  const gapTracker = new BirdTracker();
  gapTracker.update([box(.35)],0,hens);
  gapTracker.link(1,a);
  gapTracker.update([box(.36)],500,hens);
  gapTracker.update([],1000,hens);
  if (gapTracker.tracks.length) throw Error("invisible bird counted");
  gapTracker.update([box(.37)],1500,hens);
  const recovered = gapTracker.tracks[0];
  if (recovered.id!==1 || recovered.tag || recovered.motion || recovered.trail.length!==1)
    throw Error("unsafe number recovery");
  gapTracker.update([],2000,hens);
  gapTracker.update([box(.37)],3000,hens);
  if (gapTracker.tracks[0].id===1) throw Error("expired track recovered");
  const rival = new BirdTracker();
  rival.update([box(.4),box(.51)],0,hens);
  rival.update([],500,hens);
  rival.update([box(.45)],1000,hens);
  if(rival.tracks[0].id<=2) throw Error("ambiguous return");
  const tagged = new BirdTracker();
  const flock=[{tag:'P',marker:1},{tag:'Q',marker:2}];
  const scans=[{id:1,x:.39,y:.5},{id:2,x:.61,y:.5}];
  for(const at of [0,500]) tagged.update([box(.425),box(.575)],at,flock,scans);
  for(const at of [1000,1500]){
    tagged.update([box(.545),box(.455)],at,flock,scans);
    if(tagged.tracks.map(t=>t.tag).join()!=="Q,P") throw Error("lost distinct markers");
  }
  tagged.update([box(.545),box(.455)],2000,flock,[scans[0],{id:2,x:.50,y:.5}]);
  if(tagged.tracks.some(t=>t.tag || !t.blocked)) throw Error("shared marker kept a link");
  const reports=[];
  for(let i=1;i<65;i++){
    const x=i%2 ? .23 : .2;
    reports.push(...tracker.update([box(x),box(.7)],i*500,hens,[{id:0,x:.7,y:.5}]));
  }
  if(reports.length!==2 || reports[0].value!==100 || reports[1].value!==0)
    throw Error(JSON.stringify(reports));
  tracker.update([box(.5),box(.52)],32500,hens,[{id:0,x:.5,y:.5}]);
  if(tracker.tracks.some(t=>t.tag)) throw Error('crossing transferred identity');
  tracker.update([],33000,hens);
  const sighting=[{id:0,x:.5,y:.5}];
  tracker.update([box(.5)],34000,hens,sighting);
  if(tracker.tracks[0].tag) throw Error('premature relink');
  tracker.update([box(.5)],34500,hens,sighting);
  if(tracker.tracks[0].tag!=='B') throw Error('marker identity lost');
  tracker.update([box(.5)],35000,hens,[...sighting,...sighting]);
  if(tracker.tracks[0].tag) throw Error('duplicate marker');
  const watch = new QuailWatch(document.querySelector("#camera").cloneNode(true));
  const bird = x => ({id:1,box:{cx:x,cy:.5,w:.1,h:.1}});
  const one=bird(.2), two={...bird(.8),id:2};
  for (let i=0;i<=22;i++) watch.classify(one,[one,two],500*i,400,400);
  if(one.estimate!=="Resting · Apart") throw Error("separation and rest");
  watch.classify(one,[one],11500,400,400);
  if(one.estimate!=="Resting") throw Error("absent companion inferred as isolation");
  one.box.cx=.25;
  watch.classify(one,[one],12000,400,400);
  if(one.estimate!=="Walking") throw Error("movement");
  for(const [name,action] of [["Feeder","Eating"],["Water","Drinking"]]){
    watch.zones = {[name]:[.1,.4,.3,.6]};
    const t=bird(.2);
    for(let i=0;i<8;i++){
      t.box.cx=.2+.01*(i%2);
      watch.classify(t,[t],i*500,400,400);
    }
    if(t.estimate!=="Possible "+action) throw Error(name);
    watch.classify(t,[t],8000,400,400);
    if(t.estimate!=="Uncertain") throw Error("gap");
  }
  const area=[.3,.2,.7,.8];
  const covered = new NestVisit();
  for (let i=0;i<32;i++) {
    const present = i>=6 && i<=20;
    const result = covered.update(present ? [{...a,box:box(.5)}] : [], area, present ? 0 : 1, i*500);
    if (result) throw Error("covered egg attributed to visitor");
  }
  for (const gap of [1500, 2500]) {
    const session = new NestVisit();
    for (let i=0;i<25;i++) {
      const present = i>=6 && i<=14;
      const now = i*500 + (i>14 ? gap-500 : 0);
      const result = session.update(present ? [{...a,box:box(.5)}] : [],area,i>14 ? 1:0,now);
      if(result) throw Error("attributed across an observation gap");
    }
  }
  for (const count of [1,2]) {
    const history=new NestVisit(), hits=[];
    for(let i=0;i<=24;i++){
      const inside = i>=6 && i<=14 ? hens.slice(0,count).map(h=>({...h,box:box(.5)})) : [];
      const result=history.update(inside, area, i>=15 ? 1:0, i*500);
      if(result) hits.push(result);
    }
    if(hits.join()!==(count===1?'A':'')) throw Error('unsafe laying suggestion');
  }
}"""

sock = socket.socket()
sock.bind(("127.0.0.1", 0))
url = f"http://127.0.0.1:{sock.getsockname()[1]}"
sock.listen()
server = uvicorn.Server(uvicorn.Config(app.app, log_level="error"))
thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
thread.start()
try:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width":390, "height":844})
        page.set_default_timeout(8000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url + "/dashboard")
        page.evaluate(SCENARIOS)
        page.evaluate(CAMERA)
        page.locator("[name=key]").fill(os.environ["ADMIN_TOKEN"])
        page.get_by_text("Sign in").click()
        for tag in ["H01", "H02"]:
            page.locator("[data-add]").click()
            page.locator("[name=name]").fill("Bird " + tag)
            page.locator("[name=tag]").fill(tag)
            if tag == "H01":
                page.locator("[name=marker]").fill("0")
            page.locator("#modal .primary").click()
            page.locator(f"[data-hen={tag}]").wait_for()
        page.locator("[data-hen=H01]").click()
        page.locator("[data-weigh=H01]").click()
        page.locator("[name=before_g]").fill("250")
        page.locator("[name=after_g]").fill("238")
        page.locator("[name=spill_g]").fill("2")
        assert "10.00 g" in page.locator("#net-intake").inner_text()
        page.locator("[name=confirmed_single_stable]").check()
        assert page.evaluate("document.querySelector('dialog').scrollWidth <= document.querySelector('dialog').clientWidth")
        page.locator("button[value=intake]").click()
        page.get_by_text("10 g estimated", exact=False).wait_for()
        with page.expect_download() as download:
            page.locator(".marker-download").click()
        assert download.value.suggested_filename == "aruco-0.svg"
        assert page.evaluate("document.querySelector('dialog').scrollWidth <= document.querySelector('dialog').clientWidth")
        page.locator("button[value=no_egg]").click()
        page.locator("dialog:has(#modal)").wait_for(state="hidden")
        page.locator("[data-page=Flock]").click()
        page.locator("[data-filter=gaps]").click()
        assert page.locator(".daily-review li").count() == 2
        h01 = page.locator(".daily-review li").filter(has_text="H01").inner_text()
        assert "Missing movement" in h01 and "10 g feed" in h01 and "0 eggs" in h01
        assert "a laying check" not in h01
        page.locator("[data-filter=check]").click()
        page.get_by_text("No current flags", exact=False).wait_for()
        # Simulate an alert in memory only, then restore from the disposable farm.
        page.evaluate("""() => {
          Object.assign(farm.hens.find(h=>h.tag==='H02'), {status:"Inspect",reason:"Review movement"});
          render();
        }""")
        assert page.locator(".daily-review li").count() == 1
        page.get_by_text("Review movement", exact=True).wait_for()
        page.locator("[data-filter=all]").click()
        assert "H02" in page.locator(".daily-review li").first.inner_text()
        assert page.evaluate("document.body.scrollWidth <= innerWidth")
        page.evaluate("refresh()")
        page.locator("[data-page=Overview]").click()
        page.locator("#camera-toggle").click()
        page.locator("#watch summary").click()
        page.locator("#monitor-birds").check()
        page.locator("#track-results").get_by_text("H01", exact=False).wait_for()
        page.locator("#track-number").select_option(label="Track 2")
        page.locator("#track-bird").select_option("H02")
        page.locator("#link-bird").click()
        page.locator("#track-results").get_by_text("H02", exact=False).wait_for()
        assert page.evaluate("document.body.scrollWidth <= innerWidth")
        page.get_by_text("Saved activity", exact=False).wait_for(timeout=42000)
        page.wait_for_timeout(1400)
        with app.connect() as db:
            tags = {r["tag"] for r in db.execute("SELECT tag FROM events WHERE kind='activity'")}
            assert tags == {"H01", "H02"}, tags
            assert db.execute("SELECT COUNT(DISTINCT tag) FROM events WHERE behaviour IS NOT NULL").fetchone()[0] == 2
            assert db.execute("SELECT count(*) FROM egg_log").fetchone()[0] == 0
        page.locator("#camera-toggle").click()
        page.locator("#watch summary").click()
        assert page.locator("#actions-save").is_visible()
        assert page.locator("#camera-tabs").is_hidden()
        assert not errors, errors
        browser.close()
        print("Marker, manual link, motion, crossing, re-entry and nest review checks passed")
finally:
    server.should_exit = True
    thread.join(timeout=5)
    data.cleanup()
