from pathlib import Path
from unittest.mock import Mock

import chess
import chess.engine
import pytest
from fastapi import HTTPException

from coach import activity, db, teacher, training


@pytest.fixture(autouse=True)
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "coach.db")
    monkeypatch.setattr(db._local, "conn", None, raising=False)
    db.init()


@pytest.mark.parametrize("motif, expected", [("missed_fork", training.MOTIFS["missed_fork"][0]), ("unknown", None), (None, None)])
def test_home_shows_puzzle_session_theme(motif: str | None, expected: str | None) -> None:
    training.log_event("puzzle", None, True, {"motif": motif})

    feed = activity.home()["feed"]

    assert feed[0]["kind"] == "puzzles"
    assert feed[0]["motif"] == expected


def test_variations_include_other_white_openings_and_move_explanations() -> None:
    catalog = training.lesson("italian")["variations"]

    french = next(line for line in catalog if line["moves"][:2] == ["e2e4", "e7e6"])
    italian = [line for line in catalog if line["notation"][:5] == "e4 e5 Nf3 Nc6 Bc4".split()]

    assert french["lesson"] == "e4-others" and "d5" in french["notes"][1]
    assert {line["notation"][5] for line in italian} == {"Bc5", "Nf6"}
    assert all(line["notes"][5] for line in italian)
    assert all((training.get_lesson(line["lesson"]) or {})["side"] == "w" for line in catalog)


def test_lesson_score_handles_checkmate_without_engine() -> None:
    board = chess.Board()
    for san in ("f3", "e5", "g4", "Qh4#"):
        board.push_san(san)

    score = training.lesson_score(training.FenOnly(fen=board.fen()))

    assert score == {"score": "0-1", "white": 0.0}


def test_lesson_score_retries_shallow_search_then_reuses_persisted_analysis(monkeypatch: pytest.MonkeyPatch) -> None:
    from coach import app

    board = chess.Board()
    engine = Mock()
    engine.analyse.side_effect = [
        {"score": chess.engine.PovScore(chess.engine.Cp(cp), chess.WHITE), "depth": depth, "pv": [board.parse_san("e4")]}
        for depth, cp in [(9, 20), (12, 35)]
    ]
    monkeypatch.setattr(app._interactive, "_engine", lambda: engine)
    body = training.FenOnly(fen=board.fen())

    training.lesson_score(body)
    assert db.required("SELECT sf_depth FROM positions")["sf_depth"] == 9
    assert board.epd() not in training.opening_nodes("italian")["scores"]

    first = training.lesson_score(body)
    second = training.lesson_score(body)
    lesson = training.opening_nodes("italian")

    assert engine.analyse.call_count == 2
    assert first == second == lesson["scores"][board.epd()]
    assert first["score"] == "+0.35"
    assert db.required("SELECT sf_best FROM positions")["sf_best"] == "e2e4"


def test_repeated_shallow_search_backs_off_until_expiry(monkeypatch: pytest.MonkeyPatch) -> None:
    from coach import analysis, app

    analyser = analysis.Analyser(app.service.pawn)
    engine = Mock()
    engine.analyse.return_value = {"score": chess.engine.PovScore(chess.engine.Cp(20), chess.WHITE), "depth": 9}
    monkeypatch.setattr(analyser, "_engine", lambda: engine)
    clock = Mock()
    clock.monotonic.return_value = 100
    monkeypatch.setattr(analysis, "time", clock)
    board = chess.Board()

    for _ in range(4):
        analyser.eval_positions([board], 12, seconds=0.6)

    assert engine.analyse.call_count == 2
    assert db.required("SELECT sf_depth FROM positions")["sf_depth"] == 9
    clock.monotonic.return_value = 161
    analyser.eval_positions([board], 12, seconds=0.6)
    assert engine.analyse.call_count == 3


def test_shallow_search_cannot_overwrite_deeper_concurrent_result(monkeypatch: pytest.MonkeyPatch) -> None:
    from coach import app

    board = chess.Board()

    def finish_background_search(position: chess.Board, limit: chess.engine.Limit) -> chess.engine.InfoDict:
        db.connect().execute("INSERT INTO positions(epd, sf_mate, sf_depth) VALUES (?, -3, 18)", (position.epd(),))
        return {"score": chess.engine.PovScore(chess.engine.Cp(20), chess.WHITE), "depth": 9}

    engine = Mock()
    engine.analyse.side_effect = finish_background_search
    monkeypatch.setattr(app._interactive, "_engine", lambda: engine)

    result = training.lesson_score(training.FenOnly(fen=board.fen()))

    assert result == {"score": "-3M", "white": 0.0}
    assert db.required("SELECT sf_depth FROM positions")["sf_depth"] == 18


