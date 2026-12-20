"""Opening tags: first-move tags worked out from the moves, plus style tags set on each lesson."""

from __future__ import annotations

from functools import cache

import chess

STYLE_TAGS = (
    "Solid",
    "Sharp",
    "Flexible",
    "System",
    "Open game",
    "Closed game",
    "Hypermodern",
    "Fianchetto",
    "Low theory",
    "Theory-heavy",
)


def move_tags(side: str, sans: list[str]) -> list[str]:
    """'1.e4' and 'vs 1...c5' when you're White; 'vs 1.e4' and '1...c5' when you're Black."""
    out = []
    if sans:
        out.append(f"1.{sans[0]}" if side == "w" else f"vs 1.{sans[0]}")
    if len(sans) > 1:
        out.append(f"vs 1...{sans[1]}" if side == "w" else f"1...{sans[1]}")
    return out


@cache
def uci_to_san(ucis: tuple[str, ...]) -> tuple[str, ...]:
    b = chess.Board()
    out = []
    for u in ucis:
        try:
            mv = chess.Move.from_uci(u)
            if mv not in b.legal_moves:
                break
            out.append(b.san(mv))
            b.push(mv)
        except ValueError:
            break
    return tuple(out)


def lesson_tags(lesson: dict, first_sans: list[list[str]]) -> list[str]:
    """Move tags from every chapter's first two moves (yours first), then the lesson's style tags."""
    per = [move_tags(lesson["side"], s) for s in first_sans]
    out: list[str] = []
    for k in (0, 1):
        for t in per:
            if len(t) > k and t[k] not in out:
                out.append(t[k])
    for t in lesson.get("tags", []):
        if t not in out:  # imported repertoires may already carry move tags
            out.append(t)
    return out
