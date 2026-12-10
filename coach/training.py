"""Training API: today's session, habits, won positions, saved lines, the analysis board and the blunder check.

Everything you practise goes through the `drills` table, so one spaced-repetition schedule covers
your game mistakes and the lines you saved yourself (`source = 'line'`).
"""

from __future__ import annotations

import io
import json
import time
from datetime import date, timedelta
from functools import cache

import chess
import chess.engine
import chess.pgn
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from coach import db, queries
from coach.lessons import LESSON_BY_ID, LESSONS, chapter_plies, final_fen
from coach.motifs import MOTIFS
from coach.tags import lesson_tags, move_tags

router = APIRouter(prefix="/api")

SESSION_SIZE = 10
NEW_GAME_DAYS = 21
TIMEOUTS = ("timeout", "outoftime")


def _app():
    from coach import app  # late import: app.py imports this module

    return app


def _board(fen: str | None) -> chess.Board:
    try:
        return chess.Board(fen or chess.STARTING_FEN)
    except ValueError as e:
        raise HTTPException(400, "bad FEN") from e


# ------------------------------------------------------------------------------ activity / streak


def record_activity(exercises: int, correct: int):
    db.connect().execute(
        """INSERT INTO activity(day, exercises, correct) VALUES (?, ?, ?)
           ON CONFLICT(day) DO UPDATE SET exercises = exercises + excluded.exercises, correct = correct + excluded.correct""",
        (date.today().isoformat(), exercises, correct),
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


def habits(color=None, tc=None, days=None, platform=None) -> dict:
    w, a = queries.where(color, tc, days, platform)
    rows = db.rows(
        f"""SELECT m.motif, COUNT(*) AS n, SUM(m.class = 'blunder') AS blunders, AVG(m.loss) AS avg_loss
            FROM moves m JOIN games g ON g.id = m.game_id
            WHERE {w} AND m.by_user = 1 AND m.motif IS NOT NULL GROUP BY m.motif""",
        a,
    )
    total = sum(r["n"] for r in rows) or 1
    by = {r["motif"]: r for r in rows}
    out = []
    for key, (label, advice) in MOTIFS.items():
        r = by.get(key)
        if r:
            out.append(
                {
                    "motif": key,
                    "label": label,
                    "advice": advice,
                    "count": r["n"],
                    "blunders": r["blunders"],
                    "share": r["n"] / total,
                }
            )
    out.sort(key=lambda x: -x["count"])
    games = db.one(
        f"""SELECT COUNT(*) AS games, SUM(g.user_score = 0) AS losses,
               SUM(g.user_score = 0 AND g.termination IN ({",".join("?" * len(TIMEOUTS))})) AS timeouts
            FROM games g WHERE {w}""",
        [*TIMEOUTS, *a],
    )
    return {"motifs": out, "games": games["games"] or 0, "losses": games["losses"] or 0, "timeouts": games["timeouts"] or 0}


@router.get("/habits")
def get_habits(color: str = "", tc: str = "", days: str = "", platform: str = ""):
    return habits(**_app()._filters(color, tc, days, platform))


# ------------------------------------------------------------------------------ today


def _game_brief(gid: str | None) -> dict | None:
    if not gid:
        return None
    return db.one(
        """SELECT id, platform, played_at, white, black, user_color, result, user_score, opening, accuracy,
                  n_mistake, n_blunder FROM games WHERE id = ?""",
        (gid,),
    )


@router.get("/today")
def today():
    now = int(time.time())
    top = [h["motif"] for h in habits()["motifs"] if h["motif"] != "positional"][:2]
    picked: list[int] = []

    def take(sql: str, args: list, limit: int):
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
    take("SELECT id FROM drills WHERE source = 'line' AND suspended = 0 AND due_at <= ? ORDER BY due_at LIMIT 3", [now], 3)
    # 3. Your worst habits, repeated positions and pattern misses first.
    if top:
        take(
            f"""SELECT id FROM drills WHERE suspended = 0 AND due_at <= ? AND motif IN ({",".join("?" * len(top))})
                ORDER BY times_seen DESC, kind = 'pattern' DESC, box, loss DESC LIMIT 20""",
            [now, *top],
            5,
        )
    # 4. Anything else that's due.
    take(
        "SELECT id FROM drills WHERE suspended = 0 AND due_at <= ? ORDER BY times_seen DESC, box, kind = 'pattern' DESC, loss DESC LIMIT 30",
        [now],
        SESSION_SIZE,
    )

    convs = db.rows(
        """SELECT c.* FROM conversions c LEFT JOIN games g ON g.id = c.game_id WHERE c.wins = 0
           ORDER BY c.attempts, COALESCE(g.user_score, 0) < 1 DESC, g.played_at DESC LIMIT 3"""
    )
    for cv in convs:
        cv["game"] = _game_brief(cv["game_id"])
    for ng in new_games:
        ng["game"] = _game_brief(ng["game_id"])
        ng["drill_ids"] = [
            r["id"]
            for r in db.rows(
                "SELECT id FROM drills WHERE game_id = ? AND reps = 0 AND suspended = 0 ORDER BY ply", (ng["game_id"],)
            )
        ]
    due = db.one("SELECT COUNT(*) AS n, SUM(source = 'line') AS lines FROM drills WHERE suspended = 0 AND due_at <= ?", (now,))
    h = habits()
    return {
        "session": picked,
        "streak": streak(),
        "goal": SESSION_SIZE,
        "due": due["n"] or 0,
        "lines_due": due["lines"] or 0,
        "new_games": new_games,
        "conversions": convs,
        "conversions_total": db.one("SELECT COUNT(*) AS n, SUM(wins > 0) AS won FROM conversions"),
        "habits": h["motifs"][:3],
        "timeouts": h["timeouts"],
        "losses": h["losses"],
    }


@router.get("/drills/game/{game_id}")
def game_drills(game_id: str):
    """Your mistakes in one game, as drill ids in move order (for "quiz me on this game")."""
    return [r["id"] for r in db.rows("SELECT id FROM drills WHERE game_id = ? AND suspended = 0 ORDER BY ply", (game_id,))]


# ------------------------------------------------------------------------------ won positions


@router.get("/conversions")
def conversions():
    rows = db.rows(
        """SELECT c.* FROM conversions c LEFT JOIN games g ON g.id = c.game_id
           ORDER BY c.wins > 0, COALESCE(g.user_score, 0) < 1 DESC, g.played_at DESC"""
    )
    for r in rows:
        r["game"] = _game_brief(r["game_id"])
    return rows


# ------------------------------------------------------------------------------ blunder check


class CheckIn(BaseModel):
    fen: str
    uci: str


@router.post("/check-move")
def check_move(body: CheckIn):
    """How much a move gives up, and the opponent's best reply. Quick (depth 12) for the play-mode blunder check."""
    a = _app()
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
        with a._interactive_lock:
            eng = a._interactive._engine()
            best = eng.analyse(b, chess.engine.Limit(depth=12, time=1.5))
            got = eng.analyse(after, chess.engine.Limit(depth=12, time=1.5))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, str(e)) from e
    loss = max(0.0, a._wp(best["score"], me) - a._wp(got["score"], me))
    reply = (got.get("pv") or [None])[0]
    from coach.analysis import classify

    return {
        "loss": loss,
        "class": classify(loss, False),
        "reply": {"uci": reply.uci(), "san": after.san(reply)} if reply else None,
        "reply_line": a._pv_san(after, (got.get("pv") or [])[:6]),
        "best": {"uci": best["pv"][0].uci(), "san": b.san(best["pv"][0])} if best.get("pv") else None,
    }


