"""Build one private Colab upload using verified weights and YOLO detection ZIPs."""

import argparse
import hashlib
import io
import json
import math
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo

import yaml
from PIL import Image

if __package__:
    from .selection import ROOT
else:
    from selection import ROOT

CLASS_MAP = {
    "quail": 0,
    "quails": 0,
    "japanese quail": 0,
    "hen": 0,
    "hens": 0,
    "laying hen": 0,
    "laying hens": 0,
    "chicken": 0,
    "chickens": 0,
    "chickenoutside": 0,
    "egg": 1,
    "eggs": 1,
    "quail egg": 1,
    "quail eggs": 1,
    "chicken egg": 1,
    "chicken eggs": 1,
}
# Overlays are irrelevant only if a target object is also labelled.
IGNORE = {
    "tag",
    "tags",
    "damage",
    "mating",
    "doorclosed",
    "dooropen",
    "eggplastic",
    "lightoff",
    "lighton",
    "windowclosed",
    "windowopened",
    "windowopend",
}
TRUSTED_PT = "190d29a632fdea0386fe772790c184611514b220af44962cd1682da50f967fcf"


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def categories(raw):
    names = yaml.safe_load(raw)["names"]
    if isinstance(names, list):
        names = dict(enumerate(names))
    if not isinstance(names, dict):
        raise TypeError("Expected YOLO names in data.yaml")
    result = {}
    for i, name in names.items():
        cls = re.sub(r"[-_\s]+", " ", str(name).strip().lower())
        result[int(i)] = CLASS_MAP.get(cls, "ignore" if cls in IGNORE else "unknown")
    if not set(result.values()).intersection({0, 1}):
        raise ValueError(
            "No recognized quail, hen or egg class. Inspect the export's data.yaml."
        )
    return result


def remap(raw, classes):
    boxes = []
    for row in raw.decode("utf-8-sig").splitlines():
        if not row.strip():
            continue
        parts = row.split()
        if len(parts) != 5:
            raise ValueError("Choose YOLOv8 detection format with rectangular boxes")
        cls = classes.get(int(parts[0]), "unknown")
        if cls == "unknown":
            return None
        if cls == "ignore":
            continue
        x, y, w, h = map(float, parts[1:])
        if not all(map(math.isfinite, (x, y, w, h))) or not (
            0 < w <= 1
            and 0 < h <= 1
            and w / 2 - 1e-5 <= x <= 1 - w / 2 + 1e-5
            and h / 2 - 1e-5 <= y <= 1 - h / 2 + 1e-5
        ):
            raise ValueError("Invalid normalized bounding box")
        boxes.append(f"{cls} {x} {y} {w} {h}\n")
    return "".join(dict.fromkeys(boxes)).encode()


