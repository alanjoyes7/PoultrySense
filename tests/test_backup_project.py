import json

import pytest

from vision.backup_project import INDEX, backup, verify


def test_private_backup(tmp_path):
    root = tmp_path / "src"
    dest = tmp_path / "copy"
    keep = ["models/model4.pt", "dataset/data/a.txt", ".local/active-model.json"]
    for name in keep + [
        ".env",
        "data/farm.db",
        "firmware/src/farm_config.h",
        ".local/tmp.txt",
    ]:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name)
    with pytest.raises(ValueError):
        backup(root, root / "copy")
    backup(root, dest)
    index = json.loads((dest / INDEX).read_text())
    assert sorted(index) == sorted(keep)
    verify(dest, index)
    with pytest.raises(ValueError):
        backup(root, dest)
    (dest / keep[0]).write_text("corrupt")
    with pytest.raises(ValueError):
        verify(dest, index)
