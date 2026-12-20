"""Move selection on top of the Pawn model.

Additions over upstream Pawn:
- history-aware repetition avoidance (we always have the full game, so we use it),
- strength levels via sampling temperature and a top-k cut,
- an optional 2-ply "lookahead" mode: for the policy's top candidates, assume the opponent
  replies with Pawn's own best move, and score the resulting position with the value head.
- under-promotion: Pawn can only express queen promotions; we still pick an under-promotion
  if it is the only way to avoid stalemate.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

import chess
import numpy as np

from coach.pawn_model import PawnModel, encode_fen, uci_to_idx

# name -> (temperature, top_k, lookahead)
LEVELS: dict[str, tuple[float, int, bool]] = {
    "beginner": (1.6, 12, False),
    "casual": (0.9, 6, False),
    "club": (0.45, 4, False),
    "strong": (0.0, 1, False),
    "max": (0.0, 1, True),
}


@dataclass
class Candidate:
    move: chess.Move
    prob: float


def _legal(board: chess.Board) -> list[chess.Move]:
    return [m for m in board.legal_moves if not m.promotion or m.promotion == chess.QUEEN]


class PawnEngine:
    def __init__(self, model: PawnModel | None = None, batch: int = 64) -> None:
        self.model = model or PawnModel()
        self.batch = batch
        self._lock = threading.Lock()  # numpy releases the GIL; keep peak memory bounded

    # ------------------------------------------------------------ raw model access
    def raw(self, boards: list[chess.Board]) -> tuple[np.ndarray, np.ndarray, list[bool]]:
        enc = [encode_fen(b.fen()) for b in boards]
        pieces = np.stack([e[0] for e in enc])
        aux = np.array([(e[1], e[2]) for e in enc], dtype=np.int64)
        pols, vals = [], []
        with self._lock:
            for i in range(0, len(boards), self.batch):
                p, v = self.model(pieces[i : i + self.batch], aux[i : i + self.batch])
                pols.append(p)
                vals.append(1.0 / (1.0 + np.exp(-v)))
        return np.concatenate(pols), np.concatenate(vals), [e[3] for e in enc]

    def analyse(self, boards: list[chess.Board], top: int = 3) -> list[tuple[list[Candidate], float]]:
        """For each board: (candidates sorted by prob, win prob for side to move)."""
        if not boards:
            return []
        pol, val, flips = self.raw(boards)
        out = []
        for b, logits, v, flip in zip(boards, pol, val, flips):
            legal = _legal(b)
            if not legal:
                out.append(([], float(v)))
                continue
            s = logits[[uci_to_idx(m.uci(), flip) for m in legal]]
            p = np.exp(s - s.max())
            p /= p.sum()
            order = np.argsort(-p)[:top]
            out.append(([Candidate(legal[i], float(p[i])) for i in order], float(v)))
        return out

    def win_prob_white(self, board: chess.Board) -> float:
        _, v = self.analyse([board], top=1)[0]
        return v if board.turn == chess.WHITE else 1.0 - v

    # ------------------------------------------------------------ playing
    def choose(self, board: chess.Board, level: str = "strong", rng: np.random.Generator | None = None) -> chess.Move:
        temp, top_k, lookahead = LEVELS.get(level, LEVELS["strong"])
        rng = rng or np.random.default_rng()
        pol, val, flips = self.raw([board])
        logits, v, flip = pol[0], float(val[0]), flips[0]
        legal = _legal(board)
        if not legal:  # only under-promotions left (practically never)
            return next(iter(board.legal_moves))

        # Avoid repetitions when we think we're better, using the real game history.
        if v > 0.55:
            fresh = []
            for m in legal:
                board.push(m)
                if not board.is_repetition(2):
                    fresh.append(m)
                board.pop()
            legal = fresh or legal

        scores = logits[[uci_to_idx(m.uci(), flip) for m in legal]]
        order = list(np.argsort(-scores))

        if lookahead and len(legal) > 1:
            k = min(6, len(legal))
            cand = [legal[i] for i in order[:k]]
            prior = scores[order[:k]]
            values = self._two_ply(board, cand)
            prior_p = np.exp(prior - prior.max())
            prior_p /= prior_p.sum()
            # Blend: value of the line after Pawn's predicted reply, nudged by the policy prior.
            blended = values + 0.15 * prior_p
            best = cand[int(np.argmax(blended))]
        elif temp <= 0:
            best = legal[order[0]]
        else:
            keep = order[:top_k]
            s = scores[keep] / temp
            p = np.exp(s - s.max())
            best = legal[keep[int(rng.choice(len(keep), p=p / p.sum()))]]

        return self._fix_promotion(board, best)

    def _two_ply(self, board: chess.Board, cands: list[chess.Move]) -> np.ndarray:
        """Our win prob after each candidate and the opponent's most likely reply."""
        us = board.turn
        after = []
        for m in cands:
            b = board.copy(stack=False)
            b.push(m)
            after.append(b)
        replies = self.analyse(after, top=1)
        leaves, direct = [], {}
        for i, (b, (c, v)) in enumerate(zip(after, replies)):
            if b.is_checkmate():
                direct[i] = 1.0
            elif b.is_stalemate() or b.is_insufficient_material():
                direct[i] = 0.5
            elif not c:
                direct[i] = 1.0 - v
            else:
                bb = b.copy(stack=False)
                bb.push(c[0].move)
                if bb.is_checkmate():
                    direct[i] = 0.0
                else:
                    leaves.append((i, bb))
        out = np.zeros(len(cands))
        for i, v in direct.items():
            out[i] = v
        if leaves:
            res = self.analyse([b for _, b in leaves], top=1)
            for (i, b), (_, v) in zip(leaves, res):
                out[i] = v if b.turn == us else 1.0 - v
        return out

    @staticmethod
    def _fix_promotion(board: chess.Board, move: chess.Move) -> chess.Move:
        if move.promotion != chess.QUEEN:
            return move
        b = board.copy(stack=False)
        b.push(move)
        if b.is_stalemate():
            for piece in (chess.ROOK, chess.KNIGHT, chess.BISHOP):
                alt = chess.Move(move.from_square, move.to_square, promotion=piece)
                b2 = board.copy(stack=False)
                b2.push(alt)
                if not b2.is_stalemate():
                    return alt
        return move
