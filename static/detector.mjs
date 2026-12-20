import * as ort from "./ort/ort.wasm.min.mjs";
ort.env.wasm.numThreads = 1;
ort.env.wasm.wasmPaths = new URL("./ort/", self.location.href).href;
const size = 416,
  area = size * size;
const rgb = new Float32Array(area * 3);
let session;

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
    if (score < (egg ? 0.25 : 0.36)) continue;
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
self.onmessage = async ({ data }) => {
  try {
    if (data.model) {
      session = await ort.InferenceSession.create(new Uint8Array(data.model), {
        executionProviders: ["wasm"],
      });
      self.postMessage({ ready: true });
      return;
    }
    const pixels = data.pixels;
    for (let i = 0, j = 0; i < area; i++, j += 4) {
      rgb[i] = pixels[j] / 255;
      rgb[area + i] = pixels[j + 1] / 255;
      rgb[2 * area + i] = pixels[j + 2] / 255;
    }
    const input = new ort.Tensor("float32", rgb, [1, 3, size, size]);
    const result = await session.run({ [session.inputNames[0]]: input });
    self.postMessage({ boxes: decode(result[session.outputNames[0]], data) });
  } catch (error) {
    console.error(error);
    self.postMessage({ error: true });
  }
};
