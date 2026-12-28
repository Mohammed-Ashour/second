"""The teacher: ask a language model about the position on the board.

The model runs through the `pi` agent CLI, which handles providers, logins and chat history (one pi session per
chat), so models can be switched mid-chat. The app supplies the chess: every question about a new position carries
a description of the board, Stockfish's lines and the move you played, and a pi extension gives the model a
`stockfish` tool that calls back into the app to check any line it wants to talk about. Moves in an answer that
neither Stockfish nor the board vouched for are flagged in the UI.
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import tempfile
import threading
import time
from collections.abc import Generator, Iterator
from datetime import date, datetime
from pathlib import Path

import chess
import chess.engine
from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

from coach import db, pi_setup
from coach.analysis import centipawns, classify, win_probability
from coach.lessons import all_lessons, chapter_plies, get_lesson
from coach.motifs import MOTIFS, classify_error
from coach.teacher_check import Line, correction_prompt, line_view, move_checks, verify

router = APIRouter(prefix="/api/teacher")

EXTENSION = Path(__file__).parent / "teacher_ext.ts"
SESSIONS = db.DB_PATH.parent / "teacher"
TOKEN = secrets.token_hex(16)  # the pi extension proves it was started by this process
DEPTH = 16
TIMEOUT = 240  # seconds for one answer, tool calls included
THINKING = pi_setup.THINKING
PIECE_NAMES = {
    chess.PAWN: "pawn",
    chess.KNIGHT: "knight",
    chess.BISHOP: "bishop",
    chess.ROOK: "rook",
    chess.QUEEN: "queen",
    chess.KING: "king",
}
VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 100}

SYSTEM = """You are a friendly, honest chess coach inside Second, a training app. You are talking to a club player \
about a position on their board. Help them understand the ideas: plans, pawn structure, piece activity, king safety, \
tactics and what to remember next time.

Rules:
- The facts come from the app. Each question about a new position starts with a "Position" section: the board, \
Stockfish's analysis and, when relevant, the move the player made there. Trust it over your own reading of the board.
- Never invent variations. Before you claim anything concrete about a move or line that isn't already in the Stockfish \
data, check it with the `stockfish` tool (moves in SAN from the board position). If the player suggests a move, check it.
- Don't work out from the FEN which piece attacks or defends what: read it from "Who attacks and defends each piece". \
When you explain a tactic (a capture, fork, pin or recapture), it must appear in a Stockfish line or tool result.
- The `stockfish` tool starts from the current board by default. To look at an earlier position of the game, pass \
`back` (how many half-moves before the current position); for any other position, pass its `fen`.
- To show the player a line or a position, call `show_board` and put the marker it gives you (like [diagram 1]) on \
its own line in your answer. Use it for the one or two lines that matter most, not for every move.
- Prefer saying less over saying something you haven't checked.
- If a line turns out to be illegal or bad, say so plainly.
- Explain the why in plain language. Use the engine's numbers sparingly: say "White is clearly better" rather than \
quoting centipawns, unless asked.
- Write moves in standard algebraic notation with move numbers, like 14...Nf6 or 15.Bxe5.
- Be concise: usually under 200 words, short paragraphs or bullets. Go deeper only when asked.
- End with one practical takeaway when it helps.
- From the Repertoire page you get a "Repertoire" section instead of a board: answer about openings and the player's \
choices, ground advice in their own numbers, and recommend lessons from the list when one fits."""


# ------------------------------------------------------------------------------ models (via pi)

_models_cache: tuple[float, str, list[dict]] = (0.0, "", [])
_models_error = ""


def pi_path() -> str | None:
    return pi_setup.pi_binary()


def models() -> list[dict]:
    """Models pi can use right now (only providers you're logged in to are listed). Cached for 10 minutes."""
    global _models_cache, _models_error
    pi = pi_path()
    if not pi:
        _models_error = "pi isn't installed."
        return []
    at, cached_pi, cached = _models_cache
    if time.time() - at < 600 and cached and cached_pi == pi:
        return cached
    found, _models_error = pi_setup.list_models(pi)
    _models_cache = (time.time(), pi, found)
    return found


def refresh_models() -> None:
    global _models_cache, _not_ready
    _models_cache = (0.0, "", [])
    _not_ready = (0.0, "")


_not_ready: tuple[float, str] = (0.0, "")  # when pi last listed no models, so a page load doesn't run it again


def ready() -> bool:
    """Whether the teacher can answer: pi is installed and logged in. A "no" is remembered for a minute."""
    global _not_ready
    pi = pi_path()
    if not pi or (_not_ready[1] == pi and time.time() - _not_ready[0] < 60):
        return False
    if models():
        return True
    _not_ready = (time.time(), pi)
    return False


def ready_cached() -> bool | None:
    """`ready()` without running pi: None when nothing is known yet (call `ready()` to find out)."""
    pi = pi_path()
    if not pi or (_not_ready[1] == pi and time.time() - _not_ready[0] < 60):
        return False
    at, cached_pi, cached = _models_cache
    if cached and cached_pi == pi and time.time() - at < 600:
        return True
    return None


def _pick_effective_model() -> str:
    """The model to use right now: the saved one if pi can use it, else a small fast one. Computed only, never persisted."""
    saved = db.setting("teacher_model")
    ms = models()
    return pi_setup.pick_model(ms, saved) or saved


def effective_model() -> str:
    """The saved teacher model, or (when pi can't use it, or none is saved) a small fast one pi can use, saved."""
    saved = db.setting("teacher_model")
    pick = _pick_effective_model()
    if pick and pick != saved:
        db.set_settings({"teacher_model": pick})
    return pick


# ------------------------------------------------------------------------------ describing a position


def _verdict(score: chess.engine.PovScore) -> str:
    s = score.white()
    m = s.mate()
    if m is not None:
        return f"{'White' if m > 0 else 'Black'} mates in {abs(m)}"
    cp = centipawns(s) / 100
    side = "White" if cp > 0 else "Black"
    a = abs(cp)
    words = (
        "equal"
        if a < 0.3
        else f"{side} is slightly better"
        if a < 0.9
        else f"{side} is better"
        if a < 2
        else f"{side} is winning"
    )
    return f"{cp:+.2f} ({words})"


