"""Training API: today's session, habits, won positions, saved lines, the analysis board and the blunder check.

Everything you practise goes through the `drills` table, so one spaced-repetition schedule covers
your game mistakes and the lines you saved yourself (`source = 'line'`).
"""

from __future__ import annotations

import io
import json
import sqlite3
import time
from collections.abc import Iterator
from datetime import date, timedelta
from functools import lru_cache
from typing import TypedDict

import chess
import chess.engine
import chess.pgn
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from coach import db, queries
from coach import lessons as lesson_store
from coach.analysis import win_probability, wp_white_from_row
from coach.lessons import all_lessons, chapter_plies, final_fen, get_lesson, variation_catalog
from coach.motifs import MOTIFS
from coach.tags import lesson_tags, move_tags

router = APIRouter(prefix="/api")

SESSION_SIZE = 10
NEW_GAME_DAYS = 21
TIMEOUTS = ("timeout", "outoftime")


def _board(fen: str | None) -> chess.Board:
    try:
        return chess.Board(fen or chess.STARTING_FEN)
    except ValueError as e:
        raise HTTPException(400, "bad FEN") from e


# ------------------------------------------------------------------------------ activity / streak


def record_activity(exercises: int, correct: int) -> None:
    db.connect().execute(
        """INSERT INTO activity(day, exercises, correct) VALUES (?, ?, ?)
           ON CONFLICT(day) DO UPDATE SET exercises = exercises + excluded.exercises, correct = correct + excluded.correct""",
        (date.today().isoformat(), exercises, correct),
    )


def log_event(kind: str, ref: int | None, ok: bool | None, detail: dict | None = None) -> None:
    """One row in the activity feed (see coach/activity.py). The caller commits."""
    db.connect().execute(
        "INSERT INTO events(at, kind, ref, ok, detail) VALUES (?, ?, ?, ?, ?)",
        (int(time.time()), kind, ref, None if ok is None else int(ok), json.dumps(detail) if detail else None),
    )


def streak() -> dict:
    days = {r["day"]: r for r in db.rows("SELECT * FROM activity WHERE exercises > 0")}
    today = date.today()
    d = today if today.isoformat() in days else today - timedelta(days=1)
    n = 0
    while d.isoformat() in days:
        n += 1
        d -= timedelta(days=1)
    t = days.get(today.isoformat())
    last7 = [
        {
            "day": (today - timedelta(days=i)).isoformat(),
            "n": days.get((today - timedelta(days=i)).isoformat(), {}).get("exercises", 0),
        }
        for i in range(6, -1, -1)
    ]
    return {"days": n, "today": t["exercises"] if t else 0, "today_correct": t["correct"] if t else 0, "week": last7}


# ------------------------------------------------------------------------------ habits


class Habit(TypedDict):
    motif: str
    label: str
    advice: str
    count: int
    affected: int
    blunders: int
    share: float


def habits(color: str | None = None, tc: str | None = None, days: int | None = None,
           platform: str | None = None, *, recent: bool = False) -> dict:
    w, a = queries.where(color, tc, days, platform)
    if recent:
        w += " AND g.id IN (SELECT id FROM games WHERE analysed = 1 ORDER BY played_at DESC, id LIMIT 30)"
    rows = db.rows(
        f"""SELECT m.motif, COUNT(*) AS n, SUM(m.class = 'blunder') AS blunders, COUNT(DISTINCT g.id) AS affected
            FROM moves m JOIN games g ON g.id = m.game_id
            WHERE {w} AND m.by_user = 1 AND m.motif IS NOT NULL GROUP BY m.motif""",
        a,
    )
    total = sum(r["n"] for r in rows) or 1
    by = {r["motif"]: r for r in rows}
    out: list[Habit] = []
    for key, (label, advice) in MOTIFS.items():
        r = by.get(key)
        if r:
            out.append(
                {
                    "motif": key,
                    "label": label,
                    "advice": advice,
                    "count": r["n"],
                    "affected": r["affected"],
                    "blunders": r["blunders"],
                    "share": r["n"] / total,
                }
            )
    if recent:
        out.sort(key=lambda item: (item["affected"], item["blunders"], item["count"]), reverse=True)
    else:
        out.sort(key=lambda item: -item["count"])
    games = db.required(
        f"""SELECT COUNT(*) AS games, SUM(g.user_score = 0) AS losses,
               SUM(g.user_score = 0 AND g.termination IN ({",".join("?" * len(TIMEOUTS))})) AS timeouts
            FROM games g WHERE {w}""",
        [*TIMEOUTS, *a],
    )
    return {"motifs": out, "games": games["games"] or 0, "losses": games["losses"] or 0, "timeouts": games["timeouts"] or 0}


@router.get("/habits")
def get_habits(color: str = "", tc: str = "", days: str = "", platform: str = "") -> dict:
    from coach.app import _filters

    return habits(**_filters(color, tc, days, platform))


# ------------------------------------------------------------------------------ today


def _game_brief(gid: str | None) -> dict | None:
    """A game's header for Home. Games against a bot carry "bot_card": the bot as the browser sees it (name, rating,
    colour, portrait), or None when the bot has since been deleted."""
    if not gid:
        return None
    g = db.one(
        """SELECT id, platform, played_at, white, black, white_elo, black_elo, user_color, result, user_score, opening,
                  accuracy, n_mistake, n_blunder, time_class, bot FROM games WHERE id = ?""",
        (gid,),
    )
    if g and g["bot"]:
        from coach import bots

        found = bots.get(g["bot"])
        g["bot_card"] = bots.public(found) if found else None
    return g


def _session_items(ids: list[int]) -> list[dict]:
    """Each position in today's session with how you rated in the game: the class of the move you played there
    (blunder, mistake or inaccuracy), or None for saved lines and positions whose game move has no class."""
    if not ids:
        return []
    marks = {
        r["id"]: r
        for r in db.rows(
            f"""SELECT d.id, d.source, m.class FROM drills d
                LEFT JOIN moves m ON m.game_id = d.game_id AND m.ply = d.ply AND d.source = 'game'
                WHERE d.id IN ({",".join("?" * len(ids))})""",
            ids,
        )
    }
    out = []
    for i in ids:
        r = marks.get(i) or {}
        cls = r.get("class")
        out.append({"id": i, "source": r.get("source"), "class": cls if cls in ("inaccuracy", "mistake", "blunder") else None})
    return out


