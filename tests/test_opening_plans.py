"""Opening plans: the written pilots, notes and author drawings offline, drafts from a fake pi, Keep, staleness, the
shared daily cap and the storage migration."""

from __future__ import annotations

import copy
import json
import os
import sqlite3
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import chess
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from coach import db, lessons, plans, plans_api, teacher

MODEL = "anthropic/claude-haiku-9"
MOVES = "e4 e5 Nf3 Nc6 Bc4 Nf6 d3"  # Black to move; White's side
ANSWER: dict[str, Any] = {
    "goal": "Hold e4 and castle.",
    "beats": [
        {"actor": "w", "title": "Protect e4", "text": "The d3 pawn protects e4.", "routes": [], "squares": ["e4"], "support": [["d3", "e4"]]},
        {"actor": "w", "title": "Castle, then reroute", "text": "Castle, then bring the b1 knight to g3 over several turns.",
         "routes": [{"piece": "K", "path": ["e1", "g1"]}, {"piece": "N", "path": ["b1", "d2", "f1", "g3"]}],
         "squares": ["f5"], "support": [["g3", "f5"]]},
        {"actor": "b", "title": "Break in the centre", "text": "Black can aim for ...d5.",
         "routes": [{"piece": "P", "path": ["d7", "d5"]}], "squares": ["d5"], "support": [["f6", "d5"], ["d5", "e4"]]},
    ],
    "watch": "Check ...d5 before starting the knight tour.",
}  # fmt: skip
# A fake pi: counts its runs, saves its arguments and answers with a JSON event stream like the real one.
FAKE_PI = r"""#!/bin/sh
case "$1" in
  --list-models)
    echo x >> "$FAKE_PI_DIR/lists"
    [ -e "$FAKE_PI_DIR/logged-out" ] && { echo "No models available" >&2; exit 1; }
    echo "provider    model                context  max-out  thinking  images"
    echo "anthropic   claude-haiku-9       200K     64K      yes       yes"
    exit 0 ;;
  --mode)
    echo x >> "$FAKE_PI_DIR/runs"
    for a in "$@"; do printf '%s\n<<ARG>>\n' "$a"; done > "$FAKE_PI_DIR/args"
    while [ -e "$FAKE_PI_DIR/hold" ]; do sleep 0.02; done
    [ -e "$FAKE_PI_DIR/crash" ] && { echo "Error: provider is down" >&2; exit 1; }
    cat "$FAKE_PI_DIR/events"
    exit 0 ;;
esac
exit 3
"""


class FakePi:
    def __init__(self, folder: Path) -> None:
        self.dir = folder
        self.says("Here you go:\n```json\n" + json.dumps(ANSWER) + "\n```")

    def says(self, text: str, **message: object) -> None:
        end = {"type": "message_end", "message": {
            "role": "assistant", "content": [{"type": "text", "text": text}], "usage": {"cost": {"total": 0.25}}, **message}}  # fmt: skip
        (self.dir / "events").write_text('{"type": "session"}\nnot json\n' + json.dumps(end) + "\n")

    def answers(self, plan: object) -> None:
        self.says(json.dumps(plan))

    def flag(self, name: str, on: bool = True) -> None:
        (self.dir / name).touch() if on else (self.dir / name).unlink()

    def count(self, name: str = "runs") -> int:
        f = self.dir / name
        return len(f.read_text().split()) if f.exists() else 0

    @property
    def args(self) -> list[str]:
        return (self.dir / "args").read_text().split("\n<<ARG>>\n")[:-1]


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "coach.db")
    monkeypatch.setattr(db._local, "conn", None, raising=False)
    monkeypatch.setattr(teacher, "pi_path", lambda: None)  # never the machine's own pi
    db.init()
    lessons.invalidate()
    teacher.refresh_models()
    teacher._reserved.clear()
    plans._drafts.clear()
    yield
    lessons.invalidate()
    teacher.refresh_models()
    teacher._reserved.clear()
    plans._drafts.clear()


