"""Your record against each bot: the games.bot column and its one-time backfill, what /api/play/save stores, the
counts, last result and streak, /api/bots and /api/bots/{id}/record, and the record in the chat model's FACTS."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_bots import FAKE_PI, make_bot, write_bots

from coach import bots, db, teacher

MOVES = ["e2e4", "e7e5", "g1f3"]


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "coach.db")
    monkeypatch.setattr(db._local, "conn", None, raising=False)
    db.init()
    path = tmp_path / "bots.json"
    write_bots(path, make_bot(), make_bot(id="rico", name="Rico"))
    monkeypatch.setattr(bots, "BOTS_FILE", path)
    monkeypatch.setattr(bots, "_cache", None)
    monkeypatch.setattr(bots, "_user_cache", None)
    bots._usage.clear()
    teacher.refresh_models()
    yield path
    teacher.refresh_models()
    bots._usage.clear()


@pytest.fixture
def client() -> TestClient:
    from coach.app import app

    return TestClient(app)


@pytest.fixture
def fake_pi(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    pi = bindir / "pi"
    pi.write_text(FAKE_PI)
    pi.chmod(0o755)
    args = tmp_path / "pi-args.txt"
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("FAKE_PI_ARGS", str(args))
    monkeypatch.setenv("FAKE_PI_MODE", "ok")
    monkeypatch.delenv("SECOND_PI", raising=False)
    return args


def prompt_sent(args: Path) -> tuple[str, str]:
    """(system prompt, user prompt) from the fake pi's last run."""
    found = args.read_text().split("\n<<ARG>>\n")
    return found[found.index("--system-prompt") + 1], found[found.index("--") + 1]


def play(client: TestClient, level: str = "bot:testy", result: str = "1-0", color: str = "w", moves: list[str] | None = None) -> str:
    r = client.post("/api/play/save", json={"moves": moves or MOVES, "color": color, "level": level, "result": result})
    assert r.json()["saved"], r.text
    return r.json()["id"]


def bot_of(game_id: str) -> str | None:
    return db.required("SELECT bot FROM games WHERE id = ?", (game_id,))["bot"]


# ------------------------------------------------------------------------------ the column and the backfill


def old_game(gid: str, opponent: str, opening: str, *, color: str = "w", platform: str = "local") -> None:
    white, black = ("You", opponent) if color == "w" else (opponent, "You")
    db.connect().execute(
        """INSERT INTO games(id, platform, played_at, white, black, user_color, result, user_score, opening, moves, ply_count)
           VALUES (?, ?, 1, ?, ?, ?, '1-0', ?, ?, 'e2e4 e7e5', 2)""",
        (gid, platform, white, black, color, 1.0 if color == "w" else 0.0, opening),
    )


def test_backfill_maps_current_and_old_names_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bots, "BOTS_FILE", Path(bots.__file__).parent / "data" / "bots.json")
    monkeypatch.setattr(bots, "_cache", None)
    mine = bots._insert(make_bot(name="Captain Barnacle"))["id"]
    # A database from before games.bot: no column, no backfill yet.
    c = db.connect()
    c.execute("DROP INDEX games_bot")
    c.execute("DROP INDEX games_local")
    c.execute("ALTER TABLE games DROP COLUMN bot")
    c.execute("DELETE FROM settings WHERE key = 'game_bots_backfilled'")
    c.commit()
    old_game("local:rico", "Rico (bot)", "vs Rico")
    old_game("local:boom", "Boom (bot)", "vs Boom", color="b")
    old_game("local:fizz", "Professor Fizz (bot)", "vs Professor Fizz")
    old_game("local:flint", "Captain Flint (bot)", "vs Captain Flint")
    old_game("local:pip", "Pip (bot)", "vs Pip")
    old_game("local:puddle", "Puddle (bot)", "vs Puddle")
    old_game("local:mine", "Captain Barnacle (bot)", "vs Captain Barnacle", color="b")
    old_game("local:gone", "Nobody (bot)", "vs Nobody")
    old_game("local:sf", "Stockfish (depth 4)", "vs Stockfish")
    old_game("local:pawn", "Pawn (club)", "vs Pawn")
    old_game("lichess:x", "Rico (bot)", "vs Rico", platform="lichess")
    c.commit()

    db.init()
    found = {r["id"]: r["bot"] for r in db.rows("SELECT id, bot FROM games")}
    assert found == {
        "local:rico": "rico", "local:boom": "rico", "local:fizz": "kowalski", "local:flint": "skipper",
        "local:pip": "private", "local:puddle": "psyduk", "local:mine": mine,
        "local:gone": None, "local:sf": None, "local:pawn": None, "lichess:x": None,
    }  # fmt: skip
    assert bots.record("rico")["wins"] == 1 and bots.record("rico")["losses"] == 1

    # Once: a later start leaves the column alone.
    db.connect().execute("UPDATE games SET bot = NULL WHERE id = 'local:rico'")
    db.connect().commit()
    db.init()
    assert bot_of("local:rico") is None


def test_fresh_schema_has_the_column() -> None:
    assert "bot" in {r["name"] for r in db.rows("PRAGMA table_info(games)")}
    assert db.setting("game_bots_backfilled") == "1"


# ------------------------------------------------------------------------------ what /api/play/save stores


def test_play_save_stores_the_bot_id(client: TestClient, isolated: Path) -> None:
    assert bot_of(play(client)) == "testy"
    assert bot_of(play(client, "bot:boom")) == "rico"  # an old id from before the rename counts for the renamed bot
    mine = bots._insert(make_bot(name="Captain Barnacle"))["id"]
    assert bot_of(play(client, f"bot:{mine}")) == mine
    assert bot_of(play(client, "club")) is None
    assert bot_of(play(client, "sf:4")) is None


