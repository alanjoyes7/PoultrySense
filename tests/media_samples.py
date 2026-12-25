"""Small valid, synthetic media for the isolated upload tests."""
from io import BytesIO
from zipfile import ZipFile


def movie():
    import av
    out = BytesIO()
    with av.open(out, mode="w", format="mp4") as f:
        stream = f.add_stream("mpeg4", rate=5)
        stream.width = stream.height = 32
        stream.pix_fmt = "yuv420p"
        frame = av.VideoFrame(32, 32, "yuv420p")
        for plane in frame.planes:
            plane.update(bytes(plane.buffer_size))
        for packet in stream.encode(frame):
            f.mux(packet)
        for packet in stream.encode():
            f.mux(packet)
    return out.getvalue()


def training_zip():
    out = BytesIO()
    with ZipFile(out, mode="w") as f:
        f.writestr("data.yaml", "names: [bird, egg]")
    return out.getvalue()
