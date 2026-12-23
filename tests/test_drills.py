from pathlib import Path

import chess
import pytest

from coach import analysis, app, db


@pytest.fixture(autouse=True)
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "coach.db")
    monkeypatch.setattr(db._local, "conn", None, raising=False)
    db.init()


def epd_after(*sans: str) -> str:
    board = chess.Board()
    for san in sans:
        board.push_san(san)
    return board.epd()


def fen_of(epd: str) -> str:
    return chess.Board(epd + " 0 1").fen()


def add_account(username: str) -> int:
    cur = db.connect().execute(
        "INSERT INTO accounts(platform, username, added_at) VALUES ('lichess', ?, 0)", (username,)
    )
    if cur.lastrowid is None:
        raise RuntimeError('insert failed')
    return cur.lastrowid


def add_game(game_id: str, account_id: int | None, played_at: int) -> None:
    db.connect().execute(
        "INSERT INTO games(id, account_id, platform, played_at, user_color, moves, ply_count) VALUES (?, ?, 'lichess', ?, 'w', 'e2e4', 1)",
        (game_id, account_id, played_at),
    )


def add_move(game_id: str, ply: int, epd: str, loss: float = 0.2, by_user: int = 1) -> None:
    db.connect().execute(
        "INSERT INTO moves(game_id, ply, epd, uci, san, by_user, loss) VALUES (?, ?, ?, 'e2e4', 'e4', ?, ?)",
        (game_id, ply, epd, by_user, loss),
    )


def add_drill(
    epd: str,
    game_id: str | None = None,
    *,
    source: str = "game",
    reps: int = 0,
    lapses: int = 0,
    suspended: int = 0,
    times_seen: int = 1,
    box: int = 0,
    due_at: int = 0,
) -> int:
    cur = db.connect().execute(
        """INSERT INTO drills(epd, fen, played, best, loss, ply, kind, source, game_id, times_seen, box, due_at, reps, lapses, created_at, suspended)
           VALUES (?, ?, 'e2e4', 'd2d4', 0.2, 0, 'calculation', ?, ?, ?, ?, ?, ?, ?, 0, ?)""",
        (epd, fen_of(epd), source, game_id, times_seen, box, due_at, reps, lapses, suspended),
    )
    if cur.lastrowid is None:
        raise RuntimeError('insert failed')
    return cur.lastrowid


def drill(epd: str) -> dict | None:
    return db.one("SELECT * FROM drills WHERE epd = ?", (epd,))


def test_reconcile_keeps_drill_from_remaining_game() -> None:
    epd = epd_after("e4")
    account = add_account("alice")
    add_game("game-a", account, 100)
    add_game("game-b", account, 200)
    add_move("game-a", 0, epd)
    add_move("game-b", 0, epd)
    drill_id = add_drill(epd, "game-a", reps=3, lapses=1, times_seen=2, box=2, due_at=999)

    db.connect().execute("UPDATE moves SET loss = 0.01 WHERE game_id = 'game-a'")
    analysis.reconcile_drills([epd])

    row = drill(epd)
    assert row is not None
    assert row["id"] == drill_id
    assert row["times_seen"] == 1
    assert row["game_id"] == "game-b"
    assert (row["reps"], row["lapses"], row["box"], row["due_at"]) == (3, 1, 2, 999)


def test_reconcile_fixes_missing_game_id_and_keeps_suspended() -> None:
    epd = epd_after("e4", "e5")
    account = add_account("alice")
    add_game("game-a", account, 100)
    add_move("game-a", 0, epd)
    add_drill(epd, None, suspended=1, times_seen=7)

    analysis.reconcile_drills([epd])

    row = drill(epd)
    assert row is not None
    assert row["times_seen"] == 1
    assert row["game_id"] == "game-a"
    assert row["suspended"] == 1


