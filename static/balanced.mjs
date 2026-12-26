// Temporary Balanced trial. Inputs stay on this device. One frame at a time.
// The low proposal cutoff is internal. Final cutoffs remain 0.36 and 0.25/0.60.
import * as cpu from "./ort/ort.wasm.min.mjs";
import {createFusion} from "./model5_fusion.mjs";
let ort=cpu;
function configure(threads=1) {
  ort.env.wasm.numThreads = threads;
  ort.env.wasm.wasmPaths = new URL("./ort/", self.location.href).href;
}
configure();
const size = 416,
  area = size * size;
const rgb = new Float32Array(area * 3);
let verifier, base, specialist, cage;

// On capable devices a second WASM context runs independent views of the
// SAME frame. Keep the order of votes unchanged even if the helper wins.
// Small devices and browsers without nested workers use the serial path.
let helper, specialistBytes;
let frame, cancelled=false, lastYield=0;

// WASM calls can resolve in the same task. Give a camera cut a chance to
// interrupt a long scan between tiles, without issuing overlapping jobs.
async function interrupted() {
  if (!frame) return false;
  if (performance.now()-lastYield>65) {
    if(self.scheduler?.yield) await self.scheduler.yield();
    else await new Promise(done=>setTimeout(done,0));
    lastYield=performance.now();
  }
  return cancelled;
}
function offload(job) {
  if(cancelled) return Promise.resolve([]);
  return new Promise(resolve=>{
    const worker=helper;
    const timeout=setTimeout(fail,30000);
    function fail() {
      clearTimeout(timeout);
      worker.terminate();
      helper=null;
      resolve(null);
    }
    worker.onmessage=({data})=>{
      if(data.error) return fail();
      clearTimeout(timeout);
      resolve(data.result);
    };
    worker.onerror=event=>{event.preventDefault();fail();};
    worker.onmessageerror=fail;
    try { worker.postMessage({job,frame}); } catch { fail(); }
  });
}
async function assist({op,model,model3,check,pixels,layout,bitmap,scale,split,proposals,rules,threads}) {
  const result=[];
  try {
    if(op==="load") {
      configure(threads);
      specialist=await openModel("model3",model3);
      base=await openModel("model1",model);
      verifier=await openModel("check",check);
      return true;
    }
    if(op==="eggs") return await verifyEggs(bitmap,groups(proposals).slice(split),rules);
    if(op==="primary") return detect(base,pixels,layout);
    if(op==="specialist") return detect(specialist,pixels,layout);
    if(op==="near") await nearEggs(bitmap,proposals,result);
    else if(op==="mirror") await localViews(bitmap,base,scale,true,result,split,split+1);
    else if(op==="pad") await padded(bitmap,.53,false,true,result);
    else if(op==="tiles") {
      if(split!=null) await localViews(bitmap,base,scale,false,result,split);
      await localViews(bitmap,base,scale,true,result);
    }
    else throw Error("Unknown view");
    return result;
  } finally { bitmap?.close(); }
}
async function initialize(data) {
  const threads=data.threads===2 && data.parallel && !data.gpu && self.crossOriginIsolated ? 2 : 1;
  configure(threads);
  if(data.gpu) {
    // Only calibration and selected GPU sessions load the GPU runtime. One worker owns
    // the device. The page restarts with the same weights on CPU on error.
    const adapter=await navigator.gpu?.requestAdapter();
    if(!adapter || adapter.info?.isFallbackAdapter || adapter.isFallbackAdapter)
      throw Error("Hardware GPU unavailable");
    ort=await import("./ort/ort.webgpu.min.mjs");
    configure();
    ort.env.webgpu.adapter=adapter;
  } else if(data.parallel && typeof Worker!=="undefined") {
    try { helper=new Worker(self.location.href,{type:"module"}); }
    catch { helper=null; }
  }
  const ready=helper && offload({op:"load",model:data.model,model3:data.model3,check:data.check,threads});
  base=await openModel("model1",data.model);
  verifier=await openModel("check",data.check);
  cage=await openModel("cage",data.cage);
  // Keep the original bytes locally so losing the helper never changes models.
  if(await ready) specialistBytes=data.model3;
  else specialist=await openModel("model3",data.model3);
  if(data.gpu) {
    const device=ort.env.webgpu.device;
    if(!device) throw Error("GPU session unavailable");
    device.lost.then(()=>self.postMessage({error:true}));
    device.addEventListener("uncapturederror",()=>self.postMessage({error:true}));
  }
}

function overlap(a, b) {
  const w = Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x));
  const h = Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));
  return (w * h) / (a.w * a.h + b.w * b.h - w * h);
}

// YOLO11 raw output [1, 6, 3549] in padded input pixels.
function decode({ data, dims }, { left, top, width, height }, floor=.12) {
  const n = dims[2],
    candidates = [];
  if (dims[1] !== 6 || n !== 3549) throw Error("Unexpected model");
  for (let i = 0; i < n; i++) {
    const egg = data[5 * n + i] > data[4 * n + i];
    const score = data[(egg ? 5 : 4) * n + i];
    if (score < floor) continue;
    const cx = (data[i] - left) / width,
      cy = (data[n + i] - top) / height;
    if (cx < 0 || cx > 1 || cy < 0 || cy > 1) continue;
    const w = data[2 * n + i] / width,
      h = data[3 * n + i] / height;
    candidates.push({ egg, score, cx, cy, x: cx - w / 2, y: cy - h / 2, w, h });
  }
  const keep = [];
  for (const box of candidates.sort((a, b) => b.score - a.score)) {
    if (
      !keep.some((other) => other.egg === box.egg && overlap(other, box) > 0.45)
    )
      keep.push(box);
    if (keep.length === 100) break;
  }
  return keep;
}

const plane = 224 * 224;
const scene = new Float32Array(plane * 3);