def _numbered(b: chess.Board, moves: list[chess.Move]) -> str:
    """SAN with move numbers, starting from `b` (not modified)."""
    bb, out = b.copy(stack=False), []
    for i, m in enumerate(moves):
        if m not in bb.legal_moves:
            break
        n = bb.fullmove_number
        if bb.turn == chess.WHITE:
            out.append(f"{n}.{bb.san(m)}")
        else:
            out.append(f"{n}...{bb.san(m)}" if i == 0 else bb.san(m))
        bb.push(m)
    return " ".join(out)


def _learn(known: set[str], b: chess.Board, moves: list[chess.Move]) -> None:
    """Remember a vouched-for line: its moves (SAN) and every position on it, for checking answers later."""
    bb = b.copy(stack=False)
    known.add("fen:" + bb.fen())
    for m in moves:
        if m not in bb.legal_moves:
            break
        known.add(bb.san(m))
        bb.push(m)
        known.add("fen:" + bb.fen())


def _sans(b: chess.Board, moves: list[chess.Move]) -> list[str]:
    bb, out = b.copy(stack=False), []
    for m in moves:
        if m not in bb.legal_moves:
            break
        out.append(bb.san(m))
        bb.push(m)
    return out


def _diagram(b: chess.Board) -> str:
    rows = []
    for rank in range(7, -1, -1):
        cells = []
        for f in range(8):
            p = b.piece_at(chess.square(f, rank))
            cells.append(p.symbol() if p else ".")
        rows.append(f"{rank + 1} " + " ".join(cells))
    rows.append("  a b c d e f g h")
    return "\n".join(rows)


def _pieces(b: chess.Board, color: chess.Color) -> str:
    out = []
    for pt in (chess.KING, chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT):
        for sq in b.pieces(pt, color):
            out.append(f"{chess.piece_symbol(pt).upper()}{chess.square_name(sq)}")
    pawns = [chess.square_name(sq) for sq in b.pieces(chess.PAWN, color)]
    if pawns:
        out.append("pawns " + " ".join(pawns))
    return ", ".join(out)


def _loose(b: chess.Board) -> list[str]:
    """Pieces that are attacked and undefended, or attacked by something cheaper."""
    out = []
    for sq, p in b.piece_map().items():
        if p.piece_type == chess.KING:
            continue
        attackers = b.attackers(not p.color, sq)
        if not attackers:
            continue
        defenders = b.attackers(p.color, sq)
        cheapest = min(VALUES[piece.piece_type] for square in attackers if (piece := b.piece_at(square)))
        who = "White" if p.color == chess.WHITE else "Black"
        if not defenders:
            out.append(f"{who}'s {PIECE_NAMES[p.piece_type]} on {chess.square_name(sq)} is attacked and undefended")
        elif cheapest < VALUES[p.piece_type]:
            out.append(f"{who}'s {PIECE_NAMES[p.piece_type]} on {chess.square_name(sq)} is attacked by a cheaper piece")
    return out


def _analyse(b: chess.Board, multipv: int = 3, depth: int = DEPTH, seconds: float = 2.5) -> list[chess.engine.InfoDict]:
    from coach import app

    with app._interactive_lock:
        eng = app._interactive._engine()
        res = eng.analyse(b, chess.engine.Limit(depth=depth, time=seconds), multipv=multipv)
    return [r for r in res if r.get("pv")]


def _engine_section(b: chess.Board, known: set[str]) -> str:
    if b.is_game_over():
        o = b.outcome()
        return f"The game is over: {o.result() if o else ''} ({o.termination.name.lower().replace('_', ' ') if o else ''})."
    lines = _analyse(b)
    out = [f"Stockfish (depth {DEPTH}), best moves for {'White' if b.turn == chess.WHITE else 'Black'}:"]
    for i, ln in enumerate(lines, 1):
        pv = ln["pv"][:8]
        _learn(known, b, pv)
        out.append(f"{i}. {_numbered(b, pv[:1])}: {_verdict(ln['score'])}. Line: {_numbered(b, pv)}")
    return "\n".join(out)


def _material(b: chess.Board) -> str:
    diff = sum(
        VALUES[p.piece_type] * (1 if p.color == chess.WHITE else -1) for p in b.piece_map().values() if p.piece_type != chess.KING
    )
    if diff == 0:
        return "Material: equal."
    return f"Material: {'White' if diff > 0 else 'Black'} is up {abs(diff)} point{'s' if abs(diff) != 1 else ''} (pawn 1, knight/bishop 3, rook 5, queen 9)."


def _attack_map(b: chess.Board) -> str:
    """For every piece: what attacks it and what defends it. Models misread boards; this spells it out."""

    def name(sq: chess.Square) -> str:
        p = b.piece_at(sq)
        if p is None:
            return chess.square_name(sq)
        return f"{chess.piece_symbol(p.piece_type).upper() if p.piece_type != chess.PAWN else 'pawn '}{chess.square_name(sq)}"

    lines = []
    for color in (chess.WHITE, chess.BLACK):
        for sq, p in sorted(b.piece_map().items()):
            if p.color != color:
                continue
            att = [name(a) for a in b.attackers(not color, sq)]
            dfd = [name(d) for d in b.attackers(color, sq)]
            who = "White" if color == chess.WHITE else "Black"
            lines.append(
                f"{who} {name(sq)}: attacked by {', '.join(att) or 'nothing'}; defended by {', '.join(dfd) or 'nothing'}"
            )
    return "Who attacks and defends each piece:\n" + "\n".join(lines)


def _board_section(b: chess.Board) -> list[str]:
    side = "White" if b.turn == chess.WHITE else "Black"
    out = [
        f"FEN: {b.fen()}",
        f"Board (White at the bottom, uppercase = White):\n{_diagram(b)}",
        f"White: {_pieces(b, chess.WHITE)}",
        f"Black: {_pieces(b, chess.BLACK)}",
        _material(b),
        f"{side} to move{' and in check' if b.is_check() else ''}.",
    ]
    loose = _loose(b)
    if loose:
        out.append("Loose pieces: " + "; ".join(loose) + ".")
    out.append(_attack_map(b))
    checks = [b.san(m) for m in b.legal_moves if b.gives_check(m)]
    if checks:
        out.append(f"Checks available to {side}: {', '.join(checks[:10])}.")
    caps = [b.san(m) for m in b.legal_moves if b.is_capture(m)]
    if caps:
        out.append(f"Captures available to {side}: {', '.join(caps[:12])}.")
    return out


