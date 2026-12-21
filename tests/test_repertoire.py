import io
import os
import subprocess
import tarfile
import threading
import time
from pathlib import Path
from typing import Any

import chess
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from coach import cli, db, lessons, paths, repertoire, training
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


NESTED = """[Event "My Italian"]
[White "me"]
[Black "someone"]

{ Develop fast and castle. } 1. e4 { Centre. } e5 2. Nf3 Nc6 (2... d6 { Philidor. } 3. d4 exd4
(3... Nd7 { Passive. } 4. Bc4 c6) 4. Nxd4 Nf6) 3. Bc4 { Eyes f7. } Bc5 4. c3 Nf6 *
"""


def test_nested_variations_become_chapters_with_notes_and_trim() -> None:
    p = repertoire.parse_pgn(NESTED, "auto", ["Me"])
    assert p["side"] == "w" and not p["side_guessed"]
    moves = [c["moves"] for c in p["chapters"]]
    assert moves == [
        ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "c3"],  # 4...Nf6 trimmed: ends on your move
        ["e4", "e5", "Nf3", "d6", "d4", "exd4", "Nxd4"],
        ["e4", "e5", "Nf3", "d6", "d4", "Nd7", "Bc4"],
    ]
    main, phil, passive = p["chapters"]
    assert main["title"] == "My Italian" and main["notes"] == {"1.e4": "Centre.", "3.Bc4": "Eyes f7."}
    assert phil["title"] == "My Italian: 2...d6" and phil["notes"]["2...d6"] == "Philidor."
    assert passive["title"] == "My Italian: 3...Nd7" and passive["notes"]["3...Nd7"] == "Passive."
    assert p["ideas"] == ["Develop fast and castle."]
    assert p["tags"] == ["1.e4", "vs 1...e5"]
    assert p["stats"] == {"chapters": 3, "user_moves": 7, "conflicts": 0}
    # every note label is a real move of its chapter (the rule built-in lessons follow)
    for ch in p["chapters"]:
        labels = {x["label"] for x in lessons.plies_of({"moves": " ".join(ch["moves"]), "notes": {}})}
        assert set(ch["notes"]) <= labels


STUDY = """[Event "Caro study: Advance"]
[StudyName "Caro study"]
[ChapterName "Advance"]
[Orientation "black"]

1. e4 c6 2. d4 d5 3. e5 Bf5 *

[Event "Caro study: Exchange"]
[StudyName "Caro study"]
[ChapterName "Exchange"]
[Orientation "black"]

1. e4 c6 2. d4 d5 3. exd5 cxd5 4. Bd3 *

[Event "Caro study: Exchange"]
[StudyName "Caro study"]
[ChapterName "Duplicate"]
[Orientation "black"]

1. e4 c6 2. d4 d5 3. exd5 cxd5 *

[Event "Caro study: White stuff"]
[StudyName "Caro study"]
[ChapterName "For White"]
[Orientation "white"]

1. d4 d5 *
"""


def test_lichess_study_orientation_dedupe_and_other_side_skipped() -> None:
    p = repertoire.parse_pgn(STUDY, "auto", [])
    assert p["side"] == "b" and p["title"] == "Caro study"
    assert [c["title"] for c in p["chapters"]] == ["Advance", "Exchange"]
    assert p["chapters"][1]["moves"] == ["e4", "c6", "d4", "d5", "exd5", "cxd5"]
    assert any("skipped" in w for w in p["warnings"])
    assert p["tags"] == ["vs 1.e4", "1...c6"]


def test_side_guessed_when_nothing_says() -> None:
    p = repertoire.parse_pgn("1. d4 d5 2. c4 *", "auto", [])
    assert p["side"] == "w" and p["side_guessed"]
    assert p["chapters"][0]["title"] == "Queen's Gambit"  # named from the bundled opening list


def test_conflicts_include_transpositions() -> None:
    pgn = """1. d4 Nf6 2. c4 e6 3. Nc3 *

1. c4 e6 2. d4 Nf6 3. Nf3 *

1. e4 e5 2. Nf3 *

1. e4 e5 2. Bc4 *
"""
    p = repertoire.parse_pgn(pgn, "w", [])
    found = {tuple(c["moves"]): c["chapters"] for c in p["conflicts"]}
    assert found[("d4", "c4", "e4")] == [0, 1, 2, 3]  # the very first move differs
    assert found[("Nc3", "Nf3")] == [0, 1]  # same position after 1.d4 Nf6 2.c4 e6 and 1.c4 e6 2.d4 Nf6
    assert found[("Nf3", "Bc4")] == [2, 3]
    assert p["stats"]["conflicts"] == 3


@pytest.mark.parametrize(
    "pgn",
    [
        '[Variant "Chess960"]\n[FEN "bbqnnrkr/pppppppp/8/8/8/8/PPPPPPPP/BBQNNRKR w KQkq - 0 1"]\n\n1. e4 *',
        '[Variant "Crazyhouse"]\n\n1. e4 e5 *',
        '[Variant "From Position"]\n[SetUp "1"]\n[FEN "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"]\n\n1. e4 *',
    ],
)
def test_non_standard_games_are_rejected(pgn: str) -> None:
    with pytest.raises(RepertoireError, match="can't be imported"):
        repertoire.parse_pgn(pgn, "w", [])


def test_standard_from_position_is_fine_and_caps() -> None:
    pgn = f'[Variant "From Position"]\n[FEN "{chess.STARTING_FEN}"]\n\n1. e4 e5 *'
    assert repertoire.parse_pgn(pgn, "w", [])["chapters"][0]["moves"] == ["e4"]
    with pytest.raises(RepertoireError, match="2 MB"):
        repertoire.parse_pgn("1. e4 *" + " " * (2 * 1024 * 1024), "w", [])
    long = " ".join(f"{i + 1}. {w} {b}" for i, (w, b) in enumerate([("Nf3", "Nf6"), ("Ng1", "Ng8")] * 40)) + " *"
    p = repertoire.parse_pgn(long, "w", [])
    assert len(p["chapters"][0]["moves"]) == 119 and any("cut" in w for w in p["warnings"])


@pytest.mark.parametrize(
    "bad",
    [
        "https://lichess.org.evil.com/study/abcdEFGH",
        "http://lichess.org/study/abcdEFGH",
        "https://evil.com/study/abcdEFGH",
        "https://lichess.org/study/abcdEFGH/../../api/account",
        "https://lichess.org/api/study/abcdEFGH.pgn",
        "https://lichess.org/@/someone",
        "javascript:alert(1)",
        "abcdEFG",
        "abcd EFGH",
        "https://lichess.org/study/abcdEFGH?x=https://evil.com",
        "",
    ],
)
def test_study_url_validation_rejects(bad: str) -> None:
    with pytest.raises(ValueError):
        repertoire.study_ref(bad)


