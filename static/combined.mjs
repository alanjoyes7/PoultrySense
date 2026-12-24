// Local-only inference. Keep the two original workers intact for rollback.
// The low proposal cutoff is internal. Final cutoffs remain 0.36 and 0.25/0.60.
import * as ort from "./ort/ort.wasm.min.mjs";
ort.env.wasm.numThreads = 1;
ort.env.wasm.wasmPaths = new URL("./ort/", self.location.href).href;
const size = 416,
  area = size * size;
const rgb = new Float32Array(area * 3);
let verifier, base, specialist, cage;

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
const image = new OffscreenCanvas(size,size);
const ctx = image.getContext("2d",{willReadFrequently:true});

function planar(pixels, buffer, n, scale) {
  for (let i=0,j=0;i<n;i++,j+=4) {
    buffer[i]=pixels[j]/scale;
    buffer[n+i]=pixels[j+1]/scale;
    buffer[2*n+i]=pixels[j+2]/scale;
  }
}

// One vote per view. Cluster in descending score order as in vision.view_study.
function fuse(items, egg) {
  const pool = items.filter(b => b.egg === egg).sort((a,b) => b.score-a.score);
  const keep = [];
  while (pool.length) {
    const seed = pool.shift();
    const group = [seed];
    for (let view = 0; view < 4; view++) {
      if (view === seed.view) continue;
      let best=-1, value=0;
      for (let i=0; i<pool.length; i++) {
        if (pool[i].view !== view) continue;
        const match=overlap(seed,pool[i]);
        if (match > value) { value=match; best=i; }
      }
      if (value>=.45) group.push(pool.splice(best,1)[0]);
    }
    if (group.length < (egg ? 4 : 2)) continue;
    const total = group.reduce((n,b) => n+b.score,0);
    const score = egg ? seed.score : .5*seed.score + .5*total/4;
    if (score < (egg ? .25 : .36)) continue;
    const box = {egg, score};
    for (const key of ["x","y","cx","cy","w","h"])
      box[key] = group.reduce((n,b) => n+b[key]*b.score,0)/total;
    keep.push(box);
  }
  const result = [];
  for (const box of keep.sort((a,b) => b.score-a.score)) {
    if (!result.some(b => overlap(b,box)>.45)) result.push(box);
  }
  return result.slice(0,100);
}

async function four(data,session,bird) {
  const all=[];
  ctx.resetTransform();
  ctx.putImageData(new ImageData(data.pixels,size,size),0,0);
  const copy=image.transferToImageBitmap();
  try {
    for (let view=0; view<4; view++) {
      const scale = view<2 ? 1 : .82, flip = view%2;
      const width = Math.round(scale*data.width), height = Math.round(scale*data.height);
      const left = Math.floor((416-width)/2), top = Math.floor((416-height)/2);
      let pixels = data.pixels;
      if (view) {
        ctx.resetTransform();
        ctx.fillStyle="#727272";
        ctx.fillRect(0,0,416,416);
        if (flip) { ctx.translate(2*left+width,0); ctx.scale(-1,1); }
        ctx.drawImage(copy,data.left,data.top,data.width,data.height,left,top,width,height);
        pixels = ctx.getImageData(0,0,416,416).data;
      }
      planar(pixels,rgb,area,255);
      const input = new ort.Tensor("float32",rgb,[1,3,size,size]);
      const result = await session.run({[session.inputNames[0]]:input});
      for (const b of decode(result[session.outputNames[0]],{left,top,width,height})) {
        if (flip) { b.cx=1-b.cx; b.x=b.cx-b.w/2; }
        all.push({...b,view});
      }
    }
  } finally { copy.close(); }
  const keep = fuse(all,true);
  if (bird>=0) {
    for (const box of fuse(all,false)) {
      const votes = new Set(all.filter(b => !b.egg && b.score>=.36 && overlap(box,b)>=.45)
        .map(b => b.view));
      if (votes.has(0) || votes.size>=3) keep.push(box);
    }
  }
  return keep.sort((a,b) => b.score-a.score).slice(0,100);
}