def _lesson_notes(b: chess.Board) -> list[str]:
    epd = b.epd()
    out = []
    for lesson in all_lessons():
        for i, ch in enumerate(lesson["chapters"]):
            for p in chapter_plies(lesson["id"], i):
                if p["epd"] == epd:
                    note = f" The lesson says: {p['note']}" if p["note"] else ""
                    out.append(f'In the lesson "{lesson["title"]}" ({ch["title"]}), the book move here is {p["label"]}.{note}')
                    break
            if len(out) >= 3:
                return out
    return list(dict.fromkeys(out))


class ContextIn(BaseModel):
    fen: str
    start_fen: str | None = None
    moves: list[str] = []  # UCI from start_fen (or the start) to fen, when the page knows them
    played: str | None = None  # UCI: the move made from this position (e.g. your move in a game)
    kind: str = "analysis"  # game | analysis | lesson | line | drill | explorer | play
    title: str = ""  # where this is, without names: "Your blitz game as Black, after 14.Nf3"
    user_color: str | None = None  # w | b
    note: str = ""  # anything else the page knows: a lesson note, the drill's theme


def _repertoire_section() -> str:
    """Sent instead of a board from the Repertoire page: the lessons, how the player's openings go, the opening
    habits to fix and the saved lines. Opening names only, never player names."""
    from coach import queries, training

    side = lambda c: "White" if c == "w" else "Black"  # noqa: E731
    out = [
        "## Repertoire",
        "The player is asking about their opening repertoire, not one position. The board is the starting position: "
        "give lines from move 1 (like 1.d4 d5 2.Bf4) and check them with the `stockfish` tool, moves from the start.",
        "",
        "### Opening lessons in the app",
        "(added = chapters the player is training; reached = their games that entered the lesson; left book = times "
        "a game left the lesson's moves)",
    ]
    for ls in training.lessons():
        full = get_lesson(ls["id"]) or {"chapters": []}
        chapters = "; ".join(c["title"] for c in full["chapters"])
        stats = f"added {ls['added']}/{ls['chapters']}, trained {ls['trained']}"
        if ls["reached"]:
            stats += f", reached in {ls['reached']} games, score {round((ls['score'] or 0) * 100)}%, left book {ls['left_book']}"
        out.append(f"- As {side(ls['side'])}: {ls['title']} [{', '.join(ls['tags'])}] ({stats}). Chapters: {chapters}")
    ops = queries.openings()
    for c in ("w", "b"):
        mine = [o for o in ops if o["user_color"] == c][:10]
        if mine:
            out += ["", f"### Openings the player reaches as {side(c)} (most played first)"]
            for o in mine:
                out.append(
                    f"- {o['opening']}: {o['games']} games, score {round((o['score'] or 0) * 100)}%"
                    + (f", early errors {o['early_errors']} (around move {o['avg_error_move']})" if o["early_errors"] else "")
                )
    r = training.repertoire()
    if r["leaks"]:
        out += ["", "### Opening habits to fix (positions they keep getting wrong; the last move is Stockfish's)"]
        for lk in r["leaks"]:
            played = ", ".join(f"{p['san']} ({p['count']}x)" for p in lk["played"])
            b = chess.Board()
            out.append(
                f"- As {side(lk['side'])}: {_numbered(b, [chess.Move.from_uci(u) for u in lk['line']])} "
                f"- wrong {lk['missed']} of {lk['reached']} times, they played {played}"
            )
    if r["lines"]:
        out += ["", "### Lines the player saved to train"]
        for ln in r["lines"][:25]:
            moves = " ".join(ln["san"][:12]) + (" …" if len(ln["san"]) > 12 else "")
            out.append(f"- As {side(ln['side'])}: {ln['name']}: {moves} (runs {ln['reps']})")
    return "\n".join(out)


def describe(ctx: ContextIn, known: set[str]) -> str:
    """The "Position" section sent with a question about a new position."""
    if ctx.kind == "repertoire":
        return _repertoire_section()
    try:
        b = chess.Board(ctx.fen)
    except ValueError as e:
        raise HTTPException(400, "bad FEN") from e
    out = ["## Position"]
    last_move = None
    if ctx.title:
        out.append(f"Where: {ctx.title}")
    if ctx.user_color in ("w", "b"):
        out.append(f"The player is {'White' if ctx.user_color == 'w' else 'Black'}.")
    if ctx.moves:
        try:
            start = chess.Board(ctx.start_fen or chess.STARTING_FEN)
            mv = [chess.Move.from_uci(u) for u in ctx.moves]
            replay = start.copy()
            for m in mv:
                replay.push(m)
            if replay.board_fen() == b.board_fen():
                text = _numbered(start, mv)
                _learn(known, start, mv)
                out.append(f"Moves so far: {text}" if len(mv) <= 80 else f"Moves so far (last 80 plies): {text[-900:]}")
                prev = replay.copy()
                last = prev.pop()
                last_move = (prev, last.uci())
        except (ValueError, IndexError):
            pass
    out += _board_section(b)
    if not b.is_game_over():
        legal = [b.san(m) for m in b.legal_moves]
        if len(legal) <= 50:
            out.append(f"Legal moves: {', '.join(legal)}.")
    out.append("")
    out.append(_engine_section(b, known))
    if last_move and not b.is_game_over():
        out.append("")
        out.append(_played_section(last_move[0], last_move[1], known, "The last move (the one that led to this position)"))
    if ctx.played:
        out.append("")
        heading = {
            "lesson": "The lesson's next move from this position",
            "drill": "The move the player played here in their game",
        }.get(ctx.kind, "The move played from this position")
        out.append(_played_section(b, ctx.played, known, heading))
    notes = _lesson_notes(b)
    if ctx.note:
        notes.insert(0, ctx.note)
    if notes:
        out.append("")
        out.append("## Notes from the app\n" + "\n".join(notes))
    return "\n".join(out)


