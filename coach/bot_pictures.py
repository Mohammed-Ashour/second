"""Pictures you upload for your own bots: checked by their headers alone and kept in <data dir>/bot-pictures/.

The browser crops and resizes the picture (256x256, WebP or PNG) before it sends it, so the server never decodes
an image: it reads just enough of the PNG or WebP structure to be sure of the format and the size, and refuses
everything else. A bot's "portrait" is then "upload:<ext>:<version>", the version being a short hash of the bytes
so browsers fetch a new picture as soon as it changes.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import os
import re
import struct
import tempfile
import zlib
from pathlib import Path

from coach import db

SIZE = 256  # pixels, both ways
MAX_BYTES = 256 * 1024
EXTS = ("webp", "png")
TYPES = {"webp": "image/webp", "png": "image/png"}
PORTRAIT = re.compile(r"upload:(webp|png):([0-9a-f]{12})")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class PictureError(ValueError):
    pass


def folder() -> Path:
    """Next to the database, like the teacher's sessions (so a backup finds both)."""
    return db.DB_PATH.parent / "bot-pictures"


def path(bot_id: str, ext: str) -> Path:
    return folder() / f"{bot_id}.{ext}"


def version(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:12]


def portrait(ext: str, data: bytes) -> str:
    return f"upload:{ext}:{version(data)}"


# ------------------------------------------------------------------------------ checking the bytes


def _png_size(data: bytes) -> tuple[int, int]:
    """Width and height from IHDR, after walking every chunk (lengths and CRCs) up to IEND."""
    pos, size, seen_data = len(PNG_SIGNATURE), None, False
    while True:
        if pos + 12 > len(data):
            raise PictureError("The PNG is cut short.")
        length, kind = struct.unpack(">I4s", data[pos : pos + 8])
        end = pos + 12 + length
        if end > len(data):
            raise PictureError("The PNG is cut short.")
        body = data[pos + 8 : pos + 8 + length]
        (crc,) = struct.unpack(">I", data[end - 4 : end])
        if zlib.crc32(kind + body) & 0xFFFFFFFF != crc:
            raise PictureError("The PNG is damaged.")
        if size is None:
            if kind != b"IHDR" or length != 13:
                raise PictureError("The PNG has no header.")
            size = struct.unpack(">II", body[:8])
        elif kind == b"IDAT":
            seen_data = True
        elif kind in (b"acTL", b"fcTL"):
            raise PictureError("Animated pictures can't be used.")
        elif kind == b"IEND":
            if not seen_data:
                raise PictureError("The PNG has no image data.")
            if end != len(data):
                raise PictureError("The PNG has data after its end.")
            return size
        pos = end


def _vp8_size(body: bytes) -> tuple[int, int]:
    # Lossy: a 3-byte frame tag (bit 0 clear on a key frame), the start code, then 14-bit width and height.
    if len(body) < 10 or body[0] & 1 or body[3:6] != b"\x9d\x01\x2a":
        raise PictureError("The WebP picture is damaged.")
    w, h = struct.unpack("<HH", body[6:10])
    return w & 0x3FFF, h & 0x3FFF


def _vp8l_size(body: bytes) -> tuple[int, int]:
    # Lossless: the signature byte, then width-1 and height-1 in 14 bits each, an alpha bit and a 3-bit version (0).
    if len(body) < 5 or body[0] != 0x2F:
        raise PictureError("The WebP picture is damaged.")
    (bits,) = struct.unpack("<I", body[1:5])
    if bits >> 29:
        raise PictureError("The WebP picture is damaged.")
    return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1