def test_reconcile_revives_retired_drill_when_it_qualifies_again() -> None:
    epd = epd_after("c4")
    account = add_account("alice")
    add_game("game-a", account, 100)
    add_move("game-a", 0, epd, loss=0.01)
    add_drill(epd, "game-a", reps=2, times_seen=1)

    analysis.reconcile_drills([epd])
    row = drill(epd)
    assert row is not None and row["suspended"] == 1 and row["times_seen"] == 0

    db.connect().execute("UPDATE moves SET loss = 0.3 WHERE game_id = 'game-a'")
    analysis.reconcile_drills([epd])
    row = drill(epd)
    assert row is not None and row["suspended"] == 0 and row["times_seen"] == 1 and row["reps"] == 2


def test_reconcile_deletes_drill_without_history_or_references() -> None:
    epd = epd_after("e4", "e5", "Nf3")
    add_drill(epd, "game-gone", times_seen=3)

    analysis.reconcile_drills([epd])

    assert drill(epd) is None


def test_reconcile_suspends_drill_with_history_or_events() -> None:
    epd = epd_after("d4")
    epd2 = epd_after("d4", "d5")
    add_drill(epd, "game-gone", reps=2, lapses=1, times_seen=4)
    event_drill = add_drill(epd2, "game-gone")
    db.connect().execute(
        "INSERT INTO events(at, kind, ref, ok) VALUES (0, 'puzzle', ?, 1)", (event_drill,)
    )

    analysis.reconcile_drills([epd, epd2])

    row = drill(epd)
    assert row is not None and row["suspended"] == 1 and row["reps"] == 2 and row["lapses"] == 1
    row2 = drill(epd2)
    assert row2 is not None and row2["suspended"] == 1


def test_reconcile_never_touches_line_saved_or_saved_referenced_drills() -> None:
    line_epd = epd_after("c4")
    saved_epd = epd_after("c4", "e5")
    ref_epd = epd_after("c4", "e5", "Nf3")
    by_epd = epd_after("g3")
    add_drill(line_epd, "game-gone", source="line", times_seen=5)
    add_drill(saved_epd, "game-gone", source="saved", times_seen=5)
    ref_drill = add_drill(ref_epd, "game-gone", times_seen=5)
    add_drill(by_epd, "game-gone", times_seen=5)
    conn = db.connect()
    conn.execute(
        "INSERT INTO saved(title, fen, epd, drill_id, created_at) VALUES ('kept', ?, ?, ?, 0)",
        (fen_of(ref_epd), ref_epd, ref_drill),
    )
    conn.execute(
        "INSERT INTO saved(title, fen, epd, created_at) VALUES ('also kept', ?, ?, 0)", (fen_of(by_epd), by_epd)
    )

    analysis.reconcile_drills([line_epd, saved_epd, ref_epd, by_epd])

    for epd in (line_epd, saved_epd, ref_epd, by_epd):
        row = drill(epd)
        assert row is not None and row["suspended"] == 0 and row["times_seen"] == 5


def test_delete_account_reconciles_shared_and_owned_drills() -> None:
    epd_shared = epd_after("e4")
    epd_only_a = epd_after("e4", "e5")
    epd_history_a = epd_after("e4", "e5", "Nf3")
    epd_stale_a = epd_after("d4")
    alice = add_account("alice")
    bob = add_account("bob")
    add_game("alice-1", alice, 100)
    add_game("alice-2", alice, 150)
    add_game("bob-1", bob, 200)
    add_move("alice-1", 0, epd_shared)
    add_move("bob-1", 0, epd_shared)
    add_move("alice-2", 0, epd_only_a)
    add_move("alice-2", 1, epd_history_a)
    add_drill(epd_shared, "alice-1", times_seen=2)
    add_drill(epd_only_a, "alice-2")
    add_drill(epd_history_a, "alice-2", reps=2, lapses=1)
    add_drill(epd_stale_a, "alice-1")  # points at Alice's game but no qualifying move anywhere
    db.connect().commit()

    assert app.delete_account(alice) == {"ok": True}

    assert db.one("SELECT * FROM accounts WHERE id = ?", (alice,)) is None
    assert db.rows("SELECT * FROM games WHERE account_id = ?", (alice,)) == []
    shared = drill(epd_shared)
    assert shared is not None and shared["times_seen"] == 1 and shared["game_id"] == "bob-1" and shared["suspended"] == 0
    assert drill(epd_only_a) is None
    assert drill(epd_stale_a) is None
    history = drill(epd_history_a)
    assert history is not None and history["suspended"] == 1 and history["reps"] == 2 and history["lapses"] == 1


