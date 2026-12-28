"""SQLite storage. One file, WAL mode, one connection per thread."""

from __future__ import annotations

import math
import os
import sqlite3
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path

from coach import paths
from coach.pi_setup import THINKING

ROOT = paths.REPO_ROOT
DB_PATH: Path = paths.db_path()  # $SECOND_DB / $COACH_DB / <data dir>/coach.db (see coach/paths.py)

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY,
    platform TEXT NOT NULL,             -- lichess | chesscom
    username TEXT NOT NULL,
    profile_url TEXT,
    added_at INTEGER NOT NULL,
    last_sync_at INTEGER,
    last_sync_error TEXT,
    synced_through INTEGER,             -- every game <= this (down to MIN(played_at)) is known imported
    UNIQUE (platform, username COLLATE NOCASE)
);

CREATE TABLE IF NOT EXISTS games (
    id TEXT PRIMARY KEY,                -- lichess:<id> | chesscom:<id> | chessup:<hash> | pgn:<hash> | local:<uuid>
    account_id INTEGER REFERENCES accounts(id) ON DELETE CASCADE,
    platform TEXT NOT NULL,
    url TEXT,
    played_at INTEGER NOT NULL,         -- unix seconds
    white TEXT, black TEXT,
    white_elo INTEGER, black_elo INTEGER,
    user_color TEXT NOT NULL,           -- w | b
    result TEXT,                        -- 1-0 | 0-1 | 1/2-1/2
    user_score REAL,                    -- 1 | 0.5 | 0
    time_class TEXT,                    -- bullet | blitz | rapid | classical | daily | local
    time_control TEXT,
    rated INTEGER,
    termination TEXT,
    eco TEXT,
    opening TEXT,
    start_fen TEXT,                     -- NULL = standard start
    moves TEXT NOT NULL,                -- space separated UCI
    ply_count INTEGER NOT NULL,
    analysed INTEGER NOT NULL DEFAULT 0,-- 0 pending, 1 done, -1 failed
    accuracy REAL,
    n_inaccuracy INTEGER, n_mistake INTEGER, n_blunder INTEGER,
    bot TEXT                            -- the bot's id for games against a bot (Play > Bots), else NULL
);
CREATE INDEX IF NOT EXISTS games_played ON games(played_at DESC);
CREATE INDEX IF NOT EXISTS games_analysed ON games(analysed, played_at DESC);

-- Engine evaluations, shared across games (openings repeat a lot).
CREATE TABLE IF NOT EXISTS positions (
    epd TEXT PRIMARY KEY,               -- FEN without move counters
    sf_cp INTEGER,                      -- white POV centipawns (NULL if mate)
    sf_mate INTEGER,                    -- white POV mate distance (NULL if cp)
    sf_best TEXT,                       -- UCI
    sf_pv TEXT,                         -- UCI line
    sf_depth INTEGER,
    pawn_best TEXT,
    pawn_top TEXT,                      -- JSON [[uci, prob], ...]
    pawn_wp REAL                        -- white POV
);

CREATE TABLE IF NOT EXISTS moves (
    game_id TEXT NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    ply INTEGER NOT NULL,               -- 0-based half-move index
    epd TEXT NOT NULL,                  -- position before the move
    uci TEXT NOT NULL,
    san TEXT NOT NULL,
    by_user INTEGER NOT NULL,
    wp_before REAL,                     -- mover POV, best play
    wp_after REAL,                      -- mover POV, after the move played
    loss REAL,
    class TEXT,                         -- best | good | inaccuracy | mistake | blunder
    pawn_found INTEGER,                 -- Pawn's one-glance move == Stockfish best
    PRIMARY KEY (game_id, ply)
);
CREATE INDEX IF NOT EXISTS moves_epd ON moves(epd);
CREATE INDEX IF NOT EXISTS moves_user_class ON moves(by_user, class);