// Run one frame at a time. No camera pixels leave this worker.
const hashes = {
  model5:"d4aa2f9d37d3c055e9472b53c36a6fc5d649533572eb272978f4e80fce5429f9",
  model1:"2da20dc542c8fd55dd799ea8ed632726dd712958b98b8c6056803d22c0a98c55",
  model3:"2554c1c8428c0263d09a7197bd6c8abd6c42112951afeb64a707bdd99df76802",
  cage:"165729d636ad3b2c7746dcecded62fa6798715b6041c691566dd4a27dc2e85e5",
  check:"6fce4d386ed95613504dd55ef704054f38f39373cddaa8cbc784aa9518e2c62f",
};
// Keep at most one camera frame in flight. Within that frame, independent
// views can share a GPU readback. Bound queued work so a cut can cancel it.
const batchLimit=4;
async function captureModel(key,bytes) {
  const session=await ort.InferenceSession.create(new Uint8Array(bytes),{
    executionProviders:["webgpu"], enableGraphCapture:true
  });
  const device=ort.env.webgpu.device;
  const buffers=[];
  function allocate(size,usage=GPUBufferUsage.STORAGE|GPUBufferUsage.COPY_SRC|GPUBufferUsage.COPY_DST) {
    const b=device.createBuffer({size:Math.ceil(size/16)*16,usage});
    buffers.push(b);
    return b;
  }
  const input=session.inputNames[0],output=session.outputNames[0];
  const side=key==="check"?224:416;
  const dims=key==="check"?[1,8]:[1,6,3549];
  const length=dims.reduce((n,x)=>n*x)*4;
  let fallback;
  async function release() {
    try {await session.release();} catch {}
    for(const buffer of buffers) buffer.destroy();
  }
  try {
    const src=allocate(3*side*side*4),dst=allocate(length);
    const read=allocate(length*batchLimit,GPUBufferUsage.COPY_DST|GPUBufferUsage.MAP_READ);
    const feeds={[input]:ort.Tensor.fromGpuBuffer(src,{dataType:"float32",dims:[1,3,side,side]})};
    const targets={[output]:ort.Tensor.fromGpuBuffer(dst,{dataType:"float32",dims})};
    async function enqueue(build,buffer,offset) {
      device.queue.writeBuffer(src,0,build().data);
      await session.run(feeds,targets);
      const commands=device.createCommandEncoder();
      commands.copyBufferToBuffer(dst,0,buffer,offset,length);
      device.queue.submit([commands.finish()]);
    }
    let second;
    async function readView(buffer) {
      try {
        await buffer.mapAsync(GPUMapMode.READ,0,length);
        const copy=buffer.getMappedRange(0,length).slice(0);
        buffer.unmap();
        return {data:new Float32Array(copy),dims};
      } catch {
        // A pending read can fail while the next view is being submitted.
        // Report it in order, even if a later submission also fails.
        return null;
      }
    }
    async function runViews(builds) {
      if(fallback) return null;
      let pending;
      const results=[];
      try {
        second??=allocate(length,GPUBufferUsage.COPY_DST|GPUBufferUsage.MAP_READ);
        // Overlap preparation of one tile with readback of its predecessor.
        // Reuse a slot only after unmapping. Never queue a third pending view.
        for(let i=0;i<builds.length;i++) {
          if(await interrupted()) {
            await pending;
            return [];
          }
          const buffer=i%2 ? second : read;
          await enqueue(builds[i],buffer,0);
          const previous=pending;
          pending=readView(buffer);
          if(previous) {
            const result=await previous;
            if(!result) throw Error("Tile read failed");
            results.push(result);
          }
        }
        const last=await pending;
        if(!last) throw Error("Tile read failed");
        results.push(last);
        return results;
      } catch {
        await pending;
        await release();
        fallback=await openModel(key,bytes,false);
        return null;
      }
    }
    // Two different sessions can inspect the same tensor. Submit in order
    // without waiting for the first session's readback to reach JavaScript.
    async function stage(tensor) {
      if(!fallback) {
        try {
          await enqueue(()=>tensor,read,0);
          const pending=readView(read);
          return async()=>{
            const result=await pending;
            if(result) return result;
            await release();
            fallback=await openModel(key,bytes,false);
            return (await fallback.run({[input]:tensor}))[output];
          };
        } catch {
          await release();
          fallback=await openModel(key,bytes,false);
        }
      }
      return async()=>(await fallback.run({[input]:tensor}))[output];
    }
    async function runMany(inputs) {
      if(!inputs.length || inputs.length>batchLimit) throw Error("Invalid view count");
      if(!fallback) try {
        // The queue orders writes, inference and copies. Store each output
        // before reusing the same input/output buffers for the next view.
        for(let i=0;i<inputs.length;i++) {
          await enqueue(inputs[i],read,i*length);
        }
        const bytesRead=length*inputs.length;
        await read.mapAsync(GPUMapMode.READ,0,bytesRead);
        const copy=read.getMappedRange(0,bytesRead).slice(0);
        read.unmap();
        return inputs.map((_,i)=>({data:new Float32Array(copy,i*length,length/4),dims}));
      } catch {
        // Discard the entire partial batch. Rebuild the same inputs from
        // the frame and retry in order with the ordinary WebGPU session.
        await release();
        fallback=await openModel(key,bytes,false);
      }
      const results=[];
      for(const build of inputs) results.push((await fallback.run({[input]:build()}))[output]);
      return results;
    }
    return {inputNames:[input],outputNames:[output],runMany,runViews,stage,
      async run(values) {return {[output]:(await runMany([()=>values[input]]))[0]};}};
  } catch(error) {
    await release();
    throw error;
  }
}
async function openModel(key,bytes,capture=true) {
  const sha=new Uint8Array(await crypto.subtle.digest("SHA-256",bytes));
  if (Array.from(sha,v=>v.toString(16).padStart(2,"0")).join("")!==hashes[key])
    throw Error("Detector mismatch");
  if(capture && ort!==cpu && ["check","model1","cage"].includes(key) &&
     typeof ort.Tensor.fromGpuBuffer==="function" && typeof GPUBufferUsage!=="undefined") {
    // The preview worker may take ownership of the original weight buffer.
    try {return await captureModel(key,bytes.slice(0));}
    catch { /* Non-capturable graphs keep normal WebGPU inference. */ }
  }
  return ort.InferenceSession.create(new Uint8Array(bytes),{
    executionProviders:[ort===cpu ? "wasm" : "webgpu"]
  });
}
const patch=new OffscreenCanvas(224,224);
const crop=patch.getContext("2d",{willReadFrequently:true});
const scaled=new OffscreenCanvas(416,416);
const drawing=scaled.getContext("2d",{willReadFrequently:true});
const normalized=Float32Array.from({length:256},(_,v)=>v/255);
const bright=Float32Array.from({length:256},(_,v)=>Math.round(255*(v/255)**.6)/255);

