"""Prepare the private one-upload Colab comparison and model4 fine-tune."""

import csv
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import av

from vision.detector_gate import Frames

OUT = Path("runs/khoroos")
TRAINING = Path("PoultrySense-T4.zip")
ARCHIVE = Path("PoultrySense-Khoroos.zip")
NOTEBOOK = Path("PoultrySense_Khoroos.ipynb")


def silent_sample(file):
    data = io.BytesIO()
    with av.open(str(file)) as src, av.open(data, "w", format="mp4") as dst:
        stream = src.streams.video[0]
        target = dst.add_stream_from_template(stream)
        start = None
        for packet in src.demux(stream):
            if packet.dts is None:
                continue
            if start is None:
                start = packet.dts
            if (packet.dts - start) * packet.time_base > 10.4:
                break
            packet.stream = target
            dst.mux(packet)
    data.seek(0)
    with av.open(data) as check:
        if len(check.streams) != 1 or not check.streams.video:
            raise ValueError("Expected one muted stream")
        if next(check.decode(video=0), None) is None:
            raise ValueError("Cannot decode sample")
    return data.getvalue()


def package():
    with ZipFile(TRAINING) as training:
        if training.testzip() or training.read("shed.sha256").decode().strip() != sha(Path("dataset/sources/shed/reviewed.zip")):
            raise ValueError("Rebuild the T4 ZIP")
    temp = ARCHIVE.with_suffix(".tmp")
    with ZipFile(temp, "w") as z:
        z.write(TRAINING, TRAINING.name)
        for module in (
            "browser_score",
            "khoroos_compare",
            "khoroos_models",
            "khoroos_report",
            "khoroos_video",
        ):
            z.write("vision/" + module + ".py")
        z.writestr("vision/__init__.py", "")
        for split in ("val", "test"):
            frames = Frames(split)
            labels = {
                name: [frames.sources[name], truth]
                for name, truth in frames.labels.items()
            }
            baseline = OUT / f"chrome-{split}.json"
            inputs = json.loads(baseline.read_text())
            if inputs.get("frame_sha") != {
                name: hashlib.sha256(frames.read(name)).hexdigest() for name in labels
            }:
                raise ValueError(
                    "Refresh Chrome predictions with python -m vision.khoroos_baseline"
                )
            z.write(baseline)
            z.writestr(
                f"bench/{split}/labels.json",
                json.dumps(labels),
                compress_type=ZIP_DEFLATED,
            )
            for name in labels:
                z.writestr(f"bench/{split}/{name}", frames.read(name))
        with Path("dataset/sources/shed/manifest.csv").open(encoding="utf-8-sig") as f:
            names = list(
                dict.fromkeys(
                    r["recording"]
                    for r in csv.DictReader(f)
                    if r["split"] in ("val", "test")
                )
            )
        for i, name in enumerate(names, 1):
            p = Path("videos") / name
            if not p.suffix:
                p = p.with_suffix(".mp4")
            if p.resolve().parent != Path("videos").resolve():
                raise ValueError(name)
            z.writestr(f"clips/shed-{i}.mp4", silent_sample(p))
    with ZipFile(temp) as z:
        if z.testzip():
            raise ValueError("Archive corrupt")
    temp.replace(ARCHIVE)
    print(ARCHIVE, round(ARCHIVE.stat().st_size / 1e6, 1), "MB")