def _preview(drill_id: int) -> dict | None:
    """The first position of the session, and the game it came from when there is one."""
    d = db.one("SELECT fen, ply, game_id, source FROM drills WHERE id = ?", (drill_id,))
    if not d:
        return None
    game = _game_brief(d["game_id"]) if d["source"] == "game" else None
    return {"fen": d["fen"], "game": game, "move_no": _move_no(d["fen"], d["ply"]) if game else None}


def _move_no(fen: str, ply: int) -> int:
    """The move number shown for a position: its FEN's fullmove number (right for games from a set-up position too),
    or the ply count when the FEN has none."""
    parts = fen.split()
    if len(parts) >= 6 and parts[5].isdigit():
        return int(parts[5])
    return ply // 2 + 1


# One query; each game's EXISTS probe is a lookup in the partial index moves_user_motif (db.init), not a scan of
# every move you've played (moves_user_class).
FOCUS_RECENT_SQL = """SELECT g.id, g.played_at, g.white, g.black, g.white_elo, g.black_elo, g.user_color, g.user_score, g.bot,
           EXISTS (SELECT 1 FROM moves m WHERE m.game_id = g.id AND m.by_user = 1 AND m.motif = ?) AS hit
    FROM games g WHERE g.analysed = 1 ORDER BY g.played_at DESC, g.id LIMIT 30"""


def _focus_recent(motif: str) -> list[dict]:
    """Your last 30 analysed games, oldest first, each marked when the training focus showed up in it."""
    rows = db.rows(FOCUS_RECENT_SQL, (motif,))
    for r in rows:
        r["hit"] = bool(r["hit"])
    return rows[::-1]


@router.get("/today")
def today() -> dict:
    now = int(time.time())
    recent = habits(recent=True)
    tactical = [item for item in recent["motifs"] if item["motif"] != "positional"]
    top = [item["motif"] for item in tactical[:2]]
    picked: list[int] = []

    def take(sql: str, args: list, limit: int) -> None:
        for r in db.rows(sql, args):
            if len(picked) >= SESSION_SIZE or limit <= 0:
                return
            if r["id"] not in picked:
                picked.append(r["id"])
                limit -= 1

    # 1. Key moments of games you haven't reviewed yet (newest game first, in move order).
    new_games = db.rows(
        """SELECT d.game_id, COUNT(*) AS moments, MAX(g.played_at) AS played_at FROM drills d JOIN games g ON g.id = d.game_id
           WHERE d.reps = 0 AND d.suspended = 0 AND d.source = 'game' AND g.played_at >= ? GROUP BY d.game_id
           ORDER BY played_at DESC LIMIT 3""",
        (now - NEW_GAME_DAYS * 86400,),
    )
    for ng in new_games[:2]:
        take(
            "SELECT id FROM drills WHERE game_id = ? AND reps = 0 AND suspended = 0 ORDER BY loss DESC LIMIT 3",
            [ng["game_id"]],
            3,
        )
    # 2. Lines you saved, when due.
    active = db.active_drills()
    take("SELECT id FROM drills WHERE source = 'line' AND suspended = 0 AND due_at <= ? ORDER BY due_at LIMIT 3", [now], 3)
    # 3. Your worst habits, repeated positions and pattern misses first.
    if top:
        take(
            f"""SELECT id FROM drills WHERE suspended = 0 AND {active} AND due_at <= ? AND motif IN ({",".join("?" * len(top))})
                ORDER BY motif = ? DESC, times_seen DESC, kind = 'pattern' DESC, box, loss DESC LIMIT 20""",
            [now, *top, top[0]],
            5,
        )
    # 4. Anything else that's due.
    take(
        f"SELECT id FROM drills WHERE suspended = 0 AND {active} AND due_at <= ? ORDER BY times_seen DESC, box, kind = 'pattern' DESC, loss DESC LIMIT 30",
        [now],
        SESSION_SIZE,
    )

    for ng in new_games:
        ng["game"] = _game_brief(ng["game_id"])
        ng["drill_ids"] = [
            r["id"]
            for r in db.rows(
                "SELECT id FROM drills WHERE game_id = ? AND reps = 0 AND suspended = 0 ORDER BY ply", (ng["game_id"],)
            )
        ]
    due = db.required(
        f"SELECT COUNT(*) AS n, SUM(source = 'line') AS lines FROM drills WHERE suspended = 0 AND {active} AND due_at <= ?",
        (now,),
    )
    h = habits()
    focus = tactical[0] if tactical else None
    return {
        "session": picked,
        "session_items": _session_items(picked),
        "preview": _preview(picked[0]) if picked else None,
        "focus": focus,
        "focus_games": recent["games"],
        "focus_recent": _focus_recent(focus["motif"]) if focus else [],
        "streak": streak(),
        "goal": SESSION_SIZE,
        "due": due["n"] or 0,
        "lines_due": due["lines"] or 0,
        "new_games": new_games,
        "habits": h["motifs"][:3],
        "timeouts": h["timeouts"],
        "losses": h["losses"],
    }


@router.get("/drills/game/{game_id}")
def game_drills(game_id: str) -> list[int]:
    """Your mistakes in one game, as drill ids in move order (for "quiz me on this game")."""
    return [r["id"] for r in db.rows("SELECT id FROM drills WHERE game_id = ? AND suspended = 0 ORDER BY ply", (game_id,))]


def _review_line(board: chess.Board, first: str, pv: str = "") -> list[dict]:
    replies = pv.split()[1:] if pv.split()[:1] == [first] else []
    if not replies:
        after = board.copy(stack=False)
        after.push_uci(first)
        cached = db.one("SELECT sf_pv, sf_best FROM positions WHERE epd = ?", (after.epd(),))
        replies = (cached["sf_pv"] or cached["sf_best"] or "").split() if cached else []
    position = board.copy(stack=False)
    steps = []
    for uci in [first, *replies[:3]]:
        try:
            move = position.parse_uci(uci)
        except ValueError:
            break
        if not move:
            break
        san = position.san(move)
        position.push(move)
        steps.append({"san": san, "uci": uci, "fen": position.fen()})
    return steps