def test_study_url_validation_accepts() -> None:
    assert repertoire.study_ref("abcdEFGH") == ("abcdEFGH", None)
    assert repertoire.study_ref("https://lichess.org/study/abcdEFGH") == ("abcdEFGH", None)
    assert repertoire.study_ref(" https://lichess.org/study/abcdEFGH/12345678 ") == ("abcdEFGH", "12345678")


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://lichess.org/abcdEFGH", ("abcdEFGH", None)),
        ("https://lichess.org/abcdEFGH1234", ("abcdEFGH", None)),  # 12-char id -> first 8
        ("https://lichess.org/abcdEFGH/white", ("abcdEFGH", "white")),
        ("https://lichess.org/abcdEFGH/black", ("abcdEFGH", "black")),
        ("https://lichess.org/abcdEFGH/white#22", ("abcdEFGH", "white")),
        ("https://www.lichess.org/abcdEFGH#22", ("abcdEFGH", None)),
        ("abcdEFGH", ("abcdEFGH", None)),
        (" https://lichess.org/abcdEFGH/black ", ("abcdEFGH", "black")),
    ],
)
def test_game_url_validation_accepts(url: str, expected: tuple[str, str | None]) -> None:
    assert repertoire.game_ref(url) == expected


@pytest.mark.parametrize(
    "bad",
    [
        "https://lichess.org.evil.com/abcdEFGH",
        "http://lichess.org/abcdEFGH",
        "https://evil.com/abcdEFGH",
        "https://lichess.org/@/someone",
        "https://lichess.org/api/account",
        "https://lichess.org/study/abcdEFGH",  # a study, not a game
        "https://lichess.org/abcdEFG",  # 7 chars
        "https://lichess.org/abcdEFGHIJKLMN",  # 14 chars
        "https://lichess.org/abcdEFGH/red",
        "https://lichess.org/abcdEFGH?x=https://evil.com",
        "javascript:alert(1)",
        "",
    ],
)
def test_game_url_validation_rejects(bad: str) -> None:
    with pytest.raises(ValueError):
        repertoire.game_ref(bad)


GAME_PGN = """[White "me"]
[Black "opponent"]

1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 *
"""


