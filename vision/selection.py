"""Use only a locally selected and checksum-verified PyTorch checkpoint."""

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def selected_weights(root=ROOT):
    selection = root / ".local/selected-detector.json"
    if not selection.is_file():
        return None
    info = json.loads(selection.read_text(encoding="utf8"))
    if not re.fullmatch(r"model[1-9][0-9]{0,8}", info["version"]):
        raise ValueError("Invalid local checkpoint selection")
    path = root / "models" / (info["version"] + ".pt")
    with path.open("rb") as stream:
        if (
            hashlib.file_digest(stream, "sha256").hexdigest()
            != info["checkpoint_sha256"]
        ):
            raise ValueError(
                "Selected checkpoint changed. Restore the trusted local file."
            )
    return path