// Run one frame at a time. No camera pixels leave this worker.
const hashes = {
  model1:"16406c1c3f6bae0c235048c9e584c70dfd38165ca37c2b1d1c0c5fdb310a81db",
  model3:"2554c1c8428c0263d09a7197bd6c8abd6c42112951afeb64a707bdd99df76802",
  cage:"165729d636ad3b2c7746dcecded62fa6798715b6041c691566dd4a27dc2e85e5",
  check:"d4a8766cc9bac9c44c59f889c703c9992d86447610e214f4a602c7dea8e245d0",
};
async function openModel(key,bytes) {
  const sha=new Uint8Array(await crypto.subtle.digest("SHA-256",bytes));
  if (Array.from(sha,v=>v.toString(16).padStart(2,"0")).join("")!==hashes[key])
    throw Error("Detector mismatch");
  return ort.InferenceSession.create(new Uint8Array(bytes),{executionProviders:["wasm"]});
}
const patch=new OffscreenCanvas(224,224);
const crop=patch.getContext("2d",{willReadFrequently:true});
const scaled=new OffscreenCanvas(416,416);
const drawing=scaled.getContext("2d",{willReadFrequently:true});
const bright=Float32Array.from({length:256},(_,v)=>Math.round(255*(v/255)**.6)/255);

