"""Plan quail-first training without moving or editing any original split."""

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipInfo

# Pin the owner's own Colab result, verified against its export report, and
# a general COCO starting model that predates all farm adaptations.
MODEL14 = "da7eb4caab26edd109a076fce377927781f651ad98bd3e9228cd82cbc6fcdf54"
GENERIC = "0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1"
RECIPE = "quail-v3"
FOLDS = 3

# Content IDs, never filenames. Visually related clips can have different
# recording hashes. Treat these as conservative session estimates.
SESSIONS = {
    "night-wire": {
        "0ad4163d06b8fceb",
        "2c079f6ddda523cc",
        "cf654eb57980c7dc",
        "a10a7e37413afcf8",
        "cf8f24dbba7127bc",
        "847f9d53d1173ce5",
        "3e9bb5feb14572de",
        "ad9a3c3fbc2021bf",
        "06d7aef102619bea",
        "3ac0c621078f4331",
        "5b95d253ce8d230b",
    },
    "dark-cage": {
        "156f8065a75007d4",
        "488c4696e39c2e51",
        "9bb97de07620d747",
        "b7e40397f49a6425",
        "a8f467a2bc6718c6",
    },
    "shed-wire": {"1036033d6879d078", "768965545b103d07", "81794082ea14f7a4"},
    "red-rail": {"02f8ab56f9b82cf9", "3c52c69cdbb6d583"},
    "early-shed": {"shed2", "shed3", "egg1"},
}
# Set aside text overlays, uncertain species and poorly resolved commercial
# scenes in this study. Preserve their full annotations in the mixed archive.
HOLD = {"362c451b129fd404", "9cff50a7203853ed", "c3a4ff0938ff60ff", "a45b53bfe8dd1ecf"}
CROWD = 4


def recording(path):
    name = Path(path).stem.split("_", 1)[1].rsplit("_", 1)[0]
    return name.removeprefix("clip_")


def session(path, row):
    if row["source"] in {"shed", "shedcrop"}:
        for label, clips in SESSIONS.items():
            if recording(path) in clips:
                return label
    if row["source"] in {"carton", "belt", "coop"} and row["split"] == "train":
        return "egg-series-" + row["source"]
    if row["source"] == "quail":
        # The public quail export repeats viewpoints across dates.
        return "public-quail-camera"
    return row["group"]


def eligible(path, row):
    if row["source"] in {"shed", "shedcrop"}:
        return recording(path) not in HOLD
    # Egg-only sources and genuine negatives are useful for both deployments.
    return row["birds"] == 0 or row["source"] in {"quail", "fieldquail"}


def counts(records, names):
    rows = [records[p] for p in names]
    return {
        "images": len(rows),
        "birds": sum(r["birds"] for r in rows),
        "eggs": sum(r["eggs"] for r in rows),
        "negatives": sum(not (r["birds"] or r["eggs"]) for r in rows),
        "crowded": sum(r["birds"] >= CROWD for r in rows),
    }


def plan(records):
    training = {
        p: r
        for p, r in records.items()
        if r["split"] == "train" and "excluded" not in r and eligible(p, r)
    }
    groups = defaultdict(list)
    original_group = {}
    for p, row in sorted(training.items()):
        group = session(p, row)
        if original_group.setdefault(row["group"], group) != group:
            raise ValueError("Source group split by session assignment")
        groups[group].append(p)

    # Score primary images once. Derived shed crops share the original's fold
    # and may only augment its training partition.
    def primary(names):
        return [p for p in names if training[p]["source"] != "shedcrop"]

    total = counts(training, primary(training))
    if not all(total.values()):
        raise ValueError("Missing quail, egg, crowd or negative examples")
    stats = {g: counts(training, primary(names)) for g, names in groups.items()}

    def size(group):
        return sum((n / total[k]) ** 2 for k, n in stats[group].items())

    assignment, loads = {}, [Counter() for _ in range(FOLDS)]
    for group in sorted(groups, key=lambda g: (-size(g), g)):
        # Minimum increase in squared normalized load across the five targets.
        def cost(i, group=group):
            return (
                sum(
                    (2 * loads[i][k] + n) * n / total[k] ** 2
                    for k, n in stats[group].items()
                ),
                loads[i]["images"],
                i,
            )

        which = min(range(FOLDS), key=cost)
        assignment[group] = which
        loads[which].update(stats[group])
    rows = {
        p: {"group": g, "fold": assignment[g]}
        for g, paths in groups.items()
        for p in paths
    }
    folds = []
    for idx in range(FOLDS):
        fit = [p for p, r in rows.items() if r["fold"] != idx]
        valid = primary(p for p, r in rows.items() if r["fold"] == idx)
        fold = {"fit": counts(training, fit), "validation": counts(training, valid)}
        if not all(all(v.values()) for v in fold.values()):
            raise ValueError("No balanced fold possible with the current sessions")
        folds.append(fold)
    # Keep all validation for the historical camera comparison. Don't use
    # overlapping night-cage clips or hen sources to choose the quail checkpoint.
    select = sorted(
        p
        for p, r in records.items()
        if r["split"] == "val"
        and "excluded" not in r
        and eligible(p, r)
        and session(p, r) not in groups
    )
    if not all(counts(records, select).values()):
        raise ValueError("Incomplete quail development set")
    return {
        "version": 1,
        "rows": rows,
        "folds": folds,
        "groups": len(groups),
        "selection": select,
        "selection_counts": counts(records, select),
        "training": counts(training, training),
        "crowd_min": CROWD,
        "cv_seed": "yolo11n.pt",
    }


def package(root, out):
    for name, expected in (("model14.pt", MODEL14), ("yolo11n.pt", GENERIC)):
        # The fixed Colab format keeps the original training checkpoint name.
        local = "model1.pt" if name == "model14.pt" else name
        data = (root / "models" / local).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError("Restore the verified training weights for " + name)
        out.writestr(ZipInfo(name), data)
    study = plan(json.loads(out.read("audit.json"))["records"])
    raw = json.dumps(study, sort_keys=True).encode()
    out.writestr(ZipInfo("study.json"), raw)
    return {
        "recipe": RECIPE,
        "checkpoint": "model14.pt",
        "study_sha256": hashlib.sha256(raw).hexdigest(),
        "focus": study["training"],
        "folds": study["folds"],
    }