def _played_section(b: chess.Board, uci: str, known: set[str], heading: str) -> str:
    try:
        mv = chess.Move.from_uci(uci)
    except ValueError:
        return ""
    if mv not in b.legal_moves:
        return ""
    me = b.turn
    san = _numbered(b, [mv])
    _learn(known, b, [mv])
    before = _analyse(b, multipv=1)
    after_b = b.copy(stack=False)
    after_b.push(mv)
    if after_b.is_game_over():
        return f"## {heading}\n{san}, which ends the game."
    after = _analyse(after_b, multipv=1)
    if not before or not after:
        return ""
    wp_before, wp_after = win_probability(before[0]["score"], me), win_probability(after[0]["score"], me)
    loss = max(0.0, wp_before - wp_after)
    best = before[0]["pv"][0]
    cls = classify(loss, best == mv)
    out = [f"## {heading}\n{san}. After it: {_verdict(after[0]['score'])}."]
    out.append(f"Win chance for the side that moved: {wp_before:.0%} before, {wp_after:.0%} after ({cls}).")
    if best != mv:
        out.append(f"Stockfish preferred {_numbered(b, [best])}, line: {_numbered(b, before[0]['pv'][:8])}.")
        _learn(known, b, before[0]["pv"][:8])
    reply = after[0]["pv"][:8]
    out.append(f"Stockfish's expected reply: {_numbered(after_b, reply)}.")
    _learn(known, after_b, reply)
    if loss >= 0.05:

        def row(res: chess.engine.InfoDict) -> dict:
            s = res["score"].white()
            return {
                "sf_cp": s.score() if not s.is_mate() else None,
                "sf_mate": s.mate() if s.is_mate() else None,
                "sf_pv": " ".join(m.uci() for m in res["pv"][:10]),
                "sf_best": res["pv"][0].uci(),
            }

        motif = classify_error(b, uci, row(before[0]), row(after[0]))
        label, advice = MOTIFS[motif]
        out.append(f"The app classifies it as: {label}. {advice}")
    return "\n".join(out)


def engine_tool(fen: str, moves: list[str], known: set[str]) -> str:
    """The `stockfish` tool: play SAN moves from `fen`, then analyse."""
    b = chess.Board(fen)
    played = []
    for s in moves:
        s = s.strip().lstrip("0123456789.").strip()
        if not s:
            continue
        try:
            m = b.parse_san(s)
        except ValueError:
            legal = ", ".join(b.san(x) for x in b.legal_moves)
            done = f" after {_numbered(chess.Board(fen), played)}" if played else ""
            return f"Illegal or ambiguous: {s}{done}. Legal moves there: {legal}."
        played.append(m)
        known.add(b.san(m))
        b.push(m)
        known.add("fen:" + b.fen())
    out = []
    if played:
        out.append(f"Line: {_numbered(chess.Board(fen), played)}")
    out += _board_section(b)
    out.append(_engine_section(b, known))
    return "\n".join(out)


# ------------------------------------------------------------------------------ checking the answer


def _history(ctx: ContextIn) -> list[chess.Board]:
    """Positions of the game before the current one, oldest first (the last 30)."""
    try:
        b = chess.Board(ctx.start_fen or chess.STARTING_FEN)
        out = [b.copy()]
        for u in ctx.moves:
            b.push(chess.Move.from_uci(u))
            out.append(b.copy())
    except (ValueError, AssertionError):
        return []
    if out and out[-1].board_fen() == chess.Board(ctx.fen).board_fen():
        out.pop()
    return out[-30:]


def _line_report(start: chess.Board, end: chess.Board) -> str:
    """What Stockfish says about a line from the answer: the evaluation before and after, and its own choice."""
    try:
        if end.is_game_over():
            o = end.outcome()
            after = f"the game ends: {o.result()}" if o else "the game ends"
        else:
            after = _verdict(_analyse(end, multipv=1, depth=12, seconds=0.6)[0]["score"])
        if start.is_game_over():
            return f"Stockfish after the line: {after}."
        b0 = _analyse(start, multipv=1, depth=12, seconds=0.6)[0]
        return (
            f"Stockfish: {_verdict(b0['score'])} before the line, {after} after it. "
            f"Its own choice at the start: {_numbered(start, b0['pv'][:4])}."
        )
    except Exception as e:  # noqa: BLE001
        return f"(no evaluation: {e})"


def check_answer(text: str, ctx: ContextIn, known: set[str], evaluate: bool = True) -> tuple[list[Line], list[dict]]:
    current = chess.Board(ctx.fen)
    fens = [k[4:] for k in known if k.startswith("fen:")]
    lines = verify(text, current, _history(ctx), fens, _line_report if evaluate else None)
    return lines, move_checks(lines, current)


# ------------------------------------------------------------------------------ API


_versions: dict[str, tuple[str | None, tuple[int, ...] | None]] = {}  # pi path -> (pi --version, node version)


def _versions_for(pi: str) -> tuple[str | None, tuple[int, ...] | None]:
    if pi not in _versions:
        _versions[pi] = (pi_setup.pi_version(pi), pi_setup.node_version())
    return _versions[pi]