def collect(archive, output, seen, siblings, origins=None):
    # Route the reserved quail evaluation day only to test.
    counts = Counter()
    with ZipFile(archive) as z:
        entries = z.infolist()
        files = set(z.namelist())
        if len(entries) > 60000 or sum(e.file_size for e in entries) > 4_000_000_000:
            raise ValueError("Oversized archive or duplicate member names")
        configs = [p for p in files if p.split("/")[-1] in ("data.yaml", "data.yml")]
        if len(configs) != 1 or z.getinfo(configs[0]).file_size > 65536:
            raise ValueError("Use one YOLOv8 project per ZIP")
        config = configs[0]
        # Roboflow can repeat exactly the same YAML once per split.
        copies = [e for e in entries if e.filename == config]
        if (
            len(entries) - len(files) != len(copies) - 1
            or len(copies) > 3
            or any(e.file_size > 65536 or z.read(e) != z.read(config) for e in copies)
        ):
            raise ValueError("Conflicting or duplicate ZIP members")
        classes = categories(z.read(config))
        meta = yaml.safe_load(z.read(config)).get("roboflow", {})
        project = meta.get("project", "") if isinstance(meta, dict) else ""
        names = yaml.safe_load(z.read(config))["names"]
        plastic_ids = {
            str(k).encode()
            for k, v in (enumerate(names) if isinstance(names, list) else names.items())
            if str(v).lower() == "eggplastic"
        }
        source_type = {
            "quail-detector-3bm3l": "quail",
            "chicken-detection-6itdc-frb88": "dense",
        }.get(project, "coop" if plastic_ids else "rf_" + sha(archive)[:8])
        prefix = config[: -len(config.split("/")[-1])]
        for p in sorted(files):
            if not p.startswith(prefix):
                continue
            m = re.fullmatch(
                r"(train/images|images/train|test/images|images/test)/([^/\\]+)\.(jpg|jpeg|png)",
                p[len(prefix) :],
                re.IGNORECASE,
            )
            if not m:
                continue
            source = m.group(2)
            test = "test" in m.group(1)
            held_day = source_type == "quail" and source.startswith("20260622-")
            if test and not held_day:
                continue
            annotation = (
                prefix + m.group(1).replace("images", "labels") + "/" + source + ".txt"
            )
            if annotation not in files:
                counts["missing labels"] += 1
                continue
            if (
                z.getinfo(annotation).file_size > 1_000_000
                or z.getinfo(p).file_size > 32_000_000
            ):
                raise ValueError("Oversize image or label file")
            boxes = remap(z.read(annotation), classes)
            if not boxes:
                counts["unmapped or empty"] += 1
                continue
            family = (archive.name, source.split(".rf.")[0].lower())
            raw = z.read(p)
            digest = hashlib.sha256(raw).hexdigest()
            if digest in seen or family in siblings:
                counts["duplicate"] += 1
                continue
            with Image.open(io.BytesIO(raw)) as image:
                if image.width * image.height > 40_000_000 or image.format not in (
                    "PNG",
                    "JPEG",
                ):
                    raise ValueError("Expected a JPEG or PNG under 40 megapixels")
                suffix = "jpg" if image.format == "JPEG" else "png"
                image.verify()
            seen.add(digest)
            siblings.add(family)
            stem = "rf_" + digest[:32]
            split = "test" if test else "train"
            if origins is not None:
                flags = []
                if held_day and not test:
                    flags.append("reserved_quail_day")
                if source_type == "coop" and any(
                    line.split()[0] in plastic_ids
                    for line in z.read(annotation).splitlines()
                    if line.strip()
                ):
                    flags.append("plastic_egg")
                group = (
                    source_type
                    + "_"
                    + (
                        source[:8]
                        if source_type == "quail" and source[:8].isdigit()
                        else source.split(".rf.")[0]
                    )
                )
                origins[stem] = (source_type, group, flags)
            output.writestr(ZipInfo("images/" + split + "/" + stem + "." + suffix), raw)
            output.writestr(ZipInfo("labels/" + split + "/" + stem + ".txt"), boxes)
            counts["images"] += 1
            counts["bird boxes"] += sum(
                line.startswith(b"0 ") for line in boxes.splitlines()
            )
            counts["egg boxes"] += sum(
                line.startswith(b"1 ") for line in boxes.splitlines()
            )
    return counts


def local_subset(root, package):
    """Legacy RF experiment view only. Use dataset/yolo for balanced training."""
    base = root / "dataset/sources/detection/prepared/all"
    dest = base.parent / "roboflow"
    for section in ("images", "labels"):
        (dest / section / "train").mkdir(exist_ok=True, parents=True)
    rows = json.loads((base / "sources.json").read_text())
    for row in rows:
        if row["split"] == "train":
            row["image_path"] = str(base / "images/train" / (row["name"] + ".jpg"))
    with ZipFile(package) as src:
        for name in src.namelist():
            if not re.fullmatch(r"images/train/rf_[0-9a-f]{32}\.(jpg|png)", name):
                continue
            stem = Path(name).stem
            label = f"labels/train/{stem}.txt"
            (dest / name).write_bytes(src.read(name))
            (dest / label).write_bytes(src.read(label))
            rows.append(
                {
                    "name": stem,
                    "source": "roboflow",
                    "split": "train",
                    "image_path": str(dest / name),
                }
            )
    (dest / "sources.json").write_text(json.dumps(rows), encoding="utf8")
    (dest / "train.txt").write_text(
        "".join(r["image_path"] + "\n" for r in rows if r["split"] == "train"),
        encoding="utf8",
    )
    for split in ("val", "test"):
        (dest / (split + ".txt")).write_bytes((base / (split + ".txt")).read_bytes())
    (dest / "data.yaml").write_text(
        (base / "data.yaml")
        .read_text(encoding="utf8")
        .replace(base.as_posix(), dest.as_posix()),
        encoding="utf8",
    )


