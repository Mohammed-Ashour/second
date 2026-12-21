import calendar
from collections.abc import Iterator
from pathlib import Path

import pytest

from coach import db, importers
from coach.importers import add_account, store_game, sync_account


@pytest.fixture
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(db._local, "conn", None, raising=False)
    db.init()
    yield


def _ts(year: int, month: int, day: int) -> int:
    return calendar.timegm((year, month, day, 12, 0, 0, 0, 0, 0))


def _stored(account_id: int, platform: str, gid: str, played_at: int) -> None:
    assert store_game(
        {
            "id": f"{platform}:{gid}",
            "account_id": account_id,
            "platform": platform,
            "url": f"https://example.com/{gid}",
            "played_at": played_at,
            "white": "alice",
            "black": "bob",
            "white_elo": 1500,
            "black_elo": 1500,
            "user_color": "w",
            "result": "1-0",
            "user_score": 1.0,
            "time_class": "blitz",
            "time_control": "300+0",
            "rated": 1,
            "termination": "mate",
            "eco": None,
            "opening": None,
            "start_fen": None,
            "moves": ["e2e4", "e7e5"],
        }
    )


def _played(account_id: int) -> set[int]:
    return {r["played_at"] for r in db.rows("SELECT played_at FROM games WHERE account_id = ?", (account_id,))}


def _checkpoint(account_id: int) -> int | None:
    r = db.one("SELECT synced_through FROM accounts WHERE id = ?", (account_id,))
    assert r is not None
    return r["synced_through"]


def _set_checkpoint(account_id: int, value: int | None) -> None:
    c = db.connect()
    c.execute("UPDATE accounts SET synced_through = ? WHERE id = ?", (value, account_id))
    c.commit()


def _li_game(gid: str, played_at: int) -> dict:
    return {
        "id": gid,
        "variant": "standard",
        "createdAt": played_at * 1000,
        "moves": "e4 e5",
        "speed": "blitz",
        "rated": True,
        "status": "mate",
        "winner": "white",
        "players": {
            "white": {"user": {"name": "alice"}, "rating": 1500},
            "black": {"user": {"name": "bob"}, "rating": 1500},
        },
        "clock": {"initial": 300, "increment": 0},
    }


class FakeLichess:
    def __init__(self, played_ats: list[int]) -> None:
        self.games = sorted((_li_game(f"g{t}", t) for t in played_ats), key=lambda g: -g["createdAt"])
        self.fail_after: int | None = None
        self.calls: list[tuple[int | None, int | None, int | None]] = []

    def __call__(  # noqa: ANN204
        self, account: dict, since_ms: int | None, until_ms: int | None, max_games: int | None
    ) -> Iterator[dict]:
        self.calls.append((since_ms, until_ms, max_games))
        out = [
            g
            for g in self.games
            if (since_ms is None or g["createdAt"] >= since_ms) and (until_ms is None or g["createdAt"] <= until_ms)
        ]
        if max_games:
            out = out[:max_games]
        count = 0
        for g in out:
            if self.fail_after is not None and count >= self.fail_after:
                raise RuntimeError("timeout")
            yield g
            count += 1


def _stub_lichess(monkeypatch: pytest.MonkeyPatch, fake: FakeLichess) -> None:
    monkeypatch.setattr(importers, "_lichess_games", fake)


def test_interrupted_lichess_sync_recovers_on_retry(isolated_db: None, monkeypatch: pytest.MonkeyPatch) -> None:
    aid = add_account("lichess", "alice")
    _stored(aid, "lichess", "g100", 100)
    _set_checkpoint(aid, 100)
    fake = FakeLichess([100, 200, 300])
    _stub_lichess(monkeypatch, fake)
    fake.fail_after = 1  # stores 300 (newest first), then times out before 200

    with pytest.raises(RuntimeError, match="timeout"):
        sync_account(aid)
    assert _played(aid) == {100, 300}
    assert _checkpoint(aid) == 100
    assert db.required("SELECT last_sync_error FROM accounts WHERE id = ?", (aid,))["last_sync_error"] == "timeout"

    fake.fail_after = None
    assert sync_account(aid) == 1  # 300 is a duplicate, only 200 is new
    assert _played(aid) == {100, 200, 300}
    assert _checkpoint(aid) == 300
    assert fake.calls[-1][0] == 101_000  # retry re-walks from the checkpoint, not from MAX


