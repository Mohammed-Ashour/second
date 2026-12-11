"""Check the moves in a teacher answer against the board.

The answer is split into lines of moves ("12.dxc6 Bxc6 13.Bxc6+"). Each line is placed on a position it can start
from: the current board, an earlier position of the game, a position on one of Stockfish's lines from this chat, or
a position reached by an earlier line of the same answer. Then it's replayed move by move. Lines that replay are
evaluated (by a callback, Stockfish in the app); lines that don't are reported, so the model can be asked to fix them.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

import chess

MOVE_RE = re.compile(
    r"(?<![\w/-])(?P<num>\d+\s?(?:\.\.\.|…|\.)\s?|(?:\.\.\.|…)\s?)?"
    r"(?P<san>(?:[KQRBN][a-h]?[1-8]?x?[a-h][1-8](?:=[QRBN])?|[a-h]x[a-h][1-8](?:=[QRBN])?|[a-h][1-8](?:=[QRBN])?"
    r"|O-O-O|O-O|0-0-0|0-0)[+#]?)(?:[!?]{1,2})?(?![\w-])"
)
# Words before a SAN-like token that make it a piece on a square ("your Bb5"), not a move.
REFERENCE = re.compile(r"(?:\b(?:the|your|my|his|her|their|a|an|on|to|White's|Black's|whose|that)\s+)$", re.I)


@dataclass
class Token:
    san: str
    num: int | None  # move number, if written
    black: bool | None  # True: "12...", False: "12.", None: no number
    start: int
    end: int
    mark: str = ""  # "+" or "#" as written


@dataclass
class Line:
    tokens: list[Token]
    start_label: str = ""
    start_fen: str | None = None
    ok: int = 0  # how many moves replayed
    status: str = "unplaced"  # ok | illegal | unplaced | reference
    error: str = ""
    report: str = ""
    sans: list[str] = field(default_factory=list)
    fens: list[str] = field(default_factory=list)  # positions along the line, start included

    @property
    def text(self) -> str:
        out = []
        for i, t in enumerate(self.tokens):
            mv = t.san + t.mark
            if t.num is not None:
                out.append(f"{t.num}{'...' if t.black else '.'}{mv}")
            elif i == 0 and t.black:
                out.append(f"...{mv}")
            else:
                out.append(mv)
        return " ".join(out)

    @property
    def serious(self) -> bool:
        """A failure worth a correction: a numbered or multi-move line, not a lone token in prose."""
        return self.status in ("illegal", "unplaced") and (len(self.tokens) > 1 or self.tokens[0].num is not None)


def tokenize(text: str) -> list[Line]:
    lines: list[Line] = []
    cur: Line | None = None
    prev_end = -10
    for m in MOVE_RE.finditer(text):
        san = m.group("san").replace("0", "O")
        num_s = m.group("num")
        num, black = None, None
        if num_s:
            digits = re.match(r"\d+", num_s)
            num = int(digits.group()) if digits else None
            black = "..." in num_s or "…" in num_s
        bare_square = re.fullmatch(r"[a-h][1-8][+#]?", san) is not None
        gap = text[prev_end : m.start()] if prev_end >= 0 else None
        continues = (
            cur is not None and gap is not None and re.fullmatch(r"[ \t]{1,2}", gap) is not None
        )  # "Nd2, Ne1" are alternatives
        if bare_square and num_s is None and not continues:
            cur = None  # "the pawn on e5": a square, not a move
            prev_end = m.end()
            continue
        tok = Token(san.rstrip("+#"), num, black, m.start(), m.end(), san[len(san.rstrip("+#")) :])
        if continues and cur is not None:
            cur.tokens.append(tok)
        else:
            cur = Line([tok])
            before = text[max(0, m.start() - 12) : m.start()]
            if num_s is None and REFERENCE.search(before):
                cur.status = "reference"
            lines.append(cur)
        prev_end = m.end()
    return lines


def _replay(b: chess.Board, tokens: list[Token]) -> tuple[int, list[str], list[str], str]:
    bb = b.copy(stack=False)
    sans, fens = [], [bb.fen()]
    for k, t in enumerate(tokens):
        try:
            mv = bb.parse_san(t.san)
        except ValueError:
            legal = ", ".join(bb.san(x) for x in list(bb.legal_moves)[:40])
            return k, sans, fens, f"{t.san} is illegal there (legal moves: {legal})"
        sans.append(bb.san(mv))
        bb.push(mv)
        fens.append(bb.fen())
    return len(tokens), sans, fens, ""


def _fits(b: chess.Board, t: Token) -> bool:
    if t.black is not None and b.turn != (chess.BLACK if t.black else chess.WHITE):
        return False
    return t.num is None or b.fullmove_number == t.num


def verify(
    text: str,
    current: chess.Board,
    history: list[chess.Board],
    line_fens: list[str],
    evaluate: Callable[[chess.Board, chess.Board], str] | None = None,
    max_eval: int = 10,
) -> list[Line]:
    """`history`: earlier positions of the game, oldest first. `line_fens`: positions on Stockfish lines of this chat.
    `evaluate(start, end)` returns a short Stockfish report for a line that replays."""
    lines = tokenize(text)
    found: list[tuple[str, chess.Board]] = []  # positions reached by earlier lines of this answer
    hist = [(f"after {_last(b)}" if b.move_stack else "the position before", b) for b in reversed(history)]
    stock = []
    for f in dict.fromkeys(line_fens):
        try:
            stock.append(("a position on one of Stockfish's lines", chess.Board(f)))
        except ValueError:
            continue
    evaluated = 0
    for ln in lines:
        if ln.status == "reference":
            continue
        first = ln.tokens[0]
        if first.num is None and len(ln.tokens) == 1 and _piece_stands(current, history, first.san):
            ln.status = "reference"  # "Bb5" where a bishop stands on b5: a piece, not a move
            continue
        cands = [("the current position", current), *reversed(found), *hist]
        if first.num is not None or len(ln.tokens) > 1:
            cands += stock
        best = None
        numbered_fit = None  # the first position whose move number and side match, even if the move fails there
        for label, b in cands:
            if not _fits(b, first):
                continue
            k, sans, fens, err = _replay(b, ln.tokens)
            if numbered_fit is None and first.num is not None:
                numbered_fit = (k, label, b, sans, fens, err)
            if k == len(ln.tokens):
                best = (k, label, b, sans, fens, err)
                break
            if k > 0 and (best is None or k > best[0]):
                best = (k, label, b, sans, fens, err)
        if best is None and numbered_fit is not None:
            best = numbered_fit  # "4...Qh4" when it's move 4 for Black here: illegal, not unplaceable
        if best is None:
            ln.status = "unplaced"
            ln.error = "it doesn't start from the current position, the game, or any line discussed in this chat"
            continue
        k, label, b, sans, fens, err = best
        ln.ok, ln.start_label, ln.start_fen, ln.sans, ln.fens = k, label, b.fen(), sans, fens
        ln.status = "ok" if k == len(ln.tokens) else "illegal"
        ln.error = err
        for f in fens[1:]:
            found.append(("a position reached earlier in your answer", chess.Board(f)))
        if evaluate and evaluated < max_eval and k > 0:
            evaluated += 1
            ln.report = evaluate(b, chess.Board(fens[-1]))
    return lines


def _last(b: chess.Board) -> str:
    bb = b.copy()
    mv = bb.pop()
    return f"{bb.fullmove_number}{'.' if bb.turn == chess.WHITE else '...'}{bb.san(mv)}"


def _piece_stands(current: chess.Board, history: list[chess.Board], san: str) -> bool:
    m = re.fullmatch(r"([KQRBN])([a-h][1-8])", san)
    if not m:
        return False
    pt = chess.Piece.from_symbol(m.group(1)).piece_type
    sq = chess.parse_square(m.group(2))
    for b in [current, *history[-2:]]:
        p = b.piece_at(sq)
        if p and p.piece_type == pt:
            return True
    return False


def line_view(fens: list[str], sans: list[str]) -> dict:
    """A line for the panel's small board: positions (start included), moves in SAN and UCI."""
    ucis = []
    for f, s in zip(fens, sans):
        ucis.append(chess.Board(f).parse_san(s).uci())
    return {"fens": fens, "sans": sans, "ucis": ucis}


