"""Pictures you upload for your bots: strict header checks (PNG and WebP, 256x256, 256 KB), storage next to the
database, the headers they're served with, removal, export/import as a data URL, and backup/restore."""

from __future__ import annotations

import base64
import io
import json
import random
import struct
import tarfile
import zlib
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_bots import make_bot, write_bots

from coach import bot_pictures, bots, cli, db


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(db, "DB_PATH", data / "coach.db")
    monkeypatch.setattr(db._local, "conn", None, raising=False)
    db.init()
    path = tmp_path / "bots.json"
    write_bots(path, make_bot())
    monkeypatch.setattr(bots, "BOTS_FILE", path)
    monkeypatch.setattr(bots, "_cache", None)
    monkeypatch.setattr(bots, "_user_cache", None)
    yield data


@pytest.fixture
def client() -> TestClient:
    from coach.app import app

    return TestClient(app)


# ------------------------------------------------------------------------------ tiny valid images, built here


def png(width: int = 256, height: int = 256, extra: bytes = b"", noise: bool = False) -> bytes:
    """A real RGB PNG: a gradient, or random pixels (which don't compress) with noise=True."""

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)

    rng = random.Random(1)
    rows = b"".join(b"\x00" + (rng.randbytes(width * 3) if noise else bytes((x + y) % 256 for x in range(width * 3)))
                    for y in range(height))  # fmt: skip
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return bot_pictures.PNG_SIGNATURE + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(rows)) + extra + chunk(b"IEND", b"")


def riff(*chunks: tuple[bytes, bytes]) -> bytes:
    body = b"WEBP"
    for kind, data in chunks:
        body += kind + struct.pack("<I", len(data)) + data + (b"\x00" if len(data) % 2 else b"")
    return b"RIFF" + struct.pack("<I", len(body)) + body


def vp8l(width: int = 256, height: int = 256) -> bytes:
    """A lossless WebP: only its header is real (the checks never decode the image)."""
    bits = (width - 1) | ((height - 1) << 14) | (1 << 28)
    return riff((b"VP8L", b"\x2f" + struct.pack("<I", bits) + b"\x00" * 27))


def vp8(width: int = 256, height: int = 256) -> bytes:
    """A lossy WebP header: a key frame tag, the start code, then the size."""
    return riff((b"VP8 ", b"\x50\x05\x00\x9d\x01\x2a" + struct.pack("<HH", width, height) + b"\x00" * 20))


def vp8x(width: int = 256, height: int = 256, flags: int = 0x10, image: bytes | None = None) -> bytes:
    canvas = bytes([flags, 0, 0, 0]) + (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    inner = image if image is not None else vp8(width, height)[20:]
    return riff((b"VP8X", canvas), (b"ALPH", b"\x00" * 5), (b"VP8 ", inner))


def made(client: TestClient, name: str = "Captain Barnacle") -> str:
    r = client.post("/api/bots", json={**make_bot(id="ignored", name=name), "portrait": "emblems/anchor.svg"})
    assert r.status_code == 200, r.text
    return r.json()["bot"]["id"]


def upload(client: TestClient, bot_id: str, data: bytes, kind: str = "image/webp"):  # noqa: ANN201
    return client.post(f"/api/bots/{bot_id}/picture", content=data, headers={"Content-Type": kind})


# ------------------------------------------------------------------------------ checks


def test_check_accepts_png_and_every_still_webp() -> None:
    assert bot_pictures.check(png()) == "png"
    assert bot_pictures.check(vp8l()) == "webp"
    assert bot_pictures.check(vp8()) == "webp"
    assert bot_pictures.check(vp8x()) == "webp"


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "empty"),
        (b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', "Only PNG or WebP"),
        (b"\xff\xd8\xff\xe0" + b"\x00" * 200, "Only PNG or WebP"),  # a JPEG: the browser converts those
        (b"GIF89a" + b"\x00" * 200, "Only PNG or WebP"),
        (bot_pictures.PNG_SIGNATURE + b"garbage that only starts like a PNG" * 3, "PNG"),
        (png()[:-12], "cut short"),
        (png()[:50] + b"\x00" + png()[51:], "damaged"),  # a changed byte inside IDAT: the CRC catches it
        (png() + b"trailing", "after its end"),
        (png(255, 256), "256x256"),
        (png(512, 512), "256x256"),
        (vp8l(128, 128), "256x256"),
        (vp8(256, 300), "256x256"),
        (vp8x(256, 256, image=vp8(128, 128)[20:]), "damaged"),  # the canvas and the image disagree
        (vp8x(flags=0x12), "Animated"),
        (riff((b"VP8X", bytes([0x10, 0, 0, 0]) + (255).to_bytes(3, "little") * 2)), "no image data"),
        (vp8l()[:-4], "cut short"),
        (b"RIFF" + struct.pack("<I", 12) + b"WEBPVP8 " + struct.pack("<I", 100), "cut short"),
        (b"RIFF" + struct.pack("<I", 12) + b"WEBPJUNK" + b"\x00" * 4, "damaged"),
        (png(extra=struct.pack(">I", 0) + b"acTL" + struct.pack(">I", zlib.crc32(b"acTL"))), "Animated"),
    ],
)
def test_check_rejects(data: bytes, message: str) -> None:
    with pytest.raises(bot_pictures.PictureError, match=message):
        bot_pictures.check(data)