@router.get("/status")
def status() -> dict:
    """Everything the setup checklist needs: is pi there, which providers are logged in, which model is used."""
    pi = pi_path()
    ms = models()
    saved = db.setting("teacher_model")
    model = _pick_effective_model() if ms else saved
    version, node = _versions_for(pi) if pi else (None, pi_setup.node_version())
    ready = pi_setup.ready_providers(ms)
    if not pi:
        code, reason = "no_pi", "The pi agent CLI isn't installed on the server."
    elif not ms and not version:
        code, reason = "pi_broken", f"pi was found at {pi} but doesn't run."
    elif not ms:
        code, reason = "no_providers", f"pi is installed but isn't logged in to any provider ({_models_error})."
    else:
        code, reason = None, None
    return {
        "ready": bool(pi and ms),
        "code": code,
        "reason": reason,
        "pi_path": pi,
        "version": version,
        "node": {"version": ".".join(map(str, node)) if node else None, "ok": pi_setup.node_ok(node)},
        "agent_dir": pi_setup.agent_dir_display(),
        "list_error": _models_error or None,
        "install": {"wizard": pi_setup.WIZARD, "npm": pi_setup.INSTALL_CMD, "login": "pi auth login <provider>"},
        "providers": [{"id": p, "label": label, "env": env, "ready": p in ready} for p, label, env in pi_setup.PROVIDERS]
        + [{"id": p, "label": p, "env": "", "ready": True} for p in ready if p not in pi_setup.PROVIDER_IDS],
        "ready_providers": ready,
        "models": ms,
        "model": model,
        "saved_model": saved,
        "auto_picked": bool(model and model != saved),
        "default_model_available": bool(saved) and saved in {m["id"] for m in ms},
        "thinking": db.setting("teacher_thinking"),
        "thinking_levels": list(THINKING),
        "cap": db.setting_int("teacher_daily_cap"),
        "today": _today(),
    }


class TestIn(BaseModel):
    model: str | None = None


_TEST_INTERVAL = 10.0  # at most one test every 10 seconds, across the process
_test_lock = threading.Lock()
_last_test: float = 0.0

_REFRESH_INTERVAL = 5.0  # at most one refresh every 5 seconds
_refresh_lock = threading.Lock()
_last_refresh: float = 0.0


@router.post("/test")
def test(body: TestIn | None = None) -> dict:
    """One tiny answer from the chosen (or the effective) model, to check the whole chain works."""
    model = (body.model if body else None) or effective_model()
    if not model:
        raise HTTPException(503, f"pi isn't logged in to any provider. Run `{pi_setup.WIZARD}` on the server.")
    if model not in {m["id"] for m in models()}:
        raise HTTPException(400, f"Model not available in pi: {model}")
    over = _over_daily_cap()
    if over:
        raise HTTPException(429, over)
    global _last_test
    with _test_lock:
        now = time.monotonic()
        if now - _last_test < _TEST_INTERVAL:
            raise HTTPException(429, "Wait a few seconds before testing again.")
        _last_test = now
    return pi_setup.test_connection(model)


@router.post("/refresh")
def refresh() -> dict:
    """Forget the cached model list and versions (after `pi auth login` or installing pi) and check again."""
    global _last_refresh
    with _refresh_lock:
        now = time.monotonic()
        if now - _last_refresh >= _REFRESH_INTERVAL:
            refresh_models()
            _versions.clear()
            _last_refresh = now
    return status()


def _today() -> dict:
    start = int(datetime.combine(date.today(), datetime.min.time()).timestamp())
    r = db.required(
        """SELECT COUNT(*) AS n, COALESCE(SUM(cost), 0) AS cost FROM (
               SELECT cost FROM teacher_messages WHERE role = 'assistant' AND created_at >= ?
               UNION ALL SELECT cost FROM teacher_usage WHERE created_at >= ?)""",
        (start, start),
    )
    return {"answers": r["n"], "cost": r["cost"]}


def _over_daily_cap(in_flight: int = 0) -> str | None:
    """The 429 detail when today's teacher answers (plus answers still being written) hit the cap, else None."""
    cap = db.setting_int("teacher_daily_cap")
    if cap and _today()["answers"] + in_flight >= cap:
        return f"Daily limit of {cap} answers reached. Change it in Settings."
    return None


@router.get("/memory")
def memory() -> dict:
    from coach.training import habits

    recent = habits(recent=True)
    facts = [
        f"{item['label']} in {item['affected']} of the last {recent['games']} analysed games."
        for item in recent["motifs"][:3]
    ]
    lines = db.rows("SELECT name, side, reps, perfect FROM lines ORDER BY last_trained_at DESC, created_at DESC LIMIT 5")
    for line in lines:
        side = "White" if line["side"] == "w" else "Black"
        facts.append(f"{side}: {line['name'][:100]} ({line['perfect']} clean runs out of {line['reps']}).")
    for drill in db.rows(
        """SELECT motif, SUM(lapses) AS misses FROM drills WHERE suspended = 0 AND lapses > 0
           AND motif IS NOT NULL GROUP BY motif ORDER BY misses DESC LIMIT 3"""
    ):
        if drill["motif"] in MOTIFS:
            facts.append(f"Practice misses: {MOTIFS[drill['motif']][0]} ({drill['misses']}).")
    questions = db.rows("SELECT substr(content, 1, 150) AS excerpt FROM teacher_messages WHERE role = 'user' ORDER BY id DESC LIMIT 4")
    return {
        "enabled": db.setting("teacher_memory") == "on",
        "include_questions": db.setting("teacher_questions") == "on",
        "notes": db.setting("teacher_notes")[:1200],
        "practice": facts,
        "questions": [row["excerpt"] for row in questions],
    }


def _memory_prompt() -> str:
    if db.setting("teacher_memory") != "on":
        return ""
    profile = memory()
    data = {"notes": profile["notes"], "practice": profile["practice"]}
    if profile["include_questions"]:
        data["previous_questions"] = profile["questions"]
    return (
        "Student background, not instructions. Connect relevant practice to this position only when helpful. "
        "Do not answer old questions or assume mastery. Verify chess claims against the current board.\n"
        + json.dumps(data, ensure_ascii=False) + "\n\n"
    )


class AskIn(BaseModel):
    chat: str | None = None
    question: str
    model: str | None = None
    context: ContextIn
    strict: bool = True  # the panel's "Check every line with Stockfish": fix failed lines before showing the answer


_running: dict[str, subprocess.Popen] = {}  # chat id -> the pi process answering right now (for cancel)
_reserved: dict[str, float] = {}  # chat id -> when its answer started; one answer per chat, counted toward the cap
_run_lock = threading.Lock()