@router.get("/review/{game_id}")
def guided_review(game_id: str) -> dict:
    game = db.one("SELECT moves, start_fen, user_color FROM games WHERE id = ?", (game_id,))
    if not game:
        raise HTTPException(404, "Game not found")
    choices = db.rows(
        """SELECT m.ply, m.uci, m.motif, m.loss, p.sf_best, p.sf_pv FROM moves m
           JOIN positions p ON p.epd = m.epd WHERE m.game_id = ? AND m.by_user = 1
           AND m.class IN ('mistake', 'blunder', 'inaccuracy') AND p.sf_best != m.uci
           ORDER BY m.loss DESC, m.ply LIMIT 3""",
        (game_id,),
    )
    moments = []
    for choice in sorted(choices, key=lambda item: item["ply"]):
        board = _board(game["start_fen"])
        for uci in game["moves"].split()[: choice["ply"]]:
            board.push_uci(uci)
        label, advice = MOTIFS.get(choice["motif"], ("Compare the replies", "Check your opponent's strongest reply before committing."))
        moments.append({
            "fen": board.fen(), "number": board.fullmove_number, "legal": [move.uci() for move in board.legal_moves],
            "label": label, "advice": advice, "loss": choice["loss"],
            "played": _review_line(board, choice["uci"]),
            "better": _review_line(board, choice["sf_best"], choice["sf_pv"] or ""),
        })
    return {"side": game["user_color"], "moments": moments}


# ------------------------------------------------------------------------------ blunder check


class CheckIn(BaseModel):
    fen: str
    uci: str


@router.post("/check-move")
def check_move(body: CheckIn) -> dict:
    """How much a move gives up, and the opponent's best reply. Quick (depth 12) for the play-mode blunder check."""
    from coach import app

    b = _board(body.fen)
    try:
        mv = chess.Move.from_uci(body.uci)
    except ValueError as e:
        raise HTTPException(400, "bad move") from e
    if mv not in b.legal_moves:
        raise HTTPException(400, "illegal move")
    me = b.turn
    after = b.copy(stack=False)
    after.push(mv)
    if after.is_checkmate():
        return {"loss": 0.0, "class": "best", "reply": None}
    try:
        with app._interactive_lock:
            eng = app._interactive._engine()
            best = eng.analyse(b, chess.engine.Limit(depth=12, time=1.5))
            got = eng.analyse(after, chess.engine.Limit(depth=12, time=1.5))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, str(e)) from e
    loss = max(0.0, win_probability(best["score"], me) - win_probability(got["score"], me))
    reply = (got.get("pv") or [None])[0]
    from coach.analysis import classify

    return {
        "loss": loss,
        "class": classify(loss, False),
        "reply": {"uci": reply.uci(), "san": after.san(reply)} if reply else None,
        "reply_line": app._pv_san(after, (got.get("pv") or [])[:6]),
        "best": {"uci": best["pv"][0].uci(), "san": b.san(best["pv"][0])} if best.get("pv") else None,
    }


# ------------------------------------------------------------------------------ analysis board


class FenOnly(BaseModel):
    fen: str


LESSON_DEPTH = 12


def _lesson_score(row: dict) -> dict[str, str | float]:
    mate = row["sf_mate"]
    label = f"{mate:+d}M" if mate is not None else f"{row['sf_cp'] / 100:+.2f}"
    return {"score": label, "white": wp_white_from_row(row)}


@router.post("/lesson-score")
def lesson_score(body: FenOnly) -> dict[str, str | float]:
    board = _board(body.fen)
    if not board.is_valid():
        raise HTTPException(400, "Invalid position")
    outcome = board.outcome()
    if outcome:
        return {"score": outcome.result(), "white": 0.5 if outcome.winner is None else float(outcome.winner)}
    sql = "SELECT sf_cp, sf_mate, sf_depth FROM positions WHERE epd = ?"
    key = (board.epd(),)
    cached = db.one(sql, key)
    if cached and (cached["sf_depth"] or 0) >= LESSON_DEPTH:
        return _lesson_score(cached)
    from coach import app

    try:
        with app._interactive_lock:
            app._interactive.eval_positions([board], LESSON_DEPTH, seconds=0.6)
    except (OSError, RuntimeError, chess.engine.EngineError, TimeoutError) as error:
        raise HTTPException(503, "Stockfish unavailable") from error
    return _lesson_score(db.required(sql, key))


@router.post("/position")
def position(body: FenOnly) -> dict:
    return _position(_board(body.fen))


def _position(b: chess.Board) -> dict:
    out = b.outcome(claim_draw=False)
    return {
        "fen": b.fen(),
        "legal": [m.uci() for m in b.legal_moves],
        "turn": "w" if b.turn == chess.WHITE else "b",
        "check": b.is_check(),
        "over": out is not None,
        "result": out.result() if out else None,
    }


class MoveIn(BaseModel):
    fen: str
    uci: str


@router.post("/move")
def make_move(body: MoveIn) -> dict:
    b = _board(body.fen)
    try:
        mv = chess.Move.from_uci(body.uci)
    except ValueError as e:
        raise HTTPException(400, "bad move") from e
    if mv not in b.legal_moves:
        raise HTTPException(400, "illegal move")
    san = b.san(mv)
    b.push(mv)
    return {"uci": body.uci, "san": san, "epd": b.epd(), **_position(b)}


def _tree_from_node(node: chess.pgn.GameNode) -> list[dict]:
    out = []
    for child in node.variations:
        out.append(
            {
                "uci": child.move.uci(),
                "san": child.san(),
                "comment": " ".join(getattr(child, "comments", None) or [getattr(child, "comment", "")]).strip(),
                "children": _tree_from_node(child),
            }
        )
    return out


class TextIn(BaseModel):
    text: str


@router.post("/pgn/parse")
def parse_pgn(body: TextIn) -> dict:
    """A pasted PGN (variations included) or FEN, as a move tree."""
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "Paste a PGN or a FEN.")
    if "[" not in text and "." not in text and text.count("/") == 7:
        b = _board(text)
        return {"root_fen": b.fen(), "tree": [], "headers": {}, "side": "w" if b.turn else "b", "name": "Position"}
    game = chess.pgn.read_game(io.StringIO(text))
    if game is None or (not game.variations and not game.headers.get("FEN")):
        raise HTTPException(400, "That doesn't look like a PGN or a FEN.")
    h = dict(game.headers)
    root = game.board()
    names = {n.lower() for n in db.setting("pgn_names").split(",") if n.strip()} | {
        r["username"].lower() for r in db.rows("SELECT username FROM accounts")
    }
    side = "b" if h.get("Black", "").lower() in names else "w"
    w, bl = h.get("White", "?"), h.get("Black", "?")
    name = f"{w} vs {bl}" if w != "?" or bl != "?" else (h.get("Opening") or "Pasted game")
    return {
        "root_fen": root.fen(),
        "tree": _tree_from_node(game),
        "headers": h,
        "side": side,
        "name": name,
        "errors": [str(e) for e in game.errors][:3],
    }


