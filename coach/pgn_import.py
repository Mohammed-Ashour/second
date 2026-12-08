"""Import games from PGN text: ChessUp board exports, over-the-board games, other apps.

ChessUp has no public API, but its app exports PGN (one game or many). Those files have a few quirks
that this module tolerates: non-standard promotion notation (``g7xg8Q+``), missing or ``?`` dates,
and player names that are just a profile name or an AI level.
"""

from __future__ import annotations

import calendar
import hashlib
import io
import re
import time

import chess
import chess.pgn

from coach import db
from coach.importers import START_FEN, _score, store_game

SOURCES = {"chessup": "ChessUp", "pgn": "PGN"}
AI_RE = re.compile(r"\b(chessup|bot|ai|computer|cpu|engine|stockfish|level|lvl|maia|pawn)\b|^\?$|^$", re.IGNORECASE)


class _Builder(chess.pgn.GameBuilder):
    """Keeps going past a move it can't read instead of dropping the rest of the file."""

    def parse_san(self, board: chess.Board, san: str) -> chess.Move:
        try:
            return board.parse_san(san)
        except ValueError:
            cleaned = re.sub(r"[x=\-+#!?]", "", san)
            m = re.fullmatch(r"([a-h][1-8])([a-h][1-8])([QRBNqrbn])?", cleaned)
            if m:
                move = chess.Move.from_uci((m[1] + m[2] + (m[3] or "")).lower())
                if move in board.legal_moves:
                    return move
            raise


def _played_at(h: chess.pgn.Headers) -> int:
    for dk, tk in (("UTCDate", "UTCTime"), ("Date", "Time"), ("EndDate", "EndTime")):
        d = h.get(dk, "")
        m = re.fullmatch(r"(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2})", d)
        if not m:
            continue
        t = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", h.get(tk, "") or "")
        hh, mm, ss = (int(t[1]), int(t[2]), int(t[3] or 0)) if t else (12, 0, 0)
        try:
            return calendar.timegm((int(m[1]), int(m[2]), int(m[3]), hh, mm, ss))
        except (ValueError, OverflowError):
            continue
    return int(time.time())


def _time_class(tc: str | None) -> str:
    m = re.fullmatch(r"(\d+)(?:\+(\d+))?", (tc or "").strip())
    if not m:
        return "otb"
    est = int(m[1]) + 40 * int(m[2] or 0)
    return "bullet" if est < 180 else "blitz" if est < 480 else "rapid" if est < 1500 else "classical"


def _elo(h: chess.pgn.Headers, key: str) -> int | None:
    v = h.get(key, "")
    return int(v) if v.isdigit() else None


def my_names() -> set[str]:
    names = {n.strip().lower() for n in db.setting("pgn_names").split(",") if n.strip()}
    names |= {r["username"].lower() for r in db.rows("SELECT username FROM accounts")}
    return names


def _side(white: str, black: str, color: str, names: set[str]) -> str | None:
    if color in ("w", "b"):
        return color
    w, b = white.strip().lower(), black.strip().lower()
    if w in names and b not in names:
        return "w"
    if b in names and w not in names:
        return "b"
    # Playing the board's AI: you are the side that isn't the computer.
    w_ai, b_ai = bool(AI_RE.search(white.strip())), bool(AI_RE.search(black.strip()))
    if b_ai and not w_ai:
        return "w"
    if w_ai and not b_ai:
        return "b"
    return None


def import_pgn(text: str, source: str = "chessup", color: str = "auto") -> dict:
    """Store every game in ``text``. Returns counts plus a reason for each game that was skipped."""
    source = source if source in SOURCES else "pgn"
    names = my_names()
    stream = io.StringIO(text.replace("\r\n", "\n"))
    added = dupes = 0
    skipped: list[str] = []
    n = 0
    while True:
        game = chess.pgn.read_game(stream, Visitor=_Builder)
        if game is None:
            break
        n += 1
        h = game.headers
        white, black = h.get("White", "?"), h.get("Black", "?")
        label = f"Game {n} ({white} vs {black})"
        if h.get("Variant", "Standard").lower() not in ("standard", "chess", "from position"):
            skipped.append(f"{label}: variant {h['Variant']} isn't supported")
            continue
        moves = [m.uci() for m in game.mainline_moves()]
        if len(moves) < 2:
            skipped.append(f"{label}: no moves")
            continue
        side = _side(white, black, color, names)
        if side is None:
            skipped.append(f"{label}: couldn't tell which side you played. Add your name below or pick White/Black")
            continue
        fen = h.get("FEN")
        start_fen = fen if fen and fen != START_FEN else None
        result = h.get("Result", "*")
        if result == "*":
            end = game.end().board()
            out = end.outcome(claim_draw=True)
            result = out.result() if out else "*"
        played_at = _played_at(h)
        key = f"{source}|{played_at // 86400}|{start_fen or ''}|{' '.join(moves)}"
        gid = f"{source}:{hashlib.sha1(key.encode()).hexdigest()[:16]}"
        row = {
            "id": gid,
            "platform": source,
            "url": None,
            "played_at": played_at,
            "white": white,
            "black": black,
            "white_elo": _elo(h, "WhiteElo"),
            "black_elo": _elo(h, "BlackElo"),
            "user_color": side,
            "result": result,
            "user_score": _score(result, side),
            "time_class": _time_class(h.get("TimeControl")),
            "time_control": h.get("TimeControl"),
            "rated": 0,
            "termination": h.get("Termination"),
            "eco": h.get("ECO"),
            "opening": h.get("Opening"),
            "start_fen": start_fen,
            "moves": moves,
        }
        if game.errors:
            skipped.append(f"{label}: read up to move {len(moves) // 2 + 1}, the rest couldn't be parsed")
        if store_game(row):
            added += 1
        else:
            dupes += 1
    db.connect().commit()
    if n == 0:
        skipped.append("No games found. Paste the PGN text exported from the ChessUp app.")
    return {"games": n, "added": added, "duplicates": dupes, "skipped": skipped}