# ------------------------------------------------------------------------------ analysis board


class FenOnly(BaseModel):
    fen: str


@router.post("/position")
def position(body: FenOnly):
    b = _board(body.fen)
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
def make_move(body: MoveIn):
    b = _board(body.fen)
    try:
        mv = chess.Move.from_uci(body.uci)
    except ValueError as e:
        raise HTTPException(400, "bad move") from e
    if mv not in b.legal_moves:
        raise HTTPException(400, "illegal move")
    san = b.san(mv)
    b.push(mv)
    return {"uci": body.uci, "san": san, **position(FenOnly(fen=b.fen()))}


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
def parse_pgn(body: TextIn):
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
def analysis_from_game(game_id: str):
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
def analyses():
    return db.rows("SELECT id, name, root_fen, side, game_id, created_at, updated_at FROM analyses ORDER BY updated_at DESC")


@router.get("/analyses/{aid}")
def get_analysis(aid: int):
    a = db.one("SELECT * FROM analyses WHERE id = ?", (aid,))
    if not a:
        raise HTTPException(404)
    a["tree"] = json.loads(a["tree"])
    a["lines"] = db.rows("SELECT id, name, side, moves, reps FROM lines WHERE analysis_id = ?", (aid,))
    return a


@router.post("/analyses")
def save_analysis(body: AnalysisIn):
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
def delete_analysis(aid: int):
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


@router.post("/lines")
def post_line(body: LineIn):
    return {"id": create_line(body)}


def _line_epds(line: dict, side_only: bool = True) -> list[str]:
    return [p["epd"] for p in _line_plies(line["start_fen"], line["moves"].split()) if not side_only or p["turn"] == line["side"]]


