"""SQLite storage. One file, WAL mode, one connection per thread."""

from __future__ import annotations

import os
import sqlite3
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("COACH_DB", ROOT / "data" / "coach.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY,
    platform TEXT NOT NULL,             -- lichess | chesscom
    username TEXT NOT NULL,
    profile_url TEXT,
    added_at INTEGER NOT NULL,
    last_sync_at INTEGER,
    last_sync_error TEXT,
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
    n_inaccuracy INTEGER, n_mistake INTEGER, n_blunder INTEGER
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
"""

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
}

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


def init():
    c = connect()
    c.executescript(SCHEMA)
    for k, v in DEFAULT_SETTINGS.items():
        c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (k, v))
    c.commit()


def get_settings() -> dict[str, str]:
    return {r["key"]: r["value"] for r in connect().execute("SELECT key, value FROM settings")}


def setting(key: str) -> str:
    r = connect().execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return r["value"] if r else DEFAULT_SETTINGS.get(key, "")


def set_settings(values: dict[str, str]):
    c = connect()
    for k, v in values.items():
        if k in DEFAULT_SETTINGS:
            c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", (k, str(v)))
    c.commit()


def rows(sql: str, args=()) -> list[dict]:
    return [dict(r) for r in connect().execute(sql, args).fetchall()]


def one(sql: str, args=()) -> dict | None:
    r = connect().execute(sql, args).fetchone()
    return dict(r) if r else None