def test_game_import_one_chapter_and_side(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(repertoire, "fetch_lichess_game", lambda url, token=None: GAME_PGN)
    w = repertoire.build_from_game("https://lichess.org/abcdEFGH/white")
    assert w["side"] == "w" and not w["side_guessed"] and len(w["chapters"]) == 1
    assert w["chapters"][0]["moves"] == ["e4", "e5", "Nf3", "Nc6", "Bc4"]
    b = repertoire.build_from_game("https://lichess.org/abcdEFGH/black")
    assert b["side"] == "b" and b["chapters"][0]["moves"] == ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"]
    by_name = repertoire.build_from_game("https://lichess.org/abcdEFGH", user_names=["Me"])
    assert by_name["side"] == "w" and not by_name["side_guessed"]
    guessed = repertoire.build_from_game("https://lichess.org/abcdEFGH")
    assert guessed["side"] == "w" and guessed["side_guessed"]


def test_game_import_caps_plies(monkeypatch: pytest.MonkeyPatch) -> None:
    long_pgn = GAME_PGN.replace("3. Bc4 Bc5 *", "3. Bc4 Bc5 4. c3 Nf6 5. d3 d6 *")
    monkeypatch.setattr(repertoire, "fetch_lichess_game", lambda url, token=None: long_pgn)
    p = repertoire.build_from_game("https://lichess.org/abcdEFGH/black", max_plies=4)
    assert p["chapters"][0]["moves"] == ["e4", "e5", "Nf3", "Nc6"]


def test_game_preview_endpoint(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(repertoire, "fetch_lichess_game", lambda url, token=None: GAME_PGN)
    r = client.post("/api/repertoires/preview", json={"source": "lichess_game", "url": "https://lichess.org/abcdEFGH/white"})
    assert r.status_code == 200 and r.json()["side"] == "w" and len(r.json()["chapters"]) == 1
    bad = client.post("/api/repertoires/preview", json={"source": "lichess_game", "url": "https://evil.com/abcdEFGH"})
    assert bad.status_code == 400 and "Lichess game link" in bad.json()["detail"]


def test_fetch_lichess_study_builds_safe_request(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        if "private1" in str(request.url):
            return httpx.Response(403)
        return httpx.Response(200, text=STUDY)

    real = httpx.Client

    def fake_client(**kw: Any) -> httpx.Client:  # noqa: ANN401
        return real(transport=httpx.MockTransport(handler), **kw)

    monkeypatch.setattr(httpx, "Client", fake_client)
    text = repertoire.fetch_lichess_study("https://lichess.org/study/abcdEFGH/12345678", "tok")
    assert "Caro study" in text
    assert seen["url"].startswith("https://lichess.org/api/study/abcdEFGH/12345678.pgn?")
    assert "comments=true" in seen["url"] and "variations=true" in seen["url"] and "clocks=false" in seen["url"]
    assert seen["auth"] == "Bearer tok"
    with pytest.raises(RepertoireError, match="private"):
        repertoire.fetch_lichess_study("private1", None)


def test_preview_lichess_endpoint_uses_token(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    monkeypatch.setattr(repertoire, "fetch_lichess_study", lambda url, token: calls.append((url, token)) or STUDY)
    db.set_settings({"lichess_token": "secret"})
    r = client.post("/api/repertoires/preview", json={"source": "lichess", "url": "abcdEFGH"})
    assert r.status_code == 200 and r.json()["side"] == "b"
    assert calls == [("abcdEFGH", "secret")]
    bad = client.post("/api/repertoires/preview", json={"source": "lichess", "url": "https://evil.com/study/abcdEFGH"})
    assert bad.status_code == 400 and "Lichess study link" in bad.json()["detail"]


def _as_lesson(p: dict) -> dict:
    return {
        "title": p["title"], "side": p["side"], "ideas": p["ideas"],
        "chapters": [{"title": c["title"], "moves": " ".join(c["moves"]), "notes": c["notes"]} for c in p["chapters"]],
    }


def test_export_import_round_trip() -> None:
    p = repertoire.parse_pgn(NESTED, "w", [])
    back = repertoire.parse_pgn(repertoire.export_pgn(_as_lesson(p)), "auto", [])
    assert back["side"] == "w" and not back["side_guessed"]
    assert back["title"] == p["title"] and back["ideas"] == p["ideas"]
    assert [(c["title"], c["moves"], c["notes"]) for c in back["chapters"]] == [
        (c["title"], c["moves"], c["notes"]) for c in p["chapters"]
    ]


def test_every_built_in_lesson_round_trips() -> None:
    for lesson in lessons.LESSONS:
        back = repertoire.parse_pgn(repertoire.export_pgn(lesson), "auto", [])
        assert back["side"] == lesson["side"], lesson["id"]
        want = [[p["san"] for p in lessons.plies_of(ch)] for ch in lesson["chapters"]]
        want = [w for w in want if not any(o != w and o[: len(w)] == w for o in want)]  # prefixes merge into longer lines
        assert [c["moves"] for c in back["chapters"]] == want, lesson["id"]
        notes = {(i, p["san"], p["note"]) for ch in lesson["chapters"] for i, p in enumerate(lessons.plies_of(ch))}
        for ch in back["chapters"]:
            for i, p in enumerate(lessons.plies_of({"moves": " ".join(ch["moves"]), "notes": ch["notes"]})):
                if p["note"]:
                    assert (i, p["san"], p["note"]) in notes, (lesson["id"], p["label"])


def test_create_lists_as_lesson_then_delete_cleans_up(client: TestClient) -> None:
    p = client.post("/api/repertoires/preview", json={"source": "pgn", "text": NESTED, "side": "auto"}).json()
    body = {k: p[k] for k in ("title", "side", "summary", "ideas", "tags", "chapters")}
    # never trust the client: SAN is re-checked, canonicalised and notes on unknown labels dropped
    body["chapters"][0]["notes"]["9.Qh5"] = "not a move here"
    r = client.post("/api/repertoires", json={**body, "source": "pgn", "add_to_training": True})
    assert r.status_code == 200, r.text
    out = r.json()
    lid = out["lesson_id"]
    assert out["lesson_id"] == f"u{out['id']}" and len(out["lines"]) == 3

    listed = {x["id"]: x for x in client.get("/api/lessons").json()}
    assert listed[lid]["custom"] is True and listed[lid]["rep_id"] == out["id"] and listed[lid]["added"] == 3
    assert listed["italian"]["custom"] is False
    page = client.get(f"/api/lessons/{lid}").json()
    assert page["custom"] and len(page["chapters"]) == 3
    assert page["chapters"][0]["plies"][0]["note"] == "Centre."
    assert any(v["lesson"] == lid for v in page["variations"])
    assert client.get(f"/api/lessons/{lid}/branches").json()["nodes"]
    assert lid in {c["lesson"] for c in client.get("/api/branches", params={"side": "w", "path": "e2e4"}).json()["chapters"]}
    reps = client.get("/api/repertoires").json()
    assert reps[0]["lesson_id"] == lid and reps[0]["chapters"] == 3 and reps[0]["source"] == "pgn"
    stored = lessons.get_lesson(lid)
    assert stored and "9.Qh5" not in stored["chapters"][0]["notes"]

    assert client.patch(f"/api/repertoires/{out['id']}", json={"title": "Renamed", "tags": ["Sharp"]}).status_code == 200
    assert client.get(f"/api/lessons/{lid}").json()["title"] == "Renamed"

    pgn = client.get(f"/api/repertoires/{out['id']}/pgn")
    assert pgn.headers["content-type"].startswith("text/plain") and '[StudyName "Renamed"]' in pgn.text
    assert "[Orientation \"white\"]" in client.get("/api/lessons/italian/pgn").text

    # a branch saved under the lesson and a line you'd saved yourself before
    training.save_opening(lid, training.OpeningPath(moves="e2e4 e7e5 g1f3 g8f6 f3e5".split()))
    assert db.rows("SELECT * FROM drills WHERE source = 'line'")
    assert client.delete(f"/api/repertoires/{out['id']}").json() == {"ok": True, "lines_removed": 3}
    assert not db.rows("SELECT * FROM lines")
    assert not db.rows("SELECT * FROM drills WHERE source = 'line'")
    assert not db.rows("SELECT * FROM opening_paths")
    assert not db.rows("SELECT * FROM rep_chapters")
    assert lid not in {x["id"] for x in client.get("/api/lessons").json()}
    assert client.get(f"/api/lessons/{lid}").status_code == 404

    # ids are never reused, so cached plies for the old lesson can't leak into a new one
    again = client.post("/api/repertoires", json={**body, "source": "pgn"}).json()
    assert again["id"] != out["id"]


def test_create_rejects_illegal_moves_and_keeps_existing_lines(client: TestClient) -> None:
    bad = {"title": "x", "side": "w", "chapters": [{"moves": ["e4", "e5", "Ke3"]}], "source": "pgn"}
    r = client.post("/api/repertoires", json=bad)
    assert r.status_code == 400 and "Ke3" in r.json()["detail"]
    assert client.post("/api/repertoires", json={**bad, "chapters": []}).status_code == 400
    assert client.post("/api/repertoires", json={**bad, "chapters": [{"moves": ["e4"]}], "source": "x"}).status_code == 400

    mine = training.create_line(training.LineIn(name="mine", side="w", moves=["e2e4", "e7e5", "g1f3"]))
    r = client.post("/api/repertoires", json={**bad, "chapters": [{"moves": ["e4", "e5", "Nf3"]}], "add_to_training": True})
    rid = r.json()["id"]
    assert r.json()["lines"] == [mine]
    client.delete(f"/api/repertoires/{rid}")
    kept = db.rows("SELECT * FROM lines")
    assert [x["id"] for x in kept] == [mine] and kept[0]["lesson"] is None


def _game(gid: str, moves: str, score: float, side: str = "w") -> None:
    db.connect().execute(
        "INSERT INTO games(id, platform, played_at, user_color, user_score, moves, ply_count) VALUES (?, 'pgn', 0, ?, ?, ?, ?)",
        (gid, side, score, moves, len(moves.split())),
    )


def test_build_from_games() -> None:
    for i in range(6):
        _game(f"a{i}", "e2e4 e7e5 g1f3 b8c6 f1c4", 1.0 if i < 4 else 0.0)
    for i in range(3):
        _game(f"b{i}", "e2e4 c7c5 g1f3 d7d6 d2d4", 0.5)
    _game("c", "e2e4 d7d5 e4d5", 1.0)  # one game only: not a branch
    _game("d", "d2d4 d7d5", 1.0)  # your less played first move
    b = chess.Board()
    b.push_uci("e2e4")
    b.push_uci("e7e5")
    db.connect().execute("INSERT INTO positions(epd, sf_best) VALUES (?, 'b1c3')", (b.epd(),))
    db.connect().commit()

    p = repertoire.build_from_games("w", max_plies=5)
    moves = [c["moves"] for c in p["chapters"]]
    assert moves == [["e4", "e5", "Nf3", "Nc6", "Bc4"], ["e4", "c5", "Nf3", "d6", "d4"]]
    notes = p["chapters"][0]["notes"]
    assert notes["1.e4"] == "You played this 10 times: 5 wins, 3 draws, 2 losses."
    assert notes["2.Nf3"] == "You played this 6 times: 4 wins, 0 draws, 2 losses. Stockfish prefers Nc3."
    with pytest.raises(RepertoireError):
        repertoire.build_from_games("b")


def test_backup_and_restore(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = tmp_path / "data"
    monkeypatch.setenv("SECOND_DATA_DIR", str(data))
    monkeypatch.delenv("SECOND_DB", raising=False)
    monkeypatch.delenv("COACH_DB", raising=False)
    assert cli.main(["backup", str(tmp_path)]) == 1  # nothing to back up yet
    monkeypatch.setattr(db, "DB_PATH", paths.db_path())
    monkeypatch.setattr(db._local, "conn", None, raising=False)
    db.init()
    db.set_settings({"pgn_names": "me"})
    (data / "teacher").mkdir()
    (data / "teacher" / "s.jsonl").write_text("hello")

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    assert cli.main(["backup", str(out_dir)]) == 0
    archive = next(out_dir.glob("second-backup-*.tar.gz"))
    with tarfile.open(archive) as tar:
        assert {"coach.db", "teacher/s.jsonl"} <= set(tar.getnames())

    assert cli.main(["restore", str(archive)]) == 1  # a database exists: refuse without --force
    assert cli.main(["restore", str(archive), "--force"]) == 0
    assert list(data.glob("coach.db.bak-*")) and list(data.glob("teacher.bak-*"))
    assert (data / "teacher" / "s.jsonl").read_text() == "hello"

    fresh = tmp_path / "fresh"
    assert cli.main(["restore", str(archive), "--data-dir", str(fresh)]) == 0
    import sqlite3

    row = sqlite3.connect(fresh / "coach.db").execute("SELECT value FROM settings WHERE key = 'pgn_names'").fetchone()
    assert row == ("me",)
    assert (fresh / "teacher" / "s.jsonl").read_text() == "hello"


def test_restore_rejects_unsafe_archives(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SECOND_DATA_DIR", str(tmp_path / "d"))
    monkeypatch.delenv("SECOND_DB", raising=False)
    evil = tmp_path / "evil.tar.gz"
    with tarfile.open(evil, "w:gz") as tar:
        for name in ("coach.db", "../escape.txt"):
            info = tarfile.TarInfo(name)
            info.size = 1
            tar.addfile(info, io.BytesIO(b"x"))
    assert cli.main(["restore", str(evil)]) == 1
    assert not (tmp_path / "escape.txt").exists() and not (tmp_path / "d" / "coach.db").exists()


# ------------------------------------------------------------------------------ study search, openings, merging


SEARCH_JSON = {
    "paginator": {
        "currentPage": 1,
        "maxPerPage": 16,
        "currentPageResults": [
            {"id": "abcdEFGH", "name": "Caro-Kann for club players", "likes": 42, "createdAt": 1700000000000,
             "updatedAt": 1710000000000, "owner": {"name": "Coach", "id": "coach"}, "chapters": ["a", "b", "c"],
             "topics": ["Caro-Kann", 7], "visibility": "public"},
            {"id": "privPRIV", "name": "secret", "visibility": "private", "chapters": []},
            {"id": "bad/id!!", "name": "weird id", "visibility": "public"},
        ],
        "nextPage": 2,
    }
}


@pytest.fixture
def no_throttle(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(repertoire.SEARCH_THROTTLE, "gap", 0)
    monkeypatch.setattr(repertoire.EXPLORER_THROTTLE, "gap", 0)
    repertoire._search_cache.clear()
    repertoire._explorer_cache.clear()


def test_lichess_search_parses_filters_and_caches(client: TestClient, monkeypatch: pytest.MonkeyPatch,
                                                   no_throttle: None) -> None:
    calls = []

    def fake(url: str, params: dict, timeout: float, token: str | None = None) -> object:
        calls.append((url, params))
        return SEARCH_JSON

    monkeypatch.setattr(repertoire, "_get_json", fake)
    r = client.get("/api/repertoires/search/lichess", params={"q": "caro kann"})
    assert r.status_code == 200
    assert r.json() == {
        "results": [{"id": "abcdEFGH", "name": "Caro-Kann for club players", "owner": "Coach", "likes": 42,
                     "chapters": 3, "topics": ["Caro-Kann"], "updated_at": 1710000000,
                     "url": "https://lichess.org/study/abcdEFGH"}],
        "page": 1,
        "next_page": 2,
    }
    assert calls == [("https://lichess.org/study/search", {"q": "caro kann", "page": "1", "order": "popular"})]
    client.get("/api/repertoires/search/lichess", params={"q": "Caro  Kann"})
    assert len(calls) == 1  # cached per (q, page, order)
    assert client.get("/api/repertoires/search/lichess", params={"q": "c"}).status_code == 400


def test_lichess_search_order_passthrough_and_validation(client: TestClient, monkeypatch: pytest.MonkeyPatch,
                                                         no_throttle: None) -> None:
    calls = []

    def fake(url: str, params: dict, timeout: float, token: str | None = None) -> object:
        calls.append((url, params))
        return SEARCH_JSON

    monkeypatch.setattr(repertoire, "_get_json", fake)
    client.get("/api/repertoires/search/lichess", params={"q": "london", "order": "popular"})
    assert calls[-1] == ("https://lichess.org/study/search", {"q": "london", "page": "1", "order": "popular"})
    client.get("/api/repertoires/search/lichess", params={"q": "london", "order": "hot"})
    assert calls[-1] == ("https://lichess.org/study/search", {"q": "london", "page": "1", "order": "hot"})
    client.get("/api/repertoires/search/lichess", params={"q": "london", "order": "newest"})
    assert calls[-1] == ("https://lichess.org/study/search", {"q": "london", "page": "1", "order": "newest"})
    client.get("/api/repertoires/search/lichess", params={"q": "london", "order": "updated"})
    assert calls[-1] == ("https://lichess.org/study/search", {"q": "london", "page": "1", "order": "updated"})
    # relevance sends no order at all
    client.get("/api/repertoires/search/lichess", params={"q": "london", "order": "relevance"})
    assert calls[-1] == ("https://lichess.org/study/search", {"q": "london", "page": "1"})
    for bad in ("foo", "Popular", ""):
        assert client.get("/api/repertoires/search/lichess", params={"q": "london", "order": bad}).status_code == 400


@pytest.mark.parametrize("answer", [{"paginator": {"currentPageResults": "nope"}}, ["x"], {"other": 1}, None])
def test_lichess_search_failure_is_502(client: TestClient, monkeypatch: pytest.MonkeyPatch, no_throttle: None,
                                       answer: object) -> None:
    def fake(url: str, params: dict, timeout: float, token: str | None = None) -> object:
        if answer is None:
            raise repertoire.Unavailable("HTTP 500")
        return answer

    monkeypatch.setattr(repertoire, "_get_json", fake)
    r = client.get("/api/repertoires/search/lichess", params={"q": "italian"})
    assert r.status_code == 502
    assert r.json() == {"detail": "Lichess search is unavailable right now. Paste a study URL instead."}


def test_opening_search_ranking(client: TestClient) -> None:
    caro = client.get("/api/repertoires/openings", params={"q": "caro"}).json()
    assert caro[0] == {"eco": "B10", "name": "Caro-Kann Defense", "pgn": "1. e4 c6", "moves": ["e4", "c6"],
                       "side_hint": "b"}
    assert len(caro) == 20 and all("caro" in x["name"].lower() for x in caro)
    grunfeld = repertoire.search_openings("GRUNFELD")
    assert grunfeld[0]["name"] == "Grünfeld Defense" and grunfeld[0]["side_hint"] == "b"
    assert repertoire.search_openings("italian game")[0]["name"] == "Italian Game"
    assert repertoire.search_openings("italian")[0]["side_hint"] == "w"
    assert repertoire.search_openings("x") == []


def _fake_explorer(monkeypatch: pytest.MonkeyPatch, fail: bool = False) -> list[str]:
    tree = {
        "e2e4,c7c6": [("d2d4", 700, 0, 0), ("b1c3", 200, 0, 0), ("c2c4", 60, 0, 0), ("f2f4", 40, 0, 0)],
        "e2e4,c7c6,d2d4": [("d7d5", 300, 400, 200), ("g7g6", 100, 0, 0)],
        "e2e4,c7c6,b1c3": [("d7d5", 100, 300, 100)],
    }
    calls = []

    def fake(url: str, params: dict, timeout: float, token: str | None = None) -> object:
        assert url == "https://explorer.lichess.ovh/masters"
        calls.append(params["play"])
        if fail:
            raise repertoire.Unavailable("ConnectError")
        rows = tree.get(params["play"], [])
        return {"moves": [{"uci": u, "white": w, "draws": d, "black": b} for u, w, d, b in rows]}

    monkeypatch.setattr(repertoire, "_get_json", fake)
    return calls


def test_build_from_opening_with_masters(client: TestClient, monkeypatch: pytest.MonkeyPatch, no_throttle: None) -> None:
    calls = _fake_explorer(monkeypatch)
    r = client.post("/api/repertoires/preview", json={"source": "opening", "name": "caro", "side": "b", "max_plies": 4})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["title"] == "Caro-Kann Defense" and p["side"] == "b"
    assert [c["moves"] for c in p["chapters"]] == [["e4", "c6", "d4", "d5"], ["e4", "c6", "Nc3", "d5"]]
    assert p["chapters"][0]["notes"] == {"2...d5": "Masters: 90% of 1,000 games, scores 44%."}
    assert p["chapters"][1]["notes"] == {"2...d5": "Masters: 100% of 500 games, scores 50%."}
    assert calls == ["e2e4,c7c6", "e2e4,c7c6,d2d4", "e2e4,c7c6,b1c3"]
    again = client.post("/api/repertoires/preview", json={"source": "opening", "eco_pgn": "1. e4 c6", "side": "b",
                                                          "max_plies": 4}).json()
    assert again["chapters"] == p["chapters"] and len(calls) == 3  # explorer answers are cached
    repertoire._explorer_cache.clear()
    budget = repertoire.build_from_opening("b", eco_pgn="1. e4 c6", max_plies=4, budget=0)
    assert any("requests" in w for w in budget["warnings"]) and len(calls) == 3
    assert [c["moves"] for c in budget["chapters"]] == [["e4", "c6"]]


def test_build_from_opening_offline_keeps_eco_line(monkeypatch: pytest.MonkeyPatch, no_throttle: None) -> None:
    _fake_explorer(monkeypatch, fail=True)
    p = repertoire.build_from_opening("b", name="Caro-Kann Defense")
    assert [c["moves"] for c in p["chapters"]] == [["e4", "c6"]]
    assert any("couldn't be reached" in w for w in p["warnings"])
    with pytest.raises(RepertoireError):
        repertoire.build_from_opening("b", eco_pgn="1. e4")  # no move for Black at all


def test_build_from_opening_is_breadth_first_and_spends_budget_evenly(monkeypatch: pytest.MonkeyPatch,
                                                                      no_throttle: None) -> None:
    tree = {
        "e2e4,c7c6": [("d2d4", 700, 0, 0), ("b1c3", 200, 0, 0), ("c2c4", 200, 0, 0)],
        "e2e4,c7c6,d2d4": [("d7d5", 100, 300, 100)],
        "e2e4,c7c6,b1c3": [("d7d5", 100, 300, 100)],
        "e2e4,c7c6,c2c4": [("d7d5", 100, 300, 100)],
        "e2e4,c7c6,d2d4,d7d5": [("g1f3", 500, 0, 0), ("b1c3", 200, 0, 0)],
    }
    calls = []

    def fake(url: str, params: dict, timeout: float, token: str | None = None) -> object:
        calls.append(params["play"])
        return {"moves": [{"uci": u, "white": w, "draws": d, "black": b} for u, w, d, b in tree.get(params["play"], [])]}

    monkeypatch.setattr(repertoire, "_get_json", fake)
    p = repertoire.build_from_opening("b", eco_pgn="1. e4 c6", max_plies=6, budget=5)
    # every reply at a level is asked before the next level is touched (breadth-first), and the small budget
    # stops the run after the shallow levels rather than exhausting on the first deep line.
    assert calls == [
        "e2e4,c7c6",
        "e2e4,c7c6,d2d4",
        "e2e4,c7c6,b1c3",
        "e2e4,c7c6,c2c4",
        "e2e4,c7c6,d2d4,d7d5",
    ]
    assert len(p["chapters"]) == 3  # all three replies got at least one ply past the opening


def _create(client: TestClient, moves: list[list[str]], side: str = "w", training: bool = False) -> dict:
    body = {"title": "Rep", "side": side, "tags": ["Solid"], "source": "pgn", "add_to_training": training,
            "chapters": [{"moves": m} for m in moves]}
    r = client.post("/api/repertoires", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_merge_preview_statuses_and_conflicts(client: TestClient) -> None:
    rep = _create(client, [["e4", "e5", "Nf3"], ["e4", "c5", "c3"]])
    pgn = "1. e4 e5 2. Nf3 Nc6 3. Bc4 *\n\n1. e4 c5 2. c3 *\n\n1. e4 e6 2. d4 *\n\n1. e4 c5 2. Nf3 *\n\n1. e4 *"
    p = client.post("/api/repertoires/preview", json={"source": "pgn", "text": pgn, "side": "b",
                                                      "merge_into": rep["id"]}).json()
    assert p["side"] == "w"  # read from the repertoire's side, whatever the request said
    st = {" ".join(c["moves"]): (c["status"], c.get("extends")) for c in p["chapters"]}
    assert st == {
        "e4 e5 Nf3 Nc6 Bc4": ("extends", 0),
        "e4 c5 c3": ("duplicate", None),
        "e4 e6 d4": ("new", None),
        "e4 c5 Nf3": ("new", None),
    }
    conflict = next(c for c in p["conflicts"] if set(c["moves"]) == {"c3", "Nf3"})
    assert conflict["existing"] == [1] and p["stats"]["new"] == 2 and p["stats"]["duplicates"] == 1


def test_merge_keeps_chapter_indexes_stable(client: TestClient) -> None:
    rep = _create(client, [["e4", "e5", "Nf3"], ["e4", "c5", "c3"]], training=True)
    rid, lid = rep["id"], rep["lesson_id"]
    before = {r["lesson"]: r["id"] for r in db.rows("SELECT id, lesson FROM lines")}
    assert lessons.chapter_plies(lid, 0)[-1]["san"] == "Nf3"
    chapters = [{"moves": ["e4", "e5", "Nf3", "Nc6", "Bc4"], "notes": {"3.Bc4": "Italian."}},
                {"moves": ["e4", "c5", "c3"]}, {"moves": ["e4", "e6", "d4"]}]
    r = client.post(f"/api/repertoires/{rid}/merge", json={"chapters": chapters, "add_to_training": True}).json()
    assert {k: r[k] for k in ("added", "extended", "skipped")} == {"added": 1, "extended": 1, "skipped": 1}
    page = client.get(f"/api/lessons/{lid}").json()
    assert [[p["san"] for p in ch["plies"]] for ch in page["chapters"]] == [
        ["e4", "e5", "Nf3", "Nc6", "Bc4"], ["e4", "c5", "c3"], ["e4", "e6", "d4"]]
    assert page["chapters"][0]["plies"][4]["note"] == "Italian."  # cache cleared: the extended moves show at once
    after = {r["lesson"]: r["id"] for r in db.rows("SELECT id, lesson FROM lines")}
    assert after[f"{lid}:0"] == before[f"{lid}:0"] and after[f"{lid}:1"] == before[f"{lid}:1"]
    assert f"{lid}:2" in after and r["lines"] == [after[f"{lid}:2"]]  # only the new chapter is added to training
    assert client.post(f"/api/repertoires/{rid}/merge", json={"chapters": [{"moves": ["e4", "Ke7"]}]}).status_code == 400
    assert client.post("/api/repertoires/999/merge", json={"chapters": [{"moves": ["e4"]}]}).status_code == 404


def test_shared_export_keeps_title_side_and_tags(client: TestClient) -> None:
    rep = _create(client, [["e4", "c6", "d4", "d5"], ["d4", "d5"]], side="b")
    client.patch(f"/api/repertoires/{rep['id']}", json={"title": "Caro & friends", "tags": ["Solid", "Low theory"]})
    r = client.get(f"/api/repertoires/{rep['id']}/pgn", params={"download": 1})
    assert r.headers["content-disposition"] == 'attachment; filename="caro-friends.pgn"'
    assert '[Second "repertoire"]' in r.text and '[Side "black"]' in r.text and '[Tags "Solid; Low theory"]' in r.text
    assert client.get(f"/api/repertoires/{rep['id']}/pgn").headers["content-disposition"].startswith("inline")
    text = r.text.replace('[Orientation "black"]', '[Orientation "white"]')  # the Second headers win
    back = repertoire.parse_pgn(text, "auto", [])
    assert back["title"] == "Caro & friends" and back["side"] == "b" and not back["side_guessed"]
    assert {"Solid", "Low theory"} <= set(back["tags"])
    assert [c["moves"] for c in back["chapters"]] == [["e4", "c6", "d4", "d5"], ["d4", "d5"]]


# ------------------------------------------------------------------------------ pathological PGN (freeze regression)


def _pathological_pgn(n_games: int, n_plies: int = 60) -> str:
    """A PGN where every move of a knight-shuttle main line carries ~19 one-move side lines, so each game
    has ~1200 root-to-leaf paths. Fast to build, and (before the cap) quadratic to fold."""
    b0 = chess.Board()
    b1 = chess.Board()
    b1.push_san("Nf3")
    b2 = chess.Board()
    b2.push_san("Nf3")
    b2.push_san("Nf6")
    b3 = chess.Board()
    b3.push_san("Nf3")
    b3.push_san("Nf6")
    b3.push_san("Ng1")
    boards = [b0, b1, b2, b3]
    mains = ["Nf3", "Nf6", "Ng1", "Ng8"]
    games = []
    for i in range(n_games):
        parts = []
        for p in range(n_plies):
            board = boards[p % 4]
            main = mains[p % 4]
            side = [board.san(m) for m in board.legal_moves if board.san(m) != main]
            fm = p // 2 + 1
            if p % 2 == 0:
                parts.append(f"{fm}. {main}")
                for s in side:
                    parts.append(f"({fm}. {s})")
            else:
                parts.append(main)
                for s in side:
                    parts.append(f"({fm}... {s})")
        parts.append("*")
        games.append(f'[Event "g{i}"]\n\n' + " ".join(parts))
    return "\n\n".join(games)


def test_parse_pgn_pathological_finishes_quickly() -> None:
    text = _pathological_pgn(130)  # ~1.6 MB, >600 lines
    assert len(text.encode()) < repertoire.MAX_PGN_BYTES
    start = time.monotonic()
    p = repertoire.parse_pgn(text, "w", [])
    assert time.monotonic() - start < 3.0
    assert p["stats"]["chapters"] <= repertoire.MAX_CHAPTERS
    assert any("cut" in w for w in p["warnings"])  # the PGN was cut, not silently truncated


def test_finish_prefix_fold_matches_old_output() -> None:
    # A short line that is a prefix of two longer lines merges into the first (longest, then earliest).
    out = repertoire.finish("w", [
        {"title": "b", "moves": ["e4", "e5", "Nf3"], "notes": {"2.Nf3": "NF3"}},
        {"title": "c", "moves": ["e4", "e5", "Nc3"], "notes": {"2.Nc3": "NC3"}},
        {"title": "a", "moves": ["e4", "e5"], "notes": {"1.e4": "SHORT"}},
    ], [])
    assert [(c["moves"], c["title"]) for c in out] == [(["e4", "e5", "Nf3"], "b"), (["e4", "e5", "Nc3"], "c")]
    assert out[0]["notes"] == {"1.e4": "SHORT", "2.Nf3": "NF3"}
    assert out[1]["notes"] == {"2.Nc3": "NC3"}

    # A chain of prefixes folds every note into the single longest kept line.
    out = repertoire.finish("w", [
        {"title": "c", "moves": ["e4", "e5", "Nf3", "Nc6", "Bc4"], "notes": {"3.Bc4": "C"}},
        {"title": "b", "moves": ["e4", "e5", "Nf3"], "notes": {"2.Nf3": "B"}},
        {"title": "a", "moves": ["e4", "e5"], "notes": {"1.e4": "A"}},
    ], [])
    assert [(c["moves"], c["title"]) for c in out] == [(["e4", "e5", "Nf3", "Nc6", "Bc4"], "c")]
    assert out[0]["notes"] == {"1.e4": "A", "2.Nf3": "B", "3.Bc4": "C"}


# ------------------------------------------------------------------------------ delete re-links shared lines


def test_delete_repertoire_relinks_line_shared_with_builtin_lesson(client: TestClient) -> None:
    italian = lessons.LESSONS[0]
    san = [p["san"] for p in lessons.plies_of(italian["chapters"][0])]
    rep = _create(client, [san], training=True)
    rid, lid = rep["id"], rep["lesson_id"]
    line_id = db.required("SELECT id FROM lines WHERE lesson = ?", (f"{lid}:0",))["id"]

    # Adding the identical built-in chapter reuses the same line (COALESCE keeps its first link).
    assert training.lesson_add("italian", training.LessonAdd(chapter=0))["ids"] == [line_id]
    assert db.required("SELECT lesson FROM lines WHERE id = ?", (line_id,))["lesson"] == f"{lid}:0"
    epds = [e for e in training._line_epds(db.required("SELECT * FROM lines WHERE id = ?", (line_id,)))
            if e != chess.Board().epd()]
    assert epds
    for e in epds:
        assert db.one("SELECT 1 FROM drills WHERE source = 'line' AND epd = ?", (e,))

    r = client.delete(f"/api/repertoires/{rid}")
    assert r.status_code == 200 and r.json() == {"ok": True, "lines_removed": 0}
    row = db.one("SELECT * FROM lines WHERE id = ?", (line_id,))
    assert row is not None and row["lesson"] == "italian:0"
    for e in epds:
        assert db.one("SELECT 1 FROM drills WHERE source = 'line' AND epd = ?", (e,))  # drills survive


def test_delete_repertoire_deletes_unshared_line(client: TestClient) -> None:
    rep = _create(client, [["e4", "e5", "Nf3"]], training=True)
    line_id = db.required("SELECT id FROM lines WHERE lesson = ?", (f"u{rep['id']}:0",))["id"]
    assert client.delete(f"/api/repertoires/{rep['id']}").json() == {"ok": True, "lines_removed": 1}
    assert db.one("SELECT * FROM lines WHERE id = ?", (line_id,)) is None


# ------------------------------------------------------------------------------ user_lessons generation race


def test_user_lessons_does_not_cache_stale_generation(monkeypatch: pytest.MonkeyPatch) -> None:
    c = db.connect()
    c.execute("INSERT INTO repertoires(side,title,summary,ideas,tags,source,created_at,updated_at) "
              "VALUES ('w','R','','[]','[]','pgn',0,0)")
    rid = c.execute("SELECT id FROM repertoires").fetchone()[0]
    c.execute("INSERT INTO rep_chapters(rep_id,ord,title,moves,notes) VALUES (?,0,'','e4','{}')", (rid,))
    c.commit()
    lessons.invalidate()

    real_rows = db.rows
    calls = 0

    def rows(sql: str, args: tuple = ()) -> list[dict]:
        nonlocal calls
        calls += 1
        if calls == 2:  # invalidate between the two queries, before the result is cached
            lessons.invalidate()
        return real_rows(sql, args)

    monkeypatch.setattr(db, "rows", rows)
    first = lessons.user_lessons()
    assert str(db.DB_PATH) not in lessons._user_cache  # generation changed: nothing cached
    assert first and first[0]["id"] == f"u{rid}"

    monkeypatch.setattr(db, "rows", real_rows)
    second = lessons.user_lessons()
    assert str(db.DB_PATH) in lessons._user_cache
    assert [x["id"] for x in second] == [x["id"] for x in first]


# ------------------------------------------------------------------------------ concurrent merge


def test_concurrent_merges_get_distinct_ords(client: TestClient) -> None:
    rep = _create(client, [["e4", "e5", "Nf3"]])
    rid = rep["id"]
    barrier = threading.Barrier(2)
    results: list[int] = []

    def do_merge(moves: list[str]) -> None:
        barrier.wait()
        r = client.post(f"/api/repertoires/{rid}/merge", json={"chapters": [{"moves": moves}]})
        results.append(r.status_code)

    t1 = threading.Thread(target=do_merge, args=(["e4", "c5", "Nf3"],))
    t2 = threading.Thread(target=do_merge, args=(["d4", "d5", "c4"],))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert results == [200, 200]
    ords = [r["ord"] for r in db.rows("SELECT ord FROM rep_chapters WHERE rep_id = ? ORDER BY ord", (rid,))]
    assert ords == [0, 1, 2] and len(set(ords)) == 3


def test_delete_rolls_back_as_one_transaction(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    rep = _create(client, [["e4", "e5", "Nf3"], ["d4", "d5", "c4"]], training=True)
    rid = rep["id"]

    def boom(lid: int, c) -> None:  # noqa: ANN001 - test double
        raise RuntimeError("boom")

    monkeypatch.setattr(training, "_delete_line", boom)
    with pytest.raises(RuntimeError, match="boom"):
        client.delete(f"/api/repertoires/{rid}")
    # the rollback left everything in place
    assert db.one("SELECT * FROM repertoires WHERE id = ?", (rid,))
    assert len(db.rows("SELECT * FROM rep_chapters WHERE rep_id = ?", (rid,))) == 2
    assert len(db.rows("SELECT * FROM lines WHERE lesson LIKE ?", (f"u{rid}:%",))) == 2


def test_line_plies_is_bounded_cache() -> None:
    assert lessons.line_plies.cache_info().maxsize == 2048


# ------------------------------------------------------------------------------ restore safety


def _make_backup(tmp_path: Path, *, teacher: dict[str, str] | None = None, symlink: str | None = None) -> Path:
    import sqlite3

    seed = tmp_path / "seed.db"
    conn = sqlite3.connect(seed)
    try:
        for table in cli.REQUIRED_TABLES:
            conn.execute(f"CREATE TABLE {table} (id INTEGER)")
        conn.commit()
    finally:
        conn.close()
    archive = tmp_path / "backup.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        data = seed.read_bytes()
        info = tarfile.TarInfo("coach.db")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
        for name, content in (teacher or {}).items():
            info = tarfile.TarInfo(f"teacher/{name}")
            b = content.encode()
            info.size = len(b)
            tar.addfile(info, io.BytesIO(b))
        if symlink:
            info = tarfile.TarInfo(f"teacher/{symlink}")
            info.type = tarfile.SYMTYPE
            info.linkname = "target"
            info.size = 0
            tar.addfile(info)
    return archive


def _dead_pid() -> int:
    p = subprocess.Popen(["true"])
    p.wait()
    return p.pid


def test_restore_refuses_while_second_running(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("SECOND_DATA_DIR", str(data))
    monkeypatch.setenv("SECOND_PORT", "0")  # never probe the owner's live server on 8765
    monkeypatch.delenv("SECOND_DB", raising=False)
    monkeypatch.delenv("COACH_DB", raising=False)
    (data / "second.pid").write_text(str(os.getpid()))  # this test process is alive
    archive = _make_backup(tmp_path)
    with pytest.raises(RuntimeError, match=r"Second is running \(pid \d+\)\. Stop it first"):
        cli.restore(archive)
    assert not (data / "coach.db").exists()


def test_restore_allows_stale_pid(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("SECOND_DATA_DIR", str(data))
    monkeypatch.setenv("SECOND_PORT", "0")
    monkeypatch.delenv("SECOND_DB", raising=False)
    monkeypatch.delenv("COACH_DB", raising=False)
    (data / "second.pid").write_text(str(_dead_pid()))
    archive = _make_backup(tmp_path)
    out = cli.restore(archive)
    assert out == data / "coach.db" and out.exists()


def test_restore_moves_stale_wal_when_db_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("SECOND_DATA_DIR", str(data))
    monkeypatch.setenv("SECOND_PORT", "0")
    monkeypatch.delenv("SECOND_DB", raising=False)
    monkeypatch.delenv("COACH_DB", raising=False)
    (data / "coach.db-wal").write_bytes(b"stale wal")
    (data / "coach.db-shm").write_bytes(b"stale shm")
    archive = _make_backup(tmp_path)
    cli.restore(archive)
    assert (data / "coach.db").exists()
    assert not (data / "coach.db-wal").exists() and not (data / "coach.db-shm").exists()
    assert list(data.glob("coach.db-wal.bak-*")) and list(data.glob("coach.db-shm.bak-*"))


def test_backup_same_day_does_not_overwrite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import re

    data = tmp_path / "data"
    monkeypatch.setenv("SECOND_DATA_DIR", str(data))
    monkeypatch.delenv("SECOND_DB", raising=False)
    monkeypatch.delenv("COACH_DB", raising=False)
    monkeypatch.setattr(db, "DB_PATH", paths.db_path())
    monkeypatch.setattr(db._local, "conn", None, raising=False)
    db.init()
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    first = cli.backup(out_dir)
    second = cli.backup(out_dir)
    assert first != second and first.exists() and second.exists()
    assert re.search(r"-\d{6}\.tar\.gz$", second.name)


def test_restore_skips_symlinks_in_teacher(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    data = tmp_path / "data"
    monkeypatch.setenv("SECOND_DATA_DIR", str(data))
    monkeypatch.setenv("SECOND_PORT", "0")
    monkeypatch.delenv("SECOND_DB", raising=False)
    monkeypatch.delenv("COACH_DB", raising=False)
    archive = _make_backup(tmp_path, teacher={"s.jsonl": "hello"}, symlink="link")
    out = cli.restore(archive)
    assert (out.parent / "teacher" / "s.jsonl").read_text() == "hello"
    assert not (out.parent / "teacher" / "link").exists()  # symlink skipped, not extracted
    assert "Skipping teacher/link (a link)" in capsys.readouterr().err


# ------------------------------------------------------------------------------ coordinator follow-ups
def _row(sql: str, args: tuple = ()) -> dict:
    row = db.one(sql, args)
    assert row is not None, sql
    return dict(row)


def test_merge_extending_a_chapter_extends_its_training_line(client: TestClient) -> None:
    rep = _create(client, [["e4", "e5", "Nf3"]], training=True)
    rid, lid = rep["id"], rep["lesson_id"]
    line = _row("SELECT id, moves FROM lines WHERE lesson = ?", (f"{lid}:0",))
    assert line["moves"] == "e2e4 e7e5 g1f3"
    nf3 = _row("SELECT epd, box FROM drills WHERE line_move = 'g1f3'")
    db.connect().execute("UPDATE drills SET box = 3 WHERE epd = ?", (nf3["epd"],))
    db.connect().commit()
    chapters = [{"moves": ["e4", "e5", "Nf3", "Nc6", "Bc4"]}]
    r = client.post(f"/api/repertoires/{rid}/merge", json={"chapters": chapters}).json()
    assert r["extended"] == 1
    after = _row("SELECT id, moves FROM lines WHERE lesson = ?", (f"{lid}:0",))
    assert after["id"] == line["id"] and after["moves"] == "e2e4 e7e5 g1f3 b8c6 f1c4"
    assert _row("SELECT box FROM drills WHERE epd = ?", (nf3["epd"],))["box"] == 3  # progress kept
    assert _row("SELECT 1 AS ok FROM drills WHERE line_move = 'f1c4'")  # the new move is trained


def test_restore_failure_leaves_current_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import tarfile

    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("SECOND_DATA_DIR", str(data))
    monkeypatch.setenv("SECOND_PORT", "0")
    monkeypatch.delenv("SECOND_DB", raising=False)
    monkeypatch.delenv("COACH_DB", raising=False)
    (data / "coach.db").write_bytes(b"current")
    bad = tmp_path / "bad.tar.gz"
    with tarfile.open(bad, "w:gz") as tar:
        tar.add(tmp_path / "data" / "coach.db", arcname="teacher/x.jsonl")  # no coach.db inside
    with pytest.raises(ValueError):
        cli.restore(bad, force=True)
    assert (data / "coach.db").read_bytes() == b"current"
    assert not list(data.glob("*.bak-*")) and not list(data.glob("*.tmp-*"))


def test_throttle_sleeps_outside_its_lock(monkeypatch: pytest.MonkeyPatch) -> None:
    t = repertoire.Throttle(gap=1.0)
    seen: list[bool] = []
    monkeypatch.setattr(repertoire.time, "sleep", lambda s: seen.append(t.lock.locked()))
    t.wait()
    t.wait()
    t.wait()
    assert seen and not any(seen)  # nobody sleeps while holding the lock
    assert t.last - repertoire.time.monotonic() > 1.0  # the third caller got a slot two gaps out


def test_opening_build_stops_at_the_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_explorer(monkeypatch)
    monkeypatch.setattr(repertoire, "OPENING_DEADLINE", -1.0)
    out = repertoire.build_from_opening("b", eco_pgn="1. e4 c6", max_plies=8)
    assert any("Stopped early" in w for w in out["warnings"])
