"""Name the kind of error behind a mistake, in words a club player uses.

Each mistake or blunder gets one label, from the position before the move, Stockfish's best move
there, and Stockfish's view of the position after the move (its evaluation and the opponent's best
reply). It's all cheap python-chess work on top of the stored analysis; no extra engine time.
"""

from __future__ import annotations

from collections.abc import Sequence

import chess

VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 100}

# Ordered by how they're shown. Each: (label, the habit that fixes it).
MOTIFS = {
    "allowed_mate": ("Allowed a mate", "Before every move, look at all of your opponent's checks after it."),
    "hung_piece": (
        "Left material hanging",
        "Before every move, ask what it leaves undefended, and whether the piece you move is safe on its new square.",
    ),
    "allowed_tactic": (
        "Allowed a tactic",
        "Before every move, list your opponent's checks, captures and threats after it: forks and pins come from there.",
    ),
    "missed_mate": ("Missed a mate", "When the enemy king is exposed, look at every check first, even the unlikely ones."),
    "missed_capture": (
        "Missed a free piece",
        "Every move, scan for enemy pieces that are undefended or attacked by something cheaper.",
    ),
    "missed_fork": (
        "Missed a double attack",
        "Look for moves that attack two things at once, especially knight jumps and queen checks.",
    ),
    "missed_tactic": ("Missed a forcing move", "Check your forcing moves (checks, captures, threats) before quiet ones."),
    "deep_tactic": (
        "Deeper tactic",
        "Material changed hands three to five moves later. In sharp positions, follow the forcing lines a move or two "
        "further before you commit, for both sides.",
    ),
    "let_slip": (
        "Let a won game slip",
        "When you're winning, play safe: check your opponent's threats first, trade pieces, and take away their "
        "counterplay before you go for more.",
    ),
    "king_safety": (
        "Weakened your king",
        "Pawns in front of your castled king don't come back. Before you push one, ask what squares it gives up and "
        "which enemy pieces can use them.",
    ),
    "endgame": (
        "Endgame technique",
        "In the endgame: activate your king, push passed pawns, put rooks behind them, and count before you trade "
        "into a pawn ending.",
    ),
    "opening": (
        "Opening inaccuracy",
        "Develop your pieces, castle and fight for the centre; don't move a piece twice or grab pawns without a "
        "reason. If it repeats, learn the line in Repertoire.",
    ),
    "positional": (
        "Strategic error",
        "No tactic, opening, endgame or king-safety reason found: the move gave up something long-term (a weak "
        "square, a bad trade, a passive piece). Ask what your worst piece is and what your opponent wants.",
    ),
}

DEEP_PLIES = 10  # how far "Deeper tactic" looks in Stockfish's line (short tactics look 5 plies)
WINNING_CP = 300  # "Let a won game slip": you were this far ahead before the move
ENDGAME_PIECES = 4  # queens, rooks, bishops and knights left on the board, both sides


def _shelter_push(board: chess.Board, move: chess.Move) -> bool:
    """A pawn move from in front of your castled (or wing) king."""
    piece = board.piece_at(move.from_square)
    king = board.king(board.turn)
    if not piece or piece.piece_type != chess.PAWN or king is None:
        return False
    kf, kr = chess.square_file(king), chess.square_rank(king)
    home = 0 if board.turn == chess.WHITE else 7
    if abs(kr - home) > 1 or kf in (3, 4):  # king still in the middle, or walked up the board
        return False
    pf, pr = chess.square_file(move.from_square), chess.square_rank(move.from_square)
    ahead = (pr - kr) if board.turn == chess.WHITE else (kr - pr)
    return abs(pf - kf) <= 1 and 1 <= ahead <= 2


def _mate_for(score_mate: int | None, white: bool) -> int | None:
    """Mate distance from `white`'s point of view (positive = they mate), or None."""
    if score_mate is None:
        return None
    return score_mate if white else -score_mate


