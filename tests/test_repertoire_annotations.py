"""The author's arrows and squares ([%cal], [%csl]) survive import, saving, merging and export at their own position."""

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from coach import db, lessons, repertoire, training
from coach.repertoire import RepertoireError
from coach.repertoire_api import router


@pytest.fixture(autouse=True)
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "coach.db")
    monkeypatch.setattr(db._local, "conn", None, raising=False)
    db.init()
    lessons.invalidate()


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.include_router(training.router)
    app.include_router(router)
    return TestClient(app)


def arrow(a: str, b: str, color: str = "green") -> dict:
    return {"from": a, "to": b, "color": color}


def diagram(ply: int, arrows: list[dict] | None = None, squares: dict[str, str] | None = None) -> dict:
    return {"ply": ply, "arrows": arrows or [], "squares": [{"square": s, "color": c} for s, c in (squares or {}).items()]}


ROOT = diagram(0, [arrow("e2", "e4")], {"d5": "yellow"})
MARKED = """[Event "Marked Italian"]

{ Fight for the centre. [%csl Yd5][%cal Ge2e4] } 1. e4 { Centre. [%csl Gd5,Rf5] } e5 2. Nf3 Nc6
( { [%cal Bd2d4] } 2... d6 { Philidor. [%cal Rc8g4,Yb8d7] } 3. d4 { [%csl Be5] } )
3. Bc4 { Eyes f7. [%cal Gc4f7] [%clk 0:10:00] } Bc5 { [%cal Rc5f2] } *
"""


def marks(p: dict) -> list[list[dict]]:
    return [c["annotations"] for c in p["chapters"]]


def by_moves(p: dict) -> dict[str, list[dict]]:
    return {" ".join(c["moves"]): c["annotations"] for c in p["chapters"]}


def save(client: TestClient, chapters: list[dict], side: str = "w") -> dict:
    r = client.post("/api/repertoires", json={"title": "Mine", "side": side, "chapters": chapters})
    assert r.status_code == 200, r.text
    return r.json()


def stored(lesson_id: str) -> list[list[dict]]:
    lesson = lessons.get_lesson(lesson_id)
    assert lesson
    return [c["annotations"] for c in lesson["chapters"]]


# ------------------------------------------------------------------------------ parsing


def test_marks_stay_on_their_node_for_root_main_line_and_branch() -> None:
    p = repertoire.parse_pgn(MARKED, "w")
    centre = diagram(1, squares={"d5": "green", "f5": "red"})
    main, branch = p["chapters"]
    assert main["annotations"] == [ROOT, centre, diagram(5, [arrow("c4", "f7")])]  # 3...Bc5 is trimmed with its arrow
    assert branch["annotations"] == [
        ROOT, centre,
        diagram(3, [arrow("d2", "d4", "blue")]),  # before 2...d6: the position it is played from, on this branch only
        diagram(4, [arrow("c8", "g4", "red"), arrow("b8", "d7", "yellow")]),
        diagram(5, squares={"e5": "blue"}),
    ]
    assert main["notes"] == {"1.e4": "Centre.", "3.Bc4": "Eyes f7."} and branch["notes"]["2...d6"] == "Philidor."
    assert p["ideas"] == ["Fight for the centre."] and p["warnings"] == []


def test_trimming_depends_on_the_side_and_never_shifts_a_diagram() -> None:
    pgn = "1. e4 { [%cal Gd2d4] } e5 { [%cal Rg8f6] } 2. Nf3 { [%csl Ge5] } *"
    assert marks(repertoire.parse_pgn(pgn, "b")) == [[diagram(1, [arrow("d2", "d4")]), diagram(2, [arrow("g8", "f6", "red")])]]
    assert [a["ply"] for a in marks(repertoire.parse_pgn(pgn, "w"))[0]] == [1, 2, 3]


def test_marks_split_over_comments_lines_and_a_branch_intro_are_one_diagram() -> None:
    p = repertoire.parse_pgn(
        "{ Idea. [%cal Gd2d4,\nRe2e4] } 1. e4 { [%cal Gd2d4] } { [%csl Re4] } e5 ( { [%cal Rd2d4,Bf1c4] } 1... c5 2. Nf3 ) 2. Nc3 *", "w")
    found = by_moves(p)
    assert found["e4 e5 Nc3"] == [
        diagram(0, [arrow("d2", "d4"), arrow("e2", "e4", "red")]), diagram(1, [arrow("d2", "d4")], {"e4": "red"})]
    assert found["e4 c5 Nf3"][1] == diagram(1, [arrow("d2", "d4"), arrow("f1", "c4", "blue")], {"e4": "red"})
    assert p["ideas"] == ["Idea."]


def test_unreadable_marks_are_skipped_and_reported() -> None:
    p = repertoire.parse_pgn("1. e4 { ok [%cal Ge2e9,Xa1a2,Ga1a2,Ge4e4] [%csl Gi1,rD5,Gb7] [%cal ] [%cal Gb1 } *", "w")
    assert marks(p) == [[diagram(1, [arrow("a1", "a2")], {"e4": "green", "d5": "red", "b7": "green"})]]
    assert any(w.startswith("3 unreadable") for w in p["warnings"])
    repertoire.validate("w", p["chapters"])  # whatever a preview returns can be saved