@router.get("/lines")
def get_lines():
    now = int(time.time())
    rows = db.rows("SELECT * FROM lines ORDER BY last_trained_at IS NOT NULL, last_trained_at, created_at DESC")
    for r in rows:
        epds = _line_epds(r)
        r["positions"] = len(epds)
        r["due"] = (
            db.one(
                f"SELECT COUNT(*) AS n FROM drills WHERE suspended = 0 AND due_at <= ? AND epd IN ({','.join('?' * len(epds))})",
                [now, *epds],
            )["n"]
            if epds
            else 0
        )
        r["san"] = [p["san"] for p in _line_plies(r["start_fen"], r["moves"].split())]
        r["tags"] = [] if r["start_fen"] else move_tags(r["side"], r["san"])
    return rows


@router.get("/lines/{lid}")
def get_line(lid: int):
    r = db.one("SELECT * FROM lines WHERE id = ?", (lid,))
    if not r:
        raise HTTPException(404)
    r["plies"] = _line_plies(r["start_fen"], r["moves"].split())
    if r.get("lesson"):
        lid_, idx = r["lesson"].split(":")
        if lid_ in LESSON_BY_ID:
            notes = {p["uci"] + str(i): p["note"] for i, p in enumerate(chapter_plies(lid_, int(idx)))}
            for i, p in enumerate(r["plies"]):
                p["note"] = notes.get(p["uci"] + str(i), "")
            r["lesson_title"] = LESSON_BY_ID[lid_]["title"]
    b = _board(r["start_fen"])
    for u in r["moves"].split():
        b.push_uci(u)
    r["final_fen"] = b.fen()
    return r


class LineResult(BaseModel):
    mistakes: int


@router.post("/lines/{lid}/result")
def line_result(lid: int, body: LineResult):
    r = db.one("SELECT * FROM lines WHERE id = ?", (lid,))
    if not r:
        raise HTTPException(404)
    c = db.connect()
    c.execute(
        "UPDATE lines SET reps = reps + 1, perfect = perfect + ?, last_trained_at = ? WHERE id = ?",
        (int(body.mistakes == 0), int(time.time()), lid),
    )
    record_activity(1, int(body.mistakes == 0))
    c.commit()
    return {"ok": True}


@router.delete("/lines/{lid}")
def delete_line(lid: int):
    r = db.one("SELECT * FROM lines WHERE id = ?", (lid,))
    if not r:
        raise HTTPException(404)
    c = db.connect()
    c.execute("DELETE FROM lines WHERE id = ?", (lid,))
    still = set()
    for other in db.rows("SELECT * FROM lines"):
        still.update(_line_epds(other))
    for e in _line_epds(r):
        if e in still:
            continue
        c.execute("DELETE FROM drills WHERE epd = ? AND source = 'line'", (e,))
        c.execute("UPDATE drills SET line_move = NULL WHERE epd = ?", (e,))
    c.commit()
    return {"ok": True}


# ------------------------------------------------------------------------------ repertoire


@router.get("/repertoire")
def repertoire(color: str = "", tc: str = "", days: str = "", platform: str = ""):
    """Opening positions you keep getting wrong, each as a line from the start to the better move."""
    leaks = queries.repeated_mistakes(**_app()._filters(color, tc, days, platform), max_ply=20, min_missed=2, limit=12)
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


@cache
def _book_moves(side: str) -> frozenset[tuple[str, str]]:
    """Every (position, move) you play in any lesson for this side."""
    return frozenset(
        (p["epd"], p["uci"])
        for lesson in LESSONS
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


@router.get("/lessons")
def lessons():
    games = {"w": _lesson_games("w"), "b": _lesson_games("b")}
    out = []
    for lesson in LESSONS:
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
                "tags": _tags(lesson),
            }
        )
    return out


@router.get("/lessons/{lesson_id}")
def lesson(lesson_id: str):
    L = LESSON_BY_ID.get(lesson_id)
    if not L:
        raise HTTPException(404)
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
        "chapters": chapters,
        "yours": _lesson_deviations(L, games),
        "tags": _tags(L),
    }


class LessonAdd(BaseModel):
    chapter: int | None = None  # None = every chapter


@router.post("/lessons/{lesson_id}/add")
def lesson_add(lesson_id: str, body: LessonAdd):
    L = LESSON_BY_ID.get(lesson_id)
    if not L:
        raise HTTPException(404)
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
def vision_result(body: VisionIn):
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
def vision_stats():
    out = {}
    for mode in VISION_MODES:
        rows = db.rows("SELECT side, score, errors, at FROM vision WHERE mode = ? ORDER BY at DESC LIMIT 20", (mode,))
        best = db.rows("SELECT side, MAX(score) AS best, COUNT(*) AS runs FROM vision WHERE mode = ? GROUP BY side", (mode,))
        out[mode] = {"recent": rows[::-1], "best": {r["side"]: r["best"] for r in best}, "runs": sum(r["runs"] for r in best)}
    return out
