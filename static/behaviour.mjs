import * as ort from "./ort/ort.wasm.min.mjs";
ort.env.wasm.numThreads = 1;
ort.env.wasm.wasmPaths = new URL("./ort/", self.location.href).href;
const size = 128, area = size * size;
const rgb = new Float32Array(area * 3);
let session;
self.onmessage = async ({data}) => {
  try {
    if (data.model) {
      session = await ort.InferenceSession.create(new Uint8Array(data.model), {
        executionProviders: ["wasm"],
      });
      self.postMessage({ready: true});
      return;
    }
    for (let i = 0; i < area; i++) {
      for (let c = 0; c < 3; c++) rgb[c * area + i] = data.pixels[4 * i + c];
    }
    const {probability} = await session.run({
      image: new ort.Tensor("float32", rgb, [1, 3, size, size]),
      motion: new ort.Tensor("float32", Float32Array.from(data.motion), [1, 5]),
    });
    const scores = probability.data;
    const best = Math.max(...scores);
    const action = ["standing", "pecking", "walking"][scores.indexOf(best)];
    self.postMessage({action: best >= 0.7 && action ? action : "uncertain"});
  } catch {
    self.postMessage({error: true});
  }
};