CREATE TABLE IF NOT EXISTS drills (
    id INTEGER PRIMARY KEY,
    epd TEXT NOT NULL UNIQUE,
    fen TEXT NOT NULL,
    played TEXT NOT NULL,               -- the move you played (UCI)
    best TEXT NOT NULL,
    loss REAL NOT NULL,
    ply INTEGER NOT NULL,
    kind TEXT NOT NULL,                 -- pattern | calculation
    game_id TEXT,
    times_seen INTEGER NOT NULL DEFAULT 1,  -- how often you've reached this position in games
    box INTEGER NOT NULL DEFAULT 0,
    due_at INTEGER NOT NULL,
    reps INTEGER NOT NULL DEFAULT 0,
    lapses INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    suspended INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS drills_due ON drills(suspended, due_at);

CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);

-- Positions you saved ("I like this, keep it"), from any board or a teacher answer.
CREATE TABLE IF NOT EXISTS saved (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL DEFAULT 'position',  -- position | explanation
    title TEXT NOT NULL,
    fen TEXT NOT NULL,
    epd TEXT NOT NULL,
    start_fen TEXT,
    moves TEXT NOT NULL DEFAULT '',     -- UCI from start_fen to fen, when known
    side TEXT NOT NULL DEFAULT 'w',
    note TEXT NOT NULL DEFAULT '',
    href TEXT NOT NULL DEFAULT '',      -- where it was saved from
    drill_id INTEGER,                   -- set once it's been turned into a drill
    created_at INTEGER NOT NULL
);