def test_opening_graph_refreshes_game_counts_with_bounded_queries() -> None:
    board = chess.Board()
    board.push_san("e4")
    before = training.opening_nodes("italian")
    conn = db.connect()
    conn.execute("INSERT INTO games(id, platform, played_at, user_color, moves, ply_count) VALUES ('g', 'pgn', 0, 'w', 'e2e4 e7e5', 2)")
    conn.execute("INSERT INTO moves(game_id, ply, epd, uci, san, by_user) VALUES ('g', 1, ?, 'e7e5', 'e5', 0)", (board.epd(),))
    statements: list[str] = []

    conn.set_trace_callback(statements.append)
    try:
        after = training.opening_nodes("italian")
    finally:
        conn.set_trace_callback(None)

    assert len(statements) < 10
    assert before["nodes"][board.epd()]["history"] == []
    assert after["nodes"][board.epd()]["history"] == [{"uci": "e7e5", "san": "e5", "games": 1}]
    board.push_san("e5")
    assert after["nodes"][board.epd()]["games"] == 1


def test_saved_line_summary_keeps_due_state_live() -> None:
    training.create_line(training.LineIn(name="Italian", side="w", moves="e2e4 e7e5 g1f3".split()))
    before = training.get_lines()[0]

    db.connect().execute("UPDATE drills SET suspended = 1")
    after = training.get_lines()[0]

    assert before["san"] == after["san"] == ["e4", "e5", "Nf3"]
    assert before["positions"] == after["positions"] == 2
    assert before["due"] == 1 and after["due"] == 0


def test_personal_paths_share_decisions_without_changing_drills() -> None:
    first = training.OpeningPath(moves="e2e4 e7e5 g1f3 b8c6 f1c4 d7d6 d2d3".split(), prefer=True)
    second = training.OpeningPath(moves="e2e4 e7e5 f1c4 b8c6 g1f3 d7d6 b1c3".split())
    board = chess.Board()
    for move in first.moves[:-1]:
        board.push_uci(move)

    training.save_opening("italian", first)
    data = training.save_opening("italian", second)
    node = data["nodes"][board.epd()]
    answer = training.opening_answer("italian", training.MoveIn(fen=board.fen(), uci="b1c3"))
    remaining = training.remove_opening("italian", second)

    assert {"d2d3", "b1c3"} <= node["choices"].keys()
    assert node["review"]["attempts"] == 0
    assert answer["correct"] and answer["review"]["preferred"] == "d2d3"
    assert remaining["nodes"][board.epd()]["review"]["streak"] == 1
    assert not db.rows("SELECT * FROM drills")


@pytest.mark.parametrize("moves", [[], ["e2e4", "e7e5"], ["e2e4", "e7e5", "e4e6"]])
def test_invalid_or_unanswered_branch_is_not_saved(moves: list[str]) -> None:
    with pytest.raises(HTTPException):
        training.save_opening("italian", training.OpeningPath(moves=moves))
    assert not db.rows("SELECT * FROM opening_paths")


def test_black_lesson_rejects_unrelated_start_even_with_legacy_branch() -> None:
    lesson = "e5-vs-e4"
    db.connect().execute("INSERT INTO opening_paths VALUES (?, ?)", (lesson, "g1f3 a7a6"))

    with pytest.raises(HTTPException) as error:
        training.save_opening(lesson, training.OpeningPath(moves=["g1f3", "b7b6"], prefer=True))

    assert error.value.status_code == 400
    assert not db.rows("SELECT * FROM opening_reviews")
    training.save_opening(lesson, training.OpeningPath(moves=["e2e4", "a7a6"]))
    assert db.one("SELECT 1 FROM opening_paths WHERE moves = 'e2e4 a7a6'")