# ------------------------------------------------------------------------------ counting


def test_record_counts_last_and_streak(client: TestClient) -> None:
    empty = bots.record("testy")
    assert empty == {"wins": 0, "draws": 0, "losses": 0, "games": 0, "last": None, "streak": {"kind": None, "n": 0}}
    play(client, result="1-0")  # a win (as White)
    play(client, result="1/2-1/2")
    play(client, result="1-0", color="b")  # a loss (as Black)
    play(client, result="0-1")  # a loss
    play(client, result="*")  # unfinished: doesn't count
    play(client, "bot:rico", result="0-1", color="b")  # a win against Rico
    rec = bots.record("testy")
    assert rec == {"wins": 1, "draws": 1, "losses": 2, "games": 4, "last": "loss", "streak": {"kind": "loss", "n": 2}}
    rico = {"wins": 1, "draws": 0, "losses": 0, "games": 1, "last": "win", "streak": {"kind": "win", "n": 1}}
    assert bots.records() == {"testy": rec, "rico": rico}
    assert bots.record("boom") == bots.record("rico")

    play(client, result="1-0")
    assert bots.record("testy")["streak"] == {"kind": "win", "n": 1} and bots.record("testy")["last"] == "win"


def test_api_lists_records(client: TestClient) -> None:
    play(client, result="0-1")
    listing = {b["id"]: b for b in client.get("/api/bots").json()["bots"]}
    assert listing["testy"]["record"]["losses"] == 1 and listing["testy"]["record"]["games"] == 1
    assert listing["rico"]["record"]["games"] == 0
    r = client.get("/api/bots/testy/record").json()
    assert r == {"bot": "testy", "record": listing["testy"]["record"]}
    assert client.get("/api/bots/boom/record").json()["bot"] == "rico"
    assert client.get("/api/bots/u-deleted-abcd/record").json()["record"]["games"] == 0


def test_engine_records(client: TestClient) -> None:
    """Pawn and Stockfish aren't bots: their records count games by the stored opponent name, all levels together."""
    play(client, "club", result="1-0")  # a win against Pawn
    play(client, "beginner", result="1-0", color="b")  # a loss against Pawn (as Black)
    play(client, "sf:4", result="1/2-1/2")  # a draw against Stockfish
    play(client, "bot:testy", result="1-0")  # a bot game doesn't count for the engines
    play(client, "club", result="*")  # unfinished: doesn't count
    engines = client.get("/api/bots").json()["engines"]
    assert engines["pawn"] == {"wins": 1, "draws": 0, "losses": 1, "games": 2, "last": "loss", "streak": {"kind": "loss", "n": 1}}
    assert engines["stockfish"]["draws"] == 1 and engines["stockfish"]["games"] == 1


# ------------------------------------------------------------------------------ the bot knows


def say(client: TestClient, **body: Any) -> dict:  # noqa: ANN401
    r = client.post("/api/bots/say", json={"bot": "testy", "event": "greet", "moves": [], "user_color": "w", **body})
    assert r.status_code == 200, r.text
    return r.json()


def test_facts_first_game_together(client: TestClient, fake_pi: Path) -> None:
    assert say(client)["source"] == "llm"
    system, prompt = prompt_sent(fake_pi)
    assert "mention your record with the player" in system and "never invent it" in system
    assert "- This is your first game together." in prompt.split("\n\n")[0]  # inside FACTS


def test_facts_carry_the_record_and_streak(client: TestClient, fake_pi: Path) -> None:
    play(client, result="1-0")  # the player wins
    play(client, result="1/2-1/2")
    play(client, result="0-1")  # the bot wins
    play(client, result="0-1")
    say(client)
    facts = prompt_sent(fake_pi)[1].split("\n\n")[0]
    assert "Your record against this player (before this game, 4 games): you won 2, lost 1, drew 1 (last game: you won)." in facts
    assert "You have won the last 2 games in a row." in facts
    assert "first game" not in facts


def test_facts_count_a_saved_finished_game(client: TestClient, fake_pi: Path) -> None:
    moves = ["e2e4", "e7e5", "d1h5"]
    play(client, result="1-0", moves=moves)  # the player (White) won; the Play page saves before the last word
    say(client, event="loss", moves=moves, result="1-0")
    facts = prompt_sent(fake_pi)[1].split("\n\n")[0]
    assert "That was your first game together." in facts and "you lost" in facts

    play(client, result="1-0", moves=moves + ["b8c6"])
    say(client, event="loss", moves=moves + ["b8c6"], result="1-0")
    facts = prompt_sent(fake_pi)[1].split("\n\n")[0]
    assert "(this game included, 2 games): you won 0, lost 2, drew 0 (last game: the player won)." in facts
    assert "The player has won the last 2 games in a row." in facts


def test_draft_greeting_knows_your_bots_record(client: TestClient, fake_pi: Path) -> None:
    raw = make_bot(name="Captain Barnacle")
    mine = bots._insert(raw)["id"]
    play(client, f"bot:{mine}", result="1/2-1/2")
    play(client, f"bot:{mine}", result="1/2-1/2")
    say(client, bot=mine, draft={**raw, "id": mine})
    facts = prompt_sent(fake_pi)[1].split("\n\n")[0]
    assert "drew 2" in facts and "The last 2 games were draws." in facts
    say(client, bot="draft", draft=raw)  # a new bot: no games yet
    assert "first game together" in prompt_sent(fake_pi)[1]


def test_canned_lines_are_unchanged(client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    monkeypatch.setenv("HOME", str(empty))
    monkeypatch.delenv("SECOND_PI", raising=False)
    play(client, result="0-1")
    r = say(client)
    assert r["source"] == "canned" and r["text"] in make_bot()["lines"]["greet"]
