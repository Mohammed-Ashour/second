"""Name the kind of error behind a mistake, in words a club player uses.

Each mistake or blunder gets one label, from the position before the move, Stockfish's best move
there, and Stockfish's view of the position after the move (its evaluation and the opponent's best
reply). It's all cheap python-chess work on top of the stored analysis; no extra engine time.
"""

from __future__ import annotations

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
    "positional": (
        "Slow or aimless move",
        "No tactic: the move wasted time or weakened you. Ask what your worst piece is and what your opponent wants.",
    ),
}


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


def _swing(board: chess.Board, color: chess.Color, line: list[str], plies: int = 4) -> int:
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


def classify_error(board: chess.Board, played: str, before: dict | None, after: dict | None) -> str:
    """`before`/`after`: positions rows (sf_cp/sf_mate white POV, sf_best, sf_pv) before and after the move."""
    me = board.turn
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
    return "positional"
