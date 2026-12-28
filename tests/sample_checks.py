from hashlib import sha256
from io import BytesIO

from PIL import Image


def check_queue(client, admin):
    path = "/api/samples"
    for url in ("/api/guests", "/contribute", "/api/sharing", "/static/contribute.html", "/training/dataset"):
        assert client.get(url, headers=admin).status_code == 404
    assert client.post("/upload").status_code == 404
    assert client.get(path).status_code == 401
    key = client.post("/api/session", headers=admin).json()["tab"]
    headers = {"X-Farm-Tab": key, "content-type": "image/jpeg"}
    url = path + "?reason=wrong"
    assert client.post(url, headers=headers, content=b"invalid").status_code == 422
    assert client.post(url, headers=headers, content=b"x"*410000).status_code == 413
    buf = BytesIO()
    Image.new("RGB", (100, 100)).save(buf, "JPEG")
    for duplicate in (False, True):
        assert client.post(url, headers=headers, content=buf.getvalue()).json() == dict(count=1, duplicate=duplicate)
    item, = client.get(path, headers=admin).json()
    assert item["reason"] == "wrong"
    assert item["boxes"] is None
    headers["X-Reviewed-Boxes"] = "[[1,2,3,1,4]]"
    assert client.post(url, headers=headers, content=buf.getvalue()).status_code == 422
    headers["X-Reviewed-Boxes"] = "[[1,2,3,500,600]]"
    assert client.post(url, headers=headers, content=buf.getvalue()).is_success
    assert client.get(path, headers=admin).json()[0]["boxes"] == [[1,2,3,500,600]]
    src = path + "/" + item["id"]
    assert client.get(src).status_code == 401
    assert sha256(client.get(src, headers=admin).content).hexdigest() == item["id"]
    assert client.delete(src).status_code == 401
    assert client.delete(src, headers=admin).is_success
    assert not client.get(path, headers=admin).json()
