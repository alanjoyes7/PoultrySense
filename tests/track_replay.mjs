// Usage: node tests/track_replay.mjs c75ebfb runs/tracking/crowd
// Compare display continuity on identical detections. No identity ground truth.
import {execFileSync} from "node:child_process";
import {readFileSync, readdirSync} from "node:fs";
import {join} from "node:path";
import assert from "node:assert/strict";
import {performance} from "node:perf_hooks";
import vm from "node:vm";

function load(source) {
  const AR={DICTIONARIES:{ARUCO_4X4_1000:{codeList:[]}},Detector:class{}};
  return vm.runInNewContext(source+"\nBirdTracker", {AR, crypto:globalThis.crypto});
}

function replay(Tracker, frames) {
  const ids = new Set(), visible = new Set(), elapsed = [];
  let tracker, segment, count=0, blocked=0, returns=0, last=new Set();
  for (const frame of frames) {
    if (frame.segment !== segment) {
      segment=frame.segment;
      tracker=new Tracker();
      last=new Set();
    }
    const t = performance.now();
    const readings=tracker.update(frame.boxes, frame.now, []);
    elapsed.push(performance.now()-t);
    assert.equal(readings.length,0);
    assert.equal(tracker.tracks.length,frame.boxes.length);
    const current=new Set();
    for (const track of tracker.tracks) {
      const id=segment+":"+track.id;
      assert(!current.has(id) && !track.tag);
      if(ids.has(id) && !last.has(id)) returns++;
      current.add(id);
      ids.add(id);
      if (!track.blocked) visible.add(id);
      count++;
      blocked+=Number(track.blocked);
    }
    last=current;
  }
  return {count, blocked, numbers:ids.size, clearNumbers:visible.size, returns,
    p90_ms:+elapsed.sort((a,b)=>a-b)[Math.ceil(elapsed.length*.9)-1].toFixed(3)};
}
const [revision,folder]=process.argv.slice(2);
assert(/^[0-9a-f]{7,40}$/.test(revision));
const prior=load(execFileSync("git",["show",revision+":static/tracking.js"],{encoding:"utf8"}));
const current=load(readFileSync("static/tracking.js","utf8"));
const files=readdirSync(folder).filter(x=>x.endsWith(".json"));
assert(files.length);
for(const name of files){
  const frames=JSON.parse(readFileSync(join(folder,name),"utf8"));
  const before=replay(prior,frames), after=replay(current,frames);
  assert.equal(before.count,after.count);
  assert.equal(before.blocked,after.blocked);
  console.log(name.split("_")[0],JSON.stringify({frames:frames.length,before,after}));
}