@router.get("/analysis/from-game/{game_id}")
def analysis_from_game(game_id: str) -> dict:
    """A game as a move tree, with Stockfish's better move added as a variation at each of your mistakes."""
    g = queries.game_detail(game_id)
    if not g:
        raise HTTPException(404)
    b = chess.Board(g["start_fen"] or chess.STARTING_FEN)
    root: list[dict] = []
    level = root
    for m in g["moves_detail"]:
        node = {"uci": m["uci"], "san": m["san"], "comment": "", "children": []}
        alts = []
        if m["by_user"] and m["class"] in ("mistake", "blunder") and m["best"] and m["best"] != m["uci"]:
            node["comment"] = f"{m['class']}: {MOTIFS.get(m.get('motif') or '', ('',))[0]}".rstrip(": ")
            alts.append({"uci": m["best"], "san": m["best_san"], "comment": "Stockfish's move", "children": []})
        level.append(node)
        level.extend(alts)
        level = node["children"]
        b.push_uci(m["uci"])
    me, opp = (g["white"], g["black"]) if g["user_color"] == "w" else (g["black"], g["white"])
    return {
        "root_fen": g["start_fen"] or chess.STARTING_FEN,
        "tree": root,
        "side": g["user_color"],
        "name": f"{g['white']} vs {g['black']}",
        "game_id": game_id,
        "headers": {"White": g["white"], "Black": g["black"], "Opening": g["opening"] or "", "Opponent": opp, "You": me},
    }


class AnalysisIn(BaseModel):
    id: int | None = None
    name: str
    root_fen: str
    tree: list
    side: str = "w"
    game_id: str | None = None


@router.get("/analyses")
def analyses() -> list[dict]:
    return db.rows("SELECT id, name, root_fen, side, game_id, created_at, updated_at FROM analyses ORDER BY updated_at DESC")


@router.get("/analyses/{aid}")
def get_analysis(aid: int) -> dict:
    a = db.one("SELECT * FROM analyses WHERE id = ?", (aid,))
    if not a:
        raise HTTPException(404)
    a["tree"] = json.loads(a["tree"])
    a["lines"] = db.rows("SELECT id, name, side, moves, reps FROM lines WHERE analysis_id = ?", (aid,))
    return a


@router.post("/analyses")
def save_analysis(body: AnalysisIn) -> dict:
    _board(body.root_fen)
    now = int(time.time())
    c = db.connect()
    tree = json.dumps(body.tree)
    if body.id and db.one("SELECT id FROM analyses WHERE id = ?", (body.id,)):
        c.execute(
            """UPDATE analyses SET name = ?, root_fen = ?, tree = ?, side = ?, game_id = COALESCE(?, game_id), updated_at = ?
               WHERE id = ?""",
            (body.name, body.root_fen, tree, body.side, body.game_id, now, body.id),
        )
        aid = body.id
    else:
        aid = c.execute(
            "INSERT INTO analyses(name, root_fen, tree, side, game_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (body.name, body.root_fen, tree, body.side, body.game_id, now, now),
        ).lastrowid
    c.commit()
    return {"id": aid}


@router.delete("/analyses/{aid}")
def delete_analysis(aid: int) -> dict[str, bool]:
    c = db.connect()
    c.execute("DELETE FROM analyses WHERE id = ?", (aid,))
    c.execute("UPDATE lines SET analysis_id = NULL WHERE analysis_id = ?", (aid,))
    c.commit()
    return {"ok": True}


# ------------------------------------------------------------------------------ saved lines


class LineIn(BaseModel):
    name: str
    side: str
    start_fen: str | None = None
    moves: list[str]
    source: str = "analysis"
    analysis_id: int | None = None
    lesson: str | None = None


def _line_plies(start_fen: str | None, moves: list[str]) -> list[dict]:
    b = _board(start_fen)
    out = []
    for u in moves:
        mv = chess.Move.from_uci(u)
        if mv not in b.legal_moves:
            raise HTTPException(400, f"illegal move {u} in line")
        out.append(
            {
                "fen": b.fen(),
                "epd": b.epd(),
                "uci": u,
                "san": b.san(mv),
                "turn": "w" if b.turn == chess.WHITE else "b",
                "ply": b.ply(),
                "legal": [m.uci() for m in b.legal_moves],
            }
        )
        b.push(mv)
    return out


def create_line(body: LineIn) -> int:
    if body.side not in ("w", "b"):
        raise HTTPException(400, "side must be w or b")
    start = body.start_fen if body.start_fen and body.start_fen != chess.STARTING_FEN else None
    plies = _line_plies(start, body.moves)
    if not any(p["turn"] == body.side for p in plies):
        raise HTTPException(400, "The line has no moves for the side you train.")
    c = db.connect()
    now = int(time.time())
    existing = db.one(
        "SELECT id FROM lines WHERE side = ? AND COALESCE(start_fen, '') = ? AND moves = ?",
        (body.side, start or "", " ".join(body.moves)),
    )
    if existing:
        if body.lesson:
            c.execute("UPDATE lines SET lesson = COALESCE(lesson, ?) WHERE id = ?", (body.lesson, existing["id"]))
            c.commit()
        if body.analysis_id:
            c.execute("UPDATE lines SET analysis_id = ? WHERE id = ?", (body.analysis_id, existing["id"]))
            c.commit()
        return existing["id"]
    lid = c.execute(
        "INSERT INTO lines(name, side, start_fen, moves, source, analysis_id, lesson, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (body.name.strip() or "Line", body.side, start, " ".join(body.moves), body.source, body.analysis_id, body.lesson, now),
    ).lastrowid
    if lid is None:
        raise RuntimeError("Line insert returned no id")
    for p in plies:
        if p["turn"] != body.side or p["epd"] == chess.Board().epd():
            continue  # no drill for the very first move from the standard start
        c.execute(
            """INSERT INTO drills(epd, fen, played, best, loss, ply, kind, source, line_move, box, due_at, created_at)
               VALUES (?, ?, '', ?, 0, ?, 'line', 'line', ?, 0, ?, ?)
               ON CONFLICT(epd) DO UPDATE SET line_move = excluded.line_move""",
            (p["epd"], p["fen"], p["uci"], p["ply"], p["uci"], now, now),
        )
    c.commit()
    return lid


