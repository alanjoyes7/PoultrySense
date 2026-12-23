// Independent diagnostic worker. Preserve detector.mjs for the release benchmark.
// The low proposal cutoff is internal. Final cutoffs remain 0.36 and 0.25/0.60.
import * as ort from "./ort/ort.wasm.min.mjs";
ort.env.wasm.numThreads = 1;
ort.env.wasm.wasmPaths = new URL("./ort/", self.location.href).href;
const size = 416,
  area = size * size;
const rgb = new Float32Array(area * 3);
let session, verifier;

function overlap(a, b) {
  const w = Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x));
  const h = Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));
  return (w * h) / (a.w * a.h + b.w * b.h - w * h);
}

// YOLO11 raw output [1, 6, 3549] in padded input pixels.
function decode({ data, dims }, { left, top, width, height }) {
  const n = dims[2],
    candidates = [];
  if (dims[1] !== 6 || n !== 3549) throw Error("Unexpected model");
  for (let i = 0; i < n; i++) {
    const egg = data[5 * n + i] > data[4 * n + i];
    const score = data[(egg ? 5 : 4) * n + i];
    if (score < 0.12) continue;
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

async function classify(data) {
  planar(data.scene,scene,plane,1);
  const {scores} = await verifier.run({image:new ort.Tensor("float32",scene,[1,3,224,224])});
  const [present, bird] = scores.data;
  if (!Number.isFinite(present) || !Number.isFinite(bird)) throw Error("Invalid scene");
  if (present < .2) return [];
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

self.onmessage = async ({data}) => {
  try {
    if (data.model) {
      const options = {executionProviders:["wasm"]};
      session = await ort.InferenceSession.create(new Uint8Array(data.model),options);
      verifier = await ort.InferenceSession.create(new Uint8Array(data.verifier),options);
      self.postMessage({ready:true});
    } else {
      self.postMessage({boxes:await classify(data)});
    }
  } catch {
    self.postMessage({error:true});
  }
};