def test_lichess_failure_after_intermediate_commit_recovers(isolated_db: None, monkeypatch: pytest.MonkeyPatch) -> None:
    aid = add_account("lichess", "alice")
    _stored(aid, "lichess", "g0", 9_999)
    _set_checkpoint(aid, 9_999)
    new_times = [10_000 + i * 10 for i in range(60)]
    fake = FakeLichess([9_999, *new_times])
    _stub_lichess(monkeypatch, fake)
    fake.fail_after = 55  # past the 50-game intermediate commit

    with pytest.raises(RuntimeError, match="timeout"):
        sync_account(aid)
    assert _checkpoint(aid) == 9_999  # partial games are kept, the checkpoint is not advanced

    fake.fail_after = None
    sync_account(aid)
    assert _played(aid) == {9_999, *new_times}
    assert _checkpoint(aid) == max(new_times)
    assert db.required("SELECT COUNT(*) AS n FROM games WHERE account_id = ?", (aid,))["n"] == 61


def test_lichess_repeated_failures_then_success(isolated_db: None, monkeypatch: pytest.MonkeyPatch) -> None:
    aid = add_account("lichess", "alice")
    _stored(aid, "lichess", "g100", 100)
    _set_checkpoint(aid, 100)
    fake = FakeLichess([100, 200, 300, 400])
    _stub_lichess(monkeypatch, fake)

    fake.fail_after = 1
    with pytest.raises(RuntimeError, match="timeout"):
        sync_account(aid)
    fake.fail_after = 1
    with pytest.raises(RuntimeError, match="timeout"):
        sync_account(aid)
    assert _played(aid) == {100, 400}
    assert _checkpoint(aid) == 100

    fake.fail_after = None
    sync_account(aid)
    assert _played(aid) == {100, 200, 300, 400}
    assert _checkpoint(aid) == 400
    assert db.required("SELECT COUNT(*) AS n FROM games WHERE account_id = ?", (aid,))["n"] == 4


