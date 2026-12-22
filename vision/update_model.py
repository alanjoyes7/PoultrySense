"""Import the latest Colab results and promote a better browser detector."""

import argparse
import hashlib
import io
import json
import re
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile, ZipFile

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import model_store as store
from vision.browser_score import compare, decision

SITE = "https://poultrysense.onrender.com"
DATASET = store.ROOT / "dataset/sources/shed/reviewed.zip"
T4 = store.ROOT / "PoultrySense-T4.zip"
# Read-only compatibility for past research results. New builds use T4 alone.
EXPANDED = store.ROOT / "PoultrySense-Expanded.zip"
STUDY = store.ROOT / "runs/transfer/PoultrySense-Study.zip"
RUNS = store.ROOT / "runs"
REPORT_FILE = re.compile(
    r"(shed|validation|test)/(?!(?:con|nul|prn|aux|com\d|lpt\d)\.)"
    r"[a-z0-9_-]{1,100}\.(csv|jpg|png|yaml)",
    re.ASCII | re.IGNORECASE,
)


def write(path, data):
    """Replace a complete file on the same volume, including on Windows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
        tmp.write(data)
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def save(path, value):
    write(path, (json.dumps(value, indent=2) + "\n").encode())


def latest(folder):
    files = [
        p
        for p in folder.glob("*.zip")
        if p.is_file()
        and re.fullmatch(
            r"PoultrySense-results(?: \(\d+\))?\.zip", p.name, re.IGNORECASE
        )
    ]
    if not files:
        raise ValueError(
            "No PoultrySense-results ZIP in Downloads. Finish the Colab export or use --zip PATH."
        )
    return max(files, key=lambda p: (p.stat().st_mtime_ns, p.name))


def versions():
    names = {
        p.stem
        for p in store.MODELS.glob("model*.*")
        if re.fullmatch(store.VERSION, p.stem) and p.suffix in (".pt", ".onnx")
    }
    return sorted(names, key=lambda name: int(name[5:]))


def read_export(path):
    if path.stat().st_size > 128 * 1024**2:
        raise ValueError("Results ZIP exceeds 128 MiB.")
    with ZipFile(path) as z:
        entries = z.infolist()
        names = {i.filename.lower() for i in entries}
        if (
            len(names) != len(entries)
            or len(entries) > 256
            or sum(i.file_size for i in entries) > 192 * 1024**2
            or any(i.file_size > 32 * 1024**2 for i in entries)
        ):
            raise ValueError("Oversized or duplicate files in results ZIP.")
        if not {"candidate.pt", "candidate.onnx"} <= set(z.namelist()):
            raise ValueError(
                "Use PoultrySense-results.zip from the final notebook cell. Both candidate files are required."
            )
        pt = z.read("candidate.pt")
        with ZipFile(io.BytesIO(pt)) as checkpoint:
            if not any(name.endswith("/data.pkl") for name in checkpoint.namelist()):
                raise ValueError("Invalid PyTorch checkpoint file.")
        weights = store.browser_export(z.read("candidate.onnx"))
        dataset = (
            z.read("dataset.sha256").decode().strip()
            if "dataset.sha256" in names
            else None
        )
        if dataset is not None and not re.fullmatch("[a-f0-9]{64}", dataset):
            raise ValueError("Invalid dataset checksum.")
        # Never unpack user-controlled paths or deserialize a downloaded checkpoint.
        reports = {
            name: z.read(name) for name in z.namelist() if REPORT_FILE.fullmatch(name)
        }
    return pt, weights, reports, dataset


def import_zip(path):
    pt, weights, reports, dataset = read_export(path)
    sha = store.digest(weights)
    known = versions()
    for version in known:
        model = store.model_path(version)
        if model.is_file() and store.digest(model.read_bytes()) == sha:
            print(f"Already imported as {version}.")
            return version
    # Archived reports also reserve a number when an older checkpoint is moved.
    history = [
        p.parent.name
        for p in RUNS.glob("model*/import.json")
        if re.fullmatch(store.VERSION, p.parent.name)
    ]
    version = f"model{max(int(name[5:]) for name in known + history) + 1}"
    model = store.model_path(version)
    folder = RUNS / version
    print(f"Importing {path.name} as {version}")
    for name, data in reports.items():
        write(folder / name, data)
    save(
        folder / "import.json",
        {
            "version": version,
            "archive": path.name,
            "sha256": sha,
            "checkpoint_sha256": store.digest(pt),
            "dataset_sha256": dataset,
        },
    )
    write(model.with_suffix(".pt"), pt)
    write(model, weights)
    return version


def hosted_upload(active, target, data):
    """Only send owner credentials to the configured farm. Never follow redirects."""
    import requests

    env = store.ROOT / ".env"
    config = {}
    if env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            key, _, value = line.partition("=")
            config[key] = value.strip()
    if not config.get("MODEL_SITE"):
        print("Local installation only. MODEL_SITE is unset.")
        return
    if config["MODEL_SITE"] != SITE or not config.get("ADMIN_TOKEN"):
        raise ValueError("Check MODEL_SITE and ADMIN_TOKEN in the private .env file.")
    url = SITE + "/api/mobile/model"
    auth = {"Authorization": "Bearer " + config["ADMIN_TOKEN"]}

    def call(method, suffix="", **options):
        response = requests.request(
            method, url + suffix, allow_redirects=False, timeout=(15, 120), **options
        )
        if response.status_code != 200:
            raise ValueError(
                f"Live farm returned HTTP {response.status_code}. Check the site and rerun."
            )
        return response

    print("Checking the hosted detector...", flush=True)
    current = call("GET", "/info", headers=auth).json()
    if current == active:
        headers = {
            **auth,
            "If-Match": active["sha256"],
            "X-Model-Version": target["version"],
            "X-Model-SHA256": target["sha256"],
            "Content-Type": "application/octet-stream",
        }
        call("PUT", headers=headers, data=data)
    elif current != target:
        raise ValueError(
            "The live model differs from your saved baseline. Restore its local backup before publishing."
        )
    # Also handles a retry after the upload succeeded but the connection dropped.
    live = call("GET", headers=auth)
    if (
        live.headers.get("X-Model-Version") != target["version"]
        or store.digest(live.content) != target["sha256"]
    ):
        raise ValueError("Could not verify the live download. Rerun the command.")
    print("Verified the live model download.")


def activate(active, target, data):
    if (
        store.local_info() != active
        or store.model_path(target["version"]).read_bytes() != data
    ):
        raise ValueError("Model files changed during comparison. Rerun the command.")
    hosted_upload(active, target, data)
    save(store.POINTER.with_name("previous-model.json"), active)
    save(store.POINTER, target)
    print(f"Activated {target['version']}. Restart the dashboard camera to reload.")


def rollback(active):
    previous = store.POINTER.with_name("previous-model.json")
    if not previous.is_file():
        raise ValueError("No previous activation to restore.")
    target = json.loads(previous.read_text(encoding="utf-8"))
    weights = store.model_path(target["version"]).read_bytes()
    if target == active or store.digest(weights) != target["sha256"]:
        raise ValueError("Previous detector is missing or changed.")
    activate(active, target, weights)


def training_archive_matches(recorded, shed_sha):
    if not recorded:
        return False
    if recorded == shed_sha:
        return True

    def matches(path):
        if not path.is_file():
            return False
        with path.open("rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest() == recorded

    try:
        if matches(T4):
            with ZipFile(T4) as z:
                if z.read("shed.sha256").decode().strip() != shed_sha:
                    return False
                if "training.json" in z.namelist():
                    info = json.loads(z.read("training.json"))
                    return (
                        info.get("version") == 1
                        and info.get("checkpoint") == "model4.pt"
                        and "model4.pt" in z.namelist()
                    )
            package = T4
        elif matches(STUDY):
            package = STUDY
        elif matches(EXPANDED):
            package = None
        else:
            return False
        if not EXPANDED.is_file():
            return False
        with ZipFile(EXPANDED) as base:
            if base.read("shed.sha256").decode().strip() != shed_sha:
                return False
        if package is None:
            return True
        with EXPANDED.open("rb") as f, ZipFile(package) as z:
            return (
                z.read("expanded.sha256").decode().strip()
                == hashlib.file_digest(f, "sha256").hexdigest()
                and z.read("shed.sha256").decode().strip() == shed_sha
            )
    except (BadZipFile, KeyError, ValueError, AttributeError):
        return False


def release_check(candidate, weights):
    from vision.detector_gate import assess

    results = {}
    for split in ("val", "test"):
        report = assess({candidate: weights}, split)[candidate]
        results[split] = report
        if report["reasons"]:
            break
    return results


def run(args):
    active = store.local_info()
    baseline = active["version"]
    print(f"Active local browser model: {baseline}")
    if args.list:
        for name in versions():
            path = store.model_path(name)
            files = " ".join(
                ext for ext in (".pt", ".onnx") if path.with_suffix(ext).is_file()
            )
            print(f"  {name}  {files}" + ("  [active]" if name == baseline else ""))
        return
    if args.rollback:
        return rollback(active)
    if not DATASET.is_file():
        raise ValueError(
            "Rebuild the reviewed sources with vision/prepare_t4.py --refresh."
        )
    candidate = (
        args.test
        or args.compare
        or import_zip(args.zip or latest(Path.home() / "Downloads"))
    )
    weights = store.model_path(candidate).read_bytes()
    target = {"version": candidate, "sha256": store.digest(weights)}
    if target == active and not (args.test or args.compare):
        print("This detector is already active. No change.")
        return
    folder = RUNS / candidate
    metadata = folder / "import.json"
    source = (
        json.loads(metadata.read_text(encoding="utf-8")) if metadata.exists() else {}
    )
    if source and source["sha256"] != target["sha256"]:
        raise ValueError(
            "Numbered detector changed since import. Restore it from backup."
        )
    split = "test" if args.test else "val"
    with DATASET.open("rb") as f:
        dataset_sha = hashlib.file_digest(f, "sha256").hexdigest()
    models = {baseline: store.model_path(baseline).read_bytes(), candidate: weights}
    report = compare(models, DATASET, split)
    report.update(active=active, candidate=target, dataset_sha256=dataset_sha)
    scores = report["scores"]
    reasons = [] if args.test else decision(scores[baseline], scores[candidate])
    if not training_archive_matches(source.get("dataset_sha256"), dataset_sha):
        reasons.append("missing or mismatched training ZIP checksum")
    if report["frames"] < 10:
        reasons.append("fewer than 10 reviewed frames")
    if not args.test and not reasons:
        gates = release_check(candidate, weights)
        report["release_checks"] = gates
        for split, gate in gates.items():
            reasons.extend(f"{split} - {reason}" for reason in gate["reasons"])
        if not reasons and set(gates) != {"val", "test"}:
            reasons.append("incomplete detector evaluation")
    report["reasons"] = reasons
    path = folder / f"{split}-vs-{baseline}.json"
    save(path, report)
    print("Report:", path)
    if args.test or args.compare or args.dry_run:
        print("Evaluation only. No changes to the app.")
        if args.test:
            return
    if reasons:
        print(f"Keeping {baseline} because of " + ", ".join(reasons) + ".")
    elif args.compare or args.dry_run:
        print(f"{candidate} passes validation and held-out checks.")
    else:
        activate(active, target, weights)


def main():
    from filelock import FileLock, Timeout
    from google.protobuf.message import DecodeError
    from playwright.sync_api import Error as BrowserError

    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--zip", type=Path, help="Choose a results ZIP instead of the newest download"
    )
    group.add_argument("--list", action="store_true", help="List local model numbers")
    group.add_argument("--compare", metavar="MODEL", help="Validation comparison only")
    group.add_argument(
        "--test", metavar="MODEL", help="Held-out test only, never publishes"
    )
    group.add_argument(
        "--rollback", action="store_true", help="Restore the previous active detector"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Import and score without publishing"
    )
    args = parser.parse_args()
    if args.dry_run and args.rollback:
        parser.error("Use --rollback alone to restore the previous detector.")
    store.POINTER.parent.mkdir(parents=True, exist_ok=True)
    try:
        with FileLock(store.POINTER.parent / "update-model.lock", timeout=0):
            run(args)
    except Timeout:
        parser.exit(1, "Another model update is running.\n")
    except (
        OSError,
        ValueError,
        KeyError,
        SyntaxError,
        BadZipFile,
        DecodeError,
        BrowserError,
    ) as exc:
        parser.exit(1, f"Model update stopped: {exc}\n")


if __name__ == "__main__":
    main()
