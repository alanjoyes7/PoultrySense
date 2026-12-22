"""Validate reviewed labels, build a local gallery and make a Colab-only archive."""

import argparse
import csv
import html
import json
import zipfile
from pathlib import Path

import yaml
from train import dataset_spec


def export(root, dest, labelled_only=False):
    config = dataset_spec(root, labelled_only=labelled_only)
    config["path"] = "."
    summary = []
    gallery = []
    paths = []
    index = root / "imports.json"
    sources = {
        "clip_" + key[:16]: record["file"]
        for key, record in (
            json.loads(index.read_text(encoding="utf8")) if index.exists() else {}
        ).items()
    }
    groups = {}
    for split in ("train", "val", "test"):
        if split not in config:
            continue
        for p in sorted((root / "images" / split).iterdir()):
            if p.suffix.lower() not in (".jpg", ".jpeg", ".png"):
                continue
            lp = root / "labels" / split / (p.stem + ".txt")
            if labelled_only and not lp.is_file():
                continue
            paths.extend([p, lp])
            rows = [
                list(map(float, line.split()))
                for line in lp.read_text().splitlines()
                if line.strip()
            ]
            if len(set(map(tuple, rows))) != len(rows):
                raise ValueError(f"Duplicate label in {lp}")
            pp = root / "proposals" / split / (p.stem + ".json")
            proposed = json.loads(pp.read_text()) if pp.exists() else []
            source, _, frame = p.stem.rpartition("_")
            if source.startswith("clip_") or source.startswith(("shed", "egg")):
                if groups.setdefault(source, split) != split:
                    raise ValueError(f"Recording crosses splits: {source}")
            source = sources.get(source, source)
            if source.startswith(("=", "+", "-", "@")):
                source = "'" + source
            summary.append(
                [
                    split,
                    p.name,
                    source,
                    frame,
                    len(proposed),
                    sum(r[0] == 0 for r in rows),
                    sum(r[0] == 1 for r in rows),
                ]
            )
            marks = []
            for cls, x, y, w, h in rows:
                color = "#ffb611" if cls else "#34fa98"
                marks.append(
                    f'<rect x="{x - w / 2}" y="{y - h / 2}" width="{w}" height="{h}" fill="none" stroke="{color}" vector-effect="non-scaling-stroke" stroke-width="1.8"/>'
                )
            name = html.escape(p.name)
            gallery.append(
                f'<article class="{split}"><div><img loading="lazy" src="images/{split}/{name}" alt="{name}"><svg viewBox="0 0 1 1" preserveAspectRatio="none">{"".join(marks)}</svg></div><p>{split} · {name}<br>{summary[-1][-2]} birds · {summary[-1][-1]} eggs</p></article>'
            )
    with (root / "manifest.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "split",
                "filename",
                "recording",
                "frame_index",
                "draft_boxes",
                "birds",
                "eggs",
            ]
        )
        writer.writerows(summary)
    (root / "review.html").write_text(
        """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>PoultrySense label review</title>
<style>body{font:16px system-ui;background:#f3f6ee;color:#143b2c;margin:3%}header{position:sticky;top:0;background:#f3f6ee;padding:10px 0;z-index:1}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(345px,100%),1fr));gap:16px}article{background:white;border-radius:14px;overflow:hidden}div{position:relative}img{display:block;width:100%}svg{position:absolute;inset:0;width:100%;height:100%}p{margin:10px 18px}body:has(#hide:checked) svg,body:has(#val:checked) .train{display:none}body:has(#large:checked) main{grid-template-columns:minmax(0,850px)}label{margin-right:18px;display:inline-block}</style>
<h1>PoultrySense label review</h1><header>Green · bird &nbsp; Gold · egg &nbsp; <label><input type="checkbox" id="hide"> Hide boxes</label><label><input type="checkbox" id="val"> Validation only</label><label><input type="checkbox" id="large"> Large view</label></header><main>"""
        + "".join(gallery)
        + "</main></html>",
        encoding="utf8",
    )
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for p in paths:
            z.write(p, p.relative_to(root).as_posix())
        z.writestr("poultry.yaml", yaml.safe_dump(config))
        z.write(root / "manifest.csv", "manifest.csv")
    with zipfile.ZipFile(dest) as z:
        if z.testzip() is not None:
            raise ValueError("ZIP integrity check failed")
    print(
        dest,
        len(summary),
        "images",
        sum(row[-3] for row in summary),
        "initial proposals",
    )


def same_snapshot(staged, previous):
    """Ignore ZIP timestamps when the exact reviewed files are unchanged."""
    if not previous.is_file():
        return False
    try:
        with zipfile.ZipFile(staged) as fresh, zipfile.ZipFile(previous) as old:
            return fresh.namelist() == old.namelist() and all(
                fresh.read(name) == old.read(name) for name in fresh.namelist()
            )
    except zipfile.BadZipFile:
        return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path("dataset/sources/shed"))
    parser.add_argument(
        "--output", type=Path, default=Path("dataset/sources/shed/reviewed.zip")
    )
    parser.add_argument(
        "--labelled-only",
        action="store_true",
        help="Exclude pending frames from this ZIP",
    )
    args = parser.parse_args()
    from tempfile import TemporaryDirectory

    with TemporaryDirectory(dir=args.output.parent) as folder:
        staged = Path(folder) / args.output.name
        export(args.dataset, staged, args.labelled_only)
        if not same_snapshot(staged, args.output):
            staged.replace(args.output)
