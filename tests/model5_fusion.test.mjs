// Standalone with Node's test runner. No models, browser or farm data needed.
import {test} from "node:test";
import assert from "node:assert/strict";
import {createFusion} from "../static/model5_fusion.mjs";

const bird=(cx,score=.75)=>({cx,cy:.5,score,w:.08,h:.12,egg:false});
const egg=(cx,score=.78)=>({cx,cy:.5,score,w:.04,h:.07,egg:true});
const same=(a,b)=>Number(a.cx===b.cx);

function input(wire=false,contrast=200) {
  const scene=new Uint8Array(224*224*4);
  if (wire) {
    for(let i=0;i<224*224;i++) scene[4*i+1]=((i+Math.floor(i/224))%2)*contrast;
  }
  return {moving:true,scene,width:416,height:234,pixels:[]};
}
function setup(overrides={}) {
  return createFusion({
    load:async()=>true, appearance:async()=>[.95,.6],
    interrupted:async()=>false, overlap:same, contained:same,
    primary:async()=>[], detect:async()=>[], live:async()=>[bird(.3)],
    ...overrides
  });
}

test("keep detecting while loading, share a single request, fall back on failure",async()=>{
  let loads=0, finish;
  const trial=setup({load:()=>new Promise(resolve=>{loads++;finish=resolve;})});
  for (const frame of [input(true),input(true,10)]) {
    const result=await trial.evaluate(frame);
    assert.equal(result.path,"fallback");
    assert.deepEqual(result.boxes,[bird(.3)]);
  }
  finish(true);
  assert.equal(await trial.preload(),true);
  assert.equal(loads,1);
  const failed=setup({load:async()=>{throw Error("unavailable");}});
  assert.equal(await failed.preload(),false);
  assert.deepEqual((await failed.evaluate(input(true))).boxes,[bird(.3)]);
});

test("reuse scene rejection and skip Model5 on empty frames",async()=>{
  const trial=setup({appearance:async()=>[-1,-1],load:()=>assert.fail("load"),
    live:()=>assert.fail("detect")});
  assert.deepEqual((await trial.evaluate(input(true))).boxes,[]);
});

test("accept small eggs without a grid, preserve confirmed peers and suppress duplicates",async()=>{
  const trial=setup({detect:async()=>[egg(.2),bird(.2),bird(.7,.42)],
    primary:async()=>[bird(.7)],live:()=>assert.fail("grid")});
  await trial.preload();
  const result=await trial.evaluate(input(true));
  assert.equal(result.path,"sparse");
  assert.deepEqual(result.boxes,[egg(.2),bird(.7,.42)]);
});

test("never count a weak egg and reject an unsupported small object on wire",async()=>{
  const trial=setup({detect:async()=>[egg(.1,.55),bird(.7,.22)],
    live:async()=>[bird(.3),bird(.7)]});
  await trial.preload();
  assert.deepEqual((await trial.evaluate(input(true))).boxes,[bird(.7)]);
});

test("full grid for grouped birds and normal scene fallback on Model5 error",async()=>{
  const birds=[bird(.1),bird(.4),bird(.7)];
  const trial=setup({primary:async()=>birds,detect:async()=>[egg(.3)],live:async()=>birds});
  await trial.preload();
  assert.deepEqual((await trial.evaluate(input(true))).boxes,birds);
  const broken=setup({detect:async()=>{throw Error("failed inference");}});
  await broken.preload();
  for(const frame of [input(true,10),input(true)]) assert.deepEqual((await broken.evaluate(frame)).boxes,[bird(.3)]);
});

test("wire checks reuse primary votes and show only agreed provisional birds",async()=>{
  const birds=[bird(.1),bird(.4),bird(.7)];
  const hints=[];
  let calls=0;
  const trial=setup({
    detect:async()=>[...birds,egg(.1),bird(.9)],
    primary:async()=>{calls++;return birds;},
    outline:boxes=>hints.push(boxes),
    live:async data=>{
      assert.equal(data.primaryRows,birds);
      assert.equal(data.moving,false);
      return [bird(.7)];
    }
  });
  await trial.preload();
  assert.deepEqual((await trial.evaluate(input(true))).boxes,[bird(.7)]);
  await trial.evaluate({...input(true),moving:false});
  assert.equal(calls,2);
  assert.deepEqual(hints,[[bird(.4),bird(.7)]]);
});

test("empty parallel primary results are reused on wire without a repeat pass",async()=>{
  const trial=setup({
    primaryAhead:async()=>[],
    primary:()=>assert.fail("redundant primary"),
    detect:async()=>[bird(.7,.62)],
    live:async data=>{assert.deepEqual(data.primaryRows,[]);return [];}
  });
  await trial.preload();
  assert.deepEqual((await trial.evaluate(input(true))).boxes,[]);
});