def test_too_many_marks_are_cut_to_what_can_be_saved() -> None:
    pairs = [f"G{a}{b}" for a in ("a1", "b1", "c1") for b in ("a3", "b3", "c3", "d3", "e3", "f3", "g3", "h3",
             "a4", "b4", "c4", "d4", "e4", "f4", "g4", "h4", "a5", "b5", "c5", "d5", "e5", "f5", "g5", "h5")]
    note = "{ [%cal " + ",".join(pairs) + "] }"
    knights = " ".join(f"{n}. Nf3 {note} Nf6 {note} {n + 1}. Ng1 {note} Ng8 {note}" for n in range(1, 9, 2))
    p = repertoire.parse_pgn(knights + " 9. e4 *", "w")
    got = marks(p)[0]
    assert all(len(a["arrows"]) == repertoire.MAX_ARROWS for a in got)
    assert sum(len(a["arrows"]) for a in got) <= repertoire.MAX_CHAPTER_MARKS
    assert any("extra board marks" in w for w in p["warnings"]) and any("too many" in w for w in p["warnings"])
    assert repertoire.validate("w", p["chapters"])[0]["annotations"] == got


def test_duplicate_and_prefix_lines_keep_diagrams_without_mixing_them() -> None:
    pgn = "1. e4 { [%cal Gd2d4] } *\n\n1. e4 { [%cal Rf2f4] } e5 { [%csl Ge5] } 2. Nf3 *\n\n1. e4 e5 2. Nf3 { [%csl Bf7] } *"
    p = repertoire.parse_pgn(pgn, "w")
    assert marks(p) == [[
        diagram(1, [arrow("f2", "f4", "red")]), diagram(2, squares={"e5": "green"}), diagram(3, squares={"f7": "blue"})]]
    assert any("1 diagram of" in w for w in p["warnings"])
    same = repertoire.parse_pgn("1. e4 { [%cal Gd2d4] } *\n\n1. e4 { [%cal Gd2d4] } e5 2. Nf3 *", "w")
    assert marks(same) == [[diagram(1, [arrow("d2", "d4")])]] and same["warnings"] == []


# ------------------------------------------------------------------------------ what a client sends


@pytest.mark.parametrize("bad", [
    [diagram(4, [arrow("e2", "e4")])],
    [diagram(-1, [arrow("e2", "e4")])],
    [{"ply": True, "arrows": [arrow("e2", "e4")]}],
    [{"ply": 1.0, "arrows": [arrow("e2", "e4")]}],
    [{"ply": "1", "arrows": [arrow("e2", "e4")]}],
    [{"arrows": [arrow("e2", "e4")]}],
    [diagram(1, [arrow("e2", "e9")])],
    [diagram(1, [arrow("E2", "e4")])],
    [diagram(1, [arrow("e2", "e2")])],
    [diagram(1, [arrow("e2", "e4", "purple")])],
    [diagram(1, [{"from": ["e2"], "to": "e4", "color": "green"}])],
    [diagram(1, [{"from": "e2", "to": "e4"}])],
    [{"ply": 1, "arrows": ["e2e4"]}],
    [{"ply": 1, "arrows": "e2e4"}],
    [diagram(1, squares={"j1": "green"})],
    [diagram(1, squares={"a1": "G"})],
    [{"ply": 1, "squares": [{"square": "a1", "color": {}}]}],
    [diagram(1, [arrow("e2", "e4")]), diagram(1, [arrow("d2", "d4")])],
    [diagram(1, [arrow("e2", "e4")] * (repertoire.MAX_ARROWS + 1))],
    [diagram(i) for i in range(5)],
])
def test_malformed_annotations_are_refused(client: TestClient, bad: list) -> None:
    chapter = {"moves": ["e4", "e5", "Nf3"], "annotations": bad}
    with pytest.raises(RepertoireError):
        repertoire.validate("w", [chapter])
    r = client.post("/api/repertoires", json={"title": "Bad", "side": "w", "chapters": [chapter]})
    assert r.status_code == 400 and r.json()["detail"].startswith("Line 1")
    assert client.get("/api/repertoires").json() == []


def test_validate_trims_sorts_and_drops_empty_and_repeated_marks() -> None:
    out = repertoire.validate("w", [{"moves": ["e4", "e5", "Nf3", "Nc6"], "annotations": [
        diagram(4, [arrow("f1", "b5")]), diagram(3, squares={"e5": "red"}), diagram(2),
        {"ply": 0, "arrows": [arrow("e2", "e4"), arrow("e2", "e4", "red")], "extra": 1},
    ]}])
    assert out[0]["annotations"] == [diagram(0, [arrow("e2", "e4")]), diagram(3, squares={"e5": "red"})]


# ------------------------------------------------------------------------------ export