-- Teacher chats: questions about a position, answered by a language model (through pi) that checks lines with Stockfish.
CREATE TABLE IF NOT EXISTS teacher_chats (
    id TEXT PRIMARY KEY,                -- also the pi session id
    title TEXT NOT NULL,
    epd TEXT NOT NULL,                  -- the position the chat started from
    fen TEXT NOT NULL,                  -- the position it's about now (follows the board)
    context TEXT,                       -- JSON: the page's context for the current position
    known TEXT NOT NULL DEFAULT '[]',   -- JSON: moves Stockfish or the board vouched for in this chat
    model TEXT NOT NULL,
    cost REAL NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS teacher_chats_epd ON teacher_chats(epd);
CREATE TABLE IF NOT EXISTS teacher_messages (
    id INTEGER PRIMARY KEY,
    chat_id TEXT NOT NULL REFERENCES teacher_chats(id) ON DELETE CASCADE,
    role TEXT NOT NULL,                 -- user | assistant
    content TEXT NOT NULL,
    fen TEXT,
    model TEXT,
    checks TEXT,                        -- JSON: [{san, ok, uci}] for the moves in an answer
    cost REAL NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);
-- Teacher model calls outside a chat, failed ones included. They count toward teacher_daily_cap like answers do.
CREATE TABLE IF NOT EXISTS teacher_usage (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,                 -- plan
    model TEXT NOT NULL,
    cost REAL NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS teacher_usage_at ON teacher_usage(created_at);

-- Lines you saved from the analysis board or the repertoire page, trained move by move.
CREATE TABLE IF NOT EXISTS opening_paths (
    lesson TEXT NOT NULL, moves TEXT NOT NULL, PRIMARY KEY (lesson, moves)
);
CREATE TABLE IF NOT EXISTS opening_reviews (
    epd TEXT PRIMARY KEY, preferred TEXT, streak INTEGER NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0, due INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS lines (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    side TEXT NOT NULL,                 -- w | b: the side you train
    start_fen TEXT,                     -- NULL = standard start
    moves TEXT NOT NULL,                -- space separated UCI
    source TEXT NOT NULL DEFAULT 'analysis',  -- analysis | repertoire
    analysis_id INTEGER,
    reps INTEGER NOT NULL DEFAULT 0,
    perfect INTEGER NOT NULL DEFAULT 0, -- runs with no mistakes
    last_trained_at INTEGER,
    created_at INTEGER NOT NULL
);

-- Opening repertoires you imported (PGN, Lichess study, your own games). Served as lessons with id "u<id>".
-- Chapters are only appended, or extended in place by a merge, so "u<id>:<ord>" in lines.lesson stays valid.
CREATE TABLE IF NOT EXISTS repertoires (
    id INTEGER PRIMARY KEY AUTOINCREMENT,   -- AUTOINCREMENT: a deleted repertoire's lesson id is never reused
    side TEXT NOT NULL,                 -- w | b
    title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    ideas TEXT NOT NULL DEFAULT '[]',   -- JSON list of strings
    tags TEXT NOT NULL DEFAULT '[]',    -- JSON list of strings
    source TEXT NOT NULL,               -- pgn | lichess | games
    source_ref TEXT,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS rep_chapters (
    id INTEGER PRIMARY KEY,
    rep_id INTEGER NOT NULL REFERENCES repertoires(id) ON DELETE CASCADE,
    ord INTEGER NOT NULL,               -- chapter index in the lesson
    title TEXT NOT NULL,
    moves TEXT NOT NULL,                -- space separated SAN from the standard start
    notes TEXT NOT NULL DEFAULT '{}',   -- JSON {"3.Bc4": "text", "3...Bc5": "text"}
    annotations TEXT NOT NULL DEFAULT '[]', -- JSON [{ply, arrows: [{from, to, color}], squares: [{square, color}]}]
    UNIQUE (rep_id, ord)
);
-- AI-drafted opening plans you kept, one per chapter (coach/plans.py). Shown only while source_hash still matches.
CREATE TABLE IF NOT EXISTS opening_plans (
    lesson TEXT NOT NULL,               -- lesson id: "italian" or "u<repertoire id>"
    chapter INTEGER NOT NULL,           -- chapter index in the lesson
    rep_id INTEGER REFERENCES repertoires(id) ON DELETE CASCADE,  -- NULL for a built-in lesson
    plan TEXT NOT NULL,                 -- JSON
    source_hash TEXT NOT NULL,          -- the chapter content it was drafted from
    model TEXT,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (lesson, chapter)
);

-- Analysis boards (a move tree) you saved.
CREATE TABLE IF NOT EXISTS analyses (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    root_fen TEXT NOT NULL,
    tree TEXT NOT NULL,                 -- JSON {children: [{uci, san, children: [...]}]}
    side TEXT NOT NULL DEFAULT 'w',     -- board orientation / your side
    game_id TEXT,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);

-- Bots you designed or imported (Play > Bots > Create a bot). id "u-<slug>-<4 hex>", never a built-in's id;
-- data is the full character JSON in the coach/data/bots.json format (see coach/bots.py).
CREATE TABLE IF NOT EXISTS user_bots (
    id TEXT PRIMARY KEY,
    data TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);

DROP TABLE IF EXISTS conversions;  -- the old "won positions" page, removed

-- Board vision trainer runs.
CREATE TABLE IF NOT EXISTS vision (
    id INTEGER PRIMARY KEY,
    mode TEXT NOT NULL,                 -- find | name | colour | knight | bishop
    side TEXT NOT NULL,                 -- w | b | random
    score INTEGER NOT NULL,
    errors INTEGER NOT NULL DEFAULT 0,
    at INTEGER NOT NULL
);

-- One row per day you trained, for the streak.
CREATE TABLE IF NOT EXISTS activity (
    day TEXT PRIMARY KEY,               -- YYYY-MM-DD, local time
    exercises INTEGER NOT NULL DEFAULT 0,
    correct INTEGER NOT NULL DEFAULT 0
);

-- What you practised, one row per puzzle answer or line run, for the Home activity feed.
-- Vision rounds, games, saved items and teacher questions have their own tables and are read from there.
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    at INTEGER NOT NULL,
    kind TEXT NOT NULL,                 -- puzzle | line
    ref INTEGER,                        -- drills.id | lines.id
    ok INTEGER,                         -- 1 solved / perfect run, 0 not, NULL unknown (backfilled)
    detail TEXT                         -- JSON
);
CREATE INDEX IF NOT EXISTS events_at ON events(at DESC);
"""

# Columns added after the first release: (table, column, definition).
MIGRATIONS = [
    ("moves", "motif", "TEXT"),
    ("drills", "motif", "TEXT"),
    ("drills", "source", "TEXT NOT NULL DEFAULT 'game'"),  # game | line
    ("drills", "line_move", "TEXT"),  # the move your saved line plays here
    ("lines", "lesson", "TEXT"),  # "<lesson id>:<chapter index>" for lines added from a lesson
    ("teacher_messages", "diagrams", "TEXT"),
    ("teacher_messages", "revised", "INTEGER NOT NULL DEFAULT 0"),  # 1: rewritten after failing the Stockfish check
    ("accounts", "synced_through", "INTEGER"),
    ("games", "bot", "TEXT"),
    ("rep_chapters", "annotations", "TEXT NOT NULL DEFAULT '[]'"),  # the PGN author's arrows and circles
]

DEFAULT_SETTINGS = {
    "sf_depth": "14",
    "sf_threads": "1",
    "workers": str(max(1, min(4, (os.cpu_count() or 2) // 2))),
    "sf_hash_mb": "32",
    "analysis_max_ply": "0",  # 0 = whole game
    "auto_sync_hours": "6",
    "lichess_token": "",
    "stockfish_path": "",
    "pgn_names": "",  # comma separated: your name(s) in imported PGN files
    "drill_backlog": "recent",  # recent: only recent or repeated mistakes are drilled; all: every mistake ever
    "drill_recent_games": "30",
    "teacher_model": "",  # pi model: provider/id; empty = pick a small fast one pi can use (then saved here)
    "teacher_thinking": "low",  # pi thinking level: off, minimal, low, medium, high, xhigh, max
    "teacher_pi_path": "",  # empty = $SECOND_PI or `pi` on PATH
    "teacher_daily_cap": "150",  # questions per day
    "teacher_memory": "off",
    "teacher_questions": "off",
    "teacher_notes": "",
    "bot_model": "",  # pi model for the bots' chat; empty = a fast cheap one pi can use
    "bot_chat": "on",  # off = the bots only use their canned lines
    "bot_daily_cap": "300",  # model-written bot lines per day; 0 = no limit
}

# Validation for every key in DEFAULT_SETTINGS: (kind, ...) where kind is "int"/"float" with (min, max),
# "enum" with the allowed values, or "str" with a maximum length. Numeric bounds mirror the inputs in
# coach/static/app.js (sf_depth 8-30, workers/sf_threads 1-16, sf_hash_mb 16-4096, auto_sync_hours and
# teacher_daily_cap from 0, analysis_max_ply from 0); where the frontend sets no maximum, one is chosen here.
SETTING_SPEC: dict[str, tuple] = {
    "sf_depth": ("int", 8, 30),
    "sf_threads": ("int", 1, 16),
    "workers": ("int", 1, 16),
    "sf_hash_mb": ("int", 16, 4096),
    "analysis_max_ply": ("int", 0, 400),
    "auto_sync_hours": ("float", 0, 168),
    "lichess_token": ("str", 500),
    "stockfish_path": ("str", 500),
    "pgn_names": ("str", 500),
    "drill_backlog": ("enum", ("recent", "all")),
    "drill_recent_games": ("int", 5, 500),
    "teacher_model": ("str", 500),
    "teacher_thinking": ("enum", THINKING),
    "teacher_pi_path": ("str", 500),
    "teacher_daily_cap": ("int", 0, 10000),
    "teacher_memory": ("enum", ("on", "off")),
    "teacher_questions": ("enum", ("on", "off")),
    "teacher_notes": ("str", 4000),
    "bot_model": ("str", 500),
    "bot_chat": ("enum", ("on", "off")),
    "bot_daily_cap": ("int", 0, 10000),
}


def _as_int(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if math.isfinite(value) and value.is_integer() else None
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        try:
            f = float(s)
        except ValueError:
            return None
        return int(f) if math.isfinite(f) and f.is_integer() else None
    return None


def _as_float(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return float(value)
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        try:
            f = float(s)
        except ValueError:
            return None
        return f if math.isfinite(f) else None
    return None


def validate_settings(values: Mapping[str, object]) -> tuple[dict[str, str], dict[str, str]]:
    """Validate known settings, returning (normalised values to store, {key: error}). Unknown keys are ignored."""
    clean: dict[str, str] = {}
    errors: dict[str, str] = {}
    for key, value in values.items():
        spec = SETTING_SPEC.get(key)
        if spec is None:
            continue
        kind = spec[0]
        if kind == "int":
            n = _as_int(value)
            if n is None or not spec[1] <= n <= spec[2]:
                errors[key] = f"Must be a whole number between {spec[1]} and {spec[2]}."
            else:
                clean[key] = str(n)
        elif kind == "float":
            f = _as_float(value)
            if f is None or not spec[1] <= f <= spec[2]:
                errors[key] = f"Must be a number between {spec[1]} and {spec[2]}."
            else:
                clean[key] = str(int(f)) if f.is_integer() else repr(f)
        elif kind == "enum":
            if not isinstance(value, str) or value.strip() not in spec[1]:
                errors[key] = f"Must be one of: {', '.join(spec[1])}."
            else:
                clean[key] = value.strip()
        elif not isinstance(value, str):
            errors[key] = "Must be text."
        elif len(value) > spec[1]:
            errors[key] = f"Must be at most {spec[1]} characters."
        else:
            clean[key] = value
    return clean, errors

_local = threading.local()


def connect() -> sqlite3.Connection:
    c = getattr(_local, "conn", None)
    if c is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
        c.execute("PRAGMA foreign_keys=ON")
        _local.conn = c
    return c


def init() -> None:
    c = connect()
    c.executescript(SCHEMA)
    added_checkpoint = False
    for table, col, decl in MIGRATIONS:
        have = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
        if col not in have:
            c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
            if (table, col) == ("accounts", "synced_through"):
                added_checkpoint = True
    if added_checkpoint:
        # Existing data predates the checkpoint, so it is assumed complete down from MAX(played_at).
        c.execute(
            "UPDATE accounts SET synced_through = (SELECT MAX(played_at) FROM games WHERE account_id = accounts.id) "
            "WHERE synced_through IS NULL"
        )
    c.execute("CREATE INDEX IF NOT EXISTS games_bot ON games(bot, played_at DESC)")  # after the migration adds bot
    # Games played here only (records against Pawn and Stockfish), so imported games stay out of those scans.
    c.execute("CREATE INDEX IF NOT EXISTS games_local ON games(bot, played_at DESC) WHERE platform = 'local'")
    # Your moves with a motif, per game (Home's training-focus strip asks "did this motif show up in game X?").
    c.execute(
        "CREATE INDEX IF NOT EXISTS moves_user_motif ON moves(game_id, motif) WHERE by_user = 1 AND motif IS NOT NULL"
    )
    for k, v in DEFAULT_SETTINGS.items():
        c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (k, v))
    if not c.execute("SELECT 1 FROM settings WHERE key = 'events_backfilled'").fetchone():
        # Before the events log, only the last run of each line was kept: start the feed from those.
        c.execute(
            """INSERT INTO events(at, kind, ref, ok, detail)
               SELECT last_trained_at, 'line', id, NULL, NULL FROM lines WHERE last_trained_at IS NOT NULL"""
        )
        c.execute("INSERT INTO settings(key, value) VALUES ('events_backfilled', '1')")
    c.commit()
    if not c.execute("SELECT 1 FROM settings WHERE key = 'game_bots_backfilled'").fetchone():
        _backfill_game_bots(c)
        c.execute("INSERT INTO settings(key, value) VALUES ('game_bots_backfilled', '1')")
        c.commit()
    # After the bot backfill, which finds games against a bot by their "vs <name>" opening.
    if not c.execute("SELECT 1 FROM settings WHERE key = 'local_openings_backfilled'").fetchone():
        _backfill_local_openings(c)
        c.execute("INSERT INTO settings(key, value) VALUES ('local_openings_backfilled', '1')")
        c.commit()


# The built-in bots' names before they were renamed (their ids moved too, see coach.bots.RENAMED).
OLD_BOT_NAMES = {"Pip": "private", "Puddle": "psyduk", "Boom": "rico", "Professor Fizz": "kowalski", "Captain Flint": "skipper"}


def _backfill_game_bots(c: sqlite3.Connection) -> None:
    """Games against a bot saved before games.bot existed: find the bot by the opponent's name ("Rico (bot)"), the
    current names first, then the built-ins' old ones. Unknown names stay NULL."""
    found = c.execute(
        """SELECT id, CASE user_color WHEN 'w' THEN black ELSE white END AS opponent FROM games
           WHERE bot IS NULL AND platform = 'local' AND opening LIKE 'vs %'"""
    ).fetchall()
    if not found:
        return
    from coach import bots  # bots reads the database, so only import it when there is something to map

    by_name: dict[str, str] = {}
    for bot_id, bot in bots.load().items():
        by_name.setdefault(bot["name"], bot_id)
    for name, bot_id in OLD_BOT_NAMES.items():
        by_name.setdefault(name, bot_id)
    for r in found:
        opponent = r["opponent"] or ""
        if opponent.endswith(" (bot)") and (bot_id := by_name.get(opponent[: -len(" (bot)")])):
            c.execute("UPDATE games SET bot = ? WHERE id = ?", (bot_id, r["id"]))


def _backfill_local_openings(c: sqlite3.Connection) -> None:
    """Games played here used to store "vs <opponent>" as their opening: name the real opening from the moves (NULL
    for set-up positions or moves no opening covers), so filters and opening stats see it."""
    found = c.execute(
        "SELECT id, start_fen, moves FROM games WHERE platform = 'local' AND opening LIKE 'vs %'"
    ).fetchall()
    if not found:
        return
    from coach.queries import local_opening  # loads the opening book, so only when there is something to name

    for r in found:
        hit = local_opening(r["start_fen"], r["moves"])
        eco, name = hit if hit else (None, None)
        c.execute("UPDATE games SET opening = ?, eco = ? WHERE id = ?", (name, eco, r["id"]))


def get_settings() -> dict[str, str]:
    return {r["key"]: r["value"] for r in connect().execute("SELECT key, value FROM settings")}


def setting(key: str) -> str:
    r = connect().execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return r["value"] if r else DEFAULT_SETTINGS.get(key, "")


def setting_int(key: str) -> int:
    """Stored numeric setting, tolerant of values written before validation existed: unparseable values
    fall back to the default, numeric ones are clamped to the spec bounds."""
    default = _as_int(DEFAULT_SETTINGS.get(key, ""))
    parsed = _as_int(setting(key))
    if parsed is None:
        return default if default is not None else 0
    spec = SETTING_SPEC.get(key)
    if spec is not None and spec[0] == "int":
        return max(spec[1], min(spec[2], parsed))
    return parsed


def setting_float(key: str) -> float:
    """Float counterpart of setting_int."""
    default = _as_float(DEFAULT_SETTINGS.get(key, ""))
    parsed = _as_float(setting(key))
    if parsed is None:
        return default if default is not None else 0.0
    spec = SETTING_SPEC.get(key)
    if spec is not None and spec[0] == "float":
        return max(spec[1], min(spec[2], parsed))
    return parsed


def set_settings(values: dict[str, str]) -> None:
    c = connect()
    for k, v in values.items():
        if k in DEFAULT_SETTINGS:
            c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", (k, str(v)))
    c.commit()


def active_drills() -> str:
    """SQL condition for drills in the queue. By default old one-off mistakes are archived: a drill stays active if
    it's from one of your lines or saved positions, went wrong more than once, is already being learned, or comes
    from one of your most recent games (counted in games, not days, so it works however often you play)."""
    if setting("drill_backlog") == "all":
        return "1 = 1"
    n = setting_int("drill_recent_games")
    return (
        "(source != 'game' OR times_seen >= 2 OR reps > 0 OR game_id IN "
        f"(SELECT id FROM games WHERE platform != 'local' ORDER BY played_at DESC LIMIT {n}))"
    )


def rows(sql: str, args: Sequence[object] = ()) -> list[dict]:
    return [dict(r) for r in connect().execute(sql, args).fetchall()]


def one(sql: str, args: Sequence[object] = ()) -> dict | None:
    r = connect().execute(sql, args).fetchone()
    return dict(r) if r else None


def required(sql: str, args: Sequence[object] = ()) -> dict:
    row = one(sql, args)
    if row is None:
        raise LookupError("Expected a database row")
    return row