test("phone outlines reuse both compact passes and cannot become confirmed counts",async()=>{
  const events=[];
  const first=[bird(.2),bird(.7)];
  const cage=[bird(.2),bird(.6)];
  const trial=setup({
    primary:async()=>{events.push("first");return first;},
    cageView:async()=>{events.push("cage");return cage;},
    outline:hints=>{events.push("hint");assert.deepEqual(hints,[bird(.2)]);},
    detect:async()=>{events.push("specialist");return [];},
    live:async data=>{
      assert.equal(data.primaryRows,first);
      assert.equal(data.cageRows,cage);
      return [];
    }
  });
  await trial.preload();
  assert.deepEqual((await trial.evaluate({...input(true),quickCrowd:true})).boxes,[]);
  assert.deepEqual(events,["first","cage","hint","specialist"]);
});

test("fixed cameras skip preview-only cage work and still confirm the bird",async()=>{
  const trial=setup({
    primary:async()=>[bird(.2)],
    cageView:async()=>assert.fail("redundant cage preview"),
    outline:()=>assert.fail("unexpected hint"),
    detect:async()=>[bird(.2)],
    live:async()=>[bird(.2)]
  });
  await trial.preload();
  const result=await trial.evaluate({...input(true),quickCrowd:true,confirmOnly:true});
  assert.equal(result.boxes.length,1);
  assert.equal(result.boxes[0].egg,false);
});

test("no early phone hints for egg candidates, paused views, saving or ambiguous votes",async()=>{
  for(const mode of ["egg","paused","save","weak","parallel"]) {
    const frame={...input(true),quickCrowd:mode!=="save",moving:mode!=="paused"};
    const trial=setup({
      primary:async()=>[bird(.1,.4),...(mode==="egg"?[egg(.2)]:[])],
      primaryAhead:mode==="parallel" ? async()=>[] : undefined,
      cageView:async()=>{assert.equal(mode,"weak");return [bird(.1,.4)];},
      outline:()=>assert.fail("unexpected hint"),
      detect:async()=>[]
    });
    await trial.preload();
    assert.deepEqual((await trial.evaluate(frame)).boxes,[bird(.3)]);
  }
});

test("confirm only existing weak eggs with support",async()=>{
  const trial=setup({detect:async()=>[bird(.1),bird(.2),egg(.3),egg(.9)],
    live:async()=>[bird(.1),egg(.3,.25),egg(.5),egg(.7)]});
  await trial.preload();
  const {boxes}=await trial.evaluate(input());
  assert.deepEqual(boxes,[egg(.3),egg(.5),egg(.7),bird(.1)]);
});

test("replace the specialist once and await the primary on the same frame",async()=>{
  const jobs=[];
  const trial=setup({
    primaryAhead:async()=>{jobs.push("primary");return [bird(.1)];},
    detect:async()=>{jobs.push("model5");return [bird(.2)];},
    live:async({primaryRows,specialistRows})=>[...primaryRows,...specialistRows],
  });
  await trial.preload();
  const result=await trial.evaluate(input(true,10));
  assert.equal(result.path,"bird-slot");
  assert.deepEqual(jobs,["primary","model5"]);
  assert.deepEqual(result.boxes,[bird(.1),bird(.2)]);
});

test("a weak unconfirmed bird cannot short circuit Balanced to an empty result",async()=>{
  const trial=setup({detect:async()=>[bird(.7,.62)]});
  await trial.preload();
  assert.deepEqual((await trial.evaluate(input(true))).boxes,[bird(.3)]);
});

test("cancelled frames stop before a second pass",async()=>{
  const trial=setup({interrupted:async()=>true,detect:()=>assert.fail("detect"),
    live:()=>assert.fail("live")});
  await trial.preload();
  assert.deepEqual((await trial.evaluate(input(true))).boxes,[]);
});

test("a still frame waits for the optional model and gets the first result",async()=>{
  let loads=0;
  const trial=setup({load:async()=>{loads++;return true;},detect:async()=>[egg(.9)]});
  const photo={...input(true),moving:false,waitForModel5:true};
  assert.deepEqual((await trial.evaluate(photo)).boxes,[egg(.9)]);
  assert.equal(loads,1);
});

test("show a first look before Model5 and reuse its boxes without confirming them",async()=>{
  for(const type of [bird,egg]) {
    const first=[type(.3)];
    const calls=[];
    const trial=setup({
      primary:async()=>{calls.push("primary");return first;},
      firstLook:async(data,rows)=>{assert.equal(rows,first);calls.push("hint");},
      detect:async()=>{calls.push("model5");return [];},
      live:async data=>{assert.equal(data.primaryRows,first);return [];}
    });
    await trial.preload();
    const res=await trial.evaluate({...input(true),fastHints:true,quickCrowd:true});
    assert.deepEqual(res.boxes,[]);
    assert.deepEqual(calls,["primary","hint","model5"]);
  }
});

test("an optional foreground hint never changes a rejected scene into a count",async()=>{
  let hints=0;
  const trial=setup({
    appearance:async()=>[-.5,-.5],
    foreground:async()=>{hints++;return [bird(.2)];}
  });
  for(const data of [input(),{...input(),foreground:true,moving:false},{...input(),foreground:true}])
    assert.deepEqual((await trial.evaluate(data)).boxes,[]);
  assert.equal(hints,1);
});