def test_check_rejects_too_big() -> None:
    noisy = png(noise=True)
    assert 190 * 1024 < len(noisy) <= bot_pictures.MAX_BYTES and bot_pictures.check(noisy) == "png"
    padded = riff((b"VP8L", b"\x2f" + struct.pack("<I", 255 | (255 << 14)) + b"\x00" * (300 * 1024)))
    with pytest.raises(bot_pictures.PictureError, match="too big"):
        bot_pictures.check(padded)


# ------------------------------------------------------------------------------ upload, serve, remove


def test_upload_serve_and_remove(client: TestClient, isolated: Path) -> None:
    bot_id = made(client)
    data = vp8x()
    r = upload(client, bot_id, data)
    assert r.status_code == 200, r.text
    bot = r.json()["bot"]
    version = bot_pictures.version(data)
    assert bot["portrait"] == f"upload:webp:{version}"
    assert bot["portrait_url"] == f"/api/bots/{bot_id}/picture?v={version}"
    assert (isolated / "bot-pictures" / f"{bot_id}.webp").read_bytes() == data
    assert not [p for p in (isolated / "bot-pictures").iterdir() if p.name.endswith(".tmp")]
    listed = next(b for b in client.get("/api/bots").json()["bots"] if b["id"] == bot_id)
    assert listed["portrait_url"] == bot["portrait_url"]

    got = client.get(bot["portrait_url"])
    assert got.status_code == 200 and got.content == data
    assert got.headers["content-type"] == "image/webp"
    assert got.headers["x-content-type-options"] == "nosniff"
    assert got.headers["content-security-policy"] == "default-src 'none'"
    assert "immutable" in got.headers["cache-control"]
    assert client.get(f"/api/bots/{bot_id}/picture?v=old").headers["cache-control"] == "no-cache"

    # A PNG replaces it (the WebP file goes) and gets a new version.
    r = upload(client, bot_id, png(), "image/png")
    assert r.status_code == 200 and r.json()["bot"]["portrait"].startswith("upload:png:")
    assert not (isolated / "bot-pictures" / f"{bot_id}.webp").exists()
    assert client.get(r.json()["bot"]["portrait_url"]).headers["content-type"] == "image/png"

    r = client.delete(f"/api/bots/{bot_id}/picture")
    assert r.status_code == 200 and r.json()["bot"]["portrait"] == "" and r.json()["bot"]["portrait_url"] is None
    assert not list((isolated / "bot-pictures").glob(f"{bot_id}.*"))
    assert client.get(f"/api/bots/{bot_id}/picture").status_code == 404


def test_upload_rejects_bad_pictures(client: TestClient, isolated: Path) -> None:
    bot_id = made(client)
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"/>'
    for data, kind in [(svg, "image/svg+xml"), (png(300, 256), "image/png"), (b"not a png at all", "image/png"),
                       (bot_pictures.PNG_SIGNATURE + b"\x00" * 64, "image/png")]:  # fmt: skip
        r = upload(client, bot_id, data, kind)
        assert r.status_code == 400, (data[:20], r.text)
    r = upload(client, bot_id, b"\x00" * (bot_pictures.MAX_BYTES + 1))
    assert r.status_code == 413 and "too big" in r.json()["detail"]
    assert not (isolated / "bot-pictures").exists() or not list((isolated / "bot-pictures").iterdir())
    found = bots.get(bot_id)
    assert found and found["portrait"] == "emblems/anchor.svg"