def test_first_limited_import_sets_checkpoint_then_backfill_gets_the_rest(
    isolated_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    aid = add_account("lichess", "alice")
    fake = FakeLichess([100, 200, 300, 400, 500])
    _stub_lichess(monkeypatch, fake)

    assert sync_account(aid, max_games=2) == 2
    assert _played(aid) == {400, 500}
    assert _checkpoint(aid) == 500  # newest 2 are contiguous, so the checkpoint is safe to set

    assert sync_account(aid) == 0  # a normal sync does not go looking below the checkpoint
    assert _played(aid) == {400, 500}

    assert sync_account(aid, backfill=True) == 3
    assert _played(aid) == {100, 200, 300, 400, 500}
    assert _checkpoint(aid) == 500  # backfill never moves the checkpoint


def test_limited_sync_with_existing_checkpoint_does_not_advance(
    isolated_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    aid = add_account("lichess", "alice")
    _stored(aid, "lichess", "g100", 100)
    _set_checkpoint(aid, 100)
    fake = FakeLichess([100, 200, 300, 400, 500])
    _stub_lichess(monkeypatch, fake)

    assert sync_account(aid, max_games=2) == 2
    assert _played(aid) == {100, 400, 500}
    assert _checkpoint(aid) == 100  # the window above 100 was not fully walked

    assert sync_account(aid) == 2
    assert _played(aid) == {100, 200, 300, 400, 500}
    assert _checkpoint(aid) == 500


def test_missing_checkpoint_with_games_rewalks_stored_span(isolated_db: None, monkeypatch: pytest.MonkeyPatch) -> None:
    aid = add_account("lichess", "alice")
    _stored(aid, "lichess", "g100", 100)
    _stored(aid, "lichess", "g300", 300)
    assert _checkpoint(aid) is None
    fake = FakeLichess([100, 200, 300])
    _stub_lichess(monkeypatch, fake)

    sync_account(aid)
    assert _played(aid) == {100, 200, 300}
    assert _checkpoint(aid) == 300
    assert fake.calls[0][0] == 100_000  # from MIN, not from MAX


CC_PGN = '[Event "x"]\n[White "alice"]\n[Black "bob"]\n[Result "1-0"]\n\n1. e4 e5 1-0\n'


def _cc_game(gid: str, end_time: int) -> dict:
    return {
        "rules": "chess",
        "pgn": CC_PGN,
        "url": f"https://www.chess.com/game/blitz/{gid}",
        "uuid": gid,
        "end_time": end_time,
        "white": {"username": "alice", "rating": 1500, "result": "win"},
        "black": {"username": "bob", "rating": 1500, "result": "resigned"},
        "time_class": "blitz",
        "time_control": "300",
        "rated": True,
    }


class FakeChessCom:
    def __init__(self) -> None:
        self.jan = "https://api.chess.com/pub/player/alice/games/2024/01"
        self.feb = "https://api.chess.com/pub/player/alice/games/2024/02"
        self.months: dict[str, list[dict]] = {
            self.jan: [_cc_game("g_jan_old", _ts(2024, 1, 15)), _cc_game("g_jan_new", _ts(2024, 1, 20))],
            self.feb: [_cc_game("g_feb", _ts(2024, 2, 10))],
        }
        self.fail_urls: set[str] = set()

    def get(self, client: object, url: str) -> dict:
        if url.endswith("/archives"):
            return {"archives": [self.jan, self.feb]}  # oldest first, as the API returns them
        if url in self.fail_urls:
            self.fail_urls.discard(url)
            raise RuntimeError("timeout")
        return {"games": self.months.get(url, [])}


def test_interrupted_chesscom_sync_recovers_on_retry(isolated_db: None, monkeypatch: pytest.MonkeyPatch) -> None:
    aid = add_account("chesscom", "alice")
    jan_old, jan_new, feb = _ts(2024, 1, 15), _ts(2024, 1, 20), _ts(2024, 2, 10)
    _stored(aid, "chesscom", "g_jan_old", jan_old)
    _set_checkpoint(aid, jan_old)
    fake = FakeChessCom()
    monkeypatch.setattr(importers, "_cc_get", fake.get)
    fake.fail_urls = {fake.jan}  # newest month (Feb) commits, then the older month times out

    with pytest.raises(RuntimeError, match="timeout"):
        sync_account(aid)
    assert _played(aid) == {jan_old, feb}
    assert _checkpoint(aid) == jan_old

    sync_account(aid)
    assert _played(aid) == {jan_old, jan_new, feb}
    assert _checkpoint(aid) == feb


def test_migration_backfills_checkpoint_from_max_played_at(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "old.db"
    monkeypatch.setattr(db, "DB_PATH", path)
    monkeypatch.setattr(db._local, "conn", None, raising=False)
    db.init()  # build the current schema, then pretend it is an old database without the column
    c = db.connect()
    c.execute("ALTER TABLE accounts DROP COLUMN synced_through")
    c.executemany(
        "INSERT INTO accounts(id, platform, username, added_at) VALUES (?, 'lichess', ?, 0)",
        [(1, "alice"), (2, "bob")],
    )
    c.commit()
    _stored(1, "lichess", "a", 100)
    _stored(1, "lichess", "b", 300)
    c.commit()
    c.close()
    monkeypatch.setattr(db._local, "conn", None, raising=False)
    db.init()

    assert _checkpoint(1) == 300
    assert _checkpoint(2) is None  # no games: nothing to claim complete
    db.init()  # idempotent
    assert _checkpoint(1) == 300
