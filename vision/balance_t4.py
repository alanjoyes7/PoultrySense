"""Audit every pair, then sample training photos only. Never edit source labels."""

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile, ZipInfo

import cv2
import numpy as np


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def nest_test(root, out):
    archive = root / "dataset/sources/detection/chicken-nests-eggs-and-hens.zip"
    with archive.open("rb") as f:
        if (
            hashlib.file_digest(f, "sha256").hexdigest()
            != "8d6f382f61b3e8f8242d47eab8e6099804319bbb2f4cf32c967a77cd97cf25c3"
        ):
            raise ValueError("Unexpected nest archive")
    with ZipFile(archive) as src:
        for line in (
            Path(__file__).with_name("nest_egg_boxes.txt").read_text().splitlines()
        ):
            i, *coords = map(int, line.split())
            im = cv2.imdecode(
                np.frombuffer(src.read(src.namelist()[i]), np.uint8),
                cv2.IMREAD_REDUCED_COLOR_2,
            )
            raw = cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, 94])[1].tobytes()
            labels = "".join(
                f"1 {x / 144} {y / 91} {w / 144} {h / 91}\n"
                for x, y, w, h in zip(*[iter(coords)] * 4, strict=True)
            )
            out.writestr(ZipInfo(f"images/test/nestegg_{i}.jpg"), raw)
            out.writestr(ZipInfo(f"labels/test/nestegg_{i}.txt"), labels)


def inspect_image(raw, labels):
    frame = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    if frame is None or min(frame.shape[:2]) < 10:
        raise ValueError("Unreadable image")
    h, w = frame.shape[:2]
    flags = []
    rows = np.array(
        [
            list(map(float, line.split()))
            for line in labels.decode("utf-8-sig").splitlines()
            if line.strip()
        ]
    ).reshape(-1, 5)
    if len(rows):
        _c, x, y, a, b = rows.T
        if (np.minimum(a * w, b * h) < 2).any():
            flags.append("under_2px")
        if (np.maximum(a / b * w / h, b / a * h / w) > 8).any():
            flags.append("extreme_shape")

        def overlap(mid, size):
            end = mid + size / 2
            start = mid - size / 2
            return (np.minimum.outer(end, end) - np.maximum.outer(start, start)).clip(
                min=0
            )

        both = overlap(x, a) * overlap(y, b)
        iou = both / (np.add.outer(a * b, a * b) - both)
        if np.any(np.triu(iou, 1) >= 0.9):
            flags.append("overlap_90")
    thumb = cv2.resize(frame, (24, 24), interpolation=cv2.INTER_AREA)
    grey = cv2.cvtColor(cv2.resize(thumb, (9, 8)), cv2.COLOR_BGR2GRAY)
    bits = int.from_bytes(np.packbits(grey[:, 1:] > grey[:, :-1]).tobytes(), "big")
    return [int(sum(rows[:, 0] == k)) for k in range(2)], flags, bits, thumb


def near_match(bits, thumb, prior):
    for other, small, name in prior:
        if (bits ^ other).bit_count() <= 5 and cv2.norm(
            thumb, small, cv2.NORM_L1
        ) / thumb.size <= 6:
            return name
    return None


