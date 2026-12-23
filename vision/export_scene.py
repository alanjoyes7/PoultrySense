"""Export the two trained scene checks for the temporary model14 browser trial."""

import hashlib

import torch
from torchvision.models import MobileNet_V3_Small_Weights, mobilenet_v3_small

from vision.view_study import OUT, ROOT


class SceneCheck(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.encoder = mobilenet_v3_small(
            weights=MobileNet_V3_Small_Weights.DEFAULT
        ).features
        self.register_buffer(
            "coeff",
            torch.stack(
                [
                    torch.load(
                        OUT / f"{name}-ridge.pt", map_location="cpu", weights_only=True
                    )
                    for name in ("scene", "bird-scene")
                ]
            ),
        )
        self.register_buffer("mean", torch.tensor([0.485, 0.456, 0.406])[:, None, None])
        self.register_buffer("std", torch.tensor([0.229, 0.224, 0.225])[:, None, None])

    def forward(self, image):
        pixels = (image / 255.0 - self.mean) / self.std
        features = self.encoder(pixels).mean((2, 3))
        unit = torch.nn.functional.normalize(features)
        return unit @ self.coeff[:, :-1].T + self.coeff[:, -1]


if __name__ == "__main__":
    target = ROOT / "models" / "scene14.onnx"
    torch.set_num_threads(4)
    torch.onnx.export(
        SceneCheck().eval(),
        torch.zeros(1, 3, 224, 224),
        str(target),
        input_names=["image"],
        output_names=["scores"],
        opset_version=17,
        dynamo=False,
    )
    print(
        target.name,
        target.stat().st_size,
        hashlib.sha256(target.read_bytes()).hexdigest(),
    )
