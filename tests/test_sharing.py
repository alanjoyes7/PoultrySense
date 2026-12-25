from fastapi import FastAPI
from fastapi.testclient import TestClient

from media_samples import movie
import sharing


def test_isolated_portal(tmp_path):
    archive = tmp_path / "reviewed.zip"
    archive.write_bytes(b"reviewed pairs")
    inbox = tmp_path / "inbox"
    portal = sharing.contribution_app("friends", None, inbox, archive)
    upload = {"Authorization": "Bearer friends"}
    training = {"Authorization": "Bearer train"}
    sample = movie()
    with TestClient(portal) as client:
        assert client.get("/").is_success
        for asset in ("theme.css", "theme.js", "tides.svg","fonts/inter.woff2"):
            assert client.get("/static/" + asset).is_success
        assert client.get("/static/app.js").status_code == 404
        for path in ("/api/state", "/api/camera/frame", "/api/sharing", "/docs"):
            assert client.get(path).status_code == 404
        assert client.post("/api/reset").status_code == 404
        assert client.post("/upload", content=sample).status_code == 401
        assert (
            client.post("/upload", content=sample, headers=training).status_code == 401
        )
        assert (
            client.post("/upload", content=b"x" * 20, headers=upload).status_code == 415
        )
        assert client.post("/upload", content=sample, headers=upload).is_success
        files = list(inbox.iterdir())
        assert len(files) == 1 and files[0].read_bytes() == sample
        assert sharing.valid_clip(files[0].name)
        assert client.get("/training/dataset", headers=training).status_code == 401
        portal.state.training_key = "train"
        assert client.get("/training/dataset", headers=upload).status_code == 401
        assert (
            client.get("/training/dataset", headers=training).content
            == archive.read_bytes()
        )
        assert client.get("/training/other", headers=training).status_code == 404
        portal.state.training_key = None
        assert client.get("/training/dataset", headers=training).status_code == 401


def test_local_approval(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    sharing.INBOX.mkdir(parents=True)
    name = "a" * 32 + ".mp4"
    (sharing.INBOX / name).write_bytes(b"pending")
    app = FastAPI()
    sharing.install_sharing(app, lambda: None)
    with TestClient(app) as client:
        assert client.get("/api/sharing").json()["inbox"] == [name]
        assert client.post("/api/inbox/random.txt").status_code == 404
        assert client.post("/api/inbox/" + name).is_success
        assert (tmp_path / "videos" / name).read_bytes() == b"pending"
        assert client.post("/api/inbox/" + name).status_code == 404


def test_contributor_photos_are_decoded(tmp_path):
    from io import BytesIO
    from PIL import Image
    portal = sharing.contribution_app("review", None, tmp_path, tmp_path / "archive.zip")
    auth = {"Authorization": "Bearer review"}
    with TestClient(portal) as client:
        for fmt in ("JPEG", "PNG", "WEBP"):
            out = BytesIO()
            Image.new("RGB", (24, 24), color="green").save(out, format=fmt)
            photo = out.getvalue()
            assert client.post("/upload", content=photo[:20], headers=auth).status_code == 415
            assert client.post("/upload", content=photo, headers=auth).is_success
    assert sorted(f.suffix for f in tmp_path.iterdir()) == [".jpg", ".png", ".webp"]
