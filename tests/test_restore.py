"""`second restore`: a backup whose coach.db is not a usable Second database is refused before anything live
is touched, and a failure part-way through the swap rolls the completed renames back."""

import io
import sqlite3
import tarfile
from pathlib import Path

import pytest

from coach import cli, db


def _data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str = "data") -> Path:
    data = tmp_path / name
    data.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SECOND_DATA_DIR", str(data))
    monkeypatch.setenv("SECOND_PORT", "0")  # never probe the owner's live server on 8765
    monkeypatch.delenv("SECOND_DB", raising=False)
    monkeypatch.delenv("COACH_DB", raising=False)
    return data


def _valid_db(path: Path) -> bytes:
    conn = sqlite3.connect(path)
    try:
        conn.executescript(db.SCHEMA)
        conn.execute(
            "INSERT INTO accounts(id, platform, username, added_at) VALUES (?, ?, ?, ?)", (1, "lichess", "alice", 0)
        )
        conn.execute(
            "INSERT INTO games(id, account_id, platform, played_at, user_color, moves, ply_count)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("lichess:test1", 1, "lichess", 0, "w", "e2e4 e7e5", 2),
        )
        conn.commit()
    finally:
        conn.close()
    return path.read_bytes()


def _archive(
    tmp_path: Path, db_bytes: bytes, teacher: dict[str, str] | None = None, pictures: dict[str, str] | None = None
) -> Path:
    archive = tmp_path / "backup.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        info = tarfile.TarInfo("coach.db")
        info.size = len(db_bytes)
        tar.addfile(info, io.BytesIO(db_bytes))
        for folder, files in (("teacher", teacher), ("bot-pictures", pictures)):
            for name, content in (files or {}).items():
                info = tarfile.TarInfo(f"{folder}/{name}")
                data = content.encode()
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
    return archive


def _tmp_leftovers(data: Path) -> list[Path]:
    return [p for p in data.iterdir() if ".tmp-" in p.name]


def test_restore_rejects_non_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = _data_dir(tmp_path, monkeypatch)
    (data / "coach.db").write_bytes(b"current")
    archive = _archive(tmp_path, b"bad")
    with pytest.raises(ValueError, match=r"Not a valid Second database"):
        cli.restore(archive, force=True)
    assert (data / "coach.db").read_bytes() == b"current"
    assert _tmp_leftovers(data) == []
    assert not list(data.glob("*.bak-*"))


def test_restore_rejects_database_missing_second_tables(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = _data_dir(tmp_path, monkeypatch)
    (data / "coach.db").write_bytes(b"current")
    other = tmp_path / "other.db"
    conn = sqlite3.connect(other)
    conn.execute("CREATE TABLE something_else (id INTEGER)")
    conn.commit()
    conn.close()
    archive = _archive(tmp_path, other.read_bytes())
    with pytest.raises(ValueError, match=r"Not a valid Second database: missing tables"):
        cli.restore(archive, force=True)
    assert (data / "coach.db").read_bytes() == b"current"
    assert _tmp_leftovers(data) == []


def test_restore_of_real_backup_into_fresh_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = _data_dir(tmp_path, monkeypatch)
    _valid_db(data / "coach.db")
    (data / "teacher").mkdir()
    (data / "teacher" / "s.jsonl").write_text("hello")
    (data / "bot-pictures").mkdir()
    (data / "bot-pictures" / "u-a-0000.webp").write_bytes(b"picture")
    archive = cli.backup(tmp_path / "b.tar.gz")

    fresh = _data_dir(tmp_path, monkeypatch, "fresh")
    out = cli.restore(archive)
    assert out == fresh / "coach.db"
    conn = sqlite3.connect(f"file:{fresh / 'coach.db'}?mode=ro", uri=True)
    try:
        account = conn.execute("SELECT platform, username FROM accounts WHERE id = 1").fetchone()
        game = conn.execute("SELECT white, moves FROM games WHERE id = 'lichess:test1'").fetchone()
    finally:
        conn.close()
    assert account == ("lichess", "alice")
    assert game == (None, "e2e4 e7e5")
    assert (fresh / "teacher" / "s.jsonl").read_text() == "hello"
    assert (fresh / "bot-pictures" / "u-a-0000.webp").read_bytes() == b"picture"
    assert _tmp_leftovers(fresh) == []


@pytest.mark.parametrize("fail_at", range(1, 9))  # db, -wal, -shm, new db, teacher out and in, bot-pictures out and in
def test_restore_swap_failure_rolls_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fail_at: int) -> None:
    data = _data_dir(tmp_path, monkeypatch)
    (data / "coach.db").write_bytes(b"original db")
    (data / "coach.db-wal").write_bytes(b"original wal")
    (data / "coach.db-shm").write_bytes(b"original shm")
    (data / "teacher").mkdir()
    (data / "teacher" / "s.jsonl").write_text("original teacher")
    (data / "bot-pictures").mkdir()
    (data / "bot-pictures" / "u-a-0000.png").write_text("original picture")
    archive = _archive(tmp_path, _valid_db(tmp_path / "seed.db"), teacher={"s.jsonl": "restored teacher"},
                       pictures={"u-b-0000.webp": "restored picture"})  # fmt: skip

    real_replace = Path.replace
    calls = [0]

    def flaky_replace(self: Path, target: Path) -> Path:
        calls[0] += 1
        if calls[0] == fail_at:
            raise OSError(f"boom at swap step {fail_at}")
        return real_replace(self, target)

    monkeypatch.setattr(Path, "replace", flaky_replace)
    with pytest.raises(OSError, match=f"boom at swap step {fail_at}"):
        cli.restore(archive, force=True)

    assert (data / "coach.db").read_bytes() == b"original db"
    assert (data / "coach.db-wal").read_bytes() == b"original wal"
    assert (data / "coach.db-shm").read_bytes() == b"original shm"
    assert (data / "teacher" / "s.jsonl").read_text() == "original teacher"
    assert sorted(p.name for p in (data / "bot-pictures").iterdir()) == ["u-a-0000.png"]
    assert _tmp_leftovers(data) == []
    assert not list(data.glob("*.bak-*"))
