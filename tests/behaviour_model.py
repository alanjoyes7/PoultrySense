"""Compare PyTorch and the dashboard's WebAssembly runtime with local inputs."""

import base64
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import torch
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "vision"))
from action_data import BROILER_IDS, CACHE, FARMS
from train_actions import sha256
from train_behaviour import OUT, Behaviour, Encoder, Head
from train_movement import FRESH, TRAIN, VAL, Movement, WithMovement

ORT = ROOT / "static" / "ort"
URL = "http://localhost:32108"
CHECK = """async ({examples, name}) => {
  const ort = await import('/ort.wasm.min.mjs');
  ort.env.wasm.numThreads = 1;
  ort.env.wasm.wasmPaths = location.origin + '/';
  const session = await ort.InferenceSession.create('/'+name, {executionProviders:['wasm']});
  const scores = [];
  for(const [rgb, prior] of examples){
    const bytes = Float32Array.from(atob(rgb), ch=>ch.charCodeAt(0));
    const inputs = {
      image:new ort.Tensor('float32',bytes,[1,3,128,128]),
      motion:new ort.Tensor('float32',Float32Array.from(prior),[1,5])
    };
    scores.push(Array.from((await session.run(inputs)).probability.data));
  }
  await session.release();
  return scores;
}"""


def main():
    torch.set_num_threads(2)
    farms = sum(FARMS.values(), ())
    assert len(farms) == len(set(farms)) == 5
    groups = TRAIN + VAL + FRESH + BROILER_IDS
    assert len(groups) == len(set(groups))
    report = json.loads((CACHE / "movement.json").read_text())
    files = {
        "live": OUT / "behaviour.onnx",
        "v2": CACHE / "behaviour_v2.onnx",
        "v3": CACHE / "behaviour_v3.onnx",
    }
    for name, file in files.items():
        assert sha256(file) == report[name + "_sha256"]
    examples = []
    for k in range(3):
        image = cv2.imread(str(CACHE / f"chickenact-F04-{k}.jpg"))
        pixels = image[:, :, ::-1].transpose(2, 0, 1).copy()
        for motion in [[0, 0, 0, -0.2, 0], [0.29, 0.04, 0.1, -0.2, 1]]:
            examples.append((pixels, motion))

    def intercept(route):
        path = route.request.url.removeprefix(URL + "/")
        if path == "":
            return route.fulfill(
                content_type="text/html", body="<title>Local ONNX check</title>"
            )
        for file in (
            list(files.values()) + list(ORT.glob("*.mjs")) + list(ORT.glob("*.wasm"))
        ):
            if path == file.name:
                content = {
                    ".mjs": "text/javascript",
                    ".wasm": "application/wasm",
                    ".onnx": "application/octet-stream",
                }
                return route.fulfill(path=file, content_type=content[file.suffix])
        return route.abort()

    outputs = {}
    with sync_playwright() as pw, torch.inference_mode():
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page()
        page.route("**/*", intercept)
        page.goto(URL + "/")
        for name, file in files.items():
            head = WithMovement(Head(), Movement(), 0.0) if name == "v3" else Head()
            net = Behaviour(Encoder(), head)
            net.load_state_dict(
                torch.load(
                    file.with_suffix(".pt"), weights_only=True, map_location="cpu"
                )
            )
            net.eval()
            actual = page.evaluate(
                CHECK,
                {
                    "name": file.name,
                    "examples": [
                        [base64.b64encode(p.tobytes()).decode(), m] for p, m in examples
                    ],
                },
            )
            pixels = torch.from_numpy(np.stack([p for p, _ in examples])).float()
            motions = torch.tensor([m for _, m in examples], dtype=torch.float32)
            expected = net(pixels, motions).numpy()
            outputs[name] = np.asarray(actual)
            np.testing.assert_allclose(actual, expected, atol=0.0001, rtol=0.0001)
            print(name, "max error", float(np.abs(actual - expected).max()))
        browser.close()
    np.testing.assert_allclose(outputs["v2"][::2], outputs["v3"][::2], atol=1e-5)
    assert np.abs(outputs["v2"][1::2] - outputs["v3"][1::2]).max() > 1e-4


if __name__ == "__main__":
    main()
