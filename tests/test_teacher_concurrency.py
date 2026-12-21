"""One answer per chat, a strict daily cap, and the full Stockfish check on corrected answers."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from coach import db, teacher


@pytest.fixture(autouse=True)
def fresh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(db._local, "conn", None, raising=False)
    db.init()
    teacher._reserved.clear()
    yield
    teacher._reserved.clear()


def _answers_today(n: int) -> None:
    c = db.connect()
    c.execute(
        "INSERT INTO teacher_chats(id, title, epd, fen, model, created_at, updated_at) VALUES ('old', 't', '', '', 'm', 0, 0)"
    )
    for _ in range(n):
        c.execute(
            "INSERT INTO teacher_messages(chat_id, role, content, fen, model, created_at) VALUES ('old', 'assistant', 'a', '', 'm', ?)",
            (int(time.time()),),
        )
    c.commit()


def test_same_chat_is_reserved_once_under_concurrency() -> None:
    results: list[str] = []
    barrier = threading.Barrier(8)

    def go() -> None:
        barrier.wait()
        try:
            teacher._reserve("c1")
            results.append("ok")
        except HTTPException as e:
            results.append(str(e.status_code))

    threads = [threading.Thread(target=go) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["409"] * 7 + ["ok"]


def test_reservation_released_when_stream_ends_fails_or_closes() -> None:
    def ok() -> Iterator[str]:
        yield "a"

    def boom() -> Iterator[str]:
        yield "a"
        raise RuntimeError("pi died")

    teacher._reserve("c1")
    assert list(teacher._reserved_stream("c1", ok())) == ["a"]
    assert "c1" not in teacher._reserved

    teacher._reserve("c1")
    with pytest.raises(RuntimeError):
        list(teacher._reserved_stream("c1", boom()))
    assert "c1" not in teacher._reserved

    teacher._reserve("c1")
    s = teacher._reserved_stream("c1", ok())
    next(s)
    s.close()  # the client went away mid-answer
    assert "c1" not in teacher._reserved
    teacher._reserve("c1")  # and the chat can be used again


def test_never_started_stream_is_released_by_background_task_or_expiry(monkeypatch: pytest.MonkeyPatch) -> None:
    teacher._reserve("c1")
    teacher._release("c1")  # what the response's background task does
    teacher._reserve("c1")
    teacher._reserved["c1"] = time.time() - 3 * teacher.TIMEOUT  # a stream nobody ever consumed
    teacher._reserve("c1")


def test_daily_cap_counts_answers_in_flight() -> None:
    db.set_settings({"teacher_daily_cap": "2"})
    _answers_today(1)
    teacher._reserve("a")
    with pytest.raises(HTTPException) as e:
        teacher._reserve("b")
    assert e.value.status_code == 429
    teacher._release("a")
    teacher._reserve("b")


def test_bad_stored_cap_does_not_break_the_teacher() -> None:
    db.connect().execute("UPDATE settings SET value = 'lots' WHERE key = 'teacher_daily_cap'")
    db.connect().commit()
    assert teacher._over_daily_cap() is None


def _run_answer(monkeypatch: pytest.MonkeyPatch, second_pass_serious: bool) -> tuple[dict, list[dict]]:
    calls: list[dict] = []

    def fake_pi(cid: str, model: str, prompt: str):  # noqa: ANN202
        yield teacher._sse({"t": "delta", "text": "x"})
        return ["answer"], 0.0, None

    def fake_check(text: str, ctx: object, known: set[str], evaluate: bool = True) -> tuple[list, list]:
        calls.append({"evaluate": evaluate})
        serious = len(calls) == 1 or second_pass_serious
        line = SimpleNamespace(serious=serious, status="illegal" if serious else "ok")
        return [line], []

    monkeypatch.setattr(teacher, "_pi", fake_pi)
    monkeypatch.setattr(teacher, "check_answer", fake_check)
    monkeypatch.setattr(teacher, "correction_prompt", lambda lines: "fix it")
    c = db.connect()
    fen = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
    c.execute(
        "INSERT INTO teacher_chats(id, title, epd, fen, model, created_at, updated_at) VALUES ('c1', 't', '', ?, 'm', 0, 0)",
        (fen,),
    )
    c.commit()
    chat = db.required("SELECT * FROM teacher_chats WHERE id = 'c1'")
    ctx = teacher.ContextIn(fen=fen)
    events = [json.loads(e[6:]) for e in teacher._answer(chat, "why?", "p/m", ctx, ctx.model_dump_json(), False, True)]
    return events[-1], calls


def test_corrected_answer_gets_the_full_check_and_flags_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    done, calls = _run_answer(monkeypatch, second_pass_serious=True)
    assert [c["evaluate"] for c in calls] == [True, True]
    assert done["revised"] and done["unverified"] and done["failed"] == 1


def test_clean_correction_is_not_flagged(monkeypatch: pytest.MonkeyPatch) -> None:
    done, calls = _run_answer(monkeypatch, second_pass_serious=False)
    assert [c["evaluate"] for c in calls] == [True, True]
    assert done["revised"] and not done["unverified"]