def test_only_your_own_bots_have_uploads(client: TestClient) -> None:
    assert upload(client, "testy", png()).status_code == 403
    assert upload(client, "u-nobody-0000", png()).status_code == 404
    assert client.delete("/api/bots/testy/picture").status_code == 403
    assert client.delete("/api/bots/u-nobody-0000/picture").status_code == 404
    assert client.get("/api/bots/testy/picture").status_code == 404
    assert client.get("/api/bots/u-nobody-0000/picture").status_code == 404
    builtin = next(b for b in client.get("/api/bots").json()["bots"] if b["id"] == "testy")
    assert builtin["portrait_url"] == "/static/bots/testy.svg"


def test_a_new_bot_never_claims_a_picture(client: TestClient, isolated: Path) -> None:
    """The JSON can't point a bot at a file: "upload:" portraits are dropped on create and kept only by the server."""
    r = client.post("/api/bots", json={**make_bot(id="x", name="Sneaky"), "portrait": "upload:webp:0123456789ab"})
    assert r.json()["bot"]["portrait"] == ""
    assert bots._portrait("upload:webp:0123456789ab", "") == "" and bots._portrait("upload:gif:0123456789ab", "u-a-0000") == ""


def test_edit_keeps_the_picture_unless_you_choose_another(client: TestClient, isolated: Path) -> None:
    bot_id = made(client)
    picture = upload(client, bot_id, png(), "image/png").json()["bot"]["portrait"]
    body = client.get(f"/api/bots/{bot_id}/export?picture=false").json()["bot"]
    assert "picture" not in body
    # Untouched: the designer sends the portrait back (or any "upload:" value) and the picture stays.
    for sent in (picture, "upload:new"):
        r = client.put(f"/api/bots/{bot_id}", json={**body, "name": "Admiral", "portrait": sent})
        assert r.status_code == 200 and r.json()["bot"]["portrait"] == picture
    assert (isolated / "bot-pictures" / f"{bot_id}.png").is_file()
    # An emblem instead: the picture is removed.
    r = client.put(f"/api/bots/{bot_id}", json={**body, "portrait": "emblems/star.svg"})
    assert r.json()["bot"]["portrait"] == "emblems/star.svg"
    assert not (isolated / "bot-pictures" / f"{bot_id}.png").exists()
    # And without a picture an "upload:" portrait is just the initial.
    assert client.put(f"/api/bots/{bot_id}", json={**body, "portrait": picture}).json()["bot"]["portrait"] == ""


def test_deleting_the_bot_deletes_its_picture(client: TestClient, isolated: Path) -> None:
    bot_id = made(client)
    upload(client, bot_id, vp8l())
    assert (isolated / "bot-pictures" / f"{bot_id}.webp").is_file()
    assert client.delete(f"/api/bots/{bot_id}").json() == {"ok": True}
    assert not (isolated / "bot-pictures" / f"{bot_id}.webp").exists()


def test_a_missing_file_falls_back_to_the_initial(client: TestClient, isolated: Path) -> None:
    bot_id = made(client)
    upload(client, bot_id, vp8l())
    (isolated / "bot-pictures" / f"{bot_id}.webp").unlink()
    bots._changed()
    listed = next(b for b in client.get("/api/bots").json()["bots"] if b["id"] == bot_id)
    assert listed["portrait"] == "" and listed["portrait_url"] is None


# ------------------------------------------------------------------------------ export and import


def test_export_import_carries_the_picture(client: TestClient, isolated: Path) -> None:
    bot_id = made(client)
    data = png(noise=True)
    assert upload(client, bot_id, data, "image/png").status_code == 200
    exported = client.get(f"/api/bots/{bot_id}/export?download=1").json()
    url = exported["bot"]["picture"]
    assert url.startswith("data:image/png;base64,") and base64.b64decode(url.split(",", 1)[1]) == data
    text = json.dumps(exported)
    assert len(text) > bots.MAX_BOT_BYTES  # bigger than a bot without a picture may be

    r = client.post("/api/bots/import", json={"text": text})
    assert r.status_code == 200, r.text
    copy = r.json()["bot"]
    assert copy["id"] != bot_id and copy["portrait"].startswith("upload:png:")
    assert (isolated / "bot-pictures" / f"{copy['id']}.png").read_bytes() == data
    assert client.get(copy["portrait_url"]).content == data
    again = client.get(f"/api/bots/{copy['id']}/export").json()["bot"]
    stored = bots.get(copy["id"])
    assert again["picture"] == url and stored and "picture" not in bots.stored(stored)