def test_sound_alternative_does_not_replace_book(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(training, "check_move", lambda body: {"loss": 0.02, "reply": None})
    move = training.MoveIn(fen=chess.STARTING_FEN, uci="d2d4")

    result = training.opening_answer("italian", move)

    assert result["grade"] == "Sound alternative"
    assert result["review"]["streak"] == 1
    assert not db.rows("SELECT * FROM opening_paths")


def test_review_selects_three_biggest_losses_in_game_order() -> None:
    board = chess.Board()
    moves = "e2e4 e7e5 g1f3 b8c6 f1c4 g8f6 d2d3"
    conn = db.connect()
    conn.execute(
        "INSERT INTO games(id, platform, played_at, user_color, moves, ply_count, analysed) VALUES ('g', 'pgn', 0, 'w', ?, 7, 1)",
        (moves,),
    )
    for ply, uci in enumerate(moves.split()):
        move = board.parse_uci(uci)
        best = next(candidate for candidate in board.legal_moves if candidate != move)
        conn.execute("INSERT INTO positions(epd, sf_best) VALUES (?, ?)", (board.epd(), best.uci()))
        conn.execute(
            "INSERT INTO moves(game_id, ply, epd, uci, san, by_user, class, loss) VALUES ('g', ?, ?, ?, ?, ?, 'mistake', ?)",
            (ply, board.epd(), uci, board.san(move), board.turn, [0.2, 0.9, 0.1, 0.9, 0.4, 0.9, 0.3][ply]),
        )
        board.push(move)
    conn.commit()
    before = conn.total_changes

    moments = training.guided_review("g")["moments"]

    assert [moment["number"] for moment in moments] == [1, 3, 4]
    assert len(moments[0]["played"]) == 2
    for moment in moments:
        for key in ("played", "better"):
            position = chess.Board(moment["fen"])
            for step in moment[key]:
                position.push_uci(step["uci"])
                assert position.fen() == step["fen"]
    assert conn.total_changes == before


def test_review_unknown_game() -> None:
    with pytest.raises(HTTPException) as error:
        training.guided_review("missing")
    assert error.value.status_code == 404


def test_teacher_profile_requires_consent_and_separate_question_opt_in() -> None:
    conn = db.connect()
    conn.execute(
        "INSERT INTO teacher_chats(id, title, epd, fen, model, created_at, updated_at) VALUES ('chat','title',?,?, 'model',0,0)",
        (chess.Board().epd(), chess.STARTING_FEN),
    )
    conn.executemany(
        "INSERT INTO teacher_messages(chat_id, role, content, created_at) VALUES ('chat', ?, ?, 0)",
        [("user", f"question {index}") for index in range(5)] + [("assistant", "private answer")],
    )
    db.set_settings({"teacher_notes": "Practise forks"})
    assert teacher._memory_prompt() == ""
    db.set_settings({"teacher_memory": "on"})
    assert "Practise forks" in teacher._memory_prompt()
    assert "question 4" not in teacher._memory_prompt()

    db.set_settings({"teacher_questions": "on"})
    prompt = teacher._memory_prompt()

    assert "question 4" in prompt and "question 0" not in prompt
    assert "private answer" not in prompt
    db.set_settings({"teacher_memory": "off"})
    assert teacher._memory_prompt() == ""


def test_tree_combines_saved_line_and_opponent_history() -> None:
    line = training.LineIn(name="Italian", side="w", moves="e2e4 e7e5 g1f3 b8c6 f1c4".split())
    line_id = training.create_line(line)
    training.line_result(line_id, training.LineResult(mistakes=0))
    conn = db.connect()
    conn.execute("INSERT INTO games(id, platform, played_at, user_color, moves, ply_count) VALUES ('g', 'pgn', 0, 'w', 'e2e4 c7c5', 2)")
    board = chess.Board()
    board.push_san("e4")
    conn.execute(
        "INSERT INTO moves(game_id, ply, epd, uci, san, by_user) VALUES ('g', 1, ?, 'c7c5', 'c5', 0)", (board.epd(),)
    )

    node = training.branches("w", "e2e4", saved_only=True)
    options = {item["san"]: item for item in node["options"]}

    assert node["turn"] == "b"
    assert options["e5"]["perfect"] == options["e5"]["runs"] == 1
    assert options["c5"]["games"] == 1 and "branches" not in options["c5"]
    assert training.branches("w", "e2e4 c7c5", saved_only=True)["turn"] == "w"
    assert training.branches("b", saved_only=True)["saved_count"] == 0


@pytest.mark.parametrize("path", ["e2e5", "0000", "e2e4 e2e4"])
def test_tree_rejects_illegal_paths(path: str) -> None:
    with pytest.raises(HTTPException) as error:
        training.branches("b", path)
    assert error.value.status_code == 400