def _analyser(monkeypatch: pytest.MonkeyPatch) -> analysis.Analyser:
    analyser = analysis.Analyser(app.service.pawn)
    monkeypatch.setattr(analyser, "eval_positions", lambda *args, **kwargs: None)
    monkeypatch.setattr(analyser, "pawn_positions", lambda *args, **kwargs: None)
    return analyser


def _seed_analyse_game(after_cp: int) -> tuple[str, str, str]:
    """A two-ply game by White with cached evaluations; returns (game_id, start_epd, after_e4_epd)."""
    board = chess.Board()
    start_epd = board.epd()
    board.push_san("e4")
    after_epd = board.epd()
    board.push_san("e5")
    final_epd = board.epd()
    conn = db.connect()
    conn.execute(
        "INSERT INTO games(id, platform, played_at, user_color, moves, ply_count) VALUES ('g1', 'pgn', 0, 'w', 'e2e4 e7e5', 2)"
    )
    conn.executemany(
        "INSERT INTO positions(epd, sf_cp, sf_best, sf_depth) VALUES (?, ?, ?, 20)",
        [(start_epd, 0, "d2d4"), (after_epd, after_cp, "c7c5"), (final_epd, after_cp, "g1f3")],
    )
    conn.commit()
    return "g1", start_epd, after_epd


def test_analyse_game_reanalysis_to_fine_deletes_drill_without_history(monkeypatch: pytest.MonkeyPatch) -> None:
    game_id, start_epd, after_epd = _seed_analyse_game(after_cp=-200)
    analyser = _analyser(monkeypatch)

    analyser.analyse_game(game_id)
    created = drill(start_epd)
    assert created is not None and created["times_seen"] == 1 and created["game_id"] == game_id

    db.connect().execute("UPDATE positions SET sf_cp = 0 WHERE epd = ?", (after_epd,))
    db.connect().commit()
    analyser.analyse_game(game_id)

    assert drill(start_epd) is None


def test_analyse_game_reanalysis_to_fine_suspends_drill_with_history(monkeypatch: pytest.MonkeyPatch) -> None:
    game_id, start_epd, after_epd = _seed_analyse_game(after_cp=-200)
    analyser = _analyser(monkeypatch)
    analyser.analyse_game(game_id)
    db.connect().execute("UPDATE drills SET reps = 3, lapses = 1 WHERE epd = ?", (start_epd,))
    db.connect().execute("UPDATE positions SET sf_cp = 0 WHERE epd = ?", (after_epd,))
    db.connect().commit()

    analyser.analyse_game(game_id)

    row = drill(start_epd)
    assert row is not None and row["suspended"] == 1 and row["reps"] == 3 and row["lapses"] == 1


def test_analyse_game_reanalysis_to_mistake_creates_drill(monkeypatch: pytest.MonkeyPatch) -> None:
    game_id, start_epd, after_epd = _seed_analyse_game(after_cp=0)
    analyser = _analyser(monkeypatch)
    analyser.analyse_game(game_id)
    assert drill(start_epd) is None

    db.connect().execute("UPDATE positions SET sf_cp = -200 WHERE epd = ?", (after_epd,))
    db.connect().commit()
    analyser.analyse_game(game_id)

    row = drill(start_epd)
    assert row is not None and row["times_seen"] == 1 and row["game_id"] == game_id


