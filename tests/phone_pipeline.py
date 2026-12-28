"""Private bundle integration check. Run from project root in the edge environment."""
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "vision"))
from pull_samples import apply_reviews, pull
from update_dataset import ingest


def main():
    with tempfile.TemporaryDirectory() as work:
        base = Path(work)
        folder = base / "videos/train"
        dataset = base / "dataset/sources/shed"
        for name in ("runs/phone/build.py", "runs/model7/PoultrySense-Focused.ipynb", "PoultrySense-T4.zip"):
            dest = base / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, dest)
        records, blobs = [], {}
        for i, boxes in enumerate(([[1,1000,2000,3000,4000]], [], None)):
            buf = io.BytesIO()
            Image.new("RGB", (180,120), (i*80,31,60)).save(buf, "JPEG")
            key = hashlib.sha256(buf.getvalue()).hexdigest()
            records.append(dict(id=key,reason=["missed","wrong","auto"][i],boxes=boxes))
            blobs["/"+key] = buf.getvalue()

        def request(method, suffix=""):
            if method == "DELETE":
                assert any(folder.glob("*"+suffix[1:]+".jpg"))
                del blobs[suffix]
                return
            return SimpleNamespace(json=lambda:records,content=blobs.get(suffix))

        assert pull(request, folder) == 3 and not blobs
        ingest(folder.parent, dataset, 1)
        apply_reviews(folder,dataset)
        subprocess.run([sys.executable, "-B", "runs/phone/build.py"], cwd=base, check=True)
        trial = base / "runs/phone"
        cells = json.loads((trial/"PoultrySense-Phone.ipynb").read_text(encoding="utf8"))["cells"]
        scope = {"archive":(trial/"PoultrySense-T4.zip").read_bytes()}
        old = tempfile.tempdir
        try:
            tempfile.tempdir = str(base)
            exec("".join(cells[5]["source"]),scope)
        finally:
            tempfile.tempdir = old
        root = scope["root"]
        code = "".join(cells[12]["source"])
        fragment = code[code.index("    tiny=[]"):code.index("    assert all(p.parent")]
        scope.update(train=[root/k for k in sorted(scope["plan"])],fit=[],extra=[],develop=[],
                     replay_summary={},lists=lambda name,fit,dev:fit)
        exec("if True:\n"+fragment,scope)
        assert len(scope["tiny"]) == 210
        assert len(scope["train_config"]) == 66
        assert len(scope["phone"]) == 2
        labels = sorted(x.read_text().split() for x in (root/"phone/labels/train").glob("*.txt"))
        assert labels == [[],["1","0.200000","0.300000","0.200000","0.200000"]]
        print("Verified corrected egg, confirmed empty frame and exclusion of unreviewed photo.")


if __name__ == "__main__":
    main()
