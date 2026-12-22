"""Closed-set identity experiment for the 50 Chicks4FreeID hens. No camera writes."""

import hashlib
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import torch
from torchvision.models import MobileNet_V3_Small_Weights, mobilenet_v3_small

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "dataset/sources/Chicks4FreeID/chicken-re-id-all-visibility"
OUT = ROOT / "runs/identity/chicks4free"
FILES = {
    "train-00000-of-00003.parquet": "aa0a0110168388089ea02fee7649ed39d8131eb9ecd23ade091fdfff7c802112",
    "train-00001-of-00003.parquet": "e526a2fefc31e2d3d298859fe30e1d8d6a7a805bb9a36cefe4b0cdb773afde9d",
    "train-00002-of-00003.parquet": "6ddba84f3865db6317b37fe608c368ca9b8e7c6f8bf74aa242a320dfee8b9153",
    "test-00000-of-00001.parquet": "379bf5304321d5d08040f8a78e38ad7ed58b5d474db7abcfdeb76c6e9efc88f3",
}
sys.path.insert(0, str(ROOT / ".local/identity-libs"))


def extract(model, name, db, seen):
    path = DATA / name
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != FILES[name]:
            raise ValueError("Invalid source " + name)
    db.execute("select crop.bytes, identity from read_parquet(?)", [str(path)])
    feats = []
    ids = []
    while batch := db.fetchmany(12):
        images = []
        for buf, label in batch:
            digest = hashlib.sha256(buf).digest()
            if digest in seen:
                raise ValueError("Duplicate crop")
            seen.add(digest)
            arr = cv2.imdecode(np.frombuffer(buf, np.uint8), cv2.IMREAD_COLOR)
            frame = cv2.resize(arr, (224, 224), interpolation=cv2.INTER_AREA)
            images.append(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            ids.append(label)
        pixels = torch.tensor(np.stack(images)).permute(0, 3, 1, 2).float() / 255
        x = (
            pixels - torch.tensor([0.485, 0.456, 0.406])[None, :, None, None]
        ) / torch.tensor([0.229, 0.224, 0.225])[None, :, None, None]
        with torch.no_grad():
            feats.append(model(x))
    print(name, len(ids), flush=True)
    return torch.cat(feats), torch.tensor(ids)


def main():
    import duckdb

    OUT.mkdir(exist_ok=True, parents=True)
    torch.manual_seed(17)
    torch.set_num_threads(3)
    cv2.setNumThreads(1)
    db = duckdb.connect(config={"threads": "1"})
    model = mobilenet_v3_small(weights=MobileNet_V3_Small_Weights.DEFAULT)
    model.classifier = torch.nn.Identity()
    model.eval()
    seen = set()
    train = [extract(model, n, db, seen) for n in FILES if n.startswith("train")]
    x, y = [torch.cat(p) for p in zip(*train, strict=True)]
    assert set(y.tolist()) == set(range(50))
    mean = x.mean(0)
    std = x.std(0).clamp(min=0.05)
    head = torch.nn.Linear(x.size(1), 50)
    weight = y.bincount().float().rsqrt()
    opt = torch.optim.AdamW(head.parameters(), lr=0.003, weight_decay=0.02)
    for _ in range(45):
        for ids in torch.randperm(len(y)).split(64):
            opt.zero_grad()
            logits = head((x[ids] - mean) / std)
            loss = torch.nn.functional.cross_entropy(logits, y[ids], weight=weight)
            loss.backward()
            opt.step()
    torch.save(
        {
            "head": head.state_dict(),
            "mean": mean,
            "std": std,
            "encoder": "MobileNet_V3_Small_Weights.IMAGENET1K_V1",
        },
        OUT / "identity_head.pt",
    )
    tx, ty = extract(model, "test-00000-of-00001.parquet", db, seen)
    pred = head((tx - mean) / std).argmax(1)
    report = {
        "source": "https://huggingface.co/datasets/dariakern/Chicks4FreeID",
        "licence": "Daria Kern CC BY 4.0",
        "task": "Classify 50 known hens from the public dataset only",
        "train": len(y),
        "test": len(ty),
        "correct": int((pred == ty).sum()),
        "accuracy": float((pred == ty).float().mean()),
        "macro_recall": float(
            torch.stack([(pred[ty == c] == c).float().mean() for c in range(50)]).mean()
        ),
    }
    print(report)
    (OUT / "scores.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