def test_export_reads_back_the_same_and_leaves_plans_out() -> None:
    p = repertoire.parse_pgn(MARKED, "w")
    chapters = [{**c, "moves": " ".join(c["moves"]), "plan": {"goal": "SECRET PLAN", "origin": "ai_draft"}} for c in p["chapters"]]
    text = repertoire.export_pgn({**p, "chapters": chapters, "plans": ["SECRET PLAN"]})
    assert "SECRET" not in text
    assert "{ Eyes f7. [%cal Gc4f7] }" in text and "[%csl Yd5][%cal Ge2e4]" in text
    back = repertoire.parse_pgn(text, "auto")
    for key in ("title", "side", "ideas", "chapters"):
        assert back[key] == p[key], key


def test_lessons_without_annotations_export_as_before() -> None:
    for lesson in lessons.LESSONS:
        text = repertoire.export_pgn(lesson)
        assert "[%" not in text
        assert not any(marks(repertoire.parse_pgn(text, "auto")))


# ------------------------------------------------------------------------------ preview -> save -> merge -> share


def test_preview_save_share_and_reimport(client: TestClient) -> None:
    p = client.post("/api/repertoires/preview", json={"source": "pgn", "text": MARKED, "side": "w"}).json()
    rep = save(client, p["chapters"])
    assert stored(rep["lesson_id"]) == marks(p) and len(marks(p)[1]) == 5
    text = client.get(f"/api/repertoires/{rep['id']}/pgn").text
    again = client.post("/api/repertoires/preview", json={"source": "pgn", "text": text}).json()
    assert marks(again) == marks(p)
    assert [c["notes"] for c in again["chapters"]] == [c["notes"] for c in p["chapters"]]


def test_merge_keeps_your_diagrams_and_adds_the_missing_ones(client: TestClient) -> None:
    mine = [diagram(1, [arrow("d2", "d4")]), diagram(3, squares={"e5": "red"})]
    rep = save(client, [{"moves": ["e4", "e5", "Nf3"], "annotations": mine}])
    url, line = f"/api/repertoires/{rep['id']}/merge", ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "c3", "Nf6", "d3"]
    for n, extra in ((5, {}), (7, {"annotations": []})):  # an older client or a file without diagrams erases nothing
        r = client.post(url, json={"chapters": [{"moves": line[:n], **extra}]})
        assert r.json()["extended"] == 1 and stored(rep["lesson_id"]) == [mine]
    theirs = [diagram(1, [arrow("f2", "f4", "blue")]), diagram(2, squares={"d5": "blue"}), diagram(9, [arrow("d2", "d3")])]
    new = [diagram(0, [arrow("d2", "d4")])]
    r = client.post(url, json={"chapters": [
        {"moves": line, "annotations": theirs}, {"moves": ["d4"], "annotations": new}]}).json()
    assert (r["extended"], r["added"]) == (1, 1)
    assert stored(rep["lesson_id"]) == [[mine[0], theirs[1], mine[1], theirs[2]], new]
    bad = client.post(url, json={"chapters": [{"moves": ["c4"], "annotations": [diagram(2, [arrow("a1", "a2")])]}]})
    assert bad.status_code == 400 and len(stored(rep["lesson_id"])) == 2


def test_chapters_saved_before_annotations_existed(client: TestClient) -> None:
    rep = save(client, [{"moves": ["e4"], "notes": {"1.e4": "Centre."}}])
    c = db.connect()
    with c:  # what a migrated row looks like: the column's default
        c.execute("INSERT INTO rep_chapters(rep_id, ord, title, moves, notes) VALUES (?, 1, 'Old', 'd4', '{}')", (rep["id"],))
    lessons.invalidate()
    assert stored(rep["lesson_id"]) == [[], []]
    assert "[%" not in client.get(f"/api/repertoires/{rep['id']}/pgn").text
    row = {"title": "Old", "moves": "d4", "notes": "{}"}
    lesson = lessons.user_lesson({"id": 1, "source": "pgn", "side": "w", "title": "Old"}, [row])
    assert lesson["chapters"][0]["annotations"] == []


def test_annotations_are_stored_as_json(client: TestClient) -> None:
    save(client, [{"moves": ["e4"], "annotations": [ROOT]}])
    row = db.one("SELECT annotations FROM rep_chapters")
    assert row and json.loads(row["annotations"]) == [ROOT]


def test_reimport_adds_missing_diagrams_without_changing_moves(client: TestClient) -> None:
    original = ["e4", "e5", "Nf3", "Nc6", "Bc4"]
    mine = diagram(1, [arrow("e2", "e4")])
    rep = save(client, [{"moves": original, "annotations": [mine]}])
    incoming = [diagram(1, [arrow("d2", "d4")]), diagram(3, squares={"e5": "yellow"})]
    r = client.post(f"/api/repertoires/{rep['id']}/merge", json={"chapters": [{"moves": original, "annotations": incoming}]})
    assert r.status_code == 200
    assert r.json()["diagrams_added"] == 1 and r.json()["diagram_conflicts"] == 1
    assert r.json()["skipped"] == 1
    assert stored(rep["lesson_id"]) == [[mine, incoming[1]]]
    lesson = lessons.get_lesson(rep["lesson_id"])
    assert lesson and lesson["chapters"][0]["moves"] == " ".join(original)