def test_import_checks_the_picture_like_an_upload(client: TestClient, isolated: Path) -> None:
    bot = make_bot(id="u-imported-abcd", name="Imported")
    for picture in ("data:image/svg+xml;base64,PHN2Zy8+", "data:image/png;base64," + base64.b64encode(png(64, 64)).decode(),
                    "data:image/png;base64,!!!", 42, "https://example.com/x.png"):  # fmt: skip
        r = client.post("/api/bots/import", json={"text": json.dumps({"second_bot": 1, "bot": {**bot, "picture": picture}})})
        assert r.status_code == 400 and "picture" in r.json()["detail"], picture
    assert client.get("/api/bots").json()["designer"]["count"] == 0
    # Without a picture the 64 KB cap stands; with one, 512 KB.
    big = json.dumps({"second_bot": 1, "bot": {**bot, "bio": "x", "species": "y" * (70 * 1024)}})
    assert client.post("/api/bots/import", json={"text": big}).status_code == 413
    huge = json.dumps({"second_bot": 1, "bot": {**bot, "picture": "data:image/png;base64," + "A" * (600 * 1024)}})
    assert client.post("/api/bots/import", json={"text": huge}).status_code in (413, 422)
    # A bare "upload:" portrait in a file is dropped (it has no file here).
    r = client.post("/api/bots/import", json={"text": json.dumps({**bot, "portrait": "upload:webp:0123456789ab"})})
    assert r.status_code == 200 and r.json()["bot"]["portrait"] == ""


# ------------------------------------------------------------------------------ backup and restore


def test_backup_and_restore_carry_the_pictures(client: TestClient, isolated: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SECOND_DATA_DIR", str(isolated))
    monkeypatch.setenv("SECOND_PORT", "0")
    bot_id = made(client)
    data = vp8x()
    upload(client, bot_id, data)
    archive = cli.backup(tmp_path / "b.tar.gz")
    with tarfile.open(archive) as tar:
        assert f"bot-pictures/{bot_id}.webp" in tar.getnames()

    fresh = tmp_path / "fresh"
    fresh.mkdir()
    monkeypatch.setenv("SECOND_DATA_DIR", str(fresh))
    cli.restore(archive)
    assert (fresh / "bot-pictures" / f"{bot_id}.webp").read_bytes() == data
    assert not [p for p in fresh.iterdir() if ".tmp-" in p.name]

    # Restoring over a data dir with other pictures: the old folder is kept aside, like teacher/.
    monkeypatch.setenv("SECOND_DATA_DIR", str(isolated))
    (isolated / "bot-pictures" / "u-old-0000.png").write_bytes(png())
    cli.restore(archive, force=True)
    assert sorted(p.name for p in (isolated / "bot-pictures").iterdir()) == [f"{bot_id}.webp"]
    backups = list(isolated.glob("bot-pictures.bak-*"))
    assert len(backups) == 1 and (backups[0] / "u-old-0000.png").is_file()


@pytest.mark.parametrize("name", ["bot-pictures/sub/x.png", "bot-pictures/../coach.db", "other/x.png"])
def test_restore_refuses_odd_picture_entries(tmp_path: Path, name: str) -> None:
    archive = tmp_path / "odd.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        for entry in ("coach.db", name):
            info = tarfile.TarInfo(entry)
            info.size = 1
            tar.addfile(info, io.BytesIO(b"x"))
    with tarfile.open(archive) as tar, pytest.raises(ValueError, match="Unsafe path|Not a Second backup"):
        cli._backup_members(tar)


def test_restore_skips_a_picture_symlink(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    archive = tmp_path / "link.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        info = tarfile.TarInfo("coach.db")
        info.size = 1
        tar.addfile(info, io.BytesIO(b"x"))
        link = tarfile.TarInfo("bot-pictures/u-a-0000.png")
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/passwd"
        tar.addfile(link)
    with tarfile.open(archive) as tar:
        assert [m.name for m in cli._backup_members(tar)] == ["coach.db"]
    assert "a link" in capsys.readouterr().err