def latest_exports(inbox):
    """Use only the newest numbered export of each identified Roboflow project."""
    projects = {}
    standalone = []
    for archive in sorted(inbox.glob("*.zip")):
        with ZipFile(archive) as z:
            configs = {
                e.filename
                for e in z.infolist()
                if e.filename.split("/")[-1] in ("data.yaml", "data.yml")
            }
            if len(configs) != 1:
                raise ValueError(f"{archive.name}: expected one YOLO data.yaml")
            config = z.getinfo(configs.pop())
            if config.file_size > 65536:
                raise ValueError(f"{archive.name}: oversized YOLO configuration")
            info = yaml.safe_load(z.read(config))
        meta = info.get("roboflow") if isinstance(info, dict) else None
        if (
            not isinstance(meta, dict)
            or not all(
                isinstance(meta.get(k), str) and meta[k].strip()
                for k in ("workspace", "project")
            )
            or not re.fullmatch(r"[0-9]{1,9}", str(meta.get("version")))
        ):
            standalone.append(archive)
            continue
        key = (meta["workspace"].casefold(), meta["project"].casefold())
        projects.setdefault(key, []).append((int(meta["version"]), archive))
    for versions in projects.values():
        latest = max(versions)
        standalone.append(latest[1])
        for version, path in versions:
            if path == latest[1]:
                continue
            if version == latest[0] and sha(path) != sha(latest[1]):
                raise ValueError(
                    f"Conflicting exports for version {version}: {path.name}, {latest[1].name}"
                )
            print(f"Skipping {path.name}. Using {latest[1].name}.")
    return sorted(standalone)


def additional_sources(root, out, seen):
    """Retain only verified, annotated training samples from the auxiliary trials."""
    raw = root / "dataset/sources/detection"
    prepared = raw / "prepared"
    counts = Counter()
    for name, allowed in (
        ("transfer", {"chickendet", "behavior"}),
        ("farm", {"farm"}),
        ("hard7B", {"indoor_people", "pen"}),
    ):
        folder = prepared / name
        for row in json.loads((folder / "sources.json").read_text()):
            source = row["source"]
            stem = row["name"]
            if (
                row["split"] != "train"
                or source not in allowed
                or not re.fullmatch(r"[\w.-]+", stem)
            ):
                raise ValueError("Unexpected supplemental image: " + stem)
            image = (folder / "images/train" / (stem + ".jpg")).read_bytes()
            digest = hashlib.sha256(image).hexdigest()
            if digest != row["sha256"]:
                raise ValueError("Supplement changed: " + stem)
            if digest in seen:
                continue
            seen.add(digest)
            labels = (folder / "labels/train" / (stem + ".txt")).read_bytes()
            if (not labels.strip()) != (source == "indoor_people"):
                raise ValueError("Check background label: " + stem)
            out.writestr(ZipInfo("images/train/" + stem + ".jpg"), image)
            out.writestr(ZipInfo("labels/train/" + stem + ".txt"), labels)
            counts[source] += 1
    credits = json.loads((raw / "coco_people/credits.json").read_text())
    ids = {
        int(Path(n).stem.split("_")[-1])
        for n in out.namelist()
        if n.startswith("images/train/indoor_people_")
    }
    credits["images"] = [r for r in credits["images"] if r["id"] in ids]
    if len(credits["images"]) != len(ids):
        raise ValueError("Missing COCO attribution")
    out.writestr(ZipInfo("coco-credits.json"), json.dumps(credits, indent=2))
    return counts