function appearanceInput(pixels) {
  for(let i=0,j=0;i<plane;i++,j+=4) {
    scene[i]=pixels[j];
    scene[plane+i]=pixels[j+1];
    scene[2*plane+i]=pixels[j+2];
  }
  return new ort.Tensor("float32",scene,[1,3,224,224]);
}
function checkedScores(scores) {
  if(scores.data.length!==8 || !scores.data.every(Number.isFinite)) throw Error("Check failed");
  return scores.data;
}
async function appearance(pixels) {
  return checkedScores((await verifier.run({image:appearanceInput(pixels)})).scores);
}
// Hints and final verification sometimes ask for exactly the same pixels.
// Scope reuse to this bitmap and this frame, never to a similar-looking crop.
let cropScores=new WeakMap();
function cropPixels(source,x,y,right,bottom) {
  crop.drawImage(source,x,y,right-x,bottom-y,0,0,224,224);
  return crop.getImageData(0,0,224,224).data;
}
async function classifyCrop(source,x,y,right,bottom) {
  let cache=cropScores.get(source);
  if(!cache) cropScores.set(source,cache=new Map());
  const key=[x,y,right,bottom].join(",");
  if(!cache.has(key)) {
    cache.set(key,await appearance(cropPixels(source,x,y,right,bottom)));
  }
  return cache.get(key);
}
function inspectBounds(b,source) {
  const w=source.width,h=source.height;
  const r=.75*Math.max(12,b.w*w,b.h*h);
  const x=Math.max(0,Math.floor(b.cx*w-r)),y=Math.max(0,Math.floor(b.cy*h-r));
  const right=Math.min(w,Math.floor(b.cx*w+r+1)),bottom=Math.min(h,Math.floor(b.cy*h+r+1));
  return x<right && y<bottom ? [x,y,right,bottom] : null;
}
async function inspect(b,source) {
  const rect=inspectBounds(b,source);
  if(!rect) return false;
  const [, ,egg,object,margin]=await classifyCrop(source,...rect);
  return {egg,object,margin};
}
async function primeChecks(source,groups) {
  if(!verifier.runMany || groups.length<2) return;
  let cache=cropScores.get(source);
  if(!cache) cropScores.set(source,cache=new Map());
  const pending=new Map();
  for(const {box} of groups) {
    const rect=inspectBounds(box,source);
    if(!rect || cache.has(rect.join(","))) continue;
    pending.set(rect.join(","),()=>appearanceInput(cropPixels(source,...rect)));
  }
  const entries=[...pending];
  for(let i=0;i<entries.length;i+=batchLimit) {
    if(await interrupted()) return;
    const part=entries.slice(i,i+batchLimit);
    const outputs=await verifier.runMany(part.map(([,build])=>build));
    part.forEach(([key],j)=>cache.set(key,checkedScores(outputs[j])));
  }
}
function detectorInput(pixels,exposure) {
  // Both tables contain the exact float32 values used by scalar conversion.
  const levels=exposure ? bright : normalized;
  for(let i=0,j=0;i<area;i++,j+=4) {
    rgb[i]=levels[pixels[j]];
    rgb[area+i]=levels[pixels[j+1]];
    rgb[2*area+i]=levels[pixels[j+2]];
  }
  return new ort.Tensor("float32",rgb,[1,3,416,416]);
}
function detections(output,layout) {
  if(ort!==cpu && !output.data.every(Number.isFinite)) throw Error("GPU output invalid");
  return decode(output,layout,.11);
}
async function detect(net,pixels,layout,exposure=false) {
  if(await interrupted()) return [];
  const outputs=await net.run({[net.inputNames[0]]:detectorInput(pixels,exposure)});
  return detections(outputs[net.outputNames[0]],layout);
}
function mean(group,power) {
  const result={score:group[0].score,egg:group[0].egg};
  const total=group.reduce((a,b)=>a+b.score**power,0);
  for(const k of ["x","y","w","h","cx","cy"])
    result[k]=group.reduce((a,b)=>a+b[k]*(b.score**power),0)/total;
  return result;
}
function groups(rows) {
  let pool=rows.sort((a,b)=>b.score-a.score);
  const out=[];
  while(pool.length) {
    const first=pool.shift(), g=[first];
    pool=pool.filter(b=>{
      if(overlap(first,b)<.42) return true;
      if(first.tag!==b.tag || first.tile!==b.tile) g.push(b);
      return false;
    });
    const b=mean(g,2);
    if(out.every(a=>overlap(a.box,b)<=.43))
      out.push({box:b,g,votes:t=>new Set(g.filter(v=>v.score>=t).map(v=>v.tag)).size});
  }
  return out;
}
function contained(b,t) {
  const dw=Math.max(0,Math.min(b.x+b.w,t.x+t.w)-Math.max(b.x,t.x));
  const dh=Math.max(0,Math.min(b.y+b.h,t.y+t.h)-Math.max(b.y,t.y));
  return dw*dh/Math.min(b.w*b.h,t.w*t.h);
}
function positions(length,side) {
  const steps=Math.ceil((length-side)/(.68*side));
  return Array.from({length:steps+1},(_,i)=>Math.round(i*(length-side)/(steps||1)));
}
function tiles(w,h,scale) {
  if (!scale) return [[0,0,w,h]];
  const side=Math.max(1,Math.floor(Math.min(w,h)*scale));
  return positions(h,side).flatMap(y=>positions(w,side).map(x=>[x,y,side,side]));
}
async function localViews(source,net,scale,flips,rows,start=0,end=Infinity) {
  const sw=source.width,sh=source.height;
  const key=net===cage ? "cage" : "model1";
  const grid=tiles(sw,sh,scale).slice(start,end);
  const views=[];
  for(const flip of Array.isArray(flips)?flips:[flips]) {
    for(const [i,[x,y,w,h]] of grid.entries()) {
      const ratio=size/Math.max(w,h),width=Math.round(w*ratio),height=Math.round(h*ratio);
      const left=Math.floor((size-width)/2),top=Math.floor((size-height)/2);
      const pixels=()=>{
        drawing.resetTransform();
        drawing.fillStyle="#727272";
        drawing.fillRect(0,0,size,size);
        if(flip){drawing.translate(2*left+width,0);drawing.scale(-1,1);}
        drawing.drawImage(source,x,y,w,h,left,top,width,height);
        return drawing.getImageData(0,0,size,size).data;
      };
      views.push({pixels,layout:{width,height,left,top},x,y,w,h,flip,tile:start+i+1});
    }
  }
  // Two adjacent views can be in the queue before a camera cut. Larger
  // batches delay cancellation on phones with slow GPU drivers.
  const stream=net.runViews && views.length>2 ?
    await net.runViews(views.map(v=>()=>detectorInput(v.pixels(),v.flip))) : null;
  if(cancelled) return;
  const step=stream ? views.length : net.runMany ? 2 : 1;
  for(let i=0;i<views.length;i+=step) {
    if(await interrupted()) return;
    const part=views.slice(i,i+step);
    const outputs=stream || (part.length>1 ?
      await net.runMany(part.map(v=>()=>detectorInput(v.pixels(),v.flip))) : null);
    for (const [j,v] of part.entries()) {
      const {x,y,w,h,flip,tile,layout}=v;
      const boxes=outputs ? detections(outputs[j],layout) : await detect(net,v.pixels(),layout,flip);
      const tag=[key,scale,flip].join("-");
      for(const b of boxes) {
        if (b.egg && key==="cage") continue;
        if (flip) b.x=1-b.x-b.w;
        if((x && b.x<.012)||(y && b.y<.012)||(x+w<sw && b.x+b.w>.988)||(y+h<sh && b.y+b.h>.988)) continue;
        b.x=(x+w*b.x)/sw;b.y=(y+h*b.y)/sh;
        b.w*=w/sw;b.h*=h/sh;b.cx=b.x+b.w/2;b.cy=b.y+b.h/2;
        rows.push({...b,tag,tile});
      }
    }
  }
}
async function pairedViews(source,scale,rows,withCage=false) {
  // The cage network exists only in this worker. Let the helper take part
  // of the unflipped pass too so both finish together on crowded views.
  let split;
  if(helper && withCage) {
    const count=s=>tiles(source.width,source.height,s).length;
    split=Math.max(0,count(scale)-Math.round(count(.82)/2));
  }
  const job=helper && offload({op:"tiles",bitmap:source,scale,split});
  const extra=[];
  await localViews(source,base,scale,false,rows,0,split);
  if(withCage) await localViews(source,cage,.82,false,extra);
  const other=await job;
  if(other) rows.push(...other);
  else {
    if(split!=null) await localViews(source,base,scale,false,rows,split);
    await localViews(source,base,scale,true,rows);
  }
  // Preserve original tile IDs and merge order, including on helper failure.
  rows.push(...extra);
}
async function closeup(b,source) {
  const w=source.width,h=source.height,r=.56*Math.max(12,b.w*w,b.h*h);
  const x=Math.max(0,Math.floor(b.cx*w-r)),y=Math.max(0,Math.floor(b.cy*h-r));
  const right=Math.min(w,Math.floor(b.cx*w+r+1)),bottom=Math.min(h,Math.floor(b.cy*h+r+1));
  const [, , , , ,a,e,z]=await classifyCrop(source,x,y,right,bottom);
  return {eggGap:e-Math.max(a,z),birdGap:a-Math.max(e,z)};
}
async function padded(source,scale,flip,exposure,rows,net=base) {
  const sw=source.width,sh=source.height,ratio=416*scale/Math.max(sw,sh);
  const width=Math.round(sw*ratio),height=Math.round(sh*ratio);
  const left=Math.floor((416-width)/2),top=Math.floor((416-height)/2);
  drawing.resetTransform();
  drawing.fillStyle="#727272";
  drawing.fillRect(0,0,416,416);
  if(flip){drawing.translate(2*left+width,0);drawing.scale(-1,1);}
  drawing.drawImage(source,left,top,width,height);
  const pixels=drawing.getImageData(0,0,416,416).data;
  const tag=["padded",scale,flip,exposure].join("-");
  for(const b of await detect(net,pixels,{width,height,left,top},exposure)) {
    if(flip){b.cx=1-b.cx;b.x=b.cx-b.w/2;}
    rows.push({...b,tag});
  }
}
async function nearEggs(source,clusters,aug) {
  const sw=source.width,sh=source.height;
  const left=Math.min(...clusters.map(({box})=>box.x*sw)),top=Math.min(...clusters.map(({box})=>box.y*sh));
  const right=Math.max(...clusters.map(({box})=>(box.x+box.w)*sw)),bottom=Math.max(...clusters.map(({box})=>(box.y+box.h)*sh));
  for (const [scale,flip] of [[1.4,false],[1.8,true],[1.1,true]]) {
    const side=Math.min(sw,sh,Math.max(right-left,bottom-top)*scale);
    if(side<32)continue;
    const x=Math.max(0,Math.min(sw-side,(left+right-side)/2)),y=Math.max(0,Math.min(sh-side,(top+bottom-side)/2));
    drawing.resetTransform();
    if(flip){drawing.translate(416,0);drawing.scale(-1,1);}
    drawing.drawImage(source,x,y,side,side,0,0,416,416);
    const p=drawing.getImageData(0,0,416,416).data;
    for(const b of await detect(base,p,{width:416,height:416,left:0,top:0},scale>1.5)) {
      if(!b.egg)continue;
      if(flip) b.x=1-b.x-b.w;
      if(b.x<.01 || b.y<.01 || b.x+b.w>.99 || b.y+b.h>.99)continue;
      b.x=(x+side*b.x)/sw;b.y=(y+side*b.y)/sh;
      b.w*=side/sw;b.h*=side/sh;b.cx=b.x+b.w/2;b.cy=b.y+b.h/2;
      aug.push({...b,tag:'near'+scale});
    }
  }
}
async function verifyEggs(source,clusters,{many,large,present,bird}) {
  const eggs=[];
  const eligible=clusters.filter(({box,votes})=>box.score>=.25 && votes(.2)>=2);
  await primeChecks(source,eligible);
  for (const {box:b,g,votes} of eligible) {
    if(await interrupted()) return [];
    const v=await inspect(b,source);
    const both=g.some(x=>x.tag==="model1" && x.score>=.2) && g.some(x=>x.tag==="model3" && x.score>=.2);
    const known=v.object>.20 && ((both && v.egg>(bird>0?.5:.3)) ||
         (many && v.margin>(bird>0?.55:.3) && v.egg>.24 && votes(.35)>=2));
    // Do not run the tight crop classifier for an already confirmed egg.
    if(known){eggs.push(b);continue;}
    // No remaining acceptance rule can pass on a lone supporting view.
    if(v.object<=.10 || votes(.35)<2 || (bird>0 && votes(.35)<3))continue;
    const c=await closeup(b,source);
    const confirmed=c.eggGap>(bird>0?3:1) && v.object>.10 && votes(.35)>=2 &&
      (v.egg>.10 || c.eggGap>5) && (bird<=0 || votes(.35)>=3);
    // Allow a tight group of large eggs in an egg-only scene if several views
    // agree on the object and the separate crop classifier also prefers egg.
    const grouped=large && many && bird<0 && present>.40 && c.eggGap>0 &&
        b.w*b.h>.02 && b.score>=.80 && votes(.60)>=3 && v.object>.15;
    const overlapGroup=bird<0 && many && votes(.45)>=3 && v.egg>.20 && v.object>.20 && c.eggGap>0;
    const accepted=confirmed||grouped||overlapGroup;

    if(accepted)eggs.push(b);
  }
  return eggs;
}
async function live(data,source,present,bird) {
  const rows=[];
  const {left,top,width,height,pixels}=data;
  const task=data.specialistRows ?? (helper && offload({op:"specialist",pixels,layout:{left,top,width,height}}));
  let stagedCage;
  let first=data.primaryRows;
  if(data.confirmOnly && !first && !data.cageRows && bird>=0 && base.stage && cage.stage) {
    if(await interrupted()) return [];
    // Keep the shared input unchanged until both reads (including retries)
    // finish. These are exactly the two views the serial route would run.
    const tensor=detectorInput(pixels,false);
    const primaryRead=await base.stage(tensor);
    const cageRead=await cage.stage(tensor);
    first=detections(await primaryRead(),data);
    stagedCage=detections(await cageRead(),data);
  }
  first??=await detect(base,pixels,data);
  if(data.fastHints && data.moving && !data.primaryRows)
    await firstLook(data,first,present,bird);
  if(!data.confirmOnly && data.moving && frame && !cancelled && bird<0 && present>.4) {
    const preview=first.filter(b=>b.egg && b.score>=.72);
    if(preview.length>=10) self.postMessage({preview,frame,dense:true});
  }
  const third=bird<0 ? [] : data.cageRows ?? stagedCage ?? await detect(cage,pixels,data);
  // The larger specialist can still be computing. Only draw a provisional
  // outline where the two smaller bird detectors already agree.
  if(!data.confirmOnly && data.moving && frame && !cancelled && present>=.4 && third.length) {
    const preview=first.filter(b=>!b.egg && b.score>=.5 &&
      third.some(t=>!t.egg && t.score>=.5 && overlap(t,b)>.5));
    if(preview.length) self.postMessage({preview,frame});
  }
  let second=await task;
  if(!second) {
    specialist??=await openModel("model3",specialistBytes);
    second=await detect(specialist,pixels,data);
  }
  for(const b of first) rows.push({...b,tag:"model1"});
  for(const b of second) rows.push({...b,tag:"model3"});
  for(const b of third) if(!b.egg) rows.push({...b,tag:"cage"});
  if(await interrupted()) return [];
  const eggs=[],birds=[];
  const proposals=rows.filter(x=>x.egg);
  const clusters=groups(proposals);
  const potential=clusters.filter(({box})=>box.score>=.35);
  const many=potential.length>=2;
  const large=potential.some(({box:b})=>b.w*b.h>.04);
  const flock=rows.filter(b=>!b.egg);
  const initial=groups([...flock]);
  const small=initial.filter(({box:b})=>b.score>.16 && b.w*b.h<.06);
  // Weak fragments on wire can otherwise trigger a full grid of zooms.
  const crowded=bird>=0 && present>=.32 && small.length>=3 &&
    small.some(({box})=>box.score>=.36);
  // When two independent full-frame detectors agree on every plausible
  // egg, verify each crop before deciding whether extra zooms are needed.
  const rules={many,large,present,bird};
  const clearBird=bird>.3 && present>.5 && !crowded && initial.some(
    ({box:b,votes})=>b.w*b.h>.10 && votes(.70)===3);
  const clearEggs=clearBird && many && potential.every(({votes})=>votes(.60)===2)
    && clusters.every(({box:b,votes})=>b.score<.25 || votes(.60)===2);
  // An early outline is only a visual hint. It must never reach the tracker,
  // counts or activity log. Final acceptance still runs all the same checks.
  if(frame && !cancelled && (crowded || many || potential.some(({box})=>box.score>=.55))) {
    const preview=clusters.filter(({votes})=>votes(.60)>=2).map(c=>c.box);
    if(bird>=0 && present>=.4) {
      for(const {box,votes} of initial) {
        if(votes(.36)>=2 && !preview.some(e=>overlap(e,box)>.3))preview.push(box);
      }
    }
    if(preview.length || (crowded && data.moving))
      self.postMessage({preview,frame,zoom:crowded && preview.length<2,dense:potential.length>=10,
        mixed:many && initial.some(({box:b})=>b.w*b.h>.1 && b.score>.5)});
  }
  const aug=[];
  if(clearEggs) {
    const direct=await verifyEggs(source,potential,rules);
    if(cancelled) return [];
    if(direct.length===potential.length) eggs.push(...direct);
  }
  if (!eggs.length && (many || potential.some(({box})=>box.score>=.55))) {
    if (large) {
      const job=helper && offload({op:"pad",bitmap:source});
      await padded(source,.70,true,false,aug);
      const other=await job;
      if(other) aug.push(...other);
      else await padded(source,.53,false,true,aug);
      await padded(source,.82,false,false,aug);
    } else {
      // These crops and the standard views are independent. Merge in the
      // original vote order, even if the helper exits during this frame.
      const near=many && helper && offload({op:"near",bitmap:source,
        proposals:potential.map(({box})=>({box}))});
      const views=[];
      for(const [scale,flip] of [[0,true],[1,false]]) {
        await localViews(source,base,scale,flip,views);
      }
      const extra=await near;
      if(extra) aug.push(...extra);
      else if(many) await nearEggs(source,potential,aug);
      aug.push(...views);
      const paired=clusters.filter(({box,votes})=>box.score>=.60 && votes(.2)>=2);
      if (paired.length < potential.length) {
        await pairedViews(source,.63,aug);
      }
    }
    proposals.push(...aug.filter(x=>x.egg));
  }
  const eggGroups=eggs.length ? [] : groups(proposals);
  // Distribute independent crop checks using the existing CPU helper. Keep
  // deterministic merge order, including if the helper exits mid-frame.
  const split=helper && eggGroups.length>=12 ? Math.ceil(eggGroups.length/2) : eggGroups.length;
  const crops=split<eggGroups.length && offload({op:"eggs",bitmap:source,proposals,rules,split});
  eggs.push(...await verifyEggs(source,eggGroups.slice(0,split),rules));
  if(split<eggGroups.length) {
    const rest=await crops;
    if(cancelled) return [];
    eggs.push(...(rest || await verifyEggs(source,eggGroups.slice(split),rules)));
  }
  if(crowded){
    // Small birds need independent checks at a closer scale.
    const views=[];
    if(data.quickCrowd) {
      // Slow preview only. Prioritize the patch covering the most small
      // candidates. Rotate ties and the independent cage search.
      const grid=tiles(source.width,source.height,.64);
      let tile=0,best=-1;
      for(let i=0;i<grid.length;i++) {
        const j=(data.frame-1+i)%grid.length;
        const [x,y,w,h]=grid[j];
        let score=0;
        for(const {box:b} of small) {
          const u=(b.cx*source.width-x)/w,v=(b.cy*source.height-y)/h;
          if(u>.08 && u<.92 && v>.08 && v<.92) score++;
        }
        if(score>best) {best=score;tile=j;}
      }
      const mirror=helper && offload({op:"mirror",bitmap:source,scale:.64,split:tile});
      await localViews(source,base,.64,mirror ? false : [false,true],views,tile,tile+1);
      const mirrored=await mirror;
      if(mirrored) views.push(...mirrored);
      else if(mirror) await localViews(source,base,.64,true,views,tile,tile+1);
      const n=tiles(source.width,source.height,.82).length;
      const index=(data.frame-1)%n;
      await localViews(source,cage,.82,false,views,index,index+1);
    } else await pairedViews(source,.64,views,true);
    flock.push(...views.filter(x=>!x.egg));
  }
  const strong=[],eligible=[];
  if (bird>=0) for (const {box:b,g,votes} of groups(flock)) {
    if(await interrupted()) return [];
    if(b.score<.36 || eggs.some(e=>overlap(b,e)>.3))continue;
    const regular=g.filter(x=>["model1","model3","cage"].includes(x.tag));
    const count=(t)=>regular.filter(x=>x.score>=t).length;
    // Reject mathematically impossible votes before running a crop classifier.
    const possibleExtra=present>.45 && (count(.2)>=2 || (b.score>.58 && bird>.3 && count(.50)>0));
    const possibleZoom=crowded && b.w*b.h<.08 && b.score>.55 && votes(.32)>=2 &&
      (votes(.32)>=3 || count(.32)>0);
    if(count(.2)<2 && !possibleExtra && !possibleZoom)continue;
    eligible.push({box:b,g,votes,count,possibleExtra,possibleZoom});
  }
  await primeChecks(source,eligible);
  for(const {box:b,g,votes,count,possibleExtra,possibleZoom} of eligible) {
    if(await interrupted()) return [];
    const v=await inspect(b,source);
    const normal=v.egg<.35 && v.object>.15 && (present>=.4 || count(.36)>=3) && count(.2)>=2;
    if(normal) {
      // Stabilize box coordinates for original detections and reject
      // contradictions where only two very weak votes exist.
      if (!crowded || count(.36)>=2 || votes(.36)>=3 || b.score>.58) {
        strong.push({b:mean(g,2),main:true}); continue;
      }
    }
    if(v.egg>=.35 || v.object<=.05)continue;
    // Skip expensive close-ups when neither voting rule can accept the bird.
    if(!possibleExtra && !(possibleZoom && v.object>.15))continue;
    const c=await closeup(b,source);
    const extra=present>.45 && v.object>.05 && c.birdGap>3 &&
      (count(.2)>=2 || (b.score>.58 && bird>.3 && count(.50)>0));
    const supported=crowded && v.object>.15 && b.w*b.h<.08 && b.score>.55 &&
      votes(.32)>=2 && (votes(.32)>=3 || (count(.32)>0 && c.birdGap>2.5)) && c.birdGap>0;
    // A wide square crop of a bird can also include the nest. Require
    // unanimous bird votes, a non-egg crop and a positive tight close-up.
    const besideNest=clearBird && count(.70)===3 && b.w*b.h>.10 && v.egg<0 &&
      c.birdGap>1 && eggs.filter(e=>e.score>=.6).length>=2;
    if(extra||supported||besideNest)strong.push({b:mean(g,2),main:extra||besideNest});
  }
  for(const {b,main} of strong){
    if(!main && strong.some(({b:t,main:p})=> t.w*t.h>b.w*b.h*1.6 && contained(b,t)>.7 && (p || t.score>.6)))continue;
    if(birds.every(t=>overlap(t,b)<.43))birds.push(b);
  }
  return eggs.concat(birds);
}

