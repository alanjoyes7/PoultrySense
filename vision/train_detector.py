"""Fine-tune a local YOLO candidate. Never overwrite a released detector."""

import argparse
import json
import os
import random
import sys
from collections import defaultdict
from pathlib import Path

os.environ["YOLO_OFFLINE"] = "true"
os.environ["WANDB_MODE"] = "disabled"
os.environ["OMP_NUM_THREADS"] = "5"

import torch
from ultralytics import YOLO, settings

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_store


def focus_config(config):
    """Sample a training-only subset while retaining the original validation set."""
    root = config.parent
    grouped = defaultdict(list)
    for row in json.loads((root / "sources.json").read_text()):
        if row["split"] == "train":
            grouped[row["source"]].append(
                row.get(
                    "image_path", str(root / "images/train" / (row["name"] + ".jpg"))
                )
            )
    rng = random.Random(174)
    selected = []
    for source, items in grouped.items():
        if source in ("shed", "shedcrop", "speckled", "roboflow"):
            selected.extend(items)
        else:
            count = 14 if source in ("carton", "yard", "nesthen") else 8
            selected.extend(rng.sample(items, min(count, len(items))))
    print("Focused training images", len(selected), flush=True)
    (root / "focus.txt").write_text("\n".join(selected) + "\n", encoding="utf8")
    path = root / "focus.yaml"
    path.write_text(
        config.read_text(encoding="utf8").replace(
            "train: train.txt", "train: focus.txt"
        ),
        encoding="utf8",
    )
    return path


def quail_focus(config, run_name):
    """Keep every new field photo with shed, mixed, egg and background replay."""
    root = config.parent
    items = json.loads((root / "audit.json").read_text())["records"]
    grouped = defaultdict(list)
    budgets = {
        "shed": 105,
        "shedcrop": 32,
        "quail": 65,
        "speckled": 35,
        "fieldquail": 100,
        "carton": 20,
        "head": 10,
        "legs": 10,
        "indoor": 24,
        "ped": 8,
        "background": 10,
        "people": 10,
        "coop": 24,
        "nesthen": 14,
        "dense": 4,
        "farm": 10,
        "pen": 8,
        "behavior": 4,
        "chickendet": 6,
    }
    for name, row in items.items():
        if row["split"] == "train" and "excluded" not in row:
            grouped[row["source"]].append(
                (row["image"], (root / name).resolve(strict=True))
            )
    if not grouped["fieldquail"]:
        raise ValueError("Rebuild the ZIP with the field quail supplement first.")
    chosen = [
        p for source, n in budgets.items() for _, p in sorted(grouped[source])[:n]
    ]
    work = ROOT / "runs" / "detectors" / "inputs" / run_name
    work.mkdir(parents=True, exist_ok=True)
    paths = work / "train.txt"
    paths.write_text("".join(str(p) + "\n" for p in chosen), encoding="utf8")
    data = work / "data.yaml"
    data.write_text(
        f"path: {work.as_posix()}\ntrain: train.txt\nval: {(root / 'images/val').as_posix()}\nnames: [bird, egg]\n",
        encoding="utf8",
    )
    print("Targeted training", len(chosen), flush=True)
    return data


def classification_head_only(trainer):
    """Keep the YOLO11n localizer and its batch norm statistics unchanged."""
    prefix = "model.23.cv3."
    if not any(name.startswith(prefix) for name, _ in trainer.model.named_parameters()):
        raise ValueError("Expected YOLO11n classification branch")
    trainer.freeze_layer_names.append("model.23.cv2.")
    for name, param in trainer.model.named_parameters():
        if not name.startswith(prefix):
            param.requires_grad_(False)
    print("Training YOLO11n classification branch only", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default="pilot")
    parser.add_argument("--start")
    parser.add_argument("--name", required=True)
    parser.add_argument("--epochs", type=int, default=16)
    parser.add_argument("--freeze", type=int, default=10)
    parser.add_argument("--rate", type=float, default=0.00085)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--quail-focus",
        action="store_true",
        help="Train on a balanced subset with extra Japanese quail",
    )
    parser.add_argument("--classification-only", action="store_true")
    parser.add_argument(
        "--gentle",
        action="store_true",
        help="Limit bias warmup and keep small subjects at their original scale",
    )
    parser.add_argument(
        "--focus",
        action="store_true",
        help="Emphasize shed and quail photos with early stopping",
    )
    a = parser.parse_args()
    if a.classification_only:
        a.freeze = 23
    if not a.name.isalnum() or not a.data.isalnum():
        parser.error("Choose an alphanumeric run and dataset name.")
    folder = ROOT / "runs" / "detectors" / a.name
    config = ROOT / "dataset/sources" / "detection" / "prepared" / a.data / "data.yaml"
    if a.data == "yolo":
        config = ROOT / "dataset/yolo/poultry.yaml"
        if a.focus:
            parser.error(
                "The complete yolo dataset uses all training images. Remove --focus."
            )
    if folder.exists() and not a.resume:
        parser.error("Choose a new run name or --resume")
    if a.quail_focus and not a.resume:
        if a.data != "yolo" or a.focus:
            parser.error("--quail-focus requires --data yolo and no --focus")
        config = quail_focus(config, a.name)
    if a.focus and not a.resume:
        config = focus_config(config)
    torch.set_num_threads(5)
    # Disable external training loggers for the local farm videos.
    for key in (
        "wandb",
        "comet",
        "mlflow",
        "clearml",
        "neptune",
        "hub",
        "dvc",
        "raytune",
    ):
        if key in settings:
            dict.__setitem__(settings, key, False)
    if a.resume:
        model = YOLO(str((folder / "weights" / "last.pt").resolve(strict=True)))
        if a.classification_only:
            model.add_callback("on_train_start", classification_head_only)
        model.train(resume=True, device=a.device)
    else:
        from vision.selection import selected_weights

        checkpoint = a.start or selected_weights() or ROOT / "models/yolo11n.pt"
        model = YOLO(str(Path(checkpoint).resolve(strict=True)))
        if a.classification_only:
            model.add_callback("on_train_start", classification_head_only)
        model.train(
            data=str(config.resolve(strict=True)),
            epochs=a.epochs,
            imgsz=416,
            batch=8,
            patience=3 if a.focus else 7,
            device=a.device,
            workers=0,
            freeze=a.freeze,
            seed=47,
            cache="ram",
            project=str(folder.parent),
            name=a.name,
            exist_ok=False,
            plots=False,
            optimizer="AdamW",
            lr0=a.rate,
            cos_lr=True,
            warmup_epochs=0.5 if a.gentle else 1.5,
            **({"warmup_bias_lr": a.rate} if a.gentle else {}),
            mosaic=0.0 if a.focus or a.gentle else 0.45,
            close_mosaic=0 if a.focus or a.gentle else 3,
            scale=0.12 if a.gentle else 0.28,
            translate=0.05 if a.gentle else 0.1,
            fliplr=0.5,
            amp=False,
            save=True,
            verbose=False,
        )
    path = folder / "weights" / "best.pt"
    exported = YOLO(str(path)).export(
        format="onnx",
        imgsz=416,
        opset=17,
        dynamic=False,
        simplify=False,
        nms=False,
        device="cpu",
    )
    (folder / "browser.onnx").write_bytes(
        model_store.browser_export(Path(exported).read_bytes())
    )
    print("Local browser candidate", folder, flush=True)


if __name__ == "__main__":
    main()