def extend_line(line_id: int, moves: list[str]) -> bool:
    """Grow a training line to a longer move list that starts with its current moves (a repertoire chapter that
    was extended by a merge). Drills are keyed by position, so the progress on the shared moves is kept and only
    the new positions get drills. Returns False if the line is gone or the new moves don't extend it."""
    line = db.one("SELECT * FROM lines WHERE id = ?", (line_id,))
    if not line:
        return False
    old = (line["moves"] or "").split()
    if len(moves) <= len(old) or moves[: len(old)] != old:
        return False
    plies = _line_plies(line["start_fen"], moves)
    c = db.connect()
    now = int(time.time())
    c.execute("UPDATE lines SET moves = ? WHERE id = ?", (" ".join(moves), line_id))
    for p in plies[len(old):]:
        if p["turn"] != line["side"] or p["epd"] == chess.Board().epd():
            continue
        c.execute(
            """INSERT INTO drills(epd, fen, played, best, loss, ply, kind, source, line_move, box, due_at, created_at)
               VALUES (?, ?, '', ?, 0, ?, 'line', 'line', ?, 0, ?, ?)
               ON CONFLICT(epd) DO UPDATE SET line_move = excluded.line_move""",
            (p["epd"], p["fen"], p["uci"], p["ply"], p["uci"], now, now),
        )
    c.commit()
    return True


@router.post("/lines")
def post_line(body: LineIn) -> dict[str, int]:
    return {"id": create_line(body)}


def _line_epds(line: dict, side_only: bool = True) -> list[str]:
    return [p["epd"] for p in _line_plies(line["start_fen"], line["moves"].split()) if not side_only or p["turn"] == line["side"]]