def _balance(board: chess.Board, color: chess.Color) -> int:
    """Material of `color` minus the opponent's, kings excluded."""
    total = 0
    for piece_type in (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
        v = VALUE[piece_type]
        total += v * (len(board.pieces(piece_type, color)) - len(board.pieces(piece_type, not color)))
    return total


def _swing(board: chess.Board, color: chess.Color, line: Sequence[str], plies: int = 4) -> int:
    """Change in `color`'s material balance over the first `plies` moves of `line` from `board`."""
    start = _balance(board, color)
    b = board.copy(stack=False)
    for u in line[:plies]:
        m = chess.Move.from_uci(u)
        if m not in b.legal_moves:
            break
        b.push(m)
    return _balance(b, color) - start


def _cheap_capture(board: chess.Board, move: chess.Move) -> bool:
    """A capture of an undefended piece, or of a piece worth more than the capturer."""
    if not board.is_capture(move) or board.is_en_passant(move):
        return False
    victim, attacker = board.piece_at(move.to_square), board.piece_at(move.from_square)
    if not victim or not attacker:
        return False
    return VALUE[victim.piece_type] > VALUE[attacker.piece_type] or not board.is_attacked_by(victim.color, move.to_square)


def _double_attack(board: chess.Board, move: chess.Move) -> bool:
    """After `move`, the moved piece attacks two or more valuable enemy pieces (or the king plus one)."""
    after = board.copy(stack=False)
    after.push(move)
    piece = after.piece_at(move.to_square)
    if not piece:
        return False
    targets = 0
    for sq in after.attacks(move.to_square):
        t = after.piece_at(sq)
        if (
            t
            and t.color != piece.color
            and (t.piece_type == chess.KING or VALUE[t.piece_type] > VALUE[piece.piece_type] or VALUE[t.piece_type] >= 5)
        ):
            targets += 1
    return targets >= 2


def classify_error(board: chess.Board, played: str, before: dict | None, after: dict | None, ply: int | None = None) -> str:
    """`before`/`after`: positions rows (sf_cp/sf_mate white POV, sf_best, sf_pv) before and after the move.
    `ply`: the move's half-move index in the game (0-based), when the board came from an EPD without move numbers."""
    me = board.turn
    if ply is None:
        ply = (board.fullmove_number - 1) * 2 + (board.turn == chess.BLACK)
    move = chess.Move.from_uci(played)
    after_board = board.copy(stack=False)
    after_board.push(move)

    # What the move allowed.
    if after:
        mate_after = _mate_for(after.get("sf_mate"), me == chess.WHITE)
        mate_before = _mate_for(before.get("sf_mate"), me == chess.WHITE) if before else None
        if mate_after is not None and mate_after < 0 and (mate_before is None or mate_before > 0):
            return "allowed_mate"
        reply_line = (after.get("sf_pv") or after.get("sf_best") or "").split()
        # Material lost: compare with where you stood before your move.
        lost = _swing(board, me, [played, *reply_line], plies=5)
        if lost <= -1 and reply_line:
            reply = chess.Move.from_uci(reply_line[0])
            if reply in after_board.legal_moves and _cheap_capture(after_board, reply):
                return "hung_piece"
            return "allowed_tactic"
        if reply_line:
            reply = chess.Move.from_uci(reply_line[0])
            if reply in after_board.legal_moves and (after_board.gives_check(reply) or _double_attack(after_board, reply)):
                return "allowed_tactic"  # a forcing check or double attack, even if the gain comes later

    # What the move missed.
    if before:
        mate_before = _mate_for(before.get("sf_mate"), me == chess.WHITE)
        if mate_before is not None and mate_before > 0:
            return "missed_mate"
        best_line = (before.get("sf_pv") or before.get("sf_best") or "").split()
        if best_line:
            best = chess.Move.from_uci(best_line[0])
            if best in board.legal_moves:
                gain = _swing(board, me, best_line, plies=5)
                if gain >= 1 or board.gives_check(best):
                    if _cheap_capture(board, best) and gain >= 2:
                        return "missed_capture"
                    if _double_attack(board, best):
                        return "missed_fork"
                    return "missed_tactic"

    # No short tactic. Material that changes hands later in Stockfish's lines.
    reply_line = (after.get("sf_pv") or "").split() if after else []
    if reply_line and _swing(board, me, [played, *reply_line], plies=DEEP_PLIES) <= -1:
        return "deep_tactic"
    best_line = (before.get("sf_pv") or "").split() if before else []
    if best_line and _swing(board, me, best_line, plies=DEEP_PLIES) >= 2:
        return "deep_tactic"
    # Where it happened, and what kind of move it was.
    if before and before.get("sf_cp") is not None:
        cp = before["sf_cp"] if me == chess.WHITE else -before["sf_cp"]
        if cp >= WINNING_CP:
            return "let_slip"
    if _shelter_push(board, move):
        return "king_safety"
    pieces = sum(len(board.pieces(t, c)) for t in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN) for c in chess.COLORS)
    if pieces <= ENDGAME_PIECES:
        return "endgame"
    if ply < 20:
        return "opening"
    return "positional"
