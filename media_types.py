"""Identify accepted contribution containers from bytes, never from a supplied path."""

PHOTO_TYPES = (".jpg", ".png", ".webp")
UPLOAD_TYPES = (".mp4", ".mov", *PHOTO_TYPES)


def media_suffix(head: bytes) -> str | None:
    if head.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n") and head[12:16] == b"IHDR":
        return ".png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return ".webp"
    if head[4:8] == b"ftyp" and head[8:12] not in (
        b"heic",
        b"heix",
        b"mif1",
        b"avif",
        b"avis",
    ):
        return ".mov" if head[8:12] == b"qt  " else ".mp4"
    return None


def checked_media(file):
    """Read a bounded still or first video frame before accepting an upload."""
    from fastapi import HTTPException
    file.seek(0)
    ext = media_suffix(file.read(16))
    file.seek(0)
    try:
        if ext in PHOTO_TYPES:
            from PIL import Image
            formats = [{".jpg": "JPEG", ".png": "PNG", ".webp": "WEBP"}[ext]]
            with Image.open(file, formats=formats) as im:
                if im.width * im.height > 20_000_000 or getattr(im, "is_animated", False):
                    raise ValueError("Image too large or animated")
                im.verify()
            file.seek(0)
            with Image.open(file, formats=formats) as im:
                im.load()
        elif ext in (".mp4", ".mov"):
            import av
            # Never follow external references from a media container.
            with av.open(file, format="mov", options={
                "enable_drefs": "0", "use_absolute_path": "0",
                "protocol_whitelist": "none", "max_pixels": "9000000",
            }) as movie:
                stream = next((v for v in movie.streams.video
                               if not v.disposition & av.stream.Disposition.attached_pic), None)
                if stream is None or not 0 < stream.width * stream.height <= 9_000_000:
                    raise ValueError("Missing or oversized video")
                stream.codec_context.thread_count = 1
                for i, packet in enumerate(movie.demux(stream)):
                    if i >= 256:
                        raise ValueError("No usable frame")
                    if packet.decode():
                        break
                else:
                    raise ValueError("No usable frame")
        else:
            raise ValueError("Unsupported media type")
    except Exception as exc:
        raise HTTPException(415, "Choose a readable JPG, PNG, WebP, MP4 or MOV within the size limits.") from exc
    finally:
        if not file.closed:
            file.seek(0)
    return ext


def check_archive(file):
    """Validate the training ZIP without extracting any member on the server."""
    from pathlib import PureWindowsPath
    from zipfile import ZipFile, BadZipFile, ZIP_DEFLATED, ZIP_STORED
    from zlib import error as DeflateError
    from fastapi import HTTPException
    try:
        file.seek(0)
        with ZipFile(file) as archive:
            entries = archive.infolist()
            if (not any(not item.is_dir() for item in entries) or len(entries) > 25000 or
                    sum(item.file_size for item in entries) > 512 * 1024**2):
                raise ValueError
            for item in entries:
                path = PureWindowsPath(item.filename)
                if (path.anchor or ".." in path.parts or ":" in item.filename or
                        item.flag_bits & 1 or item.external_attr >> 28 == 10 or
                        item.compress_type not in (ZIP_DEFLATED, ZIP_STORED)):
                    raise ValueError
            if archive.testzip() is not None:
                raise ValueError
    except (BadZipFile, ValueError, RuntimeError, OSError, EOFError, DeflateError) as exc:
        raise HTTPException(415, "Choose an intact, unencrypted training ZIP.") from exc
    finally:
        file.seek(0)