def mark_reviewed(root, records):
    """Link the private visual review to exact source pairs, never to a filename alone."""
    shed = root / "dataset/sources/shed"
    index = shed / "label-review.json"
    review = (
        json.loads(index.read_text(encoding="utf8"))
        if index.exists()
        else {"version": "shed-v2", "held": {}, "revised": {}}
    )
    if review["version"] != "shed-v2":
        raise ValueError("Unknown shed label review")
    revised = Counter()
    for name, entry in review["revised"].items():
        split = entry["split"]
        key = f"images/{split}/shed_{name}.jpg"
        if (
            key not in records
            or sha((shed / key.replace("/shed_", "/")).read_bytes()) != entry["image"]
        ):
            raise ValueError("Changed or missing review frame " + name)
        label = shed / "labels" / split / (name + ".txt")
        if sha(label.read_bytes().replace(b"\r\n", b"\n")) != entry["label"]:
            raise ValueError(
                "Changed label. Recheck and update label-review.json for " + name
            )
        row = records[key]
        counts = entry.get("counts")
        if counts is None:
            counts = [0, 0]
            counts[entry["class"]] = entry["boxes"]
        if [row["birds"], row["eggs"]] != counts:
            raise ValueError("Rebuild from reviewed labels for " + name)
        row["review"] = review["version"]
        revised[split] += 1
    flag_file = shed / "review-flags.json"
    flagged = (
        json.loads(flag_file.read_text(encoding="utf8")) if flag_file.exists() else {}
    )
    for path, row in records.items():
        if row["source"] in ("shed", "shedcrop"):
            name = Path(path).stem.split("_", 1)[1]
            if name in review["held"]:
                raise ValueError("Held frame reappeared in the training set " + name)
            # Keep the user's saved file intact. Block its crop as well as the
            # original until the annotation has actually been revised.
            if row["split"] == "train" and name in flagged:
                current = (shed / "labels/train" / (name + ".txt")).read_bytes()
                if sha(current) == flagged[name]["label"]:
                    row["flags"].append(flagged[name]["reason"])
    if not index.exists():
        return {}
    return {
        "version": review["version"],
        "revised": dict(revised),
        "held": len(review["held"]),
        "sha256": sha(index.read_bytes()),
    }


def balance(root, src, out, origins):
    base = root / "dataset/sources/detection/prepared/all/sources.json"
    groups = {r["name"]: r["group"] for r in json.loads(base.read_text())}
    # Visual review of the Quail Detector v7 training images. Never filter the
    # reserved evaluation day by appearance or by detector performance.
    held = json.loads(Path(__file__).with_name("held_quail.json").read_text())
    records = {}
    signatures = {}
    splits = {}
    for path in src.namelist():
        if path.startswith("labels/"):
            continue
        if not path.startswith("images/"):
            out.writestr(ZipInfo(path), src.read(path))
            continue
        _, split, filename = path.split("/")
        name = Path(filename).stem
        label = f"labels/{split}/{name}.txt"
        source, group, issues = origins.get(
            name, (name.split("_")[0], groups.get(name, name), [])
        )
        key = sha(group.encode())[:20]
        if (
            "reserved_quail_day" not in issues
            and splits.setdefault(key, split) != split
        ):
            raise ValueError("Recording spans splits: " + name)
        raw = src.read(path)
        image_hash = sha(raw)
        labels = src.read(label)
        counts, flags, bits, thumb = inspect_image(raw, labels)
        flags.extend(issues)
        if source == "quail" and split == "train" and image_hash in held:
            flags.append("quail_" + held[image_hash])
        # This pinned outdoor export has sideways, stretched frames with partial labels.
        if source == "yard":
            flags.append("orientation_review")
        rec = {
            "source": source,
            "group": key,
            "split": split,
            "birds": counts[0],
            "eggs": counts[1],
            "flags": flags,
            "image": image_hash,
            "label": sha(labels),
        }
        records[path] = rec
        signatures[path] = (bits, thumb)
    review = mark_reviewed(root, records)
    prior = []
    used = defaultdict(Counter)

    # Prefer test over validation over training. Do not pick using model predictions.
    def rank(p):
        r = records[p]
        return (
            ["test", "val", "train"].index(r["split"]),
            r["source"] == "shedcrop",
            not r["eggs"],
            r["image"],
        )

    for path in sorted(records, key=rank):
        r = records[path]
        train = r["split"] == "train"
        s = r["source"]
        if train and r["flags"]:
            r["excluded"] = (
                "reserved" if "reserved_quail_day" in r["flags"] else "review"
            )
            continue
        bits, thumb = signatures[path]
        match = near_match(bits, thumb, prior)
        if match:
            r["similar_to"] = match
            if train or records[match]["split"] != r["split"]:
                r["excluded"] = "similar"
                continue
        if train:
            budget = used[s]
            # Cap both frames and total instances from dense scenes. Keep whole labels.
            photo_limit = {
                "nesthen": 132,
                "head": 48,
                "legs": 48,
                "ped": 40,
                "indoor": 102,
                "background": 37,
                "people": 39,
                "upper": 21,
                "lower": 21,
                "shedcrop": 103,
                "conveyor": 10,
            }.get(s)
            bird_limit = {
                "dense": 420,
                "coop": 400,
                "farm": 240,
                "chickendet": 160,
                "pen": 160,
                "behavior": 140,
            }.get(s)
            if (photo_limit and budget["images"] >= photo_limit) or (
                bird_limit and budget["birds"] + r["birds"] > bird_limit
            ):
                r["excluded"] = "source_cap"
                continue
            budget.update(images=1, birds=r["birds"], eggs=r["eggs"])
        prior.append((bits, thumb, path))
        label = path.replace("images/", "labels/").rsplit(".", 1)[0] + ".txt"
        for member in (path, label):
            out.writestr(ZipInfo(member), src.read(member))
    report = {
        "policy": "grouped-v2",
        "shed_review": review,
        "checked": len(records),
        "excluded": dict(
            Counter(r["excluded"] for r in records.values() if "excluded" in r)
        ),
        "training_by_source": dict(used),
        "records": records,
    }
    out.writestr(ZipInfo("audit.json"), json.dumps(report, sort_keys=True))
    print(report["excluded"])
    return {k: v for k, v in report.items() if k != "records"}


