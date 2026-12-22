"""Verify the farm subset and write it directly into the unified package."""

import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]


def add_base(z, root=ROOT):
    folder = root / "dataset/sources/detection/prepared/all"
    manifest = json.loads((folder / "sources.json").read_text())
    groups = {}
    seen = set()
    with ZipFile(root / "dataset/sources/shed/reviewed.zip") as original:
        wanted = {n for n in original.namelist() if n.startswith("images/")}
        for row in manifest:
            name, split = row["name"], row["split"]
            if groups.setdefault(row["group"], split) != split:
                raise ValueError("Mixed split: " + name)
            path = f"images/{split}/{name}.jpg"
            image = (folder / path).read_bytes()
            digest = hashlib.sha256(image).hexdigest()
            if digest in seen or digest != row["sha256"]:
                raise ValueError("Changed or duplicate image: " + path)
            seen.add(digest)
            labels = f"labels/{split}/{name}.txt"
            content = (folder / labels).read_bytes()
            if row["source"] == "shed":
                source = path.replace("/shed_", "/")
                wanted.remove(source)
                if (
                    original.read(source)
                    != (root / "dataset/sources/shed" / source).read_bytes()
                ):
                    raise ValueError("Rebuild the shed ZIP before exporting")

                def boxes(raw):
                    return [
                        list(map(float, b.split()))
                        for b in raw.decode("utf-8-sig").splitlines()
                        if b.strip()
                    ]

                if boxes(content) != boxes(
                    original.read(labels.replace("/shed_", "/"))
                ):
                    raise ValueError("Shed labels changed since packaging")
            z.writestr(ZipInfo(path), image)
            z.writestr(ZipInfo(labels), content)
        if wanted:
            raise ValueError("Missing shed images. Prepare the full dataset again")
        z.writestr(
            ZipInfo("poultry.yaml"),
            "train: images/train\nval: images/val\ntest: images/test\nnames: [bird, egg]\n",
        )
        with (root / "dataset/sources/shed/reviewed.zip").open("rb") as f:
            z.writestr(
                ZipInfo("shed.sha256"), hashlib.file_digest(f, "sha256").hexdigest()
            )
        z.writestr(
            ZipInfo("sources.txt"),
            "Private academic training only. See GUIDE.md for attribution and terms.\n"
            "Shed recordings, COCO128, Penn-Fudan Pedestrian Database, IndustoAI Egg Detection, "
            "hayriyigit Chicken Detection, laaaliiiii Chicken Nests Eggs and Hens, "
            "jan-martens0124 Quail Egg. Revised labels on selected hen and quail egg photos.\n",
        )
    return seen


if __name__ == "__main__":
    from prepare_t4 import build

    build()