def summary(package):
    """Validate the complete split and count empty labels independently of the sources."""
    seen = set()
    records = package.namelist()
    if len(records) != len(set(records)):
        raise ValueError("Duplicate member in output")
    splits = {}
    labels = {p for p in records if p.startswith("labels/")}
    for split in ("train", "val", "test"):
        counts = {"images": 0, "birds": 0, "eggs": 0, "negatives": 0}
        for n in records:
            if not n.startswith(f"images/{split}/"):
                continue
            if not re.fullmatch(r"images/(train|val|test)/[\w.-]+\.(jpg|png)", n):
                raise ValueError(n)
            digest = hashlib.sha256(package.read(n)).hexdigest()
            if digest in seen:
                raise ValueError("Duplicate photo: " + n)
            seen.add(digest)
            source = f"labels/{split}/{Path(n).stem}.txt"
            if source not in labels:
                raise ValueError("Missing or repeated label: " + source)
            labels.remove(source)
            payload = package.read(source)
            mapped = remap(payload, {0: 0, 1: 1})
            if mapped is None or len(mapped.splitlines()) != len(payload.splitlines()):
                raise ValueError("Invalid or repeated annotation: " + source)
            counts["images"] += 1
            counts["negatives"] += int(not mapped)
            for line in mapped.splitlines():
                counts["birds" if line.startswith(b"0 ") else "eggs"] += 1
        if not counts["birds"] or not counts["eggs"]:
            raise ValueError("Missing class: " + split)
        splits[split] = counts
    if labels or not splits["train"]["negatives"]:
        raise ValueError("Unpaired labels or missing training negatives")
    return splits


def retry_rename(source, destination):
    """A Windows indexer can briefly keep a freshly written folder open."""
    for delay in (0.1, 0.25, 0.5, 1, 2, 3):
        try:
            source.rename(destination)
            return
        except PermissionError:
            time.sleep(delay)
    source.rename(destination)


def publish(root, stage, package):
    """Replace only a verified, generated view. Refuse to discard manual edits."""
    dest = root / "PoultrySense-T4.zip"
    target = root / "dataset/yolo"
    pending = stage / "yolo"
    pending.mkdir()
    if target.exists():
        reference = json.loads((target / "checksums.json").read_text())
        present = {
            p.relative_to(target).as_posix()
            for p in target.rglob("*")
            if p.is_file()
            and p.name != "checksums.json"
            and not p.name.endswith(".cache")
        }
        if present != set(reference) or any(
            sha(target / n) != reference[n] for n in present
        ):
            raise ValueError(
                "Generated dataset/yolo has local edits. Preserve those edits before rebuilding."
            )
        if dest.is_file() and sha(dest) == sha(package):
            print("Dataset unchanged. Keeping the existing T4 checksum.")
            return
    checksums = {}
    with ZipFile(package) as z:
        if z.testzip():
            raise ValueError("Corrupt Colab package")
        for name in z.namelist():
            if name.startswith(("images/", "labels/")) or name in (
                "poultry.yaml",
                "training.json",
                "audit.json",
                "study.json",
            ):
                path = pending / name
                if not path.resolve().is_relative_to(pending.resolve()):
                    raise ValueError(name)
                path.parent.mkdir(parents=True, exist_ok=True)
                raw = z.read(name)
                path.write_bytes(raw)
                checksums[name] = hashlib.sha256(raw).hexdigest()
    (pending / "checksums.json").write_text(json.dumps(checksums, indent=2))
    old = stage / "old"
    if target.exists():
        retry_rename(target, old)
    try:
        retry_rename(pending, target)
        package.replace(dest)
    except OSError:
        if target.exists() and not pending.exists():
            retry_rename(target, pending)
        if old.exists():
            retry_rename(old, target)
        raise