// For unscaled video, one transferable bitmap is enough. Keep both large
// canvas readbacks off the UI thread and take every view from the same frame.
function prepare(data) {
  const {bitmap,left,top,width,height}=data;
  cropScores.delete(bitmap);
  drawing.resetTransform();
  drawing.fillStyle="#727272";
  drawing.fillRect(0,0,size,size);
  drawing.drawImage(bitmap,left,top,width,height);
  crop.drawImage(bitmap,0,0,224,224);
  data.pixels=drawing.getImageData(0,0,size,size).data;
  data.scene=crop.getImageData(0,0,224,224).data;
}
// Rotate the detector input once, including the source for zooms and verifier
// crops. The visible video and user-drawn zones stay in camera coordinates.
let turned;
function orient(data) {
  const source=data.bitmap;
  const w=source.height,h=source.width;
  if(turned?.width!==w || turned.height!==h) turned=new OffscreenCanvas(w,h);
  const ctx=turned.getContext("2d");
  if(data.turn===1) ctx.setTransform(0,1,-1,0,w,0);
  else ctx.setTransform(0,-1,1,0,0,h);
  ctx.drawImage(source,0,0);
  data.bitmap=turned.transferToImageBitmap();
  if(!data.returnFrame) source.close();
  [data.width,data.height]=[data.height,data.width];
  [data.left,data.top]=[data.top,data.left];
  data.pixels=data.scene=null;
}
// A wide camera view can include enough wall or floor to hide a flock
// from the scene classifier. Use the centre only as a second opinion.
// Coordinates and both detectors still use the original, uncropped frame.
async function recoverBirds(data) {
  const src=data.bitmap, w=src.width, h=src.height;
  crop.drawImage(src,.225*w,.225*h,.55*w,.55*h,0,0,224,224);
  const [present,bird]=await appearance(crop.getImageData(0,0,224,224).data);
  if(present<.4 || bird<.45 || await interrupted()) return [];
  const first=await detect(base,data.pixels,data);
  if(!first.some(b=>!b.egg && b.score>=.32))return [];
  const other=await detect(cage,data.pixels,data);
  const confirmed=[];
  for(const b of first) {
    if(await interrupted())return [];
    if(b.egg || b.score<.32)continue;
    const peer=other.find(t=>!t.egg && t.score>=.32 && overlap(b,t)>=.5);
    if(!peer || Math.max(b.score,peer.score)<.55)continue;
    const box=mean([b,peer].sort((a,b)=>b.score-a.score),2);
    if(confirmed.some(old=>overlap(old,box)>.4 || contained(old,box)>.7))continue;
    const v=await inspect(box,src);
    if(v.object>.20 && v.egg<.25 && (await closeup(box,src)).birdGap>2.5)
      confirmed.push(box);
  }
  return confirmed.sort((a,b)=>b.score-a.score);
}
async function evaluate(data) {
  if(!data.pixels) prepare(data);
  const [present,bird]=await appearance(data.scene);
  if(present<.2) {
    const boxes=bird>-.25 && present>-.4 ? await recoverBirds(data) : [];
    if(!boxes.length && data.foreground && data.moving && !cancelled) await foreground(data);
    return boxes;
  }
  const source=data.bitmap;
  if(!source)throw Error("Frame missing");
  const results=await live(data,source,present,bird);
  return results.sort((a,b)=>b.score-a.score).slice(0,100);
}

