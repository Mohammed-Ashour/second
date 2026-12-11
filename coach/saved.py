"""Saved positions: "I like this, keep it". From any board, or a teacher answer, with your note.

A saved position can become a drill ("find the best move here"), which then joins the spaced-repetition queue.
"""

from __future__ import annotations

import time

import chess
import chess.engine
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from coach import db

router = APIRouter(prefix="/api/saved")


def _app():
    from coach import app  # late import: app imports this module

    return app


class SavedIn(BaseModel):
    title: str = ""
    fen: str
    start_fen: str | None = None
    moves: list[str] = []  # UCI from start_fen to fen, when known
    side: str | None = None  # w | b: your side, for the board's orientation
    note: str = ""
    kind: str = "position"  # position | explanation (a teacher answer)
    href: str = ""  # where it was saved from, e.g. "#/game/…"


@router.post("")
def save(body: SavedIn):
    try:
        b = chess.Board(body.fen)
    except ValueError as e:
        raise HTTPException(400, "bad FEN") from e
    if body.kind not in ("position", "explanation"):
        raise HTTPException(400, "bad kind")
    side = body.side if body.side in ("w", "b") else ("w" if b.turn == chess.WHITE else "b")
    title = body.title.strip()[:200] or f"{'White' if b.turn == chess.WHITE else 'Black'} to move"
    c = db.connect()
    cur = c.execute(
        """INSERT INTO saved(kind, title, fen, epd, start_fen, moves, side, note, href, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            body.kind,
            title,
            b.fen(),
            b.epd(),
            body.start_fen,
            " ".join(body.moves),
            side,
            body.note.strip(),
            body.href[:300],
            int(time.time()),
        ),
    )
    c.commit()
    return {"id": cur.lastrowid}


@router.get("")
def saved():
    rows = db.rows(
        """SELECT s.*, d.box AS drill_box, d.due_at AS drill_due FROM saved s LEFT JOIN drills d ON d.id = s.drill_id
           ORDER BY s.created_at DESC"""
    )
    for r in rows:
        r["moves"] = r["moves"].split() if r["moves"] else []
    return rows


class SavedEdit(BaseModel):
    title: str | None = None
    note: str | None = None


@router.patch("/{sid}")
def edit(sid: int, body: SavedEdit):
    if not db.one("SELECT id FROM saved WHERE id = ?", (sid,)):
        raise HTTPException(404)
    c = db.connect()
    if body.title is not None:
        c.execute("UPDATE saved SET title = ? WHERE id = ?", (body.title.strip()[:200], sid))
    if body.note is not None:
        c.execute("UPDATE saved SET note = ? WHERE id = ?", (body.note.strip(), sid))
    c.commit()
    return {"ok": True}


@router.delete("/{sid}")
def delete(sid: int):
    c = db.connect()
    c.execute("DELETE FROM saved WHERE id = ?", (sid,))
    c.commit()
    return {"ok": True}


@router.post("/{sid}/drill")
def make_drill(sid: int):
    """Turn a saved position into a drill: find Stockfish's best move here."""
    s = db.one("SELECT * FROM saved WHERE id = ?", (sid,))
    if not s:
        raise HTTPException(404)
    b = chess.Board(s["fen"])
    if b.is_game_over():
        raise HTTPException(400, "The game is over in this position.")
    existing = db.one("SELECT id FROM drills WHERE epd = ?", (b.epd(),))
    if existing:
        drill_id = existing["id"]
        db.connect().execute("UPDATE drills SET suspended = 0 WHERE id = ?", (drill_id,))
    else:
        app = _app()
        try:
            with app._interactive_lock:
                info = app._interactive._engine().analyse(b, chess.engine.Limit(depth=18, time=4.0))
        except Exception as e:  # noqa: BLE001
            raise HTTPException(503, str(e)) from e
        best = info["pv"][0].uci()
        now = int(time.time())
        ply = (b.fullmove_number - 1) * 2 + (0 if b.turn == chess.WHITE else 1)
        cur = db.connect().execute(
            """INSERT INTO drills(epd, fen, played, best, loss, ply, kind, game_id, times_seen, box, due_at, created_at, source)
               VALUES (?, ?, '', ?, 0, ?, 'calculation', NULL, 1, 0, ?, ?, 'saved')""",
            (b.epd(), b.fen(), best, ply, now, now),
        )
        drill_id = cur.lastrowid
    db.connect().execute("UPDATE saved SET drill_id = ? WHERE id = ?", (drill_id, sid))
    db.connect().commit()
    return {"drill_id": drill_id}