def move_checks(lines: list[Line], current: chess.Board) -> list[dict]:
    """Per distinct move, for the UI: ok (replayed and evaluated), illegal, or unchecked. `uci` when legal now."""
    rank = {"ok": 0, "unchecked": 1, "illegal": 2}
    out: dict[str, dict] = {}
    for ln in lines:
        if ln.status == "reference":
            continue
        for i, t in enumerate(ln.tokens):
            if ln.status == "unplaced":
                st = "unchecked"
            else:
                st = "ok" if i < ln.ok else "illegal" if i == ln.ok else "unchecked"
            uci = None
            if ln.start_fen == current.fen() and i == 0 and st == "ok":
                uci = current.parse_san(t.san).uci()
            prev = out.get(t.san)
            if prev is None or rank[st] < rank[prev["status"]]:
                out[t.san] = {"san": t.san, "status": st, "ok": st == "ok", "uci": uci or (prev or {}).get("uci")}
                if st == "ok":  # the line it's in, so the panel can replay it on a small board
                    out[t.san]["line"] = line_view(ln.fens, ln.sans)
                    out[t.san]["i"] = i + 1
    return list(out.values())


def correction_prompt(lines: list[Line]) -> str:
    items = []
    for ln in lines:
        if ln.status == "reference":
            continue
        where = f" from {ln.start_label}" if ln.start_label else ""
        if ln.status == "ok":
            items.append(f'- "{ln.text}"{where}: legal. {ln.report}'.rstrip())
        elif ln.status == "illegal":
            done = " ".join(ln.sans)
            items.append(f'- "{ln.text}"{where}: {f"after {done}, " if done else ""}{ln.error}.')
        else:
            items.append(f'- "{ln.text}": couldn\'t be placed: {ln.error}.')
    return (
        "[Automatic check by Pawn Coach. This message comes from the app, not from the player.]\n"
        "I replayed every line in your last answer on the board and checked it with Stockfish:\n"
        + "\n".join(items)
        + "\n\nRewrite your answer for the player so that every move and every claim agrees with these results. "
        "Fix or drop the lines that failed, and use the stockfish tool for any new line you want to show. "
        "Reply with the complete corrected answer only, and don't mention this check."
    )