// Display only. The primary detector has already run. Verify one candidate
// per class and post the first match without waiting for specialist votes.
async function checkHint(box,source,bird) {
  const v=await inspect(box,source);
  if(box.egg && box.score<.60) return v.object>.35 && v.egg>.60;
  return box.egg ? v.object>.20 && v.egg>(bird>0?.5:.3) :
    v.object>.15 && v.egg<.35;
}
function plausible(box,bird) {
  return box.egg ? box.score>=.50 : bird>=0 && box.score>=.40;
}
async function firstLook(data,rows,present,bird) {
  if(!frame || cancelled || present<.35) return;
  const tried=new Set(), preview=[];
  for(const box of rows) {
    if(tried.has(box.egg) || !plausible(box,bird)) continue;
    tried.add(box.egg);
    if(await interrupted()) return;
    if(await checkHint(box,data.bitmap,bird) && !cancelled) {
      preview.push(box);
      self.postMessage({preview,frame,checkedHints:true});
    }
    if(tried.size===2) break;
  }
}
// Phone recordings sometimes put a portrait picture inside a wide frame.
// Trim only large, flat, symmetric borders for a display-only pass.
function insetPicture({scene,bitmap}) {
  const wide=bitmap.width>bitmap.height;
  const offset=(i,j)=>4*(wide ? j*224+i : i*224+j);
  const grey=scene[offset(1,112)+1];
  function flat(i) {
    for(let j=8;j<224;j+=16) {
      const p=offset(i,j);
      for(let c=0;c<3;c++) if(Math.abs(scene[p+c]-grey)>8) return false;
    }
    return true;
  }
  let n=0;
  while(n<92 && flat(n) && flat(223-n)) n++;
  if(n<18 || n>=92 || flat(n+3) || flat(220-n)) return null;
  const w=bitmap.width,h=bitmap.height;
  const pad=Math.round(n*(wide?w:h)/224);
  return wide ? [pad,0,w-2*pad,h] : [0,pad,w,h-2*pad];
}
// Recheck a small view with its own scene and object verification.
async function foreground(data,inset=null) {
  const {bitmap}=data, w=bitmap.width,h=bitmap.height;
  const side=Math.floor(.68*Math.min(w,h));
  if(!frame || side<64 || cancelled) return;
  const [x,y,rw,rh]=inset || [Math.floor(.5*(w-side)),Math.floor(.70*(h-side)),side,side];
  crop.drawImage(bitmap,x,y,rw,rh,0,0,224,224);
  const [present,bird]=await appearance(crop.getImageData(0,0,224,224).data);
  if(present<.20 || cancelled) return;
  const ratio=size/Math.max(rw,rh), width=Math.round(rw*ratio),height=Math.round(rh*ratio);
  const left=Math.floor((size-width)/2),top=Math.floor((size-height)/2);
  drawing.resetTransform();
  drawing.fillStyle="#727272";
  drawing.fillRect(0,0,size,size);
  drawing.drawImage(bitmap,x,y,rw,rh,left,top,width,height);
  const rows=await detect(base,drawing.getImageData(0,0,size,size).data,{width,height,left,top});
  const preview=[];
  for(const b of rows.filter(b=>plausible(b,bird)).slice(0,3)) {
    if(await interrupted()) return;
    if(b.x<.01 || b.y<.01 || b.x+b.w>.99 || b.y+b.h>.99) continue;
    b.x=(x+b.x*rw)/w; b.y=(y+b.y*rh)/h;
    b.w*=rw/w; b.h*=rh/h;
    b.cx=b.x+b.w/2; b.cy=b.y+b.h/2;
    if(await checkHint(b,bitmap,bird)) preview.push(b);
  }
  if(preview.length && !cancelled) self.postMessage({preview,frame,foreground:true,checkedHints:true});
}
// An independent worker checks the newest image during slow full scans.
async function quickView(data) {
  prepare(data);
  const [present,bird]=await appearance(data.scene);
  if(present<.35) return [];
  let candidates;
  if(data.zoom && bird>=0) {
    // Distant birds may be smaller than a few pixels in the full view.
    // Check a single central crop instead of starting a second tile scan.
    const {width:w,height:h}=data.bitmap;
    const side=Math.max(1,Math.round(.64*Math.min(w,h)));
    const x=Math.floor((w-side)/2),y=Math.floor((h-side)/2);
    drawing.drawImage(data.bitmap,x,y,side,side,0,0,size,size);
    const pixels=drawing.getImageData(0,0,size,size).data;
    candidates=(await detect(base,pixels,{width:size,height:size,left:0,top:0}))
      .filter(b=>!b.egg && b.x>.01 && b.y>.01 && b.x+b.w<.99 && b.y+b.h<.99);
    for(const b of candidates) {
      b.x=(x+b.x*side)/w; b.y=(y+b.y*side)/h;
      b.w*=side/w; b.h*=side/h;
      b.cx=b.x+b.w/2; b.cy=b.y+b.h/2;
    }
  } else candidates=await detect(base,data.pixels,data);
  const outlines=[];
  for(const box of candidates.filter(b=>plausible(b,bird)).slice(0,4)) {
    if(await checkHint(box,data.bitmap,bird)) outlines.push(box);
  }
  return outlines;
}

