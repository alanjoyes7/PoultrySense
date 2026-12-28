"""Read-only check of the local phone notebook and its matching Colab ZIP."""
from hashlib import file_digest
import json
from pathlib import Path
import re
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def check(root):
    notebook = root / "runs/phone/PoultrySense-Phone.ipynb"
    cells = json.loads(notebook.read_text(encoding="utf8"))["cells"]
    code = "\n".join("".join(c["source"]) for c in cells if c["cell_type"] == "code")
    hashes = re.findall(r'archive_sha\s*!=\s*"([a-f0-9]{64})"', code)
    if len(hashes) != 1:
        raise ValueError("Cannot identify the required ZIP hash in this notebook.")
    for archive in (notebook.with_name("PoultrySense-T4.zip"), root / "PoultrySense-T4.zip"):
        if not archive.is_file():
            continue
        with archive.open("rb") as handle:
            if file_digest(handle, "sha256").hexdigest() != hashes[0]:
                continue
        with ZipFile(archive) as package:
            images = {Path(n).stem for n in package.namelist() if n.startswith("phone/images/train/")}
            labels = {Path(n).stem for n in package.namelist() if n.startswith("phone/labels/train/")}
            if images != labels:
                raise ValueError("Phone photos and labels do not match.")
        print("Notebook:", notebook)
        print("Matching ZIP:", archive)
        print("SHA-256:", hashes[0])
        print("Reviewed phone photos included:", len(images))
        return
    raise ValueError("Neither ZIP matches the notebook. Restore the matching pair before starting Colab.")


if __name__ == "__main__":
    try:
        check(ROOT)
    except (OSError, ValueError) as error:
        raise SystemExit(str(error))
