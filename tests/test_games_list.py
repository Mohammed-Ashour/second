"""The Games list: games played here store "vs <opponent>" as their opening, which must not show as an opening name.
The list (and a puzzle's source game) gets the real opening from the moves instead; the opponent stays in white/black.
Also the puzzle "Don't show again" undo (/api/drills/{id}/unsuspend)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from coach import db, queries

RUY_LOPEZ = "e2e4 e7e5 g1f3 b8c6 f1b5"


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "coach.db")
    monkeypatch.setattr(db._local, "conn", None, raising=False)
    db.init()
    yield


def add_game(gid: str, platform: str, opening: str | None, moves: str, *, start_fen: str | None = None,
             time_class: str = "local", eco: str | None = None, played_at: int = 0) -> None:
    c = db.connect()
    c.execute(
        """INSERT INTO games(id, platform, played_at, white, black, user_color, result, user_score, time_class, opening,
               eco, start_fen, moves, ply_count)
           VALUES (?, ?, ?, 'You', 'Psyduk (bot)', 'w', '1-0', 1.0, ?, ?, ?, ?, ?, ?)""",
        (gid, platform, played_at, time_class, opening, eco, start_fen, moves, len(moves.split())),
    )
    c.commit()


def test_local_game_gets_its_real_opening() -> None:
    add_game("local:a", "local", "vs Psyduk", RUY_LOPEZ, played_at=3)
    add_game("local:b", "local", "vs Pawn", "e2e4 e7e5", start_fen="4k3/8/8/8/8/8/4P3/4K3 w - - 0 1", played_at=2)
    add_game("lichess:c", "lichess", "Sicilian Defense", "e2e4 c7c5", time_class="blitz", eco="B20", played_at=1)
    rows = {g["id"]: g for g in queries.games()["games"]}

    assert rows["local:a"]["opening"] == "Ruy Lopez" and rows["local:a"]["eco"] == "C60"
    assert rows["local:a"]["black"] == "Psyduk (bot)"  # the opponent stays in its own column
    assert rows["local:b"]["opening"] is None and rows["local:b"]["eco"] is None  # set-up position: no opening name
    assert rows["lichess:c"]["opening"] == "Sicilian Defense" and rows["lichess:c"]["eco"] == "B20"  # imported: as stored
    assert all("moves" not in g and "start_fen" not in g for g in rows.values())  # the list stays light

    detail = queries.game_detail("local:a")
    assert detail is not None and detail["opening"] == "Ruy Lopez"


def test_name_local_opening_leaves_other_games_alone() -> None:
    g = {"platform": "local", "opening": "Italian Game", "moves": RUY_LOPEZ, "start_fen": None}
    queries.name_local_opening(g)
    assert g["opening"] == "Italian Game"  # already a real name
    bad = {"platform": "local", "opening": "vs Stockfish", "moves": "e2e4 zzzz", "start_fen": None}
    queries.name_local_opening(bad)  # an unreadable move stops the walk, it doesn't raise
    assert bad["opening"] in (None, "King's Pawn Game")


def test_drill_source_and_unsuspend() -> None:
    from coach.app import app

    add_game("local:a", "local", "vs Psyduk", RUY_LOPEZ)
    c = db.connect()
    c.execute(
        """INSERT INTO drills(epd, fen, played, best, loss, ply, kind, game_id, times_seen, box, due_at, created_at)
           VALUES ('e', 'r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3', 'a7a6', 'g8f6', 0.2, 5,
                   'pattern', 'local:a', 1, 0, 0, 0)"""
    )
    c.commit()
    db.set_settings({"drill_backlog": "all"})  # the game is old: keep it in the queue anyway
    client = TestClient(app)
    d = client.get("/api/drills/next").json()["drill"]
    assert d["game"]["id"] == "local:a" and d["game"]["opening"] == "Ruy Lopez" and "moves" not in d["game"]

    assert client.post(f"/api/drills/{d['id']}/suspend").json() == {"ok": True}
    assert client.get("/api/drills/next").json()["drill"] is None
    assert client.post(f"/api/drills/{d['id']}/unsuspend").json() == {"ok": True}
    assert client.get("/api/drills/next").json()["drill"]["id"] == d["id"]


def test_local_game_saves_its_opening_for_filters_and_stats() -> None:
    from coach.app import app

    client = TestClient(app)
    r = client.post("/api/play/save", json={"moves": RUY_LOPEZ.split(), "color": "w", "level": "club", "result": "1-0"})
    gid = r.json()["id"]
    row = db.required("SELECT opening, eco FROM games WHERE id = ?", (gid,))
    assert (row["opening"], row["eco"]) == ("Ruy Lopez", "C60")

    listed = client.get("/api/games", params={"opening": "Ruy Lopez"}).json()
    assert [g["id"] for g in listed["games"]] == [gid]
    openings = {o["opening"] for o in client.get("/api/dashboard").json()["openings"]}
    assert "Ruy Lopez" in openings and not any(o.startswith("vs ") for o in openings)

    fen = "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"
    r = client.post("/api/play/save", json={"start_fen": fen, "moves": ["e2e4", "e8d7"], "color": "w", "level": "club"})
    assert db.required("SELECT opening, eco FROM games WHERE id = ?", (r.json()["id"],)) == {"opening": None, "eco": None}


def test_old_local_games_get_their_opening_backfilled() -> None:
    add_game("local:a", "local", "vs Psyduk", RUY_LOPEZ)
    add_game("local:b", "local", "vs Pawn", "e2e4 e7e5", start_fen="4k3/8/8/8/8/8/4P3/4K3 w - - 0 1")
    add_game("lichess:c", "lichess", "vs Something", "e2e4 c7c5", time_class="blitz")
    c = db.connect()
    c.execute("DELETE FROM settings WHERE key = 'local_openings_backfilled'")
    c.commit()
    db.init()
    got = {r["id"]: (r["opening"], r["eco"]) for r in db.rows("SELECT id, opening, eco FROM games")}
    assert got == {"local:a": ("Ruy Lopez", "C60"), "local:b": (None, None), "lichess:c": ("vs Something", None)}
    assert queries.games(opening="Ruy Lopez")["total"] == 1
