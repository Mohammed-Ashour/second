"""FastAPI app: JSON API + static single-page dashboard.

uv run second           # http://127.0.0.1:8765
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

import chess
import chess.engine
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.base import RequestResponseEndpoint

from coach import bots, db, paths, queries
from coach.activity import router as activity_router
from coach.analysis import DRILL_MIN_LOSS, Analyser, Service, centipawns, reconcile_drills, stockfish_path, win_probability
from coach.bots import router as bots_router
from coach.importers import AccountError, add_account, index_moves, parse_account, platform_name
from coach.motifs import MOTIFS
from coach.pgn_import import import_pgn
from coach.plans_api import router as plans_router
from coach.repertoire_api import router as repertoire_router
from coach.saved import router as saved_router
from coach.teacher import router as teacher_router
from coach.training import SESSION_SIZE, log_event, record_activity, streak
from coach.training import router as training_router

STATIC = Path(__file__).parent / "static"
service = Service()

# One interactive Stockfish for drills / on-demand evals, separate from the batch workers.
_interactive = Analyser(service.pawn)
_interactive_lock = threading.Lock()
bots.use_engine(_interactive, _interactive_lock)

BOX_DAYS = [0, 1, 3, 7, 16, 35, 90]


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
    service.start()
    yield
    service.shutdown()
    _interactive.close()


app = FastAPI(title="Second", lifespan=lifespan)
app.include_router(training_router)
app.include_router(teacher_router)
app.include_router(saved_router)
app.include_router(activity_router)
app.include_router(repertoire_router)
app.include_router(plans_router)
app.include_router(bots_router)


@app.middleware("http")
async def no_stale_assets(request: Request, call_next: RequestResponseEndpoint) -> Response:
    """Make browsers revalidate the UI files so an update never runs against an old cached stylesheet."""
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


def _filters(color: str = "", tc: str = "", days: str = "", platform: str = "") -> dict:
    return dict(color=color or None, tc=tc or None, days=int(days) if days else None, platform=platform or None)


# ------------------------------------------------------------------------------ status / settings


@app.get("/api/status")
def status() -> dict:
    return service.status()


# First-run setup: lets the UI offer a one-click Stockfish download.
_setup_state: dict = {"downloading": False, "error": None}


@app.get("/api/setup/status")
def setup_status() -> dict:
    sf = stockfish_path()
    return {"stockfish": sf, "stockfish_found": sf is not None, "weights": paths.weights_ok(), **_setup_state}


@app.post("/api/setup/stockfish")
def setup_stockfish() -> dict:
    from coach.cli import install_stockfish

    if _setup_state["downloading"]:
        return {"started": False, **_setup_state}

    def run() -> None:
        try:
            install_stockfish(progress=None)
            _setup_state["error"] = None
        except Exception as e:  # noqa: BLE001
            _setup_state["error"] = str(e)
        finally:
            _setup_state["downloading"] = False

    _setup_state.update(downloading=True, error=None)
    threading.Thread(target=run, name="stockfish-download", daemon=True).start()
    return {"started": True, **_setup_state}


@app.get("/api/settings")
def get_settings() -> dict:
    s = db.get_settings()
    s["lichess_token"] = "set" if s.get("lichess_token") else ""
    return s


@app.post("/api/settings")
def post_settings(body: dict) -> dict:
    if body.get("lichess_token") == "set":
        body.pop("lichess_token")
    clean, errors = db.validate_settings(body)
    if errors:
        raise HTTPException(422, {"errors": errors})
    before = db.get_settings()
    db.set_settings(clean)
    # Only the analysis workers are fixed at startup; everything else (the teacher's model and thinking level,
    # depth, sync) is read when it's next used.
    changed = [k for k in ("workers", "sf_threads") if k in clean and clean[k] != before.get(k)]
    return {"ok": True, "note": "Worker count and engine threads apply after a restart." if changed else ""}


# ------------------------------------------------------------------------------ accounts


class AccountIn(BaseModel):
    input: str
    platform: str = "auto"
    max_games: int | None = None


@app.get("/api/accounts")
def accounts() -> list[dict]:
    rows = db.rows(
        """SELECT a.*, COUNT(g.id) AS games, SUM(g.analysed = 1) AS analysed
           FROM accounts a LEFT JOIN games g ON g.account_id = a.id GROUP BY a.id ORDER BY a.id"""
    )
    for r in rows:
        r["platform_name"] = platform_name(r["platform"])
    return rows


@app.post("/api/accounts")
def post_account(body: AccountIn) -> dict:
    try:
        found = parse_account(body.input, body.platform)
    except AccountError as e:
        raise HTTPException(400, str(e)) from e
    ids = [add_account(p, u) for p, u in found]
    service.sync(ids, max_games=body.max_games or None)
    return {"added": [{"platform": p, "platform_name": platform_name(p), "username": u} for p, u in found]}


@app.delete("/api/accounts/{account_id}")
def delete_account(account_id: int) -> dict[str, bool]:
    c = db.connect()
    epds = {
        r["epd"]
        for r in c.execute(
            """SELECT DISTINCT m.epd FROM moves m JOIN games g ON g.id = m.game_id
               WHERE g.account_id = ? AND m.by_user = 1 AND m.loss >= ?""",
            (account_id, DRILL_MIN_LOSS),
        )
    }
    epds |= {
        r["epd"]
        for r in c.execute(
            "SELECT epd FROM drills WHERE game_id IN (SELECT id FROM games WHERE account_id = ?)", (account_id,)
        )
    }
    c.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
    reconcile_drills(epds)
    c.commit()
    return {"ok": True}


class PgnIn(BaseModel):
    pgn: str
    source: str = "chessup"
    color: str = "auto"


@app.post("/api/import/pgn")
def post_pgn(body: PgnIn) -> dict:
    if len(body.pgn) > 20_000_000:
        raise HTTPException(413, "That file is too large (20 MB max).")
    r = import_pgn(body.pgn, body.source, body.color)
    if r["added"]:
        service.kick()
    return r


@app.get("/api/import/pgn/summary")
def pgn_summary() -> list[dict]:
    return db.rows(
        """SELECT platform, COUNT(*) AS games, SUM(analysed = 1) AS analysed, MAX(played_at) AS last
           FROM games WHERE platform IN ('chessup', 'pgn') GROUP BY platform"""
    )


class SyncIn(BaseModel):
    account_id: int | None = None
    backfill: bool = False
    max_games: int | None = None


@app.post("/api/sync")
def sync(body: SyncIn) -> dict:
    started = service.sync([body.account_id] if body.account_id else None, body.max_games, body.backfill)
    return {"started": started, "message": None if started else "Already queued."}


# ------------------------------------------------------------------------------ read views


@app.get("/api/dashboard")
def dashboard(color: str = "", tc: str = "", days: str = "", platform: str = "") -> dict:
    return queries.dashboard(**_filters(color, tc, days, platform))


@app.get("/api/games")
def games(
    color: str = "",
    tc: str = "",
    days: str = "",
    platform: str = "",
    opening: str = "",
    result: str = "",
    limit: int = 50,
    offset: int = 0,
) -> dict:
    return queries.games(
        **_filters(color, tc, days, platform),
        opening=opening or None,
        result=result or None,
        limit=min(limit, 500),
        offset=offset,
    )


@app.get("/api/games/{game_id}")
def game(game_id: str) -> dict:
    g = queries.game_detail(game_id)
    if not g:
        raise HTTPException(404)
    return g


@app.post("/api/games/{game_id}/reanalyse")
def reanalyse(game_id: str) -> dict[str, bool]:
    c = db.connect()
    c.execute("UPDATE games SET analysed = 0 WHERE id = ?", (game_id,))
    c.commit()
    service.kick()
    return {"ok": True}


@app.post("/api/reanalyse-failed")
def reanalyse_failed() -> dict[str, bool]:
    c = db.connect()
    c.execute("UPDATE games SET analysed = 0 WHERE analysed = -1")
    c.commit()
    service.kick()
    return {"ok": True}


@app.get("/api/tree")
def tree(fen: str = chess.STARTING_FEN, color: str = "", tc: str = "", days: str = "", platform: str = "") -> dict:
    try:
        b = chess.Board(fen)
    except ValueError as e:
        raise HTTPException(400, "bad FEN") from e
    return queries.tree(b.epd(), **_filters(color, tc, days, platform))


@app.get("/api/openings")
def openings(color: str = "", tc: str = "", days: str = "", platform: str = "") -> list[dict]:
    return queries.openings(**_filters(color, tc, days, platform))


@app.get("/api/mistakes")
def mistakes(color: str = "", tc: str = "", days: str = "", platform: str = "", max_ply: int = 0, min_missed: int = 2) -> list[dict]:
    return queries.repeated_mistakes(
        **_filters(color, tc, days, platform), max_ply=max_ply or None, min_missed=max(1, min_missed)
    )


# ------------------------------------------------------------------------------ position tools


class FenIn(BaseModel):
    fen: str
    depth: int | None = None


@app.post("/api/eval")
def evaluate(body: FenIn) -> dict | None:
    """Stockfish + Pawn view of a position (cached)."""
    try:
        b = chess.Board(body.fen)
    except ValueError as e:
        raise HTTPException(400, "bad FEN") from e
    if b.is_game_over():
        return {"over": True}
    depth = min(body.depth or db.setting_int("sf_depth"), 24)
    try:
        with _interactive_lock:
            _interactive.eval_positions([b], depth)
            _interactive.pawn_positions([b])
            db.connect().commit()
    except Exception as e:
        raise HTTPException(503, str(e)) from e
    return queries.position_info(b.epd())


def _move_loss(board: chess.Board, move: chess.Move) -> float:
    """Win-probability the mover gives up with `move`, by Stockfish."""
    depth = db.setting_int("sf_depth")
    with _interactive_lock:
        eng = _interactive._engine()
        best = eng.analyse(board, chess.engine.Limit(depth=depth, time=3.0))["score"]
        after = board.copy(stack=False)
        after.push(move)
        if after.is_checkmate():
            return 0.0
        got = eng.analyse(after, chess.engine.Limit(depth=depth, time=3.0))["score"]

    return max(0.0, win_probability(best, board.turn) - win_probability(got, board.turn))


# ------------------------------------------------------------------------------ drills


@app.get("/api/drills/stats")
def drill_stats() -> dict:
    now = int(time.time())
    active = db.active_drills()
    out = db.required(
        f"""SELECT COUNT(*) AS total, SUM(due_at <= ?) AS due, SUM(box >= 4) AS learned,
               SUM(kind = 'pattern') AS pattern, SUM(kind = 'calculation') AS calculation,
               SUM(ply < 24) AS opening, SUM(source = 'line') AS lines, MIN(CASE WHEN due_at > ? THEN due_at END) AS next_due
           FROM drills WHERE suspended = 0 AND {active}""",
        (now, now),
    )
    out["archived"] = db.required(f"SELECT COUNT(*) AS n FROM drills WHERE suspended = 0 AND NOT {active}")["n"]
    out["backlog"] = db.setting("drill_backlog")
    out["recent_games"] = db.setting_int("drill_recent_games")
    out["motifs"] = [
        {"motif": r["motif"], "label": MOTIFS[r["motif"]][0], "n": r["n"], "due": r["due"]}
        for r in db.rows(
            f"""SELECT motif, COUNT(*) AS n, SUM(due_at <= ?) AS due FROM drills
               WHERE suspended = 0 AND {active} AND motif IS NOT NULL GROUP BY motif ORDER BY n DESC""",
            (now,),
        )
        if r["motif"] in MOTIFS
    ]
    practice = streak()
    out["done_today"] = practice["today"]
    out["week"] = practice["week"]  # the last 7 days, oldest first: the rail's practice strip
    out["goal"] = SESSION_SIZE
    return out


@app.get("/api/drills/next")
def drill_next(scope: str = "all", kind: str = "", id: int = 0, motif: str = "") -> dict:
    now = int(time.time())
    cond = ["suspended = 0", db.active_drills(), "due_at <= ?"]
    args: list[int | str] = [now]
    if id:
        cond = ["id = ?"]
        args = [id]
    if scope == "opening":
        cond.append("ply < 24")
    if kind in ("pattern", "calculation", "line"):
        cond.append("kind = ?")
        args.append(kind)
    if motif in MOTIFS:
        cond.append("motif = ?")
        args.append(motif)
    d = db.one(f"SELECT * FROM drills WHERE {' AND '.join(cond)} ORDER BY box, times_seen DESC, loss DESC LIMIT 1", args)
    if not d:
        return {"drill": None}
    b = chess.Board(d["fen"])
    d["legal"] = [m.uci() for m in b.legal_moves]
    d["played_san"] = b.san(chess.Move.from_uci(d["played"])) if d["played"] else None
    d["motif_label"] = MOTIFS[d["motif"]][0] if d["motif"] in MOTIFS else None
    d["motif_advice"] = MOTIFS[d["motif"]][1] if d["motif"] in MOTIFS else None
    line = (
        db.one("SELECT name FROM lines WHERE ' ' || moves || ' ' LIKE ? LIMIT 1", (f"% {d['line_move']} %",))
        if d["line_move"]
        else None
    )
    d["line_name"] = line["name"] if line else None
    d.pop("line_move")
    g = (
        db.one(
            """SELECT id, platform, white, black, user_color, played_at, url, opening, eco, start_fen, moves
               FROM games WHERE id = ?""",
            (d["game_id"],),
        )
        if d["game_id"]
        else None
    )
    if g:
        queries.name_local_opening(g)  # a game played here: its real opening, not "vs Pawn"
        g.pop("start_fen")
        g.pop("moves")
    d["game"] = g
    d.pop("best")  # don't leak the answer
    return {"drill": d}


class AnswerIn(BaseModel):
    uci: str
    give_up: bool = False


@app.post("/api/drills/{drill_id}/answer")
def drill_answer(drill_id: int, body: AnswerIn) -> dict:
    d = db.one("SELECT * FROM drills WHERE id = ?", (drill_id,))
    if not d:
        raise HTTPException(404)
    b = chess.Board(d["fen"])
    correct, loss = False, None
    if not body.give_up:
        try:
            mv = chess.Move.from_uci(body.uci)
        except ValueError as e:
            raise HTTPException(400, "bad move") from e
        if mv not in b.legal_moves:
            raise HTTPException(400, "illegal move")
        if body.uci in (d["best"], d["line_move"]):
            correct, loss = True, 0.0
        elif body.uci == d["played"]:
            correct, loss = False, d["loss"]
        else:
            try:
                loss = _move_loss(b, mv)
            except Exception as e:
                raise HTTPException(503, str(e)) from e
            correct = loss <= 0.03
    now = int(time.time())
    if correct:
        box = min(d["box"] + 1, len(BOX_DAYS) - 1)
        due = now + BOX_DAYS[box] * 86400
        lapses = d["lapses"]
    else:
        box, due, lapses = 0, now + 600, d["lapses"] + 1
    c = db.connect()
    c.execute("UPDATE drills SET box = ?, due_at = ?, reps = reps + 1, lapses = ? WHERE id = ?", (box, due, lapses, drill_id))
    record_activity(1, int(correct))
    log_event("puzzle", drill_id, correct, {"motif": d["motif"], "source": d["source"], "give_up": body.give_up})
    c.commit()
    pv = db.one("SELECT sf_pv FROM positions WHERE epd = ?", (d["epd"],))
    line = []
    if pv and pv["sf_pv"]:
        bb = b.copy()
        for u in pv["sf_pv"].split()[:8]:
            m = chess.Move.from_uci(u)
            if m not in bb.legal_moves:
                break
            line.append(bb.san(m))
            bb.push(m)
    return {
        "correct": correct,
        "loss": loss,
        "best": d["best"],
        "best_san": b.san(chess.Move.from_uci(d["best"])),
        "line_move": d["line_move"],
        "line_move_san": b.san(chess.Move.from_uci(d["line_move"])) if d["line_move"] else None,
        "line": line,
        "next_due": due,
        "box": box,
    }


@app.post("/api/drills/{drill_id}/suspend")
def drill_suspend(drill_id: int) -> dict[str, bool]:
    c = db.connect()
    c.execute("UPDATE drills SET suspended = 1 WHERE id = ?", (drill_id,))
    c.commit()
    return {"ok": True}


@app.post("/api/drills/{drill_id}/unsuspend")
def drill_unsuspend(drill_id: int) -> dict[str, bool]:
    """Undo "Don't show again": the puzzle goes back in the queue with its schedule as it was. Only your own
    suspension is undone: a game drill reconcile retired (suspended with times_seen = 0, after reanalysis or an
    account deletion) stays retired."""
    c = db.connect()
    d = c.execute("SELECT source, times_seen, suspended FROM drills WHERE id = ?", (drill_id,)).fetchone()
    if d is None:
        raise HTTPException(404, "No such puzzle.")
    if d["suspended"] and d["source"] == "game" and d["times_seen"] == 0:
        raise HTTPException(409, "This puzzle was retired after the game was reanalysed or removed.")
    c.execute("UPDATE drills SET suspended = 0 WHERE id = ?", (drill_id,))
    c.commit()
    return {"ok": True}


# ------------------------------------------------------------------------------ play vs Pawn


class PlayIn(BaseModel):
    start_fen: str | None = None
    moves: list[str] = []
    level: str = "strong"  # a Pawn level, "sf:<depth>" to play Stockfish at that depth, or "bot:<id>" for a bot
    engine_move: bool = False
    evaluate: bool = False  # add a quick Stockfish evaluation (for the win bar)


def _board(start_fen: str | None, moves: list[str]) -> chess.Board:
    try:
        b = chess.Board(start_fen or chess.STARTING_FEN)
        for u in moves:
            m = chess.Move.from_uci(u)
            if m not in b.legal_moves:
                raise ValueError(u)
            b.push(m)
        return b
    except ValueError as e:
        raise HTTPException(400, f"illegal position or move: {e}") from e


def _score_text(score: chess.engine.PovScore, color: chess.Color) -> str:
    s = score.pov(color)
    mate = s.mate()
    if mate is not None:
        return f"mate in {mate}" if mate > 0 else f"gets mated in {abs(mate)}"
    return f"{centipawns(s) / 100:+.2f}"


def _sf_wp_white(b: chess.Board, depth: int = 12) -> float | None:
    try:
        with _interactive_lock:
            info = _interactive._engine().analyse(b, chess.engine.Limit(depth=depth, time=1.0))
        return win_probability(info["score"], chess.WHITE)
    except Exception:  # noqa: BLE001 - the bar falls back to Pawn's estimate
        return None


def _state(b: chess.Board, start_fen: str | None, evaluate: bool = False) -> dict:
    out = b.outcome(claim_draw=True)
    ((cands, v),) = service.pawn.analyse([b], top=3) if not out else [([], 0.5)]
    wp_white = v if b.turn == chess.WHITE else 1 - v
    if out:
        wp_white = 1.0 if out.winner is chess.WHITE else 0.0 if out.winner is chess.BLACK else 0.5
    replay = chess.Board(start_fen or chess.STARTING_FEN)
    sans = []
    for m in b.move_stack:
        sans.append(replay.san(m))
        replay.push(m)
    return {
        "fen": b.fen(),
        "moves": [m.uci() for m in b.move_stack],
        "san": sans,
        "start_fen": start_fen,
        "legal": [m.uci() for m in b.legal_moves],
        "turn": "w" if b.turn == chess.WHITE else "b",
        "check": b.is_check(),
        "over": out is not None,
        "result": out.result() if out else None,
        "reason": out.termination.name.lower().replace("_", " ") if out else None,
        "pawn_wp_white": wp_white,
        "sf_wp_white": (wp_white if out else _sf_wp_white(b)) if evaluate else None,
        "hints": [{"uci": c.move.uci(), "san": b.san(c.move), "prob": c.prob} for c in cands],
    }


def _sf_depth(level: str) -> int | None:
    """The depth for a Stockfish opponent ("sf:8"), or None for Pawn."""
    if not level.startswith("sf:"):
        return None
    try:
        return max(1, min(int(level[3:]), 24))
    except ValueError:
        return 8


def _bot_move(b: chess.Board, bot: dict) -> chess.Move:
    """The bot's move with the shared Stockfish; without one (or when it fails), its book and then Pawn at about its
    strength."""
    try:
        with _interactive_lock:
            try:
                return bots.choose_move(b, bot, _interactive._engine())
            except (chess.engine.EngineError, chess.engine.EngineTerminatedError, TimeoutError):
                _interactive.close()  # a crashed engine restarts on the next request
                raise
    except Exception:  # noqa: BLE001 - no Stockfish: keep playing with Pawn
        return bots.book_move(b, bot) or service.pawn.choose(b, bots.pawn_level(bot))


@app.post("/api/play")
def play(body: PlayIn) -> dict:
    b = _board(body.start_fen, body.moves)
    if body.engine_move and not b.is_game_over(claim_draw=True):
        depth = _sf_depth(body.level)
        if body.level.startswith("bot:"):
            bot = bots.from_level(body.level)
            if not bot:
                raise HTTPException(404, "No such bot.")
            b.push(_bot_move(b, bot))
        elif depth:
            try:
                with _interactive_lock:
                    move = _interactive._engine().play(b, chess.engine.Limit(depth=depth, time=10.0)).move
            except Exception as e:  # noqa: BLE001
                raise HTTPException(503, str(e)) from e
            if move is None:
                raise HTTPException(503, "Stockfish returned no move")
            b.push(move)
        else:
            b.push(service.pawn.choose(b, body.level))
    return _state(b, body.start_fen, body.evaluate)


def _pv_san(b: chess.Board, pv: list[chess.Move]) -> list[str]:
    bb, out = b.copy(stack=False), []
    for m in pv:
        if m not in bb.legal_moves:
            break
        out.append(bb.san(m))
        bb.push(m)
    return out


@app.post("/api/hint")
def hint(body: FenIn) -> dict:
    """Stockfish's top moves, plus Pawn's instinct checked by Stockfish."""
    try:
        b = chess.Board(body.fen)
    except ValueError as e:
        raise HTTPException(400, "bad FEN") from e
    if b.is_game_over():
        return {"best": [], "pawn": [], "depth": 0}
    me = b.turn
    depth = min(int(body.depth or 16), 22)
    try:
        with _interactive_lock:
            eng = _interactive._engine()
            lines = eng.analyse(b, chess.engine.Limit(depth=depth, time=3.0), multipv=3)
            best_wp = win_probability(lines[0]["score"], me)
            scored = {ln["pv"][0]: ln["score"] for ln in lines if ln.get("pv")}
            ((cands, _v),) = service.pawn.analyse([b], top=3)
            for c in cands:
                if c.move not in scored:
                    info = eng.analyse(b, chess.engine.Limit(depth=depth, time=2.0), root_moves=[c.move])
                    scored[c.move] = info["score"]
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, str(e)) from e
    best = [
        {
            "uci": ln["pv"][0].uci(),
            "san": b.san(ln["pv"][0]),
            "score": _score_text(ln["score"], me),
            "loss": max(0.0, best_wp - win_probability(ln["score"], me)),
            "line": _pv_san(b, ln["pv"][:10]),
            "line_uci": [m.uci() for m in ln["pv"][:10]],
            "wp_white": win_probability(ln["score"], chess.WHITE),
        }
        for ln in lines
        if ln.get("pv")
    ]
    pawn = []
    for c in cands:
        loss = max(0.0, best_wp - win_probability(scored[c.move], me))
        pawn.append(
            {
                "uci": c.move.uci(),
                "san": b.san(c.move),
                "prob": c.prob,
                "score": _score_text(scored[c.move], me),
                "loss": loss,
                "verdict": "good" if loss < 0.03 else "dubious" if loss < 0.10 else "mistake",
            }
        )
    return {"best": best, "pawn": pawn, "depth": depth}


class SaveIn(BaseModel):
    start_fen: str | None = None
    moves: list[str]
    color: str
    level: str
    result: str | None = None


@app.post("/api/play/save")
def play_save(body: SaveIn) -> dict:
    b = _board(body.start_fen, body.moves)
    if len(b.move_stack) < 2:
        return {"saved": False}
    out = b.outcome(claim_draw=True)
    result = out.result() if out else (body.result or "*")
    score = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}.get(result)
    if score is not None and body.color == "b":
        score = 1 - score
    gid = f"local:{uuid.uuid4().hex[:12]}"
    depth = _sf_depth(body.level)
    character = bots.from_level(body.level)
    bot_id = None  # games.bot: the bot's current id (an old id from before a rename counts for the renamed bot)
    if body.level.startswith("bot:"):
        name = character["name"] if character else body.level[4:][:40] or "Bot"
        bot = f"{name} (bot)"
        bot_id = character["id"] if character else body.level[4:][:40] or None
    elif depth:
        bot = f"Stockfish (depth {depth})"
    else:
        bot = f"Pawn ({body.level})"
    me = "You"
    start = body.start_fen if body.start_fen and body.start_fen != chess.STARTING_FEN else None
    named = queries.local_opening(start, " ".join(body.moves))  # stored, so filters and opening stats find it
    eco, opening = named if named else (None, None)
    c = db.connect()
    c.execute(
        """INSERT INTO games(id, platform, played_at, white, black, user_color, result, user_score, time_class,
               rated, termination, opening, eco, start_fen, moves, ply_count, bot)
           VALUES (?, 'local', ?, ?, ?, ?, ?, ?, 'local', 0, ?, ?, ?, ?, ?, ?, ?)""",
        (
            gid,
            int(time.time()),
            me if body.color == "w" else bot,
            bot if body.color == "w" else me,
            body.color,
            result,
            score,
            out.termination.name.lower() if out else "unfinished",
            opening,
            eco,
            start,
            " ".join(body.moves),
            len(body.moves),
            bot_id,
        ),
    )
    index_moves(gid, start, body.moves, body.color)
    c.commit()
    service.kick()
    return {"saved": True, "id": gid}


# ------------------------------------------------------------------------------ static


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")


def main() -> None:
    """Back-compat entry point (`coach.app:main`); the real CLI lives in coach.cli."""
    import sys

    from coach.cli import main as cli_main

    sys.exit(cli_main(["serve", *sys.argv[1:]]))


if __name__ == "__main__":
    main()