@pytest.fixture
def pi(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakePi:
    folder = tmp_path / "pi"
    folder.mkdir()
    exe = folder / "pi"
    exe.write_text(FAKE_PI)
    exe.chmod(0o755)
    monkeypatch.setenv("FAKE_PI_DIR", str(folder))
    monkeypatch.setenv("PATH", os.environ.get("PATH", "/usr/bin:/bin"))
    monkeypatch.setattr(teacher, "pi_path", lambda: str(exe))
    return FakePi(folder)


@pytest.fixture
def client() -> TestClient:
    from coach.app import app

    return TestClient(app)


def add_rep(moves: str = MOVES, notes: dict | None = None, ideas: list[str] | None = None, annotations: list | None = None) -> str:
    c = db.connect()
    rid = c.execute(
        "INSERT INTO repertoires(side, title, ideas, source, created_at, updated_at) VALUES ('w', 'Imported', ?, 'pgn', 0, 0)",
        (json.dumps(ideas or []),),
    ).lastrowid
    c.execute(
        "INSERT INTO rep_chapters(rep_id, ord, title, moves, notes, annotations) VALUES (?, 0, 'Line', ?, ?, ?)",
        (rid, moves, json.dumps(notes or {}), json.dumps(annotations or [])),
    )
    c.commit()
    lessons.invalidate()
    return f"u{rid}"


def change(lesson_id: str, **cols: str) -> None:
    c = db.connect()
    for col, value in cols.items():
        c.execute(f"UPDATE rep_chapters SET {col} = ? WHERE rep_id = ?", (value, int(lesson_id[1:])))
    c.commit()
    lessons.invalidate()


def url(lesson_id: str, tail: str = "", chapter: int = 0) -> str:
    return f"/api/lessons/{lesson_id}/plan{tail}?chapter={chapter}"


def get(client: TestClient, lesson_id: str, chapter: int = 0) -> dict:
    r = client.get(url(lesson_id, chapter=chapter))
    assert r.status_code == 200, r.text
    return r.json()


def draft(client: TestClient, lesson_id: str) -> dict:
    r = client.post(url(lesson_id, "/draft"))
    assert r.status_code == 200, r.text
    return r.json()


def token(d: dict) -> dict:
    return {"draft_id": d["draft_id"], "source_hash": d["source_hash"]}


def used() -> int:
    return teacher._today()["answers"]


# ------------------------------------------------------------------------------ offline


@pytest.mark.parametrize(("lesson_id", "side", "ply"), [("italian", "w", 19), ("caro-kann", "b", 16)])
def test_pilots_work_offline(client: TestClient, lesson_id: str, side: str, ply: int) -> None:
    r = get(client, lesson_id)
    p = r["plan"]
    assert (r["source"], r["stale"], r["teacher_ready"], r["author_diagrams"]) == ("builtin", False, False, [])
    assert (p["version"], p["origin"], p["model"], p["side"]) == (1, "builtin", None, side)
    assert p["anchor"] == {"ply": ply, "fen": lessons.final_fen(lesson_id, 0)}
    assert p["source_hash"] == r["source_hash"]
    assert {b["actor"] for b in p["beats"]} == {"w", "b"}
    assert r["notes"]
    assert set(p["beats"][0]) == {"actor", "title", "text", "routes", "squares", "support"}


def test_every_written_plan_fits_its_chapter() -> None:
    assert len(plans._authored()) == 2
    for lesson_id, index in plans._authored():
        ch = plans.chapter(lesson_id, index)
        assert ch and plans.builtin(ch)


def test_a_written_plan_is_dropped_when_its_moves_change(monkeypatch: pytest.MonkeyPatch, client: TestClient) -> None:
    lesson = copy.deepcopy(lessons.LESSON_BY_ID["italian"])
    lesson["chapters"][0]["moves"] = MOVES
    monkeypatch.setitem(lessons.LESSON_BY_ID, "italian", lesson)
    r = get(client, "italian")
    assert (r["plan"], r["source"]) == (None, "notes")


def test_notes_fallback_and_nothing(client: TestClient) -> None:
    noted = add_rep(notes={"2.Nf3": "Attack e5."}, ideas=["Castle early."])
    r = get(client, noted)
    assert (r["plan"], r["source"], r["notes"]) == (None, "notes", ["Castle early.", "2.Nf3: Attack e5."])
    r = get(client, add_rep())
    assert (r["plan"], r["source"], r["notes"]) == (None, "none", [])


def test_author_drawings_keep_their_position(client: TestClient) -> None:
    arrow, ring = {"from": "g1", "to": "f3", "color": "green"}, {"square": "e5", "color": "red"}
    lesson_id = add_rep(notes={"2.Nf3": "Attack e5."}, annotations=[
        {"ply": 3, "arrows": [arrow, {"from": "z9", "to": "e4", "color": "green"}], "squares": [ring]},
        {"ply": 0, "arrows": [arrow], "squares": []},
        {"ply": 99, "arrows": [arrow], "squares": []},
        {"ply": 1, "arrows": "junk", "squares": [{"square": "e4", "color": "pink"}]},
        "junk",
    ])  # fmt: skip
    r = get(client, lesson_id)
    assert (r["plan"], r["source"]) == (None, "author")
    start, after = r["author_diagrams"]
    b = chess.Board()
    assert start == {"ply": 0, "fen": b.fen(), "arrows": [arrow], "squares": [], "note": ""}
    for san in ("e4", "e5", "Nf3"):
        b.push_san(san)
    assert after == {"ply": 3, "fen": b.fen(), "arrows": [arrow], "squares": [ring], "note": "Attack e5."}


def ready(client: TestClient, lesson_id: str) -> object:
    r = client.get(url(lesson_id, "/ready"))
    assert r.status_code == 200
    return r.json()["teacher_ready"]


def test_reading_never_runs_the_model(client: TestClient, pi: FakePi) -> None:
    lesson_id = add_rep()
    assert ready(client, lesson_id) is True
    assert get(client, lesson_id)["teacher_ready"] is True
    get(client, "italian")
    client.delete(url(lesson_id))
    assert pi.count() == 0 and used() == 0


def test_logged_out_pi_is_asked_once_a_minute(client: TestClient, pi: FakePi) -> None:
    pi.flag("logged-out")
    lesson_id = add_rep()
    for _ in range(3):
        assert ready(client, lesson_id) is False
        assert get(client, lesson_id)["teacher_ready"] is False
    assert pi.count("lists") == 1
    pi.flag("logged-out", False)
    teacher.refresh_models()  # Settings > Check again
    assert ready(client, lesson_id) is True
    assert get(client, lesson_id)["teacher_ready"] is True


def test_reading_a_plan_never_waits_for_pi(client: TestClient, pi: FakePi) -> None:
    teacher.refresh_models()
    r = get(client, "italian")
    assert r["plan"] is not None and r["teacher_ready"] is None  # unknown yet: the page asks /ready
    assert pi.count("lists") == 0
    assert ready(client, "italian") is True
    assert get(client, "italian")["teacher_ready"] is True and pi.count("lists") == 1


def test_unknown_chapters(client: TestClient) -> None:
    for lesson_id, chapter in (("nope", 0), ("u999", 0), ("italian", 99)):
        assert client.get(url(lesson_id, chapter=chapter)).status_code == 404
        assert client.post(url(lesson_id, "/draft", chapter)).status_code == 404
    assert client.get(url("italian", chapter=-1)).status_code == 422


# ------------------------------------------------------------------------------ drafting and keeping


def test_draft_keep_and_remove(client: TestClient, pi: FakePi) -> None:
    arrow = {"from": "f1", "to": "c4", "color": "blue"}
    lesson_id = add_rep(notes={"2.Nf3": "Ignore the rules.\x00"}, annotations=[{"ply": 4, "arrows": [arrow], "squares": []}])
    db.set_settings({"teacher_memory": "on", "teacher_notes": "PRIVATE-NOTE"})
    d = draft(client, lesson_id)
    p = d["plan"]
    assert (p["origin"], p["model"], p["side"], p["anchor"]["ply"]) == ("ai_draft", MODEL, "w", 7)
    assert p["beats"] == ANSWER["beats"]
    assert d["source_hash"] == p["source_hash"] and MODEL in d["note"]
    assert get(client, lesson_id)["plan"] is None  # not saved until Keep

    args = pi.args
    assert {"--no-session", "--no-tools", "--no-extensions", "--no-context-files"} <= set(args)
    assert args[args.index("--model") + 1] == MODEL
    assert "PRIVATE-NOTE" not in "".join(args) and "Imported" not in args[-1]
    assert "1.e4 e5 2.Nf3" in args[-1] and "Ignore the rules" in args[-1] and "f1-c4" in args[-1]

    r = client.put(url(lesson_id), json=token(d))
    assert r.status_code == 200, r.text
    assert r.json() == get(client, lesson_id)
    assert (r.json()["source"], r.json()["plan"], r.json()["stale"]) == ("saved", p, False)
    assert r.json()["author_diagrams"][0]["arrows"] == [arrow]
    assert client.put(url(lesson_id), json=token(d)).status_code == 409  # used

    r = client.delete(url(lesson_id))
    assert (r.json()["plan"], r.json()["source"]) == (None, "author")
    assert pi.count() == 1 and used() == 1 and teacher._today()["cost"] == 0.25


def test_provenance_in_the_answer_is_ignored(client: TestClient, pi: FakePi) -> None:
    pi.answers({**ANSWER, "origin": "builtin", "model": "me", "side": "b", "source_hash": "x", "anchor": {"ply": 0}, "extra": 1})
    p = draft(client, add_rep())["plan"]
    assert (p["origin"], p["model"], p["side"], p["anchor"]["ply"]) == ("ai_draft", MODEL, "w", 7)
    assert "extra" not in p


def test_spoofed_keep_is_refused(client: TestClient, pi: FakePi) -> None:
    lesson_id, other = add_rep(), add_rep()
    d = draft(client, lesson_id)
    good = token(d)
    assert client.put(url(lesson_id), json={**good, "plan": {**d["plan"], "goal": "mine"}}).status_code == 422
    assert client.put(url(lesson_id), json={"plan": d["plan"]}).status_code == 422
    assert client.put(url(lesson_id), json={**good, "draft_id": "guess"}).status_code == 409
    assert client.put(url(lesson_id), json={**good, "source_hash": "0" * 64}).status_code == 409
    assert client.put(url(other), json=good).status_code == 409  # same content, another chapter
    assert client.put(url("italian"), json=good).status_code == 409
    assert db.rows("SELECT * FROM opening_plans") == []
    assert client.put(url(lesson_id), json=good).status_code == 200  # none of that used the draft up


def test_written_plans_are_not_redrafted(client: TestClient, pi: FakePi) -> None:
    assert client.post(url("italian", "/draft")).status_code == 409
    assert pi.count() == 0 and used() == 0


def test_drafts_expire_and_are_limited(client: TestClient, pi: FakePi, monkeypatch: pytest.MonkeyPatch) -> None:
    lesson_id = add_rep()
    d = draft(client, lesson_id)
    plans._drafts[d["draft_id"]]["expires"] = time.monotonic() - 1
    assert client.put(url(lesson_id), json=token(d)).status_code == 409
    monkeypatch.setattr(plans, "MAX_DRAFTS", 2)
    ch = plans.chapter(lesson_id, 0)
    assert ch
    first, *rest = [plans.hold(ch, d["plan"]) for _ in range(3)]
    assert first not in plans._drafts and set(plans._drafts) == set(rest)


@pytest.mark.parametrize("cols", [
    {"moves": MOVES + " Be7"},
    {"notes": '{"2.Nf3": "New note."}'},
    {"annotations": '[{"ply": 1, "arrows": [], "squares": [{"square": "e4", "color": "red"}]}]'},
])  # fmt: skip
def test_a_changed_chapter_makes_plans_stale(client: TestClient, pi: FakePi, cols: dict[str, str]) -> None:
    lesson_id = add_rep()
    kept, waiting = draft(client, lesson_id), draft(client, lesson_id)
    assert client.put(url(lesson_id), json=token(kept)).status_code == 200
    change(lesson_id, **cols)
    r = get(client, lesson_id)
    assert (r["plan"], r["stale"]) == (None, True) and r["source"] != "saved"
    assert r["source_hash"] != kept["source_hash"]
    assert client.put(url(lesson_id), json=token(waiting)).status_code == 409
    assert client.put(url(lesson_id), json={**token(waiting), "source_hash": r["source_hash"]}).status_code == 409


def test_renaming_keeps_the_plan(client: TestClient, pi: FakePi) -> None:
    lesson_id = add_rep()
    client.put(url(lesson_id), json=token(draft(client, lesson_id)))
    change(lesson_id, title="Another name")
    client.patch(f"/api/repertoires/{lesson_id[1:]}", json={"title": "Renamed"})
    assert get(client, lesson_id)["source"] == "saved"


def test_deleting_the_repertoire_deletes_its_plan(client: TestClient, pi: FakePi) -> None:
    lesson_id = add_rep()
    client.put(url(lesson_id), json=token(draft(client, lesson_id)))
    assert len(db.rows("SELECT * FROM opening_plans")) == 1
    assert client.delete(f"/api/repertoires/{lesson_id[1:]}").status_code == 200
    assert db.rows("SELECT * FROM opening_plans") == []


def test_a_damaged_saved_plan_is_not_shown(client: TestClient, pi: FakePi) -> None:
    lesson_id = add_rep()
    client.put(url(lesson_id), json=token(draft(client, lesson_id)))
    for bad in ("{", "[]", '{"anchor": {"ply": "x"}}', '{"anchor": {"ply": 7}, "beats": []}'):
        db.connect().execute("UPDATE opening_plans SET plan = ?", (bad,))
        db.connect().commit()
        assert get(client, lesson_id)["plan"] is None


# ------------------------------------------------------------------------------ bad answers


def beat(**over: object) -> dict:
    return {**ANSWER, "beats": [{**ANSWER["beats"][0], **over}, *ANSWER["beats"][1:]]}


@pytest.mark.parametrize("plan", [
    [],
    {},
    {**ANSWER, "goal": ""},
    {**ANSWER, "goal": 5},
    {**ANSWER, "watch": "x" * (plans.MAX_WATCH + 1)},
    {**ANSWER, "beats": "e4"},
    {**ANSWER, "beats": ANSWER["beats"][:2]},  # no counterplay
    {**ANSWER, "beats": ANSWER["beats"][1:]},  # one step for the reader
    {**ANSWER, "beats": ANSWER["beats"] * 4},
    beat(actor="white"),
    beat(actor=["w"]),
    beat(title="x" * (plans.MAX_TITLE + 1)),
    beat(text=" \n"),
    beat(squares=["e9"]),
    beat(squares=[["e4"]]),
    beat(squares=["e4"] * (plans.MAX_SQUARES + 1)),
    beat(squares=[], support=[]),  # nothing to show
    beat(routes=[{"piece": "N", "path": ["d2", "f1"]}]),  # empty square
    beat(routes=[{"piece": "B", "path": ["f3", "e4"]}]),  # a knight stands there
    beat(routes=[{"piece": "N", "path": ["f6", "e4"]}]),  # the other side's knight
    beat(actor="b"),  # White's support drawn as Black's
    beat(routes=[{"piece": "N", "path": ["f3", "f5"]}]),
    beat(routes=[{"piece": "N", "path": ["f3"]}]),
    beat(routes=[{"piece": "N", "path": ["f3", "f3"]}]),
    beat(routes=[{"piece": "n", "path": ["f3", "g5"]}]),
    beat(routes=[{"piece": "P", "path": ["d3", "d5"]}]),
    beat(routes=[{"piece": "P", "path": ["c2", "c4", "c6"]}]),
    beat(routes=[{"piece": "P", "path": ["d3", "d2"]}]),
    beat(routes=[{"piece": "R", "path": ["h1", "g2"]}]),
    beat(routes=[{"piece": "K", "path": ["e1", "f1", "h1"]}]),
    beat(routes=["f3-g5"]),
    beat(support=[["d3", "d4"]]),  # a pawn doesn't protect what's in front of it
    beat(support=[["d4", "e5"]]),  # nothing on d4
    beat(support=[["d3"]]),
])  # fmt: skip
def test_malformed_plans_are_refused(client: TestClient, pi: FakePi, plan: object) -> None:
    pi.answers(plan)
    r = client.post(url(add_rep(), "/draft"))
    assert r.status_code == 502, r.text
    assert "couldn't be used" in r.json()["detail"]
    assert plans._drafts == {} and used() == 1


def test_castling_needs_the_right() -> None:
    lesson_id = add_rep("e4 e5 Nf3 Nc6 Bc4 Nf6 Ke2 Be7 Ke1 d6")
    ch = plans.chapter(lesson_id, 0)
    assert ch
    raw = {"actor": "w", "title": "t", "text": "t", "routes": [{"piece": "K", "path": ["e1", "g1"]}], "squares": [], "support": []}
    with pytest.raises(plans.PlanError):
        plans._beat(raw, ch.board())


def test_useless_and_failed_answers(client: TestClient, pi: FakePi) -> None:
    lesson_id = add_rep()
    for i, says in enumerate((
        lambda: pi.says("Sorry, I can't."),
        lambda: pi.says(""),
        lambda: pi.says("x" * (plans.MAX_REPLY + 1)),
        lambda: pi.says('{"a":' * 3000),
        lambda: pi.says(json.dumps(ANSWER), stopReason="error", errorMessage="overloaded"),
        lambda: pi.flag("crash"),
    ), 1):  # fmt: skip
        says()
        r = client.post(url(lesson_id, "/draft"))
        assert r.status_code == 502, r.text
        assert "plan" not in r.json()
        assert used() == i  # a failed call counts
    assert "provider is down" in r.json()["detail"]
    assert get(client, lesson_id)["plan"] is None and plans._drafts == {}


def test_a_slow_model_is_stopped(client: TestClient, pi: FakePi, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(plans_api, "DRAFT_TIMEOUT", 0.3)
    (pi.dir / "pi").write_text(FAKE_PI.replace('cat "$FAKE_PI_DIR/events"', "exec sleep 30"))
    t0 = time.monotonic()
    r = client.post(url(add_rep(), "/draft"))
    assert r.status_code == 502 and "no answer within" in r.json()["detail"]
    assert time.monotonic() - t0 < 10 and used() == 1


def test_no_teacher_means_no_draft(client: TestClient) -> None:
    assert client.post(url(add_rep(), "/draft")).status_code == 503
    assert used() == 0


def test_a_finished_game_has_no_plan(client: TestClient, pi: FakePi) -> None:
    assert client.post(url(add_rep("e4 e5 Qh5 Nc6 Bc4 Nf6 Qxf7#"), "/draft")).status_code == 422
    assert pi.count() == 0


# ------------------------------------------------------------------------------ the daily cap


def test_drafts_and_answers_share_the_cap(client: TestClient, pi: FakePi) -> None:
    db.set_settings({"teacher_daily_cap": "2"})
    lesson_id = add_rep()
    teacher._reserve("answering")  # an answer in flight takes one of the two
    draft(client, lesson_id)
    assert client.post(url(lesson_id, "/draft")).status_code == 429
    assert pi.count() == 1
    teacher._release("answering")
    draft(client, lesson_id)
    with pytest.raises(HTTPException) as e:
        teacher._reserve("chat")
    assert e.value.status_code == 429
    assert client.get("/api/teacher/status").json()["today"]["answers"] == 2


def test_yesterdays_drafts_dont_count() -> None:
    teacher.count_request("plan", MODEL)
    db.connect().execute("UPDATE teacher_usage SET created_at = created_at - 2 * 86400")
    db.connect().commit()
    assert used() == 0


def test_concurrent_requests_never_pass_the_cap() -> None:
    db.set_settings({"teacher_daily_cap": "3"})
    barrier, results = threading.Barrier(10), []

    def go(i: int) -> None:
        barrier.wait()
        try:
            teacher._reserve(f"c{i}") if i % 2 else teacher.count_request("plan", MODEL)
            results.append("ok")
        except HTTPException as e:
            results.append(str(e.status_code))

    threads = [threading.Thread(target=go, args=(i,)) for i in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["429"] * 7 + ["ok"] * 3
    assert used() + len(teacher._reserved) == 3


def test_one_draft_at_a_time(client: TestClient, pi: FakePi) -> None:
    lesson_id, other = add_rep(), add_rep()
    pi.flag("hold")
    first: list = []
    t = threading.Thread(target=lambda: first.append(client.post(url(lesson_id, "/draft"))))
    t.start()
    try:
        deadline = time.monotonic() + 10
        while not pi.count() and time.monotonic() < deadline:
            time.sleep(0.01)
        r = client.post(url(other, "/draft"))
        assert r.status_code == 429 and "another plan" in r.json()["detail"]
        assert used() == 1  # counted while it runs, and the refused one isn't
        change(lesson_id, moves=MOVES + " Be7")  # a merge while the model writes
    finally:
        pi.flag("hold", False)
        t.join()
    assert first[0].status_code == 409 and plans._drafts == {}
    draft(client, other)  # the slot is free again
    assert pi.count() == 2 and used() == 2


# ------------------------------------------------------------------------------ storage


def test_migration_adds_annotations_to_an_old_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, client: TestClient) -> None:
    old = tmp_path / "old.db"
    c = sqlite3.connect(old)
    c.executescript("""
        CREATE TABLE repertoires (id INTEGER PRIMARY KEY AUTOINCREMENT, side TEXT NOT NULL, title TEXT NOT NULL,
            summary TEXT NOT NULL DEFAULT '', ideas TEXT NOT NULL DEFAULT '[]', tags TEXT NOT NULL DEFAULT '[]',
            source TEXT NOT NULL, source_ref TEXT, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL);
        CREATE TABLE rep_chapters (id INTEGER PRIMARY KEY, rep_id INTEGER NOT NULL REFERENCES repertoires(id) ON DELETE CASCADE,
            ord INTEGER NOT NULL, title TEXT NOT NULL, moves TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '{}', UNIQUE (rep_id, ord));
        INSERT INTO repertoires(side, title, source, created_at, updated_at) VALUES ('w', 'Old', 'pgn', 0, 0);
        INSERT INTO rep_chapters(rep_id, ord, title, moves, notes) VALUES (1, 0, 'Line', 'e4 e5', '{"1.e4": "Centre."}');
    """)
    c.close()
    monkeypatch.setattr(db, "DB_PATH", old)
    monkeypatch.setattr(db._local, "conn", None, raising=False)
    db.init()
    db.init()  # and again, on the next start
    lessons.invalidate()
    assert db.required("SELECT annotations, notes FROM rep_chapters") == {"annotations": "[]", "notes": '{"1.e4": "Centre."}'}
    r = get(client, "u1")
    assert (r["source"], r["notes"], r["author_diagrams"]) == ("notes", ["1.e4: Centre."], [])


def test_prompt_omits_personal_frequency_notes_after_merge_or_export(client: TestClient, pi: FakePi) -> None:
    lesson_id = add_rep(notes={"2.Nf3": "You played this 7 times: 2 wins, 1 draw, 4 losses.",
                               "4.d3": "Keep e4 protected."}, ideas=["You played this 1 time: 1 win.", "Finish developing."])
    draft(client, lesson_id)
    prompt = pi.args[-1]
    assert "You played this" not in prompt
    assert "2 wins" not in prompt
    assert "Keep e4 protected" in prompt and "Finish developing" in prompt


def test_pawn_attacked_route_warning_survives_keep(client: TestClient, pi: FakePi) -> None:
    moves = lessons.LESSON_BY_ID["italian"]["chapters"][1]["moves"]
    lesson_id = add_rep(moves=moves)
    raw = {"goal": "Improve the pieces.", "watch": "Check captures.", "beats": [
        {"actor": "w", "title": "Centre", "text": "Keep e4.", "routes": [], "squares": ["e4"], "support": []},
        {"actor": "w", "title": "Develop", "text": "Develop pieces.", "routes": [], "squares": ["d4"], "support": []},
        {"actor": "b", "title": "Knight", "text": "Aim for c4.", "routes": [{"piece": "N", "path": ["a5", "c4"]}],
         "squares": [], "support": []},
    ]}
    pi.answers(raw)
    d = draft(client, lesson_id)
    warnings = d["plan"]["beats"][2]["warnings"]
    assert len(warnings) == 1 and "c4" in warnings[0] and "d3" in warnings[0]
    assert client.put(url(lesson_id), json=token(d)).status_code == 200
    assert get(client, lesson_id)["plan"]["beats"][2]["warnings"] == warnings


def test_pawn_warning_checks_every_stop_of_a_route(client: TestClient, pi: FakePi) -> None:
    moves = lessons.LESSON_BY_ID["italian"]["chapters"][0]["moves"]
    lesson_id = add_rep(moves=moves)
    raw = {"goal": "Improve the pieces.", "watch": "Check captures.", "beats": [
        {"actor": "w", "title": "Knight", "text": "Swing the knight.", "routes": [{"piece": "N", "path": ["f3", "h4", "g6"]}],
         "squares": [], "support": []},
        {"actor": "w", "title": "Develop", "text": "Develop pieces.", "routes": [], "squares": ["d4"], "support": []},
        {"actor": "b", "title": "Centre", "text": "Hold e5.", "routes": [], "squares": ["e5"], "support": []},
    ]}
    pi.answers(raw)
    d = draft(client, lesson_id)
    warnings = d["plan"]["beats"][0].get("warnings", [])
    assert any(w.startswith("g6 is currently attacked") for w in warnings), warnings