@lru_cache(maxsize=256)
def _line_summary(start_fen: str | None, moves: str, side: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    board = _board(start_fen)
    epds, notation = [], []
    for uci in moves.split():
        if board.turn == (side == "w"):
            epds.append(board.epd())
        notation.append(board.san_and_push(board.parse_uci(uci)))
    return tuple(epds), tuple(notation)


def _position_batches(keys: list[str]) -> Iterator[tuple[list[str], str]]:
    for offset in range(0, len(keys), 900):
        batch = keys[offset : offset + 900]
        yield batch, ",".join("?" * len(batch))


@router.get("/lines")
def get_lines() -> list[dict]:
    rows = db.rows("SELECT * FROM lines ORDER BY last_trained_at IS NOT NULL, last_trained_at, created_at DESC")
    if not rows:
        return []
    summaries = [_line_summary(row["start_fen"], row["moves"], row["side"]) for row in rows]
    keys = {epd for epds, _ in summaries for epd in epds}
    now = int(time.time())
    due: set[str] = set()
    for batch, marks in _position_batches(list(keys)):
        sql = f"SELECT epd FROM drills WHERE suspended = 0 AND due_at <= ? AND epd IN ({marks})"
        due.update(row["epd"] for row in db.rows(sql, [now, *batch]))
    for r, (epds, notation) in zip(rows, summaries, strict=True):
        r["positions"] = len(epds)
        r["due"] = len(due.intersection(epds))
        r["san"] = list(notation)
        r["tags"] = [] if r["start_fen"] else move_tags(r["side"], r["san"])
    return rows


@router.get("/lines/{lid}")
def get_line(lid: int) -> dict:
    r = db.one("SELECT * FROM lines WHERE id = ?", (lid,))
    if not r:
        raise HTTPException(404)
    r["plies"] = _line_plies(r["start_fen"], r["moves"].split())
    if r.get("lesson"):
        lid_, idx = r["lesson"].split(":")
        source = get_lesson(lid_)
        if source and 0 <= int(idx) < len(source["chapters"]):
            notes = {p["uci"] + str(i): p["note"] for i, p in enumerate(chapter_plies(lid_, int(idx)))}
            for i, p in enumerate(r["plies"]):
                p["note"] = notes.get(p["uci"] + str(i), "")
            r["lesson_title"] = source["title"]
    b = _board(r["start_fen"])
    for u in r["moves"].split():
        b.push_uci(u)
    r["final_fen"] = b.fen()
    return r


class LineResult(BaseModel):
    mistakes: int


@router.post("/lines/{lid}/result")
def line_result(lid: int, body: LineResult) -> dict[str, bool]:
    r = db.one("SELECT * FROM lines WHERE id = ?", (lid,))
    if not r:
        raise HTTPException(404)
    c = db.connect()
    c.execute(
        "UPDATE lines SET reps = reps + 1, perfect = perfect + ?, last_trained_at = ? WHERE id = ?",
        (int(body.mistakes == 0), int(time.time()), lid),
    )
    record_activity(1, int(body.mistakes == 0))
    log_event("line", lid, body.mistakes == 0, {"mistakes": body.mistakes})
    c.commit()
    return {"ok": True}


@router.delete("/lines/{lid}")
def delete_line(lid: int) -> dict[str, bool]:
    c = db.connect()
    _delete_line(lid, c)
    c.commit()
    return {"ok": True}


def _delete_line(lid: int, c: sqlite3.Connection) -> None:
    """Delete a line and any drills nothing else uses, without committing (joins the caller's transaction)."""
    r = c.execute("SELECT * FROM lines WHERE id = ?", (lid,)).fetchone()
    if not r:
        raise HTTPException(404)
    c.execute("DELETE FROM lines WHERE id = ?", (lid,))
    still = set()
    for other in c.execute("SELECT * FROM lines"):
        still.update(_line_epds(other))
    for e in _line_epds(r):
        if e in still:
            continue
        c.execute("DELETE FROM drills WHERE epd = ? AND source = 'line'", (e,))
        c.execute("UPDATE drills SET line_move = NULL WHERE epd = ?", (e,))


# ------------------------------------------------------------------------------ repertoire


@router.get("/repertoire")
def repertoire(color: str = "", tc: str = "", days: str = "", platform: str = "") -> dict:
    """Opening positions you keep getting wrong, each as a line from the start to the better move."""
    from coach.app import _filters

    leaks = queries.repeated_mistakes(**_filters(color, tc, days, platform), max_ply=20, min_missed=2, limit=12)
    out = []
    for lk in leaks:
        if not lk["best"]:
            continue
        path = None
        for gid in lk["game_ids"]:
            g = db.one("SELECT start_fen, moves, opening FROM games WHERE id = ?", (gid,))
            m = db.one("SELECT ply FROM moves WHERE game_id = ? AND epd = ? ORDER BY ply LIMIT 1", (gid, lk["epd"]))
            if g and m and not g["start_fen"]:
                path = g["moves"].split()[: m["ply"]]
                lk["opening"] = g["opening"]
                break
        if path is None:
            continue
        moves = [*path, lk["best"]]
        plies = _line_plies(None, moves)
        lk["line"] = moves
        lk["line_san"] = [p["san"] for p in plies]
        lk["tags"] = move_tags(lk["side"], lk["line_san"])
        lk["saved"] = db.one(
            "SELECT id FROM lines WHERE side = ? AND start_fen IS NULL AND moves = ?", (lk["side"], " ".join(moves))
        )
        out.append(lk)
    return {"leaks": out, "lines": get_lines()}


# ------------------------------------------------------------------------------ opening lessons


def _entry_ply(lesson: dict, idx: int) -> int:
    """How many plies into a chapter before it's this chapter and not a sibling (at least 2)."""
    mine = [p["uci"] for p in chapter_plies(lesson["id"], idx)]
    need = 2
    for j in range(len(lesson["chapters"])):
        if j == idx:
            continue
        other = [p["uci"] for p in chapter_plies(lesson["id"], j)]
        common = 0
        while common < min(len(mine), len(other)) and mine[common] == other[common]:
            common += 1
        need = max(need, common + 1)
    return min(need, len(mine))


def _chapter_stats(lesson: dict, idx: int, games: list[dict]) -> dict:
    """How your games went in this line: how often you reached it, and where you left it."""
    plies = chapter_plies(lesson["id"], idx)
    line = [p["uci"] for p in plies]
    entry = _entry_ply(lesson, idx)
    reached, scores, completed = 0, [], 0
    left: dict[tuple[int, str], int] = {}
    ids: list[str] = []
    for g in games:
        mv = g["moves"].split()
        k = 0
        while k < min(len(mv), len(line)) and mv[k] == line[k]:
            k += 1
        if k < entry:
            continue
        reached += 1
        ids.append(g["id"])
        if g["user_score"] is not None:
            scores.append(g["user_score"])
        if k >= len(line):
            completed += 1
        elif k < len(mv) and plies[k]["turn"] == lesson["side"]:
            left[(k, mv[k])] = left.get((k, mv[k]), 0) + 1
    deviations = []
    for (k, u), n in sorted(left.items(), key=lambda x: -x[1])[:3]:
        b = chess.Board(plies[k]["fen"])
        try:
            played = b.san(chess.Move.from_uci(u))
        except (ValueError, AssertionError):
            continue
        deviations.append({"ply": k, "label": plies[k]["label"], "book": plies[k]["san"], "played": played, "count": n})
    return {
        "reached": reached,
        "score": sum(scores) / len(scores) if scores else None,
        "completed": completed,
        "deviations": deviations,
        "entry": entry,
        "game_ids": ids[:20],
    }


def _book_moves(side: str) -> frozenset[tuple[str, str]]:
    """Every (position, move) you play in any lesson for this side."""
    return _book_moves_for(side, lesson_store.cache_key())


@lru_cache(maxsize=8)
def _book_moves_for(side: str, _key: tuple[str, int]) -> frozenset[tuple[str, str]]:
    return frozenset(
        (p["epd"], p["uci"])
        for lesson in all_lessons()
        if lesson["side"] == side
        for i in range(len(lesson["chapters"]))
        for p in chapter_plies(lesson["id"], i)
        if p["turn"] == side
    )


def _lesson_deviations(lesson: dict, games: list[dict]) -> dict:
    """Match each game against every chapter; where you left the book on your own move, and how often."""
    lines = [[p["uci"] for p in chapter_plies(lesson["id"], i)] for i in range(len(lesson["chapters"]))]
    reached, scores, completed = 0, [], 0
    left: dict[tuple[str, str], dict] = {}
    for g in games:
        mv = g["moves"].split()
        best_k, best_i = 0, 0
        for i, line in enumerate(lines):
            k = 0
            while k < min(len(mv), len(line)) and mv[k] == line[k]:
                k += 1
            if k > best_k:
                best_k, best_i = k, i
        if best_k < 2:
            continue
        line = lines[best_i]
        if best_k < min(len(line), len(mv)):
            p = chapter_plies(lesson["id"], best_i)[best_k]
            if p["turn"] == lesson["side"] and (p["epd"], mv[best_k]) in _book_moves(lesson["side"]):
                continue  # you followed another lesson's line: this game belongs there
        reached += 1
        if g["user_score"] is not None:
            scores.append(g["user_score"])
        if best_k >= len(line):
            completed += 1
            continue
        if best_k >= len(mv):
            continue
        p = chapter_plies(lesson["id"], best_i)[best_k]
        if p["turn"] != lesson["side"]:
            continue  # your opponent left the book: not your mistake
        key = (p["epd"], mv[best_k])
        if key not in left:
            b = chess.Board(p["fen"])
            try:
                played = b.san(chess.Move.from_uci(mv[best_k]))
            except (ValueError, AssertionError):
                continue
            path = chapter_plies(lesson["id"], best_i)[:best_k]
            left[key] = {
                "path": [q["label"] if q["turn"] == "w" or i == 0 else q["san"] for i, q in enumerate(path)],
                "label": p["label"],
                "book": p["san"],
                "book_uci": p["uci"],
                "played": played,
                "played_uci": mv[best_k],
                "fen": p["fen"],
                "chapter": best_i,
                "count": 0,
                "scores": [],
            }
        left[key]["count"] += 1
        if g["user_score"] is not None:
            left[key]["scores"].append(g["user_score"])
    devs = sorted(left.values(), key=lambda d: -d["count"])[:6]
    for d in devs:
        sc = d.pop("scores")
        d["score"] = sum(sc) / len(sc) if sc else None
    return {
        "reached": reached,
        "score": sum(scores) / len(scores) if scores else None,
        "completed": completed,
        "deviations": devs,
    }


def _lesson_games(side: str) -> list[dict]:
    return db.rows(
        "SELECT id, moves, user_score FROM games WHERE user_color = ? AND start_fen IS NULL ORDER BY played_at DESC", (side,)
    )


def _tags(lesson: dict) -> list[str]:
    firsts = [[p["san"] for p in chapter_plies(lesson["id"], i)[:2]] for i in range(len(lesson["chapters"]))]
    return lesson_tags(lesson, firsts)


def _added(lesson_id: str) -> dict[int, dict]:
    rows = db.rows("SELECT id, lesson, reps, perfect, last_trained_at FROM lines WHERE lesson LIKE ?", (f"{lesson_id}:%",))
    return {int(r["lesson"].split(":")[1]): r for r in rows}


@router.get("/branches")
def branches(side: str = "w", path: str = "", saved_only: bool = False) -> dict:
    if side not in ("w", "b"):
        raise HTTPException(400, "Choose White or Black")
    board = chess.Board()
    moves = path.split()
    notation = []
    for uci in moves:
        try:
            move = board.parse_uci(uci)
        except ValueError as error:
            raise HTTPException(400, "Invalid opening path") from error
        if not move:
            raise HTTPException(400, "Invalid opening path")
        notation.append(board.san(move))
        board.push(move)
    depth = len(moves)
    history = queries.tree(board.epd(), color=side)
    options = {item["uci"]: {"san": item["san"], "games": item["games"], "errors": item["errors"]} for item in history["moves"]}
    lines = db.rows("SELECT id, name, moves, reps, perfect FROM lines WHERE side = ? AND start_fen IS NULL", (side,))
    saved = {line["moves"]: line for line in lines}
    chapters = []
    notes = []

    def add(sequence: list[str], title: str, lesson_id: str | None = None, chapter: int = 0) -> None:
        if sequence[:depth] != moves:
            return
        line = saved.get(" ".join(sequence))
        if saved_only and not line:
            return
        if depth:
            chapters.append({"title": title, "lesson": lesson_id, "chapter": chapter, "line": line})
        if depth == len(sequence):
            return
        uci = sequence[depth]
        option = options.setdefault(uci, {"san": board.san(chess.Move.from_uci(uci)), "games": 0, "errors": 0})
        option["branches"] = option.get("branches", 0) + 1
        if line:
            option["saved"] = option.get("saved", 0) + 1
            option["runs"] = option.get("runs", 0) + line["reps"]
            option["perfect"] = option.get("perfect", 0) + line["perfect"]

    catalog = set()
    for lesson in all_lessons():
        if lesson["side"] != side:
            continue
        for index, chapter in enumerate(lesson["chapters"]):
            plies = chapter_plies(lesson["id"], index)
            sequence = [ply["uci"] for ply in plies]
            if sequence[:depth] != moves or (saved_only and " ".join(sequence) not in saved):
                continue
            catalog.add(" ".join(sequence))
            add(sequence, f"{lesson['title']}: {chapter['title']}", lesson["id"], index)
            if depth and plies[depth - 1]["note"]:
                notes.append(plies[depth - 1]["note"])
            if depth == len(plies):
                notes.extend(lesson["ideas"])
    for sequence, line in saved.items():
        if sequence not in catalog:
            add(sequence.split(), line["name"])
    return {
        **position(FenOnly(fen=board.fen())), "notation": notation, "notes": list(dict.fromkeys(notes)),
        "options": [{"uci": uci, **option} for uci, option in options.items()], "chapters": chapters,
        "saved_count": len(saved),
    }


@router.get("/lessons")
def lessons() -> list[dict]:
    games = {"w": _lesson_games("w"), "b": _lesson_games("b")}
    out = []
    for lesson in all_lessons():
        added = _added(lesson["id"])
        dv = _lesson_deviations(lesson, games[lesson["side"]])
        out.append(
            {
                "id": lesson["id"],
                "side": lesson["side"],
                "title": lesson["title"],
                "summary": lesson["summary"],
                "chapters": len(lesson["chapters"]),
                "added": len(added),
                "trained": sum(1 for r in added.values() if r["reps"]),
                "reached": dv["reached"],
                "score": dv["score"],
                "left_book": sum(d["count"] for d in dv["deviations"]),
                "first": chapter_plies(lesson["id"], 0)[0]["san"],
                "entry": " ".join(ply["uci"] for ply in chapter_plies(lesson["id"], 0)[:2]),
                "tags": _tags(lesson),
                "custom": bool(lesson.get("custom")),
                **({"rep_id": lesson["rep_id"], "source": lesson["source"]} if lesson.get("custom") else {}),
            }
        )
    return out


def _lesson_or_404(lesson_id: str) -> dict:
    lesson = get_lesson(lesson_id)
    if not lesson:
        raise HTTPException(404)
    return lesson


class OpeningPath(BaseModel):
    moves: list[str]
    prefer: bool = False


def _opening_paths(lesson_id: str) -> Iterator[tuple[list[str], bool]]:
    lesson = get_lesson(lesson_id)
    if not lesson:
        raise HTTPException(404)
    for index in range(len(lesson["chapters"])):
        yield [ply["uci"] for ply in chapter_plies(lesson_id, index)], False
    for row in db.rows("SELECT moves FROM opening_paths WHERE lesson = ?", (lesson_id,)):
        yield row["moves"].split(), True


@lru_cache(maxsize=256)
def _opening_path(moves: tuple[str, ...]) -> tuple[list[dict], list[str]]:
    board = chess.Board()
    positions = [{"epd": board.epd(), **_position(board)}]
    notation = []
    for uci in moves:
        notation.append(board.san_and_push(board.parse_uci(uci)))
        positions.append({"epd": board.epd(), **_position(board)})
    return positions, notation


def _opening_graph(lesson_id: str) -> tuple[dict[str, dict], list[dict]]:
    nodes: dict[str, dict] = {}
    personal = []
    for moves, saved in _opening_paths(lesson_id):
        positions, notation = _opening_path(tuple(moves))
        for index, uci in enumerate(moves):
            state = positions[index]
            epd = state["epd"]
            if epd not in nodes:
                nodes[epd] = {**state, "path": moves[:index], "notation": notation[:index], "choices": {}, "children": {}}
            nodes[epd]["choices"][uci] = notation[index]
            nodes[epd]["children"][uci] = positions[index + 1]["epd"]
        if saved:
            personal.append({"moves": moves, "notation": notation, "end": positions[-1], "epd": positions[-1]["epd"]})
    return nodes, personal


@router.get("/lessons/{lesson_id}/branches")
def opening_nodes(lesson_id: str) -> dict:
    nodes, personal = _opening_graph(lesson_id)
    side = _lesson_or_404(lesson_id)["side"]
    for node in nodes.values():
        if node["turn"] == side:
            node["review"] = {}
        else:
            node["history"] = []
    scores = {}
    for batch, marks in _position_batches(list(nodes)):
        for row in db.rows(f"SELECT * FROM opening_reviews WHERE epd IN ({marks})", batch):
            if "review" in nodes[row["epd"]]:
                nodes[row["epd"]]["review"] = row
        for row in db.rows(f"SELECT epd, sf_cp, sf_mate FROM positions WHERE sf_depth >= ? AND epd IN ({marks})",
                           [LESSON_DEPTH, *batch]):
            scores[row["epd"]] = _lesson_score(row)
        history = db.rows(
            f"""SELECT m.epd, m.uci, m.san, COUNT(*) AS games FROM moves m JOIN games g ON g.id=m.game_id
                WHERE g.user_color=? AND m.by_user=0 AND m.epd IN ({marks})
                GROUP BY m.epd, m.uci ORDER BY games DESC, m.uci""", [side, *batch])
        for item in history:
            parent = nodes[item.pop("epd")]
            if "history" not in parent:
                continue
            parent["history"].append(item)
            child = nodes.get(parent["children"].get(item["uci"]))
            if child:
                child["games"] = child.get("games", 0) + item["games"]
    return {"nodes": nodes, "personal": personal, "scores": scores}


@router.post("/lessons/{lesson_id}/branches")
def save_opening(lesson_id: str, body: OpeningPath) -> dict:
    paths = list(_opening_paths(lesson_id))
    starts = {moves[0] for moves, personal in paths if not personal and moves}
    if not 1 <= len(body.moves) <= 100 or body.moves[0] not in starts:
        raise HTTPException(400, "Start from this opening and use at most 100 plies.")
    board = chess.Board()
    for uci in body.moves:
        epd = board.epd()
        if board.is_game_over() or uci not in [move.uci() for move in board.legal_moves]:
            raise HTTPException(400, "Illegal branch move")
        board.push_uci(uci)
    if board.turn == (_lesson_or_404(lesson_id)["side"] == "w"):
        raise HTTPException(400, "Finish with your response.")
    with db.connect() as conn:
        if not any(moves[:len(body.moves)] == body.moves for moves, _ in paths):
            conn.execute("INSERT OR IGNORE INTO opening_paths VALUES (?, ?)", (lesson_id, " ".join(body.moves)))
        if body.prefer:
            conn.execute("""INSERT INTO opening_reviews(epd, preferred) VALUES (?, ?)
                            ON CONFLICT(epd) DO UPDATE SET preferred = excluded.preferred""", (epd, body.moves[-1]))
    return opening_nodes(lesson_id)


@router.delete("/lessons/{lesson_id}/branches")
def remove_opening(lesson_id: str, body: OpeningPath) -> dict:
    with db.connect() as conn:
        conn.execute("DELETE FROM opening_paths WHERE lesson=? AND moves=?", (lesson_id, " ".join(body.moves)))
    return opening_nodes(lesson_id)


@router.post("/lessons/{lesson_id}/answer")
def opening_answer(lesson_id: str, body: MoveIn) -> dict:
    epd = _board(body.fen).epd()
    nodes, _ = _opening_graph(lesson_id)
    node = nodes.get(epd)
    if not node or node["turn"] != _lesson_or_404(lesson_id)["side"] or body.uci not in node["legal"]:
        raise HTTPException(400, "Not a practice move")
    result = None
    grade = "Repertoire move"
    if body.uci not in node["choices"]:
        result = check_move(CheckIn(fen=node["fen"], uci=body.uci))
        grade = "Sound alternative" if result["loss"] <= 0.03 else (
            "Mistake" if result["class"] in ("mistake", "blunder") else "Playable inaccuracy")
    correct = not result or result["loss"] <= 0.03
    review = db.one("SELECT streak FROM opening_reviews WHERE epd = ?", (epd,))
    streak = (review["streak"] if review else 0) + 1 if correct else 0
    due = int(time.time()) + ([600, 86400, 3*86400, 7*86400, 14*86400, 30*86400][min(streak, 5)])
    with db.connect() as conn:
        conn.execute("""INSERT INTO opening_reviews(epd, streak, attempts, due) VALUES (?, ?, 1, ?)
                        ON CONFLICT(epd) DO UPDATE SET streak=excluded.streak, attempts=attempts+1, due=excluded.due""",
                     (epd, streak, due))
    return {"grade": grade, "correct": correct, "engine": result, "review": db.one(
        "SELECT * FROM opening_reviews WHERE epd = ?", (epd,))}


@router.get("/lessons/{lesson_id}")
def lesson(lesson_id: str) -> dict:
    L = _lesson_or_404(lesson_id)
    games = _lesson_games(L["side"])
    added = _added(lesson_id)
    chapters = []
    for i, ch in enumerate(L["chapters"]):
        chapters.append(
            {
                "index": i,
                "title": ch["title"],
                "plies": list(chapter_plies(lesson_id, i)),
                "final_fen": final_fen(lesson_id, i),
                "stats": _chapter_stats(L, i, games),
                "line": added.get(i),
            }
        )
    return {k: L[k] for k in ("id", "side", "title", "summary", "ideas")} | {
        "custom": bool(L.get("custom")),
        **({"rep_id": L["rep_id"], "source": L["source"]} if L.get("custom") else {}),
        "chapters": chapters,
        "yours": _lesson_deviations(L, games),
        "variations": variation_catalog(L["side"]),
        "tags": _tags(L),
    }


class LessonAdd(BaseModel):
    chapter: int | None = None  # None = every chapter


@router.post("/lessons/{lesson_id}/add")
def lesson_add(lesson_id: str, body: LessonAdd) -> dict[str, list[int]]:
    L = _lesson_or_404(lesson_id)
    idxs = [body.chapter] if body.chapter is not None else list(range(len(L["chapters"])))
    ids = []
    for i in idxs:
        if not 0 <= i < len(L["chapters"]):
            raise HTTPException(400, "no such chapter")
        ids.append(
            create_line(
                LineIn(
                    name=f"{L['title']}: {L['chapters'][i]['title']}",
                    side=L["side"],
                    moves=[p["uci"] for p in chapter_plies(lesson_id, i)],
                    source="lesson",
                    lesson=f"{lesson_id}:{i}",
                )
            )
        )
    return {"ids": ids}


# ------------------------------------------------------------------------------ board vision

VISION_MODES = ("find", "name", "colour", "knight", "bishop")


class VisionIn(BaseModel):
    mode: str
    side: str = "w"
    score: int
    errors: int = 0


@router.post("/vision")
def vision_result(body: VisionIn) -> dict:
    if body.mode not in VISION_MODES:
        raise HTTPException(400, "unknown mode")
    c = db.connect()
    prev = db.one("SELECT MAX(score) AS best FROM vision WHERE mode = ? AND side = ?", (body.mode, body.side))
    c.execute(
        "INSERT INTO vision(mode, side, score, errors, at) VALUES (?, ?, ?, ?, ?)",
        (body.mode, body.side, max(0, body.score), max(0, body.errors), int(time.time())),
    )
    record_activity(1, 1)
    c.commit()
    return {"best_before": prev["best"] if prev else None}


@router.get("/vision")
def vision_stats() -> dict:
    out = {}
    for mode in VISION_MODES:
        rows = db.rows("SELECT side, score, errors, at FROM vision WHERE mode = ? ORDER BY at DESC LIMIT 20", (mode,))
        best = db.rows("SELECT side, MAX(score) AS best, COUNT(*) AS runs FROM vision WHERE mode = ? GROUP BY side", (mode,))
        out[mode] = {"recent": rows[::-1], "best": {r["side"]: r["best"] for r in best}, "runs": sum(r["runs"] for r in best)}
    return out