# ------------------------------------------------------------------------------ review fixes


def test_reconcile_moves_ply_with_game_id() -> None:
    """When the drill's game no longer qualifies, it points at the other game *and* that game's ply."""
    epd = epd_after("e4", "e5")
    account = add_account("alice")
    add_game("game-a", account, 100)
    add_game("game-b", account, 200)
    add_move("game-a", 0, epd)
    add_move("game-b", 6, epd)
    add_drill(epd, "game-a", reps=1, times_seen=2)
    db.connect().execute("UPDATE moves SET loss = 0.01 WHERE game_id = 'game-a'")
    analysis.reconcile_drills([epd])
    row = drill(epd)
    assert row is not None and row["game_id"] == "game-b" and row["ply"] == 6
    assert chess.Board(row["fen"]).fullmove_number == 4


def test_preview_move_number_from_fen_and_session_mark() -> None:
    """A game from a set-up position: the move number comes from the FEN, and the strip finds the move's class."""
    from coach import training

    fen = "4k3/8/8/8/8/8/4P3/4K3 w - - 0 30"
    epd = chess.Board(fen).epd()
    account = add_account("alice")
    add_game("game-a", account, 100)
    add_move("game-a", 2, epd)
    db.connect().execute("UPDATE moves SET class = 'blunder' WHERE game_id = 'game-a'")
    cur = db.connect().execute(
        """INSERT INTO drills(epd, fen, played, best, loss, ply, kind, game_id, due_at, created_at)
           VALUES (?, ?, 'e2e4', 'e2e3', 0.3, 2, 'calculation', 'game-a', 0, 0)""",
        (epd, fen),
    )
    drill_id = cur.lastrowid
    assert drill_id is not None
    preview = training._preview(drill_id)
    assert preview is not None and preview["move_no"] == 30
    assert training._session_items([drill_id])[0]["class"] == "blunder"


def test_focus_recent_uses_partial_motif_index() -> None:
    from coach import training

    assert db.one("SELECT name FROM sqlite_master WHERE type = 'index' AND name = 'moves_user_motif'")
    plan = " ".join(r[3] for r in db.connect().execute("EXPLAIN QUERY PLAN " + training.FOCUS_RECENT_SQL, ("fork",)))
    assert "moves_user_motif" in plan and "moves_user_class" not in plan
    account = add_account("alice")
    add_game("game-a", account, 100)
    add_move("game-a", 0, epd_after("e4"))
    db.connect().execute("UPDATE games SET analysed = 1")
    db.connect().execute("UPDATE moves SET motif = 'fork'")
    assert [r["hit"] for r in training._focus_recent("fork")] == [True]
    assert [r["hit"] for r in training._focus_recent("pin")] == [False]


def test_unsuspend_only_undoes_your_own_suspension() -> None:
    from fastapi.testclient import TestClient

    client = TestClient(app.app)
    mine = add_drill(epd_after("e4"), "game-gone", reps=1, times_seen=2)
    db.connect().commit()
    assert client.post(f"/api/drills/{mine}/suspend").json() == {"ok": True}
    assert client.post(f"/api/drills/{mine}/unsuspend").json() == {"ok": True}
    assert db.required("SELECT suspended FROM drills WHERE id = ?", (mine,))["suspended"] == 0

    retired_epd = epd_after("d4")
    retired = add_drill(retired_epd, "game-gone", reps=2, times_seen=1)
    db.connect().commit()
    analysis.reconcile_drills([retired_epd])  # the game is gone: retired, history kept
    db.connect().commit()
    r = client.post(f"/api/drills/{retired}/unsuspend")
    assert r.status_code == 409
    assert db.required("SELECT suspended FROM drills WHERE id = ?", (retired,))["suspended"] == 1

    assert client.post("/api/drills/999999/unsuspend").status_code == 404