def field_quail(root, out, origins):
    """Optional private academic training supplement. Only import pinned JPEGs."""
    folder = root / "dataset/sources/detection/japanese_quail"
    if not folder.exists():
        return
    records = json.loads(Path(__file__).with_name("field_quail.json").read_text())
    for photo, rec in records.items():
        if not photo.isdecimal() or rec["license"] not in {"cc0", "cc-by", "cc-by-nc"}:
            raise ValueError("Review iNaturalist photo and license")
        raw = (folder / (photo + ".jpg")).read_bytes()
        if sha(raw) != rec["sha256"]:
            raise ValueError("Changed quail source: " + photo)
        name = "fieldquail_" + photo
        labels = "".join(" ".join(map(str, box)) + "\n" for box in rec["boxes"])
        out.writestr(ZipInfo("images/train/" + name + ".jpg"), raw)
        out.writestr(ZipInfo("labels/train/" + name + ".txt"), labels)
        origins[name] = ("fieldquail", rec["observation"], [])
    out.writestr(ZipInfo("field-quail-credits.json"), json.dumps(records, indent=2))


def download_field_quail(root):
    """Restore only the 57 pinned, attributed photos. Never overwrite modified photos."""
    import requests

    folder = root / "dataset/sources/detection/japanese_quail"
    folder.mkdir(parents=True, exist_ok=True)
    records = json.loads(Path(__file__).with_name("field_quail.json").read_text())
    with requests.Session() as http:
        for photo, rec in records.items():
            url = rec["url"]
            if not photo.isdecimal() or not url.startswith(
                (
                    "https://inaturalist-open-data.s3.amazonaws.com/photos/",
                    "https://static.inaturalist.org/photos/",
                )
            ):
                raise ValueError("Unexpected photo address")
            path = folder / (photo + ".jpg")
            if path.exists():
                if sha(path.read_bytes()) != rec["sha256"]:
                    raise ValueError("Local photo changed: " + photo)
                continue
            resp = http.get(url, timeout=30, allow_redirects=False)
            resp.raise_for_status()
            if sha(resp.content) != rec["sha256"]:
                raise ValueError("Photo unavailable or changed: " + photo)
            with path.open("xb") as f:
                f.write(resp.content)
    print("Verified field quail photos:", len(records))