def build(root=ROOT):
    if __package__:
        from .pack_detector import add_base
    else:
        from pack_detector import add_base
    raw = root / "dataset/sources"
    inbox = raw / "roboflow"
    inbox.mkdir(parents=True, exist_ok=True)
    archives = latest_exports(inbox)
    weights = root / "models/reference.pt"
    if sha(weights) != TRUSTED_PT:
        raise ValueError("Restore the verified reference.pt checkpoint before packaging.")
    (root / ".local").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=root / ".local", prefix="colab-") as td:
        stage = Path(td)
        tmp = stage / "training.zip"
        with ZipFile(tmp, "w") as out:
            seen = add_base(out, root)
            out.writestr(ZipInfo("model4.pt"), weights.read_bytes())
            log = []
            origins = {}
            families = set()
            for archive in archives:
                counts = collect(archive, out, seen, families, origins)
                if not counts["images"] or (
                    "quail" in archive.stem.lower()
                    and not counts["bird boxes"]
                    and "egg" not in archive.stem.lower()
                ):
                    raise ValueError("No usable data from " + archive.name)
                print(archive.name, dict(counts))
                log.append(f"{archive.name} {sha(archive)} {dict(counts)}")
            additional_sources(root, out, seen)
            if __package__:
                from .integrate_detector import integrate
            else:
                from integrate_detector import integrate
            integrated = integrate(root, out, seen, origins)
            print("Extra training candidates", dict(integrated))
            log.extend(
                [
                    "Fei Shi and Weihong Ma, CageAwareEggDataset, CC BY 4.0. Channel 2 egg belt crops only. https://huggingface.co/datasets/Fish916/CageAwareEggDataset",
                    "Jonathan Aguilar, Huevos de gallina, cropped training polygons converted to boxes. https://www.kaggle.com/datasets/jonathanaguilara/huevos-de-gallina",
                    "Mohamed Traore, Chicken Detection and Tracking v2, public domain. New hand labels on selected training photos. https://universe.roboflow.com/chickens/chicken-detection-and-tracking",
                    "Additional ChickenDet training photos only. File provenance and crop windows in additional-training.json.",
                ]
            )
            log.extend(
                [
                    "ChickenDet training photos and labels, ChickenVerse, CC BY-NC-SA 4.0 https://doi.org/10.5281/zenodo.20672799",
                    "Chicken Behavior Analysis, Zarrat Ehsan and Mohtavipour Shafti https://github.com/TaherehZarratEhsan/Chicken-Behavior-Analysis",
                    "COCO 2017 background samples only. Per-image attribution in coco-credits.json.",
                    "Japanese quail from iNaturalist where included. See field-quail-credits.json for sources, attributions, license codes and new box annotations.",
                    "Private academic study only. Keep the footage, weights and results private.",
                ]
            )
            out.writestr(ZipInfo("external-sources.txt"), "\n".join(log))
            if __package__:
                from .balance_t4 import balance, field_quail, nest_test
            else:
                from balance_t4 import balance, field_quail, nest_test
            nest_test(root, out)
            field_quail(root, out, origins)
        balanced = stage / "balanced.zip"
        with ZipFile(tmp) as src, ZipFile(balanced, "w") as out:
            summary(src)
            audit = balance(root, src, out, origins)
        tmp = balanced
        with ZipFile(tmp) as src:
            splits = summary(src)
        with ZipFile(tmp, "a") as out:
            if __package__:
                from .quail_study import package
            else:
                from quail_study import package
            info = {
                "version": 1,
                "splits": splits,
                "audit": audit,
                **package(root, out),
            }
            out.writestr(ZipInfo("training.json"), json.dumps(info, indent=2))
            if sum(e.file_size for e in out.infolist()) > 4_000_000_000:
                raise ValueError("Archive exceeds 4 GB")
        if archives:
            local_subset(root, tmp)
        publish(root, stage, tmp)
    print(json.dumps(info, indent=2))
    print("Upload only", root / "PoultrySense-T4.zip")


def refresh():
    """Rebuild from reviewed pairs only, including the browser validation data."""
    for script, *args in [
        ("export_shed.py", "--labelled-only"),
        ("prepare_detector.py", "--expanded", "--name", "mixed"),
        ("prepare_detector.py", "--full", "--name", "all"),
    ]:
        subprocess.run(
            [sys.executable, "-B", str(ROOT / "vision" / script), *args],
            cwd=ROOT,
            check=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Refresh reviewed farm sources and benchmarks first. Pending frames are excluded.",
    )
    parser.add_argument(
        "--field-quail",
        action="store_true",
        help="Retrieve missing Japanese quail photos by checksum before building",
    )
    args = parser.parse_args()
    if args.field_quail:
        if __package__:
            from .balance_t4 import download_field_quail
        else:
            from balance_t4 import download_field_quail
        download_field_quail(ROOT)
    if args.refresh:
        refresh()
    build()