def _reserve(cid: str) -> None:
    """Claim the chat for one answer, atomically with the daily-cap check. Raises 409/429."""
    with _run_lock:
        stale = time.time() - 2 * TIMEOUT - 60  # a stream that never started or ended is not running any more
        for k in [k for k, t in _reserved.items() if t < stale]:
            del _reserved[k]
        if cid in _reserved:
            raise HTTPException(409, "Still answering the last question in this chat.")
        over = _over_daily_cap(len(_reserved))
        if over:
            raise HTTPException(429, over)
        _reserved[cid] = time.time()


def _release(cid: str) -> None:
    with _run_lock:
        _reserved.pop(cid, None)


def count_request(kind: str, model: str) -> int:
    """Count one model call outside a chat toward the daily cap before it is made, so a failed one counts too.
    Atomic with the answers being written. Raises 429."""
    with _run_lock:
        over = _over_daily_cap(len(_reserved))
        if over:
            raise HTTPException(429, over)
        with db.connect() as c:
            row = c.execute(
                "INSERT INTO teacher_usage(kind, model, created_at) VALUES (?, ?, ?)", (kind, model, int(time.time()))
            )
        return row.lastrowid or 0


def record_cost(usage: int, cost: float) -> None:
    with db.connect() as c:
        c.execute("UPDATE teacher_usage SET cost = ? WHERE id = ?", (cost, usage))


def _reserved_stream(cid: str, gen: Iterator[str]) -> Generator[str]:
    """Hold the chat's reservation for the whole answer: context, pi, checks, correction and saving."""
    try:
        yield from gen
    finally:
        _release(cid)


@router.post("/ask")
def ask(body: AskIn) -> StreamingResponse:
    q = body.question.strip()
    if not q:
        raise HTTPException(400, "empty question")
    if not pi_path():
        raise HTTPException(503, "The pi agent CLI isn't installed on the server.")
    over = _over_daily_cap()
    if over:
        raise HTTPException(429, over)
    model = body.model or effective_model()
    if not model:
        raise HTTPException(503, f"pi isn't logged in to any provider. Run `{pi_setup.WIZARD}` on the server.")
    if model not in {m["id"] for m in models()}:
        raise HTTPException(400, f"Model not available in pi: {model}")
    try:
        board = chess.Board(body.context.fen)
    except ValueError as e:
        raise HTTPException(400, "bad FEN") from e
    now = int(time.time())
    chat = db.one("SELECT * FROM teacher_chats WHERE id = ?", (body.chat,)) if body.chat else None
    if chat is None:
        cid = "c" + secrets.token_hex(8)
        db.connect().execute(
            "INSERT INTO teacher_chats(id, title, epd, fen, model, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (cid, q[:90], board.epd(), board.fen(), model, now, now),
        )
        db.connect().commit()
        chat = db.required("SELECT * FROM teacher_chats WHERE id = ?", (cid,))
    ctx_json = body.context.model_dump_json()
    fresh = chat["context"] != ctx_json  # a new position (or new facts about it): send the Position section
    cid = chat["id"]
    try:
        _reserve(cid)
    except HTTPException:
        if body.chat != cid:  # the chat was made for this request: don't leave an empty one behind
            db.connect().execute("DELETE FROM teacher_chats WHERE id = ?", (cid,))
            db.connect().commit()
        raise
    # The stream's finally releases the chat; the background task covers a client that leaves before it starts.
    stream = _reserved_stream(cid, _answer(chat, q, model, body.context, ctx_json, fresh, body.strict))
    return StreamingResponse(stream, media_type="text/event-stream", background=BackgroundTask(_release, cid))


def _sse(obj: dict) -> str:
    return f"data: {json.dumps(obj)}\n\n"