def sha(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


UPLOAD = """import hashlib, io, tempfile, zipfile, os, sys
from pathlib import Path
from google.colab import files

uploaded=files.upload()
if len(uploaded)!=1:
    raise ValueError("Select only PoultrySense-Khoroos.zip")
blob=next(iter(uploaded.values()))
if hashlib.sha256(blob).hexdigest()!="EXPECTED":
    raise ValueError("Wrong ZIP or notebook version. Select the matching PoultrySense-Khoroos.zip.")
work=Path(tempfile.mkdtemp(prefix="shed-study-")).resolve()
with zipfile.ZipFile(io.BytesIO(blob)) as bundle:
    if bundle.testzip():raise ValueError("Damaged upload")
    for item in bundle.infolist():
        dst=(work/item.filename).resolve()
        if work not in dst.parents or item.is_dir():raise ValueError(item.filename)
        dst.parent.mkdir(exist_ok=True,parents=True)
        with dst.open("xb") as f:f.write(bundle.read(item))
os.chdir(work)
archive=(work/"PoultrySense-T4.zip").read_bytes()
del blob,uploaded
print("Private study files verified.")"""

REPLAY = """import subprocess, shutil, sys
def run(*args):
    subprocess.run([sys.executable,*map(str,args)], check=True, cwd=work)
if REPLAY_KHOROOS:
    if sys.version_info<(3,12):raise RuntimeError("Choose a Python 3.12+ Colab runtime")
    run("-m","pip","install","-q","khoroos[onnx-gpu]==0.6.0","transformers>=4.55,<6")
    run("-c","import torch, onnxruntime as rt; print(rt.get_available_providers()); assert 'CUDAExecutionProvider' in rt.get_available_providers()")
    run("-m","vision.khoroos_compare","--device","cuda","--batch","2")
    run("-m","vision.khoroos_report")
    run("-m","vision.khoroos_video",*sorted((work/"clips").glob("*.mp4")),"--weights",root/"model4.pt","--device","cuda")
    reports=work/"runs/khoroos"
    results=shutil.make_archive(str(work/"Khoroos-review"),"zip",reports)
    files.download(results)
else:
    print("Replay skipped. Your existing Windows comparison remains available.")"""


def notebook():
    source = json.loads(Path("PoultrySense_Colab.ipynb").read_text(encoding="utf8"))
    cells = source["cells"]
    output = []

    def put(kind, body):
        cell = {
            "cell_type": kind,
            "source": body.strip().splitlines(True),
            "metadata": {},
            "id": f"study-{len(output):02d}",
        }
        if kind == "code":
            cell.update(execution_count=None, outputs=[])
        output.append(cell)

    def copy(i):
        put(cells[i]["cell_type"], "".join(cells[i]["source"]))

    put(
        "markdown",
        """# PoultrySense · Shed study and model4 fine-tuning

Use a private **T4 GPU** runtime. Upload only **PoultrySense-Khoroos.zip** when asked. The ZIP contains your training set, model4, held-out images, muted shed excerpts and the comparison code. Keep it private.

**Fast path** — leave the replay off and run the training cells in order. The last training cell downloads **PoultrySense-results.zip**. The live camera remains unchanged.

**Optional replay** — run the final section to compare the original model4 browser predictions with two Khoroos detectors and test VideoMAE. This replay is independent of the newly trained checkpoint. Khoroos is restricted to noncommercial use. [Software](https://pypi.org/project/khoroos/0.6.0/) · [Detector](https://huggingface.co/amirivojdan/khoroos_detector_dfine_n) · [Action model](https://huggingface.co/amirivojdan/khoroos_action_videomae_small)""",
    )
    copy(1)
    copy(2)
    put(
        "markdown",
        "## 1. Upload the private experiment bundle\nUse the notebook and ZIP generated together. A checksum prevents mixing versions.",
    )
    put("code", UPLOAD.replace("EXPECTED", sha(ARCHIVE)))
    copy(5)
    copy(6)
    copy(7)
    put(
        "markdown",
        """## 3. Fine-tune the winning detector

Start from the verified **model4** weights. Train both bird and egg detection at 416 px with a low learning rate. Stop early after 12 epochs without improvement. Only training images update the weights. Reduce the batch to 8 if GPU memory is limited. Disable external experiment loggers for this session.""",
    )
    train = "".join(cells[9]["source"])
    train = train.replace(
        "from ultralytics import YOLO, settings",
        """from ultralytics import YOLO, settings
os.environ["WANDB_MODE"]="disabled"
for key in ("wandb","comet","mlflow","clearml","neptune","hub","dvc","raytune"):
    if key in settings:
        dict.__setitem__(settings,key,False)""",
    )
    train = train.replace(
        "fine_tune = initial.is_file()",
        "fine_tune = initial.is_file()\nif not fine_tune: raise ValueError('Expected the starting checkpoint model4.pt')",
    )
    train = train.replace(
        "YOLO(str(initial) if fine_tune else 'yolo11n.pt')", "YOLO(str(initial))"
    )
    put("code", train)
    for i in range(10, 16):
        copy(i)
    put(
        "markdown",
        r"""## Back on Windows

Keep the original dataset ZIPs on your PC. Leave **PoultrySense-results.zip** in Downloads. Open PowerShell in the project folder and run the dry run first.

~~~powershell
.\.edge\Scripts\python vision/update_model.py --dry-run
~~~

Use the following command only if all comparison and release checks pass.

~~~powershell
.\.edge\Scripts\python vision/update_model.py
~~~

The release targets are 95% precision and 85% recall for each class and zero false boxes on the negative images. Review the complete Chrome evaluation, including egg-check mode. Avoid repeatedly selecting checkpoints from the same test footage.""",
    )
    put(
        "markdown",
        """## Optional · Replay Khoroos on the T4

**Skip this section to save GPU time.** To run only the replay, finish section 1, then jump here. Set the switch below to True. The replay needs Python 3.12+ and an active NVIDIA runtime. It downloads the three pinned Khoroos models.

The script reruns both D-FINE detectors and evaluates model4's saved Chrome outputs on the identical frames. It then runs model4 with Khoroos tracking and VideoMAE on five short excerpts. Download **Khoroos-review.zip** and open **comparison.html**. Check the annotated MP4 files alongside each activity CSV. A suggested action is unverified. The IDs restart for each video. Do not import this review ZIP as a trained model.""",
    )
    put("code", "REPLAY_KHOROOS = False # @param {type:'boolean'}\n" + REPLAY)
    source.update(
        cells=output,
        nbformat=4,
        nbformat_minor=5,
        metadata={
            "accelerator": "GPU",
            "colab": {"gpuType": "T4"},
            "kernelspec": {
                "name": "python3",
                "display_name": "Python 3",
                "language": "python",
            },
        },
    )
    NOTEBOOK.write_text(
        json.dumps(source, indent=1, ensure_ascii=False) + "\n", encoding="utf8"
    )
    print(NOTEBOOK)


if __name__ == "__main__":
    package()
    notebook()
