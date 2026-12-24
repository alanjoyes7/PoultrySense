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