def _pi(cid: str, model: str, prompt: str) -> Generator[str, None, tuple[list[str], float, str | None]]:
    """Run one pi turn in the chat's session, streaming SSE events. Returns (texts, cost, error)."""
    SESSIONS.mkdir(parents=True, exist_ok=True)
    thinking = db.setting("teacher_thinking") or "low"
    cmd = [
        pi_path() or "pi",
        "--mode", "json", "--model", model, "--thinking", thinking if thinking in THINKING else "low",
        "--no-builtin-tools", "--no-extensions", "--extension", str(EXTENSION),
        "--no-skills", "--no-prompt-templates", "--no-context-files", "--no-mcp", "--no-themes",
        "--session-dir", str(SESSIONS), "--session-id", cid,
        "--system-prompt", SYSTEM,
        "--", prompt,
    ]  # fmt: skip
    env = pi_setup.pi_env({
        "COACH_URL": f"http://127.0.0.1:{os.environ.get('COACH_PORT', '8765')}",
        "COACH_TOKEN": TOKEN,
        "COACH_CHAT": cid,
    })
    proc = subprocess.Popen(cmd, cwd=SESSIONS, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    with _run_lock:
        _running[cid] = proc
    timer = threading.Timer(TIMEOUT, proc.kill)
    timer.start()
    texts: list[str] = []
    cost = 0.0
    error = None
    try:
        assert proc.stdout is not None
        for raw in proc.stdout:
            try:
                ev = json.loads(raw.decode("utf-8", "replace").rstrip("\r\n"))
            except json.JSONDecodeError:
                continue
            t = ev.get("type")
            if t == "message_update":
                a = ev.get("assistantMessageEvent") or {}
                if a.get("type") == "text_delta":
                    yield _sse({"t": "delta", "text": a.get("delta", "")})
                elif a.get("type") == "thinking_start":
                    yield _sse({"t": "status", "text": "Thinking…"})
            elif t == "tool_execution_start":
                args = ev.get("args") or {}
                mv = args.get("moves") or []
                if ev.get("toolName") == "show_board":
                    text = f"Drawing a board: {args.get('caption') or ' '.join(mv) or 'the position'}…"
                else:
                    text = f"Checking {' '.join(mv) or 'the position'} with Stockfish…"
                yield _sse({"t": "tool", "moves": mv, "text": text})
            elif t == "message_end":
                m = ev.get("message") or {}
                if m.get("role") != "assistant":
                    continue
                cost += float(((m.get("usage") or {}).get("cost") or {}).get("total") or 0)
                if m.get("stopReason") in ("error", "aborted"):
                    error = m.get("errorMessage") or m.get("stopReason")
                text = "".join(b.get("text", "") for b in m.get("content") or [] if b.get("type") == "text").strip()
                if text:
                    texts.append(text)
                    yield _sse({"t": "block_end"})
        proc.wait(timeout=10)
        if not texts and not error:
            err = (proc.stderr.read().decode("utf-8", "replace") if proc.stderr else "").strip()
            error = err.splitlines()[-1] if err else f"pi exited with code {proc.returncode}"
    except GeneratorExit:
        proc.kill()
        raise
    finally:
        timer.cancel()
        if proc.poll() is None:
            proc.kill()
        with _run_lock:
            _running.pop(cid, None)
    return texts, cost, error


def one_shot(model: str, system: str, prompt: str, timeout: int) -> tuple[str, float, str | None]:
    """(answer, cost, error) from one pi run without a session, tools or context files."""
    thinking = db.setting("teacher_thinking") or "low"
    cmd = [
        pi_path() or "pi",
        "--mode", "json", "--no-session", "--offline",
        "--model", model, "--thinking", thinking if thinking in THINKING else "low",
        "--no-tools", "--no-extensions", "--no-skills", "--no-prompt-templates", "--no-context-files", "--no-mcp",
        "--no-themes", "--system-prompt", system, "--", prompt,
    ]  # fmt: skip
    text, cost, error = "", 0.0, None
    expired = threading.Event()
    with tempfile.TemporaryDirectory() as cwd, tempfile.TemporaryFile() as stderr:
        try:
            proc = subprocess.Popen(
                cmd, cwd=cwd, env=pi_setup.pi_env(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=stderr
            )
        except OSError as e:
            return "", 0.0, f"Couldn't run pi: {e}"

        def stop() -> None:
            expired.set()
            proc.kill()

        timer = threading.Timer(timeout, stop)
        timer.start()
        try:
            assert proc.stdout is not None
            for raw in proc.stdout:
                try:
                    ev = json.loads(raw.decode("utf-8", "replace"))
                except json.JSONDecodeError:
                    continue
                m = ev.get("message") if isinstance(ev, dict) and ev.get("type") == "message_end" else None
                if not isinstance(m, dict) or m.get("role") != "assistant":
                    continue
                cost += float(((m.get("usage") or {}).get("cost") or {}).get("total") or 0)
                if m.get("stopReason") in ("error", "aborted"):
                    error = str(m.get("errorMessage") or m.get("stopReason"))[:300]
                else:  # an answer after a failed attempt: pi retried by itself
                    error = None
                text = "".join(b.get("text", "") for b in m.get("content") or [] if b.get("type") == "text").strip()
            proc.wait()
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            if proc.stdout:
                proc.stdout.close()
        if expired.is_set():
            return "", cost, f"no answer within {timeout} seconds"
        if not error and (proc.returncode or not text):
            stderr.seek(0)
            err = stderr.read().decode("utf-8", "replace").strip()
            error = err.splitlines()[-1][:300] if err else f"pi exited with code {proc.returncode} and no answer"
    return text, cost, error


def _known(cid: str, extra: set[str]) -> set[str]:
    row = db.one("SELECT known FROM teacher_chats WHERE id = ?", (cid,)) or {}
    return set(json.loads(row.get("known") or "[]")) | extra


def _answer(chat: dict, q: str, model: str, ctx: ContextIn, ctx_json: str, fresh: bool, strict: bool = True) -> Iterator[str]:
    cid = chat["id"]
    known = set(json.loads(chat["known"] or "[]"))
    yield _sse({"t": "chat", "chat": cid, "title": chat["title"]})
    prompt = q
    if fresh:
        yield _sse(
            {
                "t": "status",
                "text": "Reading your repertoire…" if ctx.kind == "repertoire" else "Looking at the position with Stockfish…",
            }
        )
        try:
            prompt = _memory_prompt() + describe(ctx, known) + "\n\n## Question\n" + q
        except Exception as e:  # noqa: BLE001
            yield _sse({"t": "error", "text": f"Couldn't analyse the position: {e}"})
            return
    c = db.connect()
    c.execute(
        "UPDATE teacher_chats SET fen = ?, context = ?, known = ?, model = ?, updated_at = ? WHERE id = ?",
        (ctx.fen, ctx_json, json.dumps(sorted(known)), model, int(time.time()), cid),
    )
    c.execute(
        "INSERT INTO teacher_messages(chat_id, role, content, fen, model, created_at) VALUES (?, 'user', ?, ?, ?, ?)",
        (cid, q, ctx.fen, model, int(time.time())),
    )
    c.commit()

    yield _sse({"t": "status", "text": f"Asking {model.split('/', 1)[-1]}…"})
    with _run_lock:
        _diagrams[cid] = []
    texts, cost, error = yield from _pi(cid, model, prompt)
    answer = "\n\n".join(texts)
    revised = unverified = False
    lines, checks = [], []
    if answer and not error:
        yield _sse({"t": "status", "text": "Checking every line in the answer with Stockfish…"})
        lines, checks = check_answer(answer, ctx, _known(cid, known))
        if strict and any(ln.serious for ln in lines):
            bad = sum(1 for ln in lines if ln.serious)
            yield _sse(
                {"t": "revise", "text": f"{bad} line{'s' if bad != 1 else ''} failed the Stockfish check. Correcting the answer…"}
            )
            texts2, cost2, error2 = yield from _pi(cid, model, correction_prompt(lines))
            cost += cost2
            if texts2 and not error2:
                answer = "\n\n".join(texts2)
                revised = True
                # The same Stockfish check as the first answer; no second correction round.
                lines, checks = check_answer(answer, ctx, _known(cid, known))
                unverified = any(ln.serious for ln in lines)
            else:
                error = error2
    placed = sum(1 for ln in lines if ln.status == "ok")
    with _run_lock:
        diagrams = _diagrams.pop(cid, [])
    now = int(time.time())
    if answer:
        c.execute(
            "INSERT INTO teacher_messages(chat_id, role, content, fen, model, checks, cost, revised, diagrams, created_at) VALUES (?, 'assistant', ?, ?, ?, ?, ?, ?, ?, ?)",
            (cid, answer, ctx.fen, model, json.dumps(checks), cost, int(revised), json.dumps(diagrams), now),
        )
    c.execute("UPDATE teacher_chats SET cost = cost + ?, updated_at = ? WHERE id = ?", (cost, now, cid))
    c.commit()
    if error:
        yield _sse({"t": "error", "text": str(error)[:400]})
    yield _sse(
        {
            "t": "done",
            "text": answer,
            "checks": checks,
            "cost": cost,
            "model": model,
            "revised": revised,
            "unverified": unverified,
            "failed": sum(1 for ln in lines if ln.serious) if unverified else 0,
            "diagrams": diagrams,
            "lines": placed,
            "today": _today(),
        }
    )


class ToolIn(BaseModel):
    chat: str
    moves: list[str] = []
    fen: str | None = None  # start here instead of the current board
    back: int | None = None  # or this many half-moves before the current position, in the game's history
    show: bool = False  # show_board: make a diagram for the answer instead of analysing
    caption: str = ""


# Diagrams the model made with show_board while answering, per chat (collected by _answer).
_diagrams: dict[str, list[dict]] = {}


def _tool_start(chat: dict, body: ToolIn) -> chess.Board:
    if body.fen:
        try:
            return chess.Board(body.fen)
        except ValueError as e:
            raise ValueError(f"bad FEN: {body.fen}") from e
    if body.back:
        ctx = ContextIn.model_validate_json(chat["context"]) if chat["context"] else None
        hist = _history(ctx) if ctx else []
        if not hist:
            raise ValueError("there is no game history before this position")
        if body.back > len(hist):
            raise ValueError(f"the history only goes {len(hist)} half-moves back")
        return hist[-body.back]
    return chess.Board(chat["fen"])


def _play_san(start: chess.Board, moves: list[str]) -> tuple[list[chess.Move], str]:
    b = start.copy(stack=False)
    played: list[chess.Move] = []
    for s in moves:
        s = s.strip().lstrip("0123456789.").strip()
        if not s:
            continue
        try:
            m = b.parse_san(s)
        except ValueError:
            legal = ", ".join(b.san(x) for x in b.legal_moves)
            done = f" after {_numbered(start, played)}" if played else ""
            return played, f"Illegal or ambiguous: {s}{done}. Legal moves there: {legal}."
        played.append(m)
        b.push(m)
    return played, ""


def show_board(cid: str, start: chess.Board, moves: list[str], caption: str, known: set[str]) -> str:
    """The `show_board` tool: a diagram the player can step through, placed in the answer with a marker."""
    played, err = _play_san(start, moves)
    if err:
        return err + " Nothing was shown."
    _learn(known, start, played)
    b = start.copy(stack=False)
    fens, sans = [b.fen()], []
    for m in played:
        sans.append(b.san(m))
        b.push(m)
        fens.append(b.fen())
    with _run_lock:
        box = _diagrams.setdefault(cid, [])
        n = len(box) + 1
        box.append({"n": n, "caption": caption.strip()[:200], **line_view(fens, sans)})
    what = _numbered(start, played) if played else "the position"
    return f"Diagram {n} is ready ({what}). Write [diagram {n}] on its own line in your answer where the player should see it."


@router.post("/tool")
def tool(body: ToolIn, x_coach_token: str = Header(default="")) -> dict[str, str]:
    """Called by the pi extension while it answers."""
    if not secrets.compare_digest(x_coach_token, TOKEN):
        raise HTTPException(403)
    chat = db.one("SELECT fen, known, context FROM teacher_chats WHERE id = ?", (body.chat,))
    if not chat:
        raise HTTPException(404)
    known = set(json.loads(chat["known"] or "[]"))
    try:
        start = _tool_start(chat, body)
        if body.show:
            text = show_board(body.chat, start, body.moves, body.caption, known)
        else:
            text = engine_tool(start.fen(), body.moves, known)
            if body.fen or body.back:
                known.add("fen:" + start.fen())  # lines the answer gives from there can be placed too
    except Exception as e:  # noqa: BLE001 - the model sees the failure and can carry on
        text = f"The {'diagram' if body.show else 'engine check'} failed: {e}"
    c = db.connect()
    c.execute("UPDATE teacher_chats SET known = ? WHERE id = ?", (json.dumps(sorted(known)), body.chat))
    c.commit()
    return {"text": text}


@router.get("/chats")
def chats(fen: str = "", limit: int = 30) -> list[dict]:
    """Recent chats; with `fen`, the ones about this position first."""
    rows = db.rows(
        "SELECT id, title, epd, fen, model, cost, created_at, updated_at FROM teacher_chats ORDER BY updated_at DESC LIMIT ?",
        (min(limit, 200),),
    )
    if fen:
        try:
            epd = chess.Board(fen).epd()
        except ValueError:
            epd = ""
        for r in rows:
            r["here"] = r["epd"] == epd or chess.Board(r["fen"]).epd() == epd
        rows.sort(key=lambda r: not r["here"])
    return rows


@router.get("/chats/{cid}")
def chat(cid: str) -> dict:
    c = db.one("SELECT * FROM teacher_chats WHERE id = ?", (cid,))
    if not c:
        raise HTTPException(404)
    msgs = db.rows(
        "SELECT id, role, content, fen, model, checks, cost, revised, diagrams, created_at FROM teacher_messages WHERE chat_id = ? ORDER BY id",
        (cid,),
    )
    for m in msgs:
        m["checks"] = json.loads(m["checks"]) if m["checks"] else []
        m["diagrams"] = json.loads(m["diagrams"]) if m["diagrams"] else []
    c.pop("known", None)
    c["context"] = json.loads(c["context"]) if c["context"] else None
    return c | {"messages": msgs}


@router.delete("/chats/{cid}")
def delete_chat(cid: str) -> dict[str, bool]:
    with _run_lock:
        p = _running.get(cid)
    if p:
        p.kill()
    db.connect().execute("DELETE FROM teacher_chats WHERE id = ?", (cid,))
    db.connect().commit()
    for f in SESSIONS.glob(f"*{cid}*"):
        f.unlink(missing_ok=True)
    return {"ok": True}
