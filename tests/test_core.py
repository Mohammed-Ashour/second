from pathlib import Path

import chess
import pytest

from coach.analysis import classify, move_accuracy
from coach.importers import CHESSCOM_RE, LICHESS_RE, AccountError, parse_account
from coach.pawn_engine import PawnEngine


@pytest.fixture(scope="module")
def engine() -> PawnEngine:
    return PawnEngine()


@pytest.mark.parametrize(
    ("text", "platform", "user"),
    [
        ("https://lichess.org/@/SomeUser", "lichess", "SomeUser"),
        ("lichess.org/@/some_user/all", "lichess", "some_user"),
        ("https://www.chess.com/member/hikaru", "chesscom", "hikaru"),
        ("chess.com/players/Some-One", "chesscom", "Some-One"),
    ],
)
def test_parse_links(text: str, platform: str, user: str) -> None:
    assert parse_account(text) == [(platform, user)]


def test_regexes_reject_other_sites() -> None:
    assert not LICHESS_RE.search("https://example.com/@/x")
    assert not CHESSCOM_RE.search("https://example.com/member/x")


def test_bad_handle() -> None:
    with pytest.raises(AccountError):
        parse_account("not a handle!!", "lichess")


def test_classify_and_accuracy() -> None:
    assert classify(0.0, True) == "best"
    assert classify(0.06, False) == "inaccuracy"
    assert classify(0.12, False) == "mistake"
    assert classify(0.2, False) == "blunder"
    assert move_accuracy(0) > 99 and move_accuracy(0.3) < 30


def test_pawn_finds_mate_in_one(engine: PawnEngine) -> None:
    b = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5Q2/PPPP1PPP/RNB1K1NR w KQkq - 2 4")
    for level in ("strong", "max"):
        assert engine.choose(b, level).uci() == "f3f7"


def test_pawn_plays_legal_moves_all_levels(engine: PawnEngine) -> None:
    b = chess.Board()
    for level in ("beginner", "casual", "club", "strong", "max"):
        assert engine.choose(b, level) in b.legal_moves


def test_underpromotion_avoids_stalemate(engine: PawnEngine) -> None:
    # Queening on b8 stalemates the black king on a6? Use a known position: K on a8 trapped.
    b = chess.Board("k7/2P5/1K6/8/8/8/8/8 w - - 0 1")
    m = PawnEngine._fix_promotion(b, chess.Move.from_uci("c7c8q"))
    b.push(m)
    assert not b.is_stalemate()


CHESSUP_PGN = """[Event "ChessUp Game"]
[Date "2026.11.30"]
[White "Mohammed"]
[Black "ChessUp Level 5"]
[Result "1-0"]

1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7# 1-0

[Event "ChessUp Game"]
[Date "2026.12.01"]
[White "ChessUp AI"]
[Black "Mo"]
[Result "0-1"]

1. a4 h5 2. a5 h4 3. a6 h3 4. axb7 hxg2 5. b7xa8Q g2xh1Q 6. Qxb8 Qxg1 0-1

[Event "Casual"]
[White "Alice"]
[Black "Bob"]
[Result "*"]

1. d4 d5 *
"""


def test_pgn_import_chessup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from coach import db
    from coach.pgn_import import import_pgn

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    db._local.__dict__.clear()
    db.init()
    r = import_pgn(CHESSUP_PGN, "chessup")
    assert r["games"] == 3 and r["added"] == 2, r
    assert len(r["skipped"]) == 1 and "which side" in r["skipped"][0], r
    g = db.rows("SELECT * FROM games ORDER BY played_at")
    assert [x["user_color"] for x in g] == ["w", "b"]
    assert g[0]["user_score"] == 1.0 and g[1]["user_score"] == 1.0
    assert g[1]["moves"].endswith("b7a8q g2h1q a8b8 h1g1")  # ChessUp-style promotions
    assert g[0]["time_class"] == "otb" and g[0]["platform"] == "chessup"
    assert import_pgn(CHESSUP_PGN, "chessup")["duplicates"] == 2
    assert import_pgn(CHESSUP_PGN, "chessup", color="w")["added"] == 1