// This path uses the bundled coop photo only. Never post these boxes as
// live results or send them to the tracker. Time the complete detection path.
async function benchmark(sample) {
  const bitmap=await createImageBitmap(sample);
  try {
    const ratio=size/Math.max(bitmap.width,bitmap.height);
    const width=Math.round(bitmap.width*ratio),height=Math.round(bitmap.height*ratio);
    const left=Math.floor((size-width)/2),top=Math.floor((size-height)/2);
    const input={bitmap,width,height,left,top};
    await evaluate(input); // Shader compilation and first-run setup are one-time costs.
    const times=[];
    let boxes;
    for(let i=0;i<3;i++) {
      const start=performance.now();
      prepare(input);
      boxes=await evaluate(input);
      times.push(performance.now()-start);
    }
    const ms=times.sort((a,b)=>a-b)[1];
    if(!(ms>0) || !boxes.length) throw Error("No reliable benchmark");
    return {ms,boxes};
  } finally { bitmap.close(); }
}

// The page owns authentication. Extra weights arrive on demand, independently
// of the current frame. A missing asset leaves the ordinary Balanced path intact.
let fusion, receiveModel5;
function requestModel5() {
  return new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>receiveModel5?.(null),30000);
    receiveModel5=bytes=>{
      clearTimeout(timer);
      receiveModel5=null;
      if (bytes) resolve(bytes);
      else reject(Error("Specialist unavailable"));
    };
    self.postMessage({requestModel5:true});
  });
}
function setupFusion(bytes) {
  return createFusion({
    load:async()=>{
      const weights=bytes || await requestModel5();
      bytes=null;
      return openModel("model5",weights);
    },
    prepare,appearance,recoverBirds,live,firstLook,foreground,primary:d=>detect(base,d.pixels,d),
    cageView:d=>detect(cage,d.pixels,d),
    primaryAhead:({pixels,left,top,width,height})=>helper &&
      offload({op:"primary",pixels,layout:{left,top,width,height}}),
    outline:preview=>{if(frame && !cancelled) self.postMessage({preview,frame});},
    detect,overlap,contained,interrupted
  });
}

