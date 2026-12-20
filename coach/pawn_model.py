"""NumPy port of Pawn (github.com/d3xvn/pawn, MIT), a 0.94M-parameter searchless chess transformer.

The original runs on MLX (Apple silicon). This file re-implements the forward pass in plain
NumPy so it runs on any CPU with no ML framework. Weights are read straight from the original
safetensors file (bf16 tensors are widened to float32, and all maths is done in float32).
"""

from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np

PIECES = "PNBRQK"
OWN = {c: i + 1 for i, c in enumerate(PIECES)}  # 1..6
OPP = {c: i + 7 for i, c in enumerate(PIECES)}  # 7..12

DEFAULT_WEIGHTS = Path(__file__).resolve().parent.parent / "weights" / "pawn-1m"


# ---------------------------------------------------------------- board encoding (same as upstream)


def encode_fen(fen: str) -> tuple[np.ndarray, int, int, bool]:
    """Returns (pieces[64] int, castle int, ep int, flip bool). Always from the side to move."""
    placement, stm, castling, ep = fen.split()[:4]
    flip = stm == "b"
    board = np.zeros(64, dtype=np.int64)
    rank, file = 7, 0
    for ch in placement:
        if ch == "/":
            rank -= 1
            file = 0
        elif ch.isdigit():
            file += int(ch)
        else:
            white = ch.isupper()
            sq = rank * 8 + file
            if flip:
                sq ^= 56
            board[sq] = OWN[ch.upper()] if white != flip else OPP[ch.upper()]
            file += 1
    c = 0
    if castling != "-":
        own_k, own_q, opp_k, opp_q = ("k", "q", "K", "Q") if flip else ("K", "Q", "k", "q")
        c = (own_k in castling) | (own_q in castling) << 1 | (opp_k in castling) << 2 | (opp_q in castling) << 3
    e = 0 if ep == "-" else ord(ep[0]) - ord("a") + 1
    return board, c, e, flip


def uci_to_idx(uci: str, flip: bool) -> int:
    f = (ord(uci[0]) - 97) + 8 * (ord(uci[1]) - 49)
    t = (ord(uci[2]) - 97) + 8 * (ord(uci[3]) - 49)
    if flip:
        f ^= 56
        t ^= 56
    return f * 64 + t


# ---------------------------------------------------------------- safetensors reader

_DT = {"F32": np.float32, "F16": np.float16, "BF16": np.uint16}


def read_safetensors(path: str | Path) -> dict[str, np.ndarray]:
    raw = Path(path).read_bytes()
    n = struct.unpack("<Q", raw[:8])[0]
    header = json.loads(raw[8 : 8 + n])
    base = 8 + n
    out = {}
    for name, meta in header.items():
        if name == "__metadata__":
            continue
        lo, hi = meta["data_offsets"]
        arr = np.frombuffer(raw[base + lo : base + hi], dtype=_DT[meta["dtype"]])
        if meta["dtype"] == "BF16":
            arr = (arr.astype(np.uint32) << 16).view(np.float32)
        out[name] = arr.astype(np.float32).reshape(meta["shape"])
    return out


# ---------------------------------------------------------------- ops


def _erf(x: np.ndarray) -> np.ndarray:
    # Abramowitz & Stegun 7.1.26 (max abs error 1.5e-7): plenty for float32 inference.
    s = np.sign(x)
    a = np.abs(x)
    t = 1.0 / (1.0 + 0.3275911 * a)
    y = 1.0 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * np.exp(-a * a)
    return s * y


def gelu(x: np.ndarray) -> np.ndarray:
    return 0.5 * x * (1.0 + _erf(x / np.sqrt(2.0)))


def silu(x: np.ndarray) -> np.ndarray:
    return x / (1.0 + np.exp(-x))


def rms_norm(x: np.ndarray, w: np.ndarray, eps: float = 1e-5) -> np.ndarray:
    return x / np.sqrt(np.mean(x * x, axis=-1, keepdims=True) + eps) * w


def layer_norm(x: np.ndarray, w: np.ndarray, b: np.ndarray, eps: float = 1e-5) -> np.ndarray:
    mu = x.mean(-1, keepdims=True)
    var = ((x - mu) ** 2).mean(-1, keepdims=True)
    return (x - mu) / np.sqrt(var + eps) * w + b


def softmax(x: np.ndarray, axis: int = -1) -> np.ndarray:
    x = x - x.max(axis=axis, keepdims=True)
    e = np.exp(x)
    return e / e.sum(axis=axis, keepdims=True)


class PawnModel:
    """Forward pass: (B,64) piece ids + (B,2) [castle, ep] -> policy logits (B,4096), value logit (B,)."""

    def __init__(self, path: str | Path = DEFAULT_WEIGHTS) -> None:
        path = str(path)
        self.cfg = json.loads(Path(path + ".json").read_text())
        self.w = read_safetensors(path + ".safetensors")
        self.n_params = int(sum(v.size for v in self.w.values()))
        # Pre-transpose linear weights once.
        self.t = {k: np.ascontiguousarray(v.T) for k, v in self.w.items() if k.endswith(".weight") and v.ndim == 2}

    def _lin(self, x: np.ndarray, name: str, bias: bool = True) -> np.ndarray:
        y = x @ self.t[name + ".weight"]
        if bias and (name + ".bias") in self.w:
            y = y + self.w[name + ".bias"]
        return y

    def __call__(self, boards: np.ndarray, aux: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        c, w = self.cfg, self.w
        B = boards.shape[0]
        d, H = c["dim"], c["heads"]
        dh = d // H
        x = w["piece.weight"][boards] + w["square"]
        x = x + (w["castle.weight"][aux[:, 0]] + w["ep.weight"][aux[:, 1]])[:, None]
        for i in range(c["layers"]):
            p = f"blocks.{i}."
            y = rms_norm(x, w[p + "n1.weight"])
            qkv = self._lin(y, p + "qkv", bias=False).reshape(B, 64, 3, H, dh).transpose(2, 0, 3, 1, 4)
            q = rms_norm(qkv[0], w[p + "qn.weight"])
            k = rms_norm(qkv[1], w[p + "kn.weight"])
            v = qkv[2]
            scores = (q @ k.transpose(0, 1, 3, 2)) * dh**-0.5
            if c["gab"]:
                z = y.reshape(B, 64, c["gab_pool"], -1).mean(-1).reshape(B, -1)
                z = layer_norm(gelu(self._lin(z, p + "gab.compress")), w[p + "gab.norm1.weight"], w[p + "gab.norm1.bias"])
                z = gelu(self._lin(z, p + "gab.mix")).reshape(B, H, c["gab_templates"])
                z = layer_norm(z, w[p + "gab.norm2.weight"], w[p + "gab.norm2.bias"])
                scores = scores + self._lin(z, "templates").reshape(B, H, 64, 64)
            a = softmax(scores) @ v
            x = x + self._lin(a.transpose(0, 2, 1, 3).reshape(B, 64, d), p + "proj", bias=False)
            g, u = np.split(self._lin(rms_norm(x, w[p + "n2.weight"]), p + "up", bias=False), 2, axis=-1)
            x = x + self._lin(silu(g) * u, p + "down", bias=False)
        x = rms_norm(x, w["norm.weight"])
        pol = (self._lin(x, "pq") @ self._lin(x, "pk").transpose(0, 2, 1)) * c["policy_dim"] ** -0.5
        v = gelu(self._lin(gelu(self._lin(x, "v1")).reshape(B, -1), "v2"))
        return pol.reshape(B, -1), self._lin(v, "v3")[:, 0]