def test_motifs() -> None:
    import chess

    from coach.motifs import classify_error

    # Qe2?? walks into Rxe2: the queen is lost for a rook.
    b = chess.Board("4k3/4r3/8/8/8/8/8/3QK3 w - - 0 1")
    after = {"sf_cp": -450, "sf_mate": None, "sf_best": "e7e2", "sf_pv": "e7e2 e1e2"}
    before = {"sf_cp": 420, "sf_mate": None, "sf_best": "d1d8", "sf_pv": "d1d8 e8d8"}
    assert classify_error(b, "d1e2", before, after) == "hung_piece"
    # Mate in one on the board (Rh8#), played something else.
    b = chess.Board("6k1/5ppp/8/8/8/8/8/K6R w - - 0 1")
    before = {"sf_cp": None, "sf_mate": 1, "sf_best": "h1h8", "sf_pv": "h1h8"}
    after = {"sf_cp": 500, "sf_mate": None, "sf_best": "g8f8", "sf_pv": "g8f8"}
    assert classify_error(b, "a1b2", before, after) == "missed_mate"
    # Walking into a back-rank mate.
    b = chess.Board("6k1/5ppp/8/8/8/8/r7/K6R w - - 0 1")
    after = {"sf_cp": None, "sf_mate": -1, "sf_best": "a2a1", "sf_pv": "a2a1"}
    before = {"sf_cp": 0, "sf_mate": None, "sf_best": "a1b1", "sf_pv": "a1b1"}
    assert classify_error(b, "h1h2", before, after) in ("allowed_mate", "hung_piece")

    quiet = {"sf_cp": 30, "sf_mate": None, "sf_best": "", "sf_pv": ""}
    # g4 in front of the castled king, with no tactic in sight.
    b = chess.Board("r1bq1rk1/pppp1ppp/2n2n2/2b1p3/2B1P3/2NP1N2/PPP2PPP/R1BQ1RK1 w - - 0 7")
    assert classify_error(b, "g2g4", quiet, quiet) == "king_safety"
    # The same quiet error, early on: an opening inaccuracy; with few pieces left: endgame technique.
    assert classify_error(b, "a2a3", quiet, quiet) == "opening"
    assert classify_error(chess.Board("8/5pk1/6p1/8/3R4/6P1/5PK1/3r4 w - - 0 40"), "d4d7", quiet, quiet) == "endgame"
    # Way ahead before the move: letting it slip.
    ahead = {**quiet, "sf_cp": 600}
    assert classify_error(chess.Board("8/5pk1/6p1/8/3R4/6P1/5PK1/3r4 w - - 0 40"), "d4d7", ahead, quiet) == "let_slip"
    # Material lost only on move 4 of the reply line: a deeper tactic (white to move, a pawn falls at the end).
    b = chess.Board("4k3/8/8/8/8/8/P7/4K2r w - - 0 40")
    later = {"sf_cp": -200, "sf_mate": None, "sf_best": "e8d7", "sf_pv": "e8d7 e2d3 d7c6 d3c4 h1h2 c4b4 h2a2"}
    assert classify_error(b, "e1e2", quiet, later) == "deep_tactic"