self.onmessage=async ({data})=>{
  if ("model5Reply" in data) {
    receiveModel5?.(data.model5Reply);
    return;
  }
  if(data.cancel) {
    if(data.cancel===frame) {
      cancelled=true;
      helper?.postMessage(data);
    }
    return;
  }
  frame=data.frame;
  // Preserve the camera orientation for the UI even when the inference
  // bitmap is rotated. Transfer ownership back only on a completed check.
  const checkedFrame=data.returnFrame ? data.bitmap : null;
  cropScores=new WeakMap();
  cancelled=false;
  lastYield=performance.now();
  try {
    if(data.turn && data.bitmap) orient(data);
    if(data.previewModel) {
      base=await openModel("model1",data.previewModel);
      verifier=await openModel("check",data.check);
      self.postMessage({previewReady:true});
    } else if(data.quick) {
      self.postMessage({outlines:await quickView(data)});
    } else if(data.job) {
      self.postMessage({result:await assist(data.job)});
    } else if(data.model) {
      await initialize(data);
      if(data.enableFusion || data.model5) fusion=setupFusion(data.model5);
      if(data.model5 && !await fusion.preload()) throw Error("Invalid specialist");
      const ready={ready:true,parallel:!!helper,gpu:ort!==cpu,returnsFrame:true};
      if(data.sample) {
        const {model,model3,check,cage}=data;
        const buffers={model,model3,check,cage};
        // Return the weights so the next processor can start without
        // downloading them again or keeping two detector stacks in memory.
        const timing=await benchmark(data.sample);
        self.postMessage({...ready,timing,buffers},Object.values(buffers));
      } else if(data.allowPreview) {
        const {model,check}=data;
        self.postMessage({...ready,buffers:{model,check}},[model,check]);
      } else self.postMessage(ready);
    } else {
      if(data.foreground && data.moving) {
        if(!data.pixels) prepare(data);
        const inset=insetPicture(data);
        if(inset) {
          data.foreground=false;
          await foreground(data,inset);
        }
      }
      const boxes=fusion ? (await fusion.evaluate(data)).boxes : await evaluate(data);
      if(cancelled) self.postMessage({skipped:true});
      else if(checkedFrame) self.postMessage({boxes,checkedFrame},[checkedFrame]);
      else self.postMessage({boxes});
    }
  }catch{
    self.postMessage({error:true});
  }finally{
    if(checkedFrame!==data.bitmap) checkedFrame?.close();
    data.bitmap?.close();
  }
};