def _webp_size(data: bytes) -> tuple[int, int]:
    """Width and height of a still WebP: a simple VP8 or VP8L file, or a VP8X one (whose canvas must match)."""
    (riff_size,) = struct.unpack("<I", data[4:8])
    if riff_size + 8 != len(data) or riff_size % 2:
        raise PictureError("The WebP picture is cut short or has data after its end.")
    pos, canvas, image = 12, None, None
    while pos < len(data):
        if pos + 8 > len(data):
            raise PictureError("The WebP picture is damaged.")
        kind, length = struct.unpack("<4sI", data[pos : pos + 8])
        body = data[pos + 8 : pos + 8 + length]
        if len(body) != length:
            raise PictureError("The WebP picture is cut short.")
        if pos == 12 and kind not in (b"VP8 ", b"VP8L", b"VP8X"):
            raise PictureError("The WebP picture is damaged.")
        if kind == b"VP8X":
            if pos != 12 or length < 10:
                raise PictureError("The WebP picture is damaged.")
            if body[0] & 0x02:
                raise PictureError("Animated pictures can't be used.")
            canvas = (int.from_bytes(body[4:7], "little") + 1, int.from_bytes(body[7:10], "little") + 1)
        elif kind in (b"ANIM", b"ANMF"):
            raise PictureError("Animated pictures can't be used.")
        elif kind in (b"VP8 ", b"VP8L") and image is None:
            image = _vp8_size(body) if kind == b"VP8 " else _vp8l_size(body)
        pos += 8 + length + (length & 1)
    if image is None:
        raise PictureError("The WebP picture has no image data.")
    if canvas is not None and canvas != image:
        raise PictureError("The WebP picture is damaged.")
    return image


def check(data: bytes) -> str:
    """The picture's extension ("png" or "webp") if it's one Second keeps, else PictureError saying why."""
    if not data:
        raise PictureError("The picture is empty.")
    if len(data) > MAX_BYTES:
        raise PictureError(f"The picture is too big ({len(data) // 1024} KB; {MAX_BYTES // 1024} KB at most).")
    try:
        if data.startswith(PNG_SIGNATURE):
            ext, (w, h) = "png", _png_size(data)
        elif len(data) >= 20 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            ext, (w, h) = "webp", _webp_size(data)
        else:
            raise PictureError("Only PNG or WebP pictures are kept (the designer converts others for you).")
    except struct.error as e:
        raise PictureError("The picture is damaged.") from e
    if (w, h) != (SIZE, SIZE):
        raise PictureError(f"The picture must be {SIZE}x{SIZE} pixels (this one is {w}x{h}).")
    return ext


def to_data_url(data: bytes, ext: str) -> str:
    return f"data:{TYPES[ext]};base64,{base64.b64encode(data).decode()}"


def from_data_url(value: object) -> bytes:
    """The bytes of a "data:image/...;base64,..." picture from an exported bot (checked later by check())."""
    if not isinstance(value, str):
        raise PictureError("The picture must be a data URL.")
    m = re.fullmatch(r"data:image/(?:webp|png);base64,([A-Za-z0-9+/=\s]+)", value)
    if not m:
        raise PictureError("The picture must be a PNG or WebP data URL.")
    if len(m[1]) > (MAX_BYTES * 4) // 3 + 8:
        raise PictureError(f"The picture is too big ({MAX_BYTES // 1024} KB at most).")
    try:
        return base64.b64decode(m[1], validate=False)
    except (binascii.Error, ValueError) as e:
        raise PictureError("The picture isn't valid base64.") from e


# ------------------------------------------------------------------------------ files


def find(bot_id: str, value: str) -> Path | None:
    """The file for a bot's "upload:..." portrait, if it's there."""
    m = PORTRAIT.fullmatch(value)
    if not m:
        return None
    found = path(bot_id, m[1])
    return found if found.is_file() else None


def write(bot_id: str, data: bytes) -> str:
    """Check the picture, store it (temp file + rename, so a reader never sees half a file) and drop the bot's picture
    in the other format. Returns the new portrait value."""
    ext = check(data)
    where = folder()
    where.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{bot_id}.", suffix=".tmp", dir=where)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path(bot_id, ext))
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    for other in EXTS:
        if other != ext:
            path(bot_id, other).unlink(missing_ok=True)
    return portrait(ext, data)


def remove(bot_id: str) -> None:
    for ext in EXTS:
        path(bot_id, ext).unlink(missing_ok=True)