async function appearance(pixels) {
  planar(pixels,scene,plane,1);
  const {scores}=await verifier.run({image:new ort.Tensor("float32",scene,[1,3,224,224])});
  if(scores.data.length!==4 || !scores.data.every(Number.isFinite)) throw Error("Check failed");
  return scores.data;
}
async function inspect(b,source) {
  const w=source.width,h=source.height;
  const r=.75*Math.max(12,b.w*w,b.h*h);
  const x=Math.max(0,Math.floor(b.cx*w-r)),y=Math.max(0,Math.floor(b.cy*h-r));
  const right=Math.min(w,Math.floor(b.cx*w+r+1)),bottom=Math.min(h,Math.floor(b.cy*h+r+1));
  if (x>=right || y>=bottom) return false;
  crop.drawImage(source,x,y,right-x,bottom-y,0,0,224,224);
  const [, ,egg,object]=await appearance(crop.getImageData(0,0,224,224).data);
  return {egg,object};
}
async function detect(net,pixels,layout,exposure=false) {
  if (exposure) {
    for(let i=0,j=0;i<area;i++,j+=4) {
      rgb[i]=bright[pixels[j]];
      rgb[area+i]=bright[pixels[j+1]];
      rgb[2*area+i]=bright[pixels[j+2]];
    }
  } else planar(pixels,rgb,area,255);
  const outputs=await net.run({[net.inputNames[0]]:new ort.Tensor("float32",rgb,[1,3,416,416])});
  return decode(outputs[net.outputNames[0]],layout,.11);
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
async function localViews(source,nets,scale,flip,rows) {
  const sw=source.width,sh=source.height;
  let tile=0;
  for (const [x,y,w,h] of tiles(sw,sh,scale)) {
    tile++;
    const ratio=416/Math.max(w,h),width=Math.round(w*ratio),height=Math.round(h*ratio);
    const left=Math.floor((416-width)/2),top=Math.floor((416-height)/2);
    drawing.resetTransform();
    drawing.fillStyle="#727272";
    drawing.fillRect(0,0,416,416);
    if(flip){drawing.translate(2*left+width,0);drawing.scale(-1,1);}
    drawing.drawImage(source,x,y,w,h,left,top,width,height);
    const pixels=drawing.getImageData(0,0,416,416).data;
    for (const [key,net] of nets) {
      const tag=[key,scale,flip].join("-");
      for(const b of await detect(net,pixels,{width,height,left,top},flip)) {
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
async function full(data,source,present,bird) {
  const rows=[];
  for(const [key,net] of [["model1",base],["model3",specialist]])
    for(const b of await four(data,net,bird)) rows.push({...b,tag:key+"-four"});
  const nets=[["model1",base],["model3",specialist],["cage",cage]];
  for(const flip of [false,true]) for(const scale of [0,1,.63])
    await localViews(source,nets,scale,flip,rows);
  const eggs=[];
  for(const {box:b,votes} of groups(rows.filter(b=>b.egg))) {
    if (b.score<.25 || votes(.5)<4) continue;
    const check=await inspect(b,source);
    if(check.object>.20 && check.egg>(bird>0?.5:.30)) eggs.push(b);
  }
  if (bird<0) return eggs;
  const flocks=groups(rows.filter(b=>!b.egg));
  const far=flocks.filter(({box:b,votes})=>b.score>.45 && votes(.25)>=4 && b.w*b.h<.05).length>=4 &&
    !flocks.some(({box:b,votes})=>b.w*b.h>.06 && b.score>.55 && votes(.25)>=4);
  const birds=[];
  for(const {box:b,g,votes} of flocks) {
    if (b.score<.36 || eggs.some(e=>overlap(e,b)>.3)) continue;
    const primary=g.some(x=>x.tag==="model1-four");
    if(far && votes(.25)<3) continue;
    if(!primary) {
      if(present<.4 || (!far && (b.score<=.5 || votes(.25)<(g.some(x=>x.tag.endsWith("-four"))?5:12)))) continue;
      const check=await inspect(b,source);
      if(!(check.object>.15 && check.egg<.4)) continue;
    }
    birds.push({b,primary,g});
  }
  const out=birds.filter(({b,primary})=>primary || !birds.some(({b:t,primary:p})=>
    t.w*t.h>b.w*b.h*1.6 && contained(b,t)>.7 && (p || t.score>.6)));
  return eggs.concat(out.map(({g})=>mean(g,1)));
}

// For video, sample each detector once per check. Each box must have
// independent support. Run a small appearance check only on plausible boxes.
async function live(data,source,present,bird) {
  const rows=[];
  for(const [tag,net] of [["model1",base],["model3",specialist],["cage",cage]]) {
    for(const b of await detect(net,data.pixels,data))
      if(!b.egg || tag!=="cage") rows.push({...b,tag});
  }
  const eggs=[],birds=[];
  for (const {box:b,votes} of groups(rows.filter(x=>x.egg))) {
    if(b.score<.25 || votes(.2)<2) continue;
    const v=await inspect(b,source);
    if(v.object>.20 && v.egg>(bird>0?.5:.3)) eggs.push(b);
  }
  if (bird>=0) for (const {box:b,g,votes} of groups(rows.filter(x=>!x.egg))) {
    if(b.score<.36 || votes(.2)<2 || eggs.some(e=>overlap(b,e)>.3))continue;
    const v=await inspect(b,source);
    if(v.egg<.35 && v.object>.15 && (present>=.4 || votes(.36)>=3))
      birds.push(mean(g,1));
  }
  return eggs.concat(birds);
}
async function evaluate(data) {
  const [present,bird]=await appearance(data.scene);
  if(present<.2) return [];
  const source=data.bitmap;
  if(!source)throw Error("Frame missing");
  const results=await (data.full?full:live)(data,source,present,bird);
  return results.sort((a,b)=>b.score-a.score).slice(0,100);
}
self.onmessage=async ({data})=>{
  try {
    if(data.model) {
      base=await openModel("model1",data.model);
      verifier=await openModel("check",data.check);
      cage=await openModel("cage",data.cage);
      specialist=await openModel("model3",data.model3);
      self.postMessage({ready:true});
    } else {
      self.postMessage({boxes:await evaluate(data)});
    }
  }catch{
    self.postMessage({error:true});
  }finally{
    data.bitmap?.close();
  }
};