def test_lines_and_streak(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from coach import db
    from coach.training import LineIn, create_line, record_activity, streak

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    db._local.__dict__.clear()
    db.init()
    lid = create_line(LineIn(name="Englund fix", side="w", moves=["g1f3", "e7e5", "f3e5"]))
    drills = db.rows("SELECT * FROM drills WHERE source = 'line'")
    assert len(drills) == 1 and drills[0]["best"] == "f3e5"  # no drill for move one from the start
    assert create_line(LineIn(name="again", side="w", moves=["g1f3", "e7e5", "f3e5"])) == lid
    record_activity(3, 2)
    db.connect().commit()
    s = streak()
    assert s["days"] == 1 and s["today"] == 3


def test_training_focus(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from coach import db, training

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "focus.db")
    monkeypatch.setattr(db._local, "conn", None, raising=False)
    db.init()
    assert training.today()["focus"] is None
    conn = db.connect()
    conn.executemany(
        "INSERT INTO games(id, platform, played_at, user_color, moves, ply_count, analysed) "
        "VALUES (?, 'pgn', ?, 'w', 'e2e4', 1, 1)",
        [(str(index), index) for index in range(31)],
    )
    conn.executemany(
        "INSERT INTO moves(game_id, ply, epd, uci, san, by_user, class, motif) "
        "VALUES (?, ?, 'start', 'e2e4', 'e4', 1, ?, ?)",
        [(str(index), 0, 'blunder', 'hung_piece') for index in range(2)]
        + [('2', 0, 'mistake', 'missed_mate'), ('3', 0, 'mistake', 'missed_mate')],
    )
    conn.commit()

    result = training.today()

    assert result["focus_games"] == 30
    assert result["focus"]["motif"] == "missed_mate"
    assert result["focus"]["affected"] == 2
    assert result["preview"] is None


def test_lessons_are_valid() -> None:
    from coach.lessons import LESSONS, chapter_plies

    assert {x["side"] for x in LESSONS} == {"w", "b"}
    for lesson in LESSONS:
        for i, ch in enumerate(lesson["chapters"]):
            plies = chapter_plies(lesson["id"], i)  # raises on an illegal or ambiguous move
            labels = {p["label"] for p in plies}
            assert set(ch["notes"]) <= labels, (lesson["id"], i, set(ch["notes"]) - labels)
            assert plies[-1]["turn"] == lesson["side"], (lesson["id"], i, "a line should end on your own move")


def test_vision_scores(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from coach import db
    from coach.training import VisionIn, vision_result, vision_stats

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    db._local.__dict__.clear()
    db.init()
    assert vision_result(VisionIn(mode="find", side="b", score=12, errors=1))["best_before"] is None
    assert vision_result(VisionIn(mode="find", side="b", score=15))["best_before"] == 12
    st = vision_stats()
    assert st["find"]["best"]["b"] == 15 and st["find"]["runs"] == 2


def test_other_lesson_book_move_is_not_a_deviation() -> None:
    from coach.lessons import LESSON_BY_ID
    from coach.training import _lesson_deviations

    dragon = {"moves": "e2e4 c7c5 g1f3 b8c6 d2d4 c5d4", "user_score": 1.0}  # 2...Nc6: book in the Dragon lesson
    off = {"moves": "e2e4 c7c5 g1f3 h7h6", "user_score": 0.0}  # 2...h6: in no lesson
    najdorf = _lesson_deviations(LESSON_BY_ID["sicilian"], [dragon, off])
    assert najdorf["reached"] == 1
    assert [d["played"] for d in najdorf["deviations"]] == ["h6"]
    assert _lesson_deviations(LESSON_BY_ID["sicilian-dragon"], [dragon])["reached"] == 1


def test_tags() -> None:
    from coach.lessons import LESSONS
    from coach.tags import STYLE_TAGS, move_tags
    from coach.training import _tags

    assert move_tags("w", ["e4", "e5", "Nf3"]) == ["1.e4", "vs 1...e5"]
    assert move_tags("b", ["e4", "c5"]) == ["vs 1.e4", "1...c5"]
    for lesson in LESSONS:
        assert set(lesson["tags"]) <= set(STYLE_TAGS), lesson["id"]
    by_id = {x["id"]: _tags(x) for x in LESSONS}
    assert by_id["caro-kann"][:2] == ["vs 1.e4", "1...c6"]
    assert "vs 1...c5" in by_id["e4-others"] and "1.e4" in by_id["e4-others"]


def test_teacher_board_facts_and_move_checks() -> None:
    import chess

    from coach.teacher import _attack_map, _material
    from coach.teacher_check import correction_prompt, move_checks, verify

    b = chess.Board()
    history = [b.copy()]
    for m in "e4 e5 Nf3 Nc6 Bc4 Nf6 Ng5".split():
        b.push_san(m)
        history.append(b.copy())
    history.pop()
    assert _material(b) == "Material: equal."
    assert "Black pawn f7: attacked by Bc4, Ng5; defended by Ke8" in _attack_map(b)

    text = (
        "Play 4...d5! 5.exd5 Na5, and watch White's Bb5 ideas. After 3...Nf6 4.Ng5 the knight eyes f7. "
        "Not 4...Nxe4 5.Bxf7+ Ke7. 4...Qh4 fails, and 9.Bb3 c6 is from another game."
    )
    lines = {ln.text: ln for ln in verify(text, b, history, [])}
    assert lines["4...d5 5.exd5 Na5"].status == "ok"
    assert lines["Bb5"].status == "reference"  # a piece, not a move
    assert lines["3...Nf6 4.Ng5"].status == "ok"  # placed on an earlier position of the game
    assert lines["4...Nxe4 5.Bxf7+ Ke7"].status == "ok"
    assert lines["4...Qh4"].status == "illegal" and lines["4...Qh4"].serious  # e7 blocks the queen
    assert lines["9.Bb3 c6"].status == "unplaced" and lines["9.Bb3 c6"].serious
    checks = {c["san"]: c for c in move_checks(list(lines.values()), b)}
    assert checks["d5"]["ok"] and checks["d5"]["uci"] == "d7d5"
    assert checks["Qh4"]["status"] == "illegal" and checks["Bb3"]["status"] == "unchecked"
    assert "Bb5" not in checks
    prompt = correction_prompt(list(lines.values()))
    assert "Qh4 is illegal there" in prompt and "couldn't be placed" in prompt


def test_saved_positions_and_drill_backlog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import chess

    from coach import db

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(db._local, "conn", None, raising=False)
    db.init()
    from coach.saved import SavedIn, save, saved

    b = chess.Board()
    b.push_san("e4")
    sid = save(SavedIn(title="", fen=b.fen(), note="Kings pawn", moves=["e2e4"]))["id"]
    rows = saved()
    assert rows[0]["id"] == sid and rows[0]["title"] == "Black to move" and rows[0]["moves"] == ["e2e4"]
    # A drill from a saved position (no game, nothing "played") is always active, even with old mistakes archived.
    c = db.connect()
    c.execute(
        "INSERT INTO drills(epd, fen, played, best, loss, ply, kind, game_id, times_seen, box, due_at, created_at, source)"
        " VALUES (?, ?, '', 'e7e5', 0, 1, 'calculation', NULL, 1, 0, 0, 0, 'saved')",
        (b.epd(), b.fen()),
    )
    c.execute(
        "INSERT INTO drills(epd, fen, played, best, loss, ply, kind, game_id, times_seen, box, due_at, created_at, source)"
        " VALUES ('x', 'x', 'a2a3', 'a2a4', 0.2, 1, 'calculation', 'old-game', 1, 0, 0, 0, 'game')"
    )
    c.commit()
    active = db.active_drills()
    assert [r["source"] for r in db.rows(f"SELECT source FROM drills WHERE {active}")] == ["saved"]
    db.set_settings({"drill_backlog": "all"})
    assert len(db.rows(f"SELECT id FROM drills WHERE {db.active_drills()}")) == 2


def test_teacher_tool_start_and_diagrams(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import json

    from coach import db, teacher
    from coach.teacher_check import move_checks, verify

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    db._local.__dict__.clear()
    db.init()
    moves = ["e2e4", "e7e5", "g1f3", "b8c6"]
    b = chess.Board()
    for u in moves:
        b.push_uci(u)
    ctx = teacher.ContextIn(fen=b.fen(), moves=moves, kind="game", user_color="w")
    db.connect().execute(
        "INSERT INTO teacher_chats(id, title, epd, fen, context, known, model, created_at, updated_at) VALUES ('c1', 't', ?, ?, ?, '[]', 'm', 0, 0)",
        (b.epd(), b.fen(), ctx.model_dump_json()),
    )
    db.connect().commit()
    chat = db.one("SELECT fen, known, context FROM teacher_chats WHERE id = 'c1'")
    assert chat is not None
    # back=2: the position before 2.Nf3, so 2.Bc4 is legal from there but not from the current board.
    start = teacher._tool_start(chat, teacher.ToolIn(chat="c1", back=2))
    assert start.fullmove_number == 2 and start.turn == chess.WHITE and start.piece_at(chess.G1)
    assert teacher._tool_start(chat, teacher.ToolIn(chat="c1", fen=chess.STARTING_FEN)).fen() == chess.STARTING_FEN
    known: set[str] = set()
    text = teacher.show_board("c1", start, ["Bc4", "Nc6", "Qh5"], "Early queen", known)
    assert "[diagram 1]" in text
    d = teacher._diagrams.pop("c1")[0]
    assert d["sans"] == ["Bc4", "Nc6", "Qh5"] and d["ucis"][0] == "f1c4" and len(d["fens"]) == 4 and d["caption"] == "Early queen"
    assert "Illegal" in teacher.show_board("c1", start, ["Bb7"], "", known)
    # Checked moves carry their line, so the panel can replay it.
    lines = verify("After 3.Bb5 a6 4.Ba4 Black keeps the pin.", b, [], [], None)
    checks = {c["san"]: c for c in move_checks(lines, b)}
    assert checks["Ba4"]["line"]["sans"] == ["Bb5", "a6", "Ba4"] and checks["Ba4"]["i"] == 3
    json.dumps(checks)  # stored as JSON


def test_today_session_marks_source_and_focus_history(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from coach import db, training

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "home.db")
    monkeypatch.setattr(db._local, "conn", None, raising=False)
    db.init()
    empty = training.today()
    assert empty["session_items"] == [] and empty["focus_recent"] == [] and empty["preview"] is None
    conn = db.connect()
    conn.executemany(
        "INSERT INTO games(id, platform, played_at, white, black, user_color, user_score, moves, ply_count, analysed, bot) "
        "VALUES (?, 'local', ?, 'You', ?, 'w', 0, 'e2e4', 1, 1, ?)",
        [("g1", 100, "Psyduk (bot)", "psyduk"), ("g2", 200, "someone", None)],
    )
    conn.executemany(
        "INSERT INTO moves(game_id, ply, epd, uci, san, by_user, class, motif) VALUES (?, ?, ?, 'e2e4', 'e4', 1, ?, ?)",
        [("g1", 4, "a", "blunder", "hung_piece"), ("g2", 9, "b", "inaccuracy", None)],
    )
    conn.executemany(
        "INSERT INTO drills(epd, fen, played, best, loss, ply, kind, game_id, due_at, created_at, source, times_seen) "
        "VALUES (?, ?, 'e2e4', 'd2d4', ?, ?, 'pattern', ?, 0, 0, ?, 2)",
        [
            ("a", chess.STARTING_FEN.rsplit(" ", 1)[0] + " 3", 0.4, 4, "g1", "game"),
            ("b", chess.STARTING_FEN, 0.1, 9, "g2", "game"),
            ("c", chess.STARTING_FEN, 0.0, 2, None, "line"),
        ],
    )
    conn.commit()

    result = training.today()

    marks = {item["class"] for item in result["session_items"]}
    assert marks == {"blunder", "inaccuracy", None}
    assert len(result["session_items"]) == len(result["session"]) == 3
    line = next(item for item in result["session_items"] if item["source"] == "line")
    assert line["class"] is None
    assert result["preview"]["game"] is None and result["preview"]["move_no"] is None  # a saved line comes first
    blunder = next(item["id"] for item in result["session_items"] if item["class"] == "blunder")
    source = training._preview(blunder)
    assert source is not None and source["game"]["id"] == "g1" and source["game"]["bot"] == "psyduk"
    card = source["game"]["bot_card"]
    assert card["name"] == "Psyduk" and card["rating"] and card["portrait_url"].endswith("psyduk.svg")
    other = training._game_brief("g2")
    assert "persona" not in card and other is not None and "bot_card" not in other
    assert source["move_no"] == 3  # ply 4 is White's third move
    assert result["focus"]["motif"] == "hung_piece"
    assert [(g["id"], g["hit"]) for g in result["focus_recent"]] == [("g1", True), ("g2", False)]
