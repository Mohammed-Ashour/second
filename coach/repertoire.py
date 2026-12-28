"""Imported opening repertoires: PGN files, Lichess studies and your own games, turned into lessons.

A repertoire is stored like a built-in lesson (see coach/lessons.py): chapters of SAN moves from the standard start,
each ending on your own move, with notes keyed by move label ("3.Bc4", "3...Bc5"). This module only converts and
validates; coach/repertoire_api.py stores them and serves them as lessons with id "u<id>".
"""

from __future__ import annotations

import io
import re
import threading
import time
import unicodedata
from collections import Counter
from functools import cache
from pathlib import Path

import chess
import chess.pgn
import httpx

from coach import db
from coach.lessons import _label, plies_of
from coach.tags import move_tags

MAX_PGN_BYTES = 2 * 1024 * 1024
MAX_CHAPTERS = 300
MAX_PLIES = 120  # 60 moves each side
MAX_NOTE = 2000
MAX_IDEAS = 12
MAX_ARROWS = 64  # arrows in one diagram (squares are bounded by the board)
MAX_CHAPTER_MARKS = 500  # arrows and squares in one chapter: variations repeat the diagrams of the moves they share
OPENINGS_TSV = Path(__file__).parent / "data" / "openings.tsv"
STUDY_URL_RE = re.compile(r"^https://(?:www\.)?lichess\.org/study/([A-Za-z0-9]{8})(?:/([A-Za-z0-9]{8}))?/?$")
STUDY_ID_RE = re.compile(r"^[A-Za-z0-9]{8}$")
GAME_URL_RE = re.compile(r"^https://(?:www\.)?lichess\.org/([A-Za-z0-9]{8})(?:[A-Za-z0-9]{4})?(?:/(white|black))?(?:#\d+)?/?$")
COMMAND_RE = re.compile(r"\[%[^\]]*\]")  # [%cal ...], [%csl ...], [%clk ...], [%eval ...]
MARK_RE = re.compile(r"\[%(?:cal|csl)\s+([^\]]*)\]", re.IGNORECASE)  # the author's arrows and squares
MARK_TOKEN_RE = re.compile(r"([GRYB])([a-h][1-8])([a-h][1-8])?", re.IGNORECASE)
MARK_COLORS = {"G": "green", "R": "red", "Y": "yellow", "B": "blue"}
SIDE_NAME = {"w": "White", "b": "Black"}


class RepertoireError(ValueError):
    """Bad input the user can fix; the message is shown as is."""


# ------------------------------------------------------------------------------ opening names


@cache
def _openings() -> dict[str, tuple[str, str, int]]:
    """EPD after the named line -> (eco, name, plies). From the CC0 lichess-org/chess-openings data."""
    out: dict[str, tuple[str, str, int]] = {}
    if not OPENINGS_TSV.is_file():
        return out
    for row in OPENINGS_TSV.read_text(encoding="utf-8").splitlines():
        if not row or row.startswith("#") or row.startswith("eco\t"):
            continue
        parts = row.split("\t")
        if len(parts) != 3:
            continue
        eco, name, pgn = parts
        b = chess.Board()
        try:
            for tok in pgn.split():
                if not tok[0].isdigit():
                    b.push_san(tok)
        except ValueError:
            continue
        prev = out.get(b.epd())
        if prev is None or b.ply() > prev[2]:
            out[b.epd()] = (eco, name, b.ply())
    return out


def opening_name(sans: list[str]) -> tuple[str, str] | None:
    """(eco, name) of the deepest named position along the moves (transpositions count)."""
    names = _openings()
    b = chess.Board()
    best = None
    for san in sans:
        b.push_san(san)
        hit = names.get(b.epd())
        if hit:
            best = (hit[0], hit[1])
    return best


# ------------------------------------------------------------------------------ PGN -> preview


def _comment(node: chess.pgn.GameNode, starting: bool = False) -> str:
    """Comment text after a move (or before it, for the first move of a variation). Works with python-chess 1.x
    (`comment: str`) and 2.x (`comments: list[str]`)."""
    names = ("starting_comments", "starting_comment") if starting else ("comments", "comment")
    for name in names:
        v = getattr(node, name, None)
        if v is not None:
            return "\n".join(v) if isinstance(v, list) else str(v)
    return ""


def _set_comment(node: chess.pgn.GameNode, text: str) -> None:
    if hasattr(node, "comments"):
        setattr(node, "comments", [text])  # noqa: B010 - python-chess 2.x
    else:
        setattr(node, "comment", text)  # noqa: B010 - python-chess 1.x


def _clean(comment: str) -> str:
    return " ".join(COMMAND_RE.sub(" ", comment or "").split())[:MAX_NOTE]


# The author's diagrams: chapter["annotations"] is [{"ply", "arrows": [{"from", "to", "color"}], "squares": [{"square",
# "color"}]}], sorted by ply, one entry per position. ply is the number of moves played, so 0 is the start position.


def _diagram(ply: int, arrows: list[tuple[str, str, str]], squares: list[tuple[str, str]]) -> dict | None:
    """One annotations entry, or None without marks. A repeated arrow or square keeps its first colour."""
    a = {(x, y): c for x, y, c in reversed(arrows)}
    s = {x: c for x, c in reversed(squares)}
    if not a and not s:
        return None
    return {
        "ply": ply,
        "arrows": [{"from": x, "to": y, "color": a[x, y]} for x, y in dict.fromkeys((x, y) for x, y, _ in arrows)],
        "squares": [{"square": x, "color": s[x]} for x in dict.fromkeys(x for x, _ in squares)],
    }


def _read_marks(comment: str, ply: int, skipped: list[str]) -> dict | None:
    """The [%cal ...] arrows and [%csl ...] squares in a comment. Marks that can't be used are added to skipped.
    Like python-chess, one square is a square and two different ones an arrow, whichever command they are in."""
    arrows: list[tuple[str, str, str]] = []
    squares: list[tuple[str, str]] = []
    for body in MARK_RE.findall(comment):
        for token in body.replace(",", " ").split():
            m = MARK_TOKEN_RE.fullmatch(token)
            if not m:
                skipped.append(token)
                continue
            color, start, end = MARK_COLORS[m[1].upper()], m[2].lower(), (m[3] or m[2]).lower()
            if start == end:
                squares.append((start, color))
            else:
                arrows.append((start, end, color))
    out = _diagram(ply, arrows, squares)
    if out:
        skipped.extend(a["from"] + a["to"] for a in out["arrows"][MAX_ARROWS:])
        out["arrows"] = out["arrows"][:MAX_ARROWS]
    return out


def merge_annotations(kept: list[dict], extra: list[dict]) -> tuple[list[dict], int]:
    """kept plus the diagrams of extra at positions where kept has none, and how many of extra were left out. Two
    different diagrams of one position are never mixed: the result would be a picture neither author drew."""
    at = {a["ply"]: a for a in kept}
    total = sum(len(a["arrows"]) + len(a["squares"]) for a in kept)
    left_out = 0
    for a in extra:
        n = len(a["arrows"]) + len(a["squares"])
        if a["ply"] in at:
            left_out += at[a["ply"]] != a
        elif total + n > MAX_CHAPTER_MARKS:
            left_out += 1
        else:
            at[a["ply"]] = a
            total += n
    return [at[k] for k in sorted(at)], left_out


def _check_annotations(raw: list, plies: int, where: str) -> list[dict]:
    """Diagrams sent by a client: known squares and colours, on a position of the line, one entry per position."""
    if not isinstance(raw, list) or len(raw) > plies + 1:
        raise RepertoireError(f"{where}: at most one diagram per position.")

    def pick(mark: object, *keys: str) -> tuple[str, ...]:
        got = tuple(mark.get(k) for k in keys) if isinstance(mark, dict) else ()
        vals = tuple(v for v in got if isinstance(v, str))
        if len(vals) != len(keys) or vals[-1] not in MARK_COLORS.values() or any(v not in chess.SQUARE_NAMES for v in vals[:-1]):
            raise RepertoireError(f"{where}: an arrow or square needs real squares and green, red, yellow or blue.")
        return vals

    out: dict[int, dict] = {}
    total = 0
    for a in raw:
        ply = a.get("ply") if isinstance(a, dict) else None
        if not isinstance(ply, int) or isinstance(ply, bool) or not 0 <= ply <= plies:
            raise RepertoireError(f"{where}: a diagram's ply must be between 0 and {plies}.")
        if ply in out:
            raise RepertoireError(f"{where}: two diagrams at ply {ply}.")
        arrows, squares = a.get("arrows", []), a.get("squares", [])
        if not isinstance(arrows, list) or not isinstance(squares, list):
            raise RepertoireError(f"{where}: arrows and squares must be lists.")
        total += len(arrows) + len(squares)
        if len(arrows) > MAX_ARROWS or len(squares) > 64 or total > MAX_CHAPTER_MARKS:
            raise RepertoireError(f"{where} has too many arrows or squares.")
        pairs = [pick(m, "from", "to", "color") for m in arrows]
        if any(x == y for x, y, _ in pairs):
            raise RepertoireError(f"{where}: an arrow needs two different squares.")
        entry = _diagram(ply, [(x, y, c) for x, y, c in pairs], [(x, c) for x, c in (pick(m, "square", "color") for m in squares)])
        if entry:
            out[ply] = entry
    return [out[k] for k in sorted(out)]


def _marks_pgn(entry: dict | None) -> str:
    """An annotations entry as PGN commands: "[%csl Gd4][%cal Rc4f7]"."""
    if not entry:
        return ""
    csl = ",".join(s["color"][0].upper() + s["square"] for s in entry["squares"])
    cal = ",".join(a["color"][0].upper() + a["from"] + a["to"] for a in entry["arrows"])
    return (f"[%csl {csl}]" if csl else "") + (f"[%cal {cal}]" if cal else "")


def _notation(sans: list[str], limit: int = 6) -> str:
    out, b = [], chess.Board()
    for san in sans[:limit]:
        out.append((_label(b) + san) if b.turn == chess.WHITE or not out else san)
        b.push_san(san)
    return " ".join(out)


def _header(game: chess.pgn.Game, key: str) -> str:
    v = (game.headers.get(key) or "").strip()
    return "" if v in ("?", "-", "") else v


def _check_start(game: chess.pgn.Game) -> str | None:
    """Why this game can't be imported (v1: standard chess from the standard start only), or None."""
    variant = _header(game, "Variant").lower()
    if variant and variant not in ("standard", "from position", "chess"):
        return f"{game.headers.get('Variant')} isn't supported, only standard chess"
    fen = _header(game, "FEN")
    if fen and fen.split()[:4] != chess.STARTING_FEN.split()[:4]:
        return "it starts from a custom position; only lines from the standard starting position can be imported"
    return None


def _paths(game: chess.pgn.Game, max_paths: int,
           skipped: list[str]) -> list[tuple[list[str], dict[str, str], list[dict], bool, int]]:
    """Every root-to-leaf path: (sans, notes by label, annotations, is main line, ply where it last branched off).
    Marks that can't be used are added to skipped."""
    out: list[tuple[list[str], dict[str, str], list[dict], bool, int]] = []

    def walk(node: chess.pgn.GameNode, sans: list[str], notes: dict[str, str], marks: list[dict], main: bool,
             split: int) -> None:
        if len(out) >= max_paths:
            return
        # A comment before a variation's first move is about the position the variation starts from, on this branch.
        here = _read_marks(_comment(node), len(sans), skipped)
        marks = [*marks, here] if here else marks
        if not node.variations or len(sans) >= MAX_PLIES:
            out.append((sans, notes, marks, main, split))
            return
        board = node.board()
        for i, child in enumerate(node.variations):
            move = child.move
            if move not in board.legal_moves:
                continue
            san = board.san(move)
            label = _label(board) + san
            text = " ".join(t for t in (_clean(_comment(child, True)), _clean(_comment(child))) if t)
            n = dict(notes)
            if text:
                n[label] = text[:MAX_NOTE]
            before = _read_marks(_comment(child, True), len(sans), skipped)
            m = marks
            if before and here:  # the same author on the same position: one diagram, the move's own marks first
                both = _read_marks(_marks_pgn(here) + _marks_pgn(before), len(sans), skipped)
                m = [*marks[:-1], both] if both else marks
            elif before:
                m = [*marks, before]
            walk(child, [*sans, san], n, m, main and i == 0, len(sans) if i else split)

    walk(game, [], {}, [], True, 10**6)
    return out


def _trim(sans: list[str], side: str) -> list[str]:
    """Drop trailing opponent moves so the chapter ends on your move."""
    want = 0 if side == "w" else 1
    sans = sans[:MAX_PLIES]
    while sans and (len(sans) - 1) % 2 != want:
        sans = sans[:-1]
    return sans


def _game_side(game: chess.pgn.Game, names: set[str]) -> str | None:
    shared = _header(game, "Side").lower() if _header(game, "Second") == "repertoire" else ""
    if shared in ("w", "b", "white", "black"):
        return shared[0]
    o = _header(game, "Orientation").lower()
    if o in ("white", "black"):
        return o[0]
    w, b = _header(game, "White").lower(), _header(game, "Black").lower()
    if w in names and b not in names:
        return "w"
    if b in names and w not in names:
        return "b"
    return None


def finish(side: str, chapters: list[dict], warnings: list[str]) -> list[dict]:
    """Trim, dedupe and drop chapters that are a prefix of another one (their notes and diagrams move to the
    longer one). Diagrams of trimmed moves are dropped, never moved to another position."""
    seen: dict[tuple[str, ...], dict] = {}
    left_out = 0
    for ch in chapters:
        sans = _trim(list(ch["moves"]), side)
        if not sans:
            continue
        labels = {_label_at(sans, i) for i in range(len(sans))}
        notes = {k: v for k, v in ch["notes"].items() if k in labels}
        marks = [a for a in ch.get("annotations") or [] if a["ply"] <= len(sans)]
        key = tuple(sans)
        if key in seen:
            for k, v in notes.items():
                seen[key]["notes"].setdefault(k, v)
            seen[key]["annotations"], n = merge_annotations(seen[key]["annotations"], marks)
            left_out += n
            continue
        marks, n = merge_annotations([], marks)
        left_out += n
        seen[key] = {"title": ch["title"], "moves": sans, "notes": notes, "annotations": marks}
    keys = list(seen)
    # A key is a prefix of a longer one iff, after sorting, it is a prefix of the next key in sorted order.
    skeys = sorted(keys)
    drop: set[tuple[str, ...]] = set()
    for i in range(len(skeys) - 1):
        k, nxt = skeys[i], skeys[i + 1]
        if nxt[: len(k)] == k:
            drop.add(k)
    if drop:
        for k, target in _fold_targets(keys, skeys, drop).items():
            for lab, v in seen[k]["notes"].items():
                seen[target]["notes"].setdefault(lab, v)
            seen[target]["annotations"], n = merge_annotations(seen[target]["annotations"], seen[k]["annotations"])
            left_out += n
    if left_out:
        warnings.append(f"{left_out} diagram{'s' * (left_out != 1)} of arrows and squares left out: another line had a "
                        "different one for the same position, or the line had too many.")
    out = [seen[k] for k in keys if k not in drop]  # original order
    if len(out) > MAX_CHAPTERS:
        warnings.append(f"Only the first {MAX_CHAPTERS} of {len(out)} lines were kept.")
        out = out[:MAX_CHAPTERS]
    return out


def _fold_targets(keys: list[tuple[str, ...]], skeys: list[tuple[str, ...]],
                  drop: set[tuple[str, ...]]) -> dict[tuple[str, ...], tuple[str, ...]]:
    """For each dropped key, the kept key that absorbs its notes: the deepest kept key in its subtree
    (longest extension), ties broken by earliest insertion order — the same choice the old linear scan made."""
    order = {k: i for i, k in enumerate(keys)}
    # Nearest shorter prefix in sorted (DFS) order gives the trie parent.
    parent: dict[tuple[str, ...], tuple[str, ...]] = {}
    stack: list[tuple[str, ...]] = []
    for k in skeys:
        while stack and k[: len(stack[-1])] != stack[-1]:
            stack.pop()
        if stack:
            parent[k] = stack[-1]
        stack.append(k)
    children: dict[tuple[str, ...], list[tuple[str, ...]]] = {k: [] for k in skeys}
    for k, p in parent.items():
        children[p].append(k)
    best: dict[tuple[str, ...], tuple[str, ...]] = {}
    for k in sorted(skeys, key=len, reverse=True):  # children (longer) before their parents
        own = k if k not in drop else None
        cands = [c for c in ([own] + [best[c] for c in children[k]]) if c is not None]
        if cands:
            best[k] = max(cands, key=lambda c: (len(c), -order[c]))
    return {k: best[k] for k in drop}


def _label_at(sans: list[str], i: int) -> str:
    n = i // 2 + 1
    return f"{n}.{sans[i]}" if i % 2 == 0 else f"{n}...{sans[i]}"


def conflicts(side: str, chapters: list[dict]) -> list[dict]:
    """Positions (transpositions included) where your side plays different moves in different chapters."""
    at: dict[str, dict] = {}
    for idx, ch in enumerate(chapters):
        b = chess.Board()
        for san in ch["moves"]:
            if (b.turn == chess.WHITE) == (side == "w"):
                e = at.setdefault(b.epd(), {"fen": b.fen(), "moves": {}})
                e["moves"].setdefault(san, set()).add(idx)
            b.push_san(san)
    out = []
    for e in at.values():
        if len(e["moves"]) > 1:
            out.append({
                "fen": e["fen"],
                "moves": sorted(e["moves"], key=lambda s: min(e["moves"][s])),
                "chapters": sorted(set().union(*e["moves"].values())),
            })
    return out


def user_moves(side: str, chapters: list[dict]) -> int:
    seen = set()
    for ch in chapters:
        b = chess.Board()
        for san in ch["moves"]:
            if (b.turn == chess.WHITE) == (side == "w"):
                seen.add((b.epd(), san))
            b.push_san(san)
    return len(seen)


def auto_tags(side: str, chapters: list[dict]) -> list[str]:
    per = [move_tags(side, ch["moves"][:2]) for ch in chapters]
    out: list[str] = []
    for k in (0, 1):
        for t in per:
            if len(t) > k and t[k] not in out:
                out.append(t[k])
    return out[:12]


def _suggest_title(side: str, chapters: list[dict]) -> str:
    families = Counter()
    for ch in chapters:
        hit = opening_name(ch["moves"])
        if hit:
            families[hit[1].split(":")[0]] += 1
    if families:
        top = [f for f, _ in families.most_common(2)]
        return " and ".join(top) if len(top) == 2 and len(families) == 2 else top[0]
    return f"My {SIDE_NAME[side]} repertoire"


def preview(side: str, chapters: list[dict], *, title: str = "", summary: str = "", ideas: list[str] | None = None,
            warnings: list[str] | None = None, side_guessed: bool = False, tags: list[str] | None = None) -> dict:
    """The shape POST /api/repertoires/preview returns."""
    warnings = list(warnings or [])
    chapters = finish(side, chapters, warnings)
    if not chapters:
        raise RepertoireError(f"No lines with a move for {SIDE_NAME[side]} were found.")
    for ch in chapters:
        if not ch["title"]:
            hit = opening_name(ch["moves"])
            ch["title"] = hit[1] if hit else _notation(ch["moves"])
    found = conflicts(side, chapters)
    title = title or _suggest_title(side, chapters)
    if not summary:
        firsts = sorted({_notation(ch["moves"], 2) for ch in chapters})
        summary = f"{len(chapters)} line{'s' * (len(chapters) != 1)} for {SIDE_NAME[side]}: {', '.join(firsts[:6])}" + (
            ", ..." if len(firsts) > 6 else "")
    return {
        "title": title[:200],
        "side": side,
        "side_guessed": side_guessed,
        "summary": summary[:2000],
        "ideas": list(dict.fromkeys(i for i in (ideas or []) if i))[:MAX_IDEAS],
        "tags": list(dict.fromkeys([*auto_tags(side, chapters), *(tags or [])]))[:20],
        "chapters": chapters,
        "conflicts": found,
        "warnings": warnings,
        "stats": {"chapters": len(chapters), "user_moves": user_moves(side, chapters), "conflicts": len(found)},
    }


def parse_pgn(text: str, side: str = "auto", user_names: list[str] | None = None) -> dict:
    """One or more PGN games (a Lichess study exports one game per chapter) -> a repertoire preview.
    Every root-to-leaf path, variations included, becomes a chapter that ends on your move."""
    if len(text.encode("utf-8", "replace")) > MAX_PGN_BYTES:
        raise RepertoireError("The PGN is larger than 2 MB. Split it into smaller files.")
    if side not in ("w", "b", "auto"):
        raise RepertoireError("side must be w, b or auto")
    names = {n.strip().lower() for n in (user_names or []) if n.strip()}
    path_limit = 2 * MAX_CHAPTERS
    games: list[chess.pgn.Game] = []
    kept: list[chess.pgn.Game] = []
    warnings: list[str] = []
    rejected: list[str] = []
    chapters: list[dict] = []
    ideas: list[str] = []
    guessed = False
    wrong_side = 0
    capped = False
    cut = False
    skipped: list[str] = []  # unreadable arrows and squares
    skip_other = side == "auto"  # only auto mode drops chapters of the other side
    stream = io.StringIO(text)
    # Read, orient and collect in one pass so a huge PGN stops at the path limit instead of
    # freezing the server on every game's variations.
    while len(games) < 2 * MAX_CHAPTERS and len(chapters) < path_limit:
        try:
            game = chess.pgn.read_game(stream)
        except (ValueError, IndexError) as e:  # pragma: no cover - python-chess is lenient
            raise RepertoireError(f"Couldn't read the PGN: {e}") from e
        if game is None:
            break
        n = len(games) + len(rejected) + 1
        why = _check_start(game)
        if why:
            rejected.append(f"Game {n} was skipped: {why}.")
            continue
        if game.errors:
            warnings.append(f"Game {n}: {len(game.errors)} unreadable or illegal move(s) were skipped.")
        games.append(game)
        g_side = _game_side(game, names)
        if side == "auto":  # the first game decides the orientation
            side = g_side or "w"
            guessed = not g_side
        if skip_other and g_side and g_side != side:
            wrong_side += 1
            continue
        kept.append(game)
        base = _header(game, "ChapterName") or _header(game, "Event")
        intro = _clean(_comment(game))
        if intro:
            ideas.extend(line.strip() for line in COMMAND_RE.sub(" ", _comment(game)).splitlines() if _clean(line))
            if not base and len(intro) <= 60:
                base = intro
        remaining = path_limit - len(chapters)
        if remaining <= 0:
            cut = True
            break
        for sans, notes, marks, main, split in _paths(game, remaining, skipped):
            if len(sans) >= MAX_PLIES:
                capped = True
            if main:
                title = base
            else:
                lab = _label_at(sans, split) if split < len(sans) else ""
                title = f"{base}: {lab}" if base and lab else ""
            chapters.append({"title": title[:200], "moves": sans, "notes": notes, "annotations": marks})
        if len(chapters) >= path_limit:
            cut = True
            break
    if not games:
        if rejected:
            raise RepertoireError(rejected[0].replace("Game 1 was skipped: ", "This PGN can't be imported: "))
        raise RepertoireError("No games found. Paste PGN text like: 1. e4 e5 2. Nf3 Nc6 3. Bc4")
    warnings.extend(rejected)
    if wrong_side:
        warnings.append(
            f"{wrong_side} chapter{'s' * (wrong_side != 1)} for {SIDE_NAME['w' if side == 'b' else 'b']} "
            "were skipped; import them as a separate repertoire.")
    if skipped:
        warnings.append(f"{len(skipped)} unreadable or extra board mark{'s' * (len(skipped) != 1)} "
                        "(arrows and coloured squares) left out.")
    if capped:
        warnings.append(f"Lines longer than {MAX_PLIES // 2} moves were cut.")
    if cut:
        warnings.append(f"More than {path_limit} lines were found; the rest of the PGN was cut. Split it into smaller files.")
    shared = [g for g in kept if _header(g, "Second") == "repertoire"]  # exported by Second: title, side and tags
    titles = {_header(g, "RepertoireTitle") for g in shared} - {""} or {_header(g, "StudyName") for g in kept} - {""}
    title = titles.pop() if len(titles) == 1 else (_header(kept[0], "Event") if len(kept) == 1 else "")
    tags = list(dict.fromkeys(
        t.strip()[:40] for g in shared for t in _header(g, "Tags").split(";") if t.strip()))
    ideas = [_clean(i) for i in ideas]
    return preview(side, chapters, title=title, ideas=ideas, warnings=warnings, side_guessed=guessed, tags=tags)


def validate(side: str, chapters: list[dict]) -> list[dict]:
    """Server-side check of chapters sent by a client: replay every move, canonical SAN, notes on real moves only,
    diagrams on real positions only."""
    if side not in ("w", "b"):
        raise RepertoireError("side must be w or b")
    if not chapters:
        raise RepertoireError("A repertoire needs at least one line.")
    if len(chapters) > MAX_CHAPTERS:
        raise RepertoireError(f"At most {MAX_CHAPTERS} lines per repertoire.")
    out = []
    for i, ch in enumerate(chapters, 1):
        moves = ch.get("moves") or []
        if isinstance(moves, str):
            moves = moves.split()
        if len(moves) > MAX_PLIES:
            raise RepertoireError(f"Line {i} is longer than {MAX_PLIES // 2} moves.")
        b = chess.Board()
        sans: list[str] = []
        relabel: dict[str, str] = {}
        for san in moves:
            try:
                mv = b.parse_san(str(san))
            except ValueError as e:
                raise RepertoireError(f"Line {i}: {san} is not a legal move after {_notation(sans, 120) or 'the start'}.") from e
            canon = b.san(mv)
            relabel[_label(b) + str(san)] = _label(b) + canon
            sans.append(canon)
            b.push(mv)
        notes = {}
        for k, v in (ch.get("notes") or {}).items():
            k = relabel.get(str(k), str(k))
            text = str(v).strip()[:MAX_NOTE]
            if text:
                notes[k] = text
        marks = _check_annotations(ch.get("annotations") or [], len(sans), f"Line {i}")
        out.append({"title": str(ch.get("title") or "").strip()[:200], "moves": sans, "notes": notes, "annotations": marks})
    warnings: list[str] = []
    out = finish(side, out, warnings)
    if not out:
        raise RepertoireError(f"No line has a move for {SIDE_NAME[side]}.")
    for ch in out:
        if not ch["title"]:
            hit = opening_name(ch["moves"])
            ch["title"] = hit[1] if hit else _notation(ch["moves"])
    return out


# ------------------------------------------------------------------------------ export


def export_pgn(lesson: dict) -> str:
    """One game per chapter, with the chapter name, orientation, notes as comments and the author's arrows and squares
    as [%cal] and [%csl]. parse_pgn reads it back. Opening plans are left out: a drafted plan isn't the author's text."""
    out = []
    orientation = "white" if lesson["side"] == "w" else "black"
    for i, ch in enumerate(lesson["chapters"]):
        game = chess.pgn.Game()
        same = ch["title"] == lesson["title"] or ch["title"].startswith(f"{lesson['title']}:")
        game.headers["Event"] = ch["title"] if same else f"{lesson['title']}: {ch['title']}"
        game.headers["StudyName"] = lesson["title"]
        game.headers["ChapterName"] = ch["title"]
        game.headers["Orientation"] = orientation
        game.headers["Second"] = "repertoire"
        game.headers["RepertoireTitle"] = lesson["title"]
        game.headers["Side"] = orientation
        if lesson.get("tags"):
            game.headers["Tags"] = "; ".join(t.replace(";", ",") for t in lesson["tags"])
        game.headers["Result"] = "*"
        marks = {a["ply"]: _marks_pgn(a) for a in ch.get("annotations") or []}
        ideas = lesson.get("ideas") or [] if i == 0 else []
        if ideas or 0 in marks:
            _set_comment(game, "\n".join([*ideas, *([marks[0]] if 0 in marks else [])]))
        node: chess.pgn.GameNode = game
        for ply, p in enumerate(plies_of(ch), 1):
            node = node.add_variation(chess.Move.from_uci(p["uci"]))
            text = " ".join(t for t in (p["note"], marks.get(ply, "")) if t)
            if text:
                _set_comment(node, text)
        out.append(str(game))
    return "\n\n".join(out) + "\n"


# ------------------------------------------------------------------------------ Lichess studies


def study_ref(url_or_id: str) -> tuple[str, str | None]:
    """(study id, chapter id or None) from https://lichess.org/study/<id>[/<chapter>] or a bare 8-character id.
    Anything else raises ValueError, so we only ever fetch from lichess.org."""
    s = (url_or_id or "").strip()
    if STUDY_ID_RE.match(s):
        return s, None
    m = STUDY_URL_RE.match(s)
    if not m:
        raise RepertoireError("Paste a Lichess study link like https://lichess.org/study/abcd1234")
    return m.group(1), m.group(2)


def game_ref(url_or_id: str) -> tuple[str, str | None]:
    """(game id, side from the URL or None) from https://lichess.org/<8-char id>[/white|/black][#ply] (a 12-char id
    uses its first 8 characters) or a bare 8-character id. Strict: https and lichess.org (or www) only, and a
    redirect is never followed, so anything else raises ValueError before any request."""
    s = (url_or_id or "").strip()
    if STUDY_ID_RE.match(s):
        return s, None
    m = GAME_URL_RE.match(s)
    if not m:
        raise RepertoireError("Paste a Lichess game link like https://lichess.org/abcd1234")
    return m.group(1), m.group(2)


def fetch_lichess_study(url_or_id: str, token: str | None = None) -> str:
    from coach.importers import UA

    sid, chapter = study_ref(url_or_id)
    url = f"https://lichess.org/api/study/{sid}/{chapter}.pgn" if chapter else f"https://lichess.org/api/study/{sid}.pgn"
    headers = {"User-Agent": UA, "Accept": "application/x-chess-pgn"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    params = {"comments": "true", "variations": "true", "clocks": "false"}
    try:
        with httpx.Client(timeout=20.0, follow_redirects=False) as c, c.stream(
            "GET", url, params=params, headers=headers
        ) as r:
            if r.status_code == 404:
                raise RepertoireError("Lichess has no study (or chapter) with that link.")
            if r.status_code in (401, 403):
                raise RepertoireError("That study is private. Add a Lichess token in Settings, or make the study public.")
            if r.status_code == 429:
                raise RepertoireError("Lichess is rate limiting requests. Try again in a minute.")
            if r.status_code != 200:
                raise RepertoireError(f"Lichess answered {r.status_code}. Try again later.")
            body = bytearray()
            for chunk in r.iter_bytes():
                body.extend(chunk)
                if len(body) > MAX_PGN_BYTES:
                    raise RepertoireError("That study is larger than 2 MB. Import single chapters instead.")
    except httpx.HTTPError as e:
        raise RepertoireError(f"Couldn't reach Lichess: {e.__class__.__name__}") from e
    return body.decode("utf-8", "replace")


def fetch_lichess_game(url_or_id: str, token: str | None = None) -> str:
    """One Lichess game's PGN via the game/export endpoint (moves + tags only; no redirects)."""
    from coach.importers import UA

    gid, _side = game_ref(url_or_id)
    url = f"https://lichess.org/game/export/{gid}"
    headers = {"User-Agent": UA, "Accept": "application/x-chess-pgn"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    params = {"moves": "true", "tags": "true", "clocks": "false", "evals": "false", "literate": "false"}
    try:
        with httpx.Client(timeout=20.0, follow_redirects=False) as c, c.stream(
            "GET", url, params=params, headers=headers
        ) as r:
            if r.status_code == 404:
                raise RepertoireError("Lichess has no game with that link.")
            if r.status_code in (401, 403):
                raise RepertoireError("That game isn't accessible. Its account may be closed.")
            if r.status_code == 429:
                raise RepertoireError("Lichess is rate limiting requests. Try again in a minute.")
            if r.status_code != 200:
                raise RepertoireError(f"Lichess answered {r.status_code}. Try again later.")
            body = bytearray()
            for chunk in r.iter_bytes():
                body.extend(chunk)
                if len(body) > MAX_PGN_BYTES:
                    raise RepertoireError("That game is larger than 2 MB.")
    except httpx.HTTPError as e:
        raise RepertoireError(f"Couldn't reach Lichess: {e.__class__.__name__}") from e
    return body.decode("utf-8", "replace")


def build_from_game(url: str, token: str | None = None, max_plies: int = 20,
                    user_names: list[str] | None = None, side: str = "auto") -> dict:
    """One chapter from the opening of a Lichess game: the first max_plies plies, read as the side from the URL
    (/white or /black) or, failing that, whichever of White/Black is your account."""
    _gid, url_side = game_ref(url)
    max_plies = max(2, min(int(max_plies), MAX_PLIES))
    game = chess.pgn.read_game(io.StringIO(fetch_lichess_game(url, token)))
    if game is None:
        raise RepertoireError("Couldn't read that game's moves.")
    why = _check_start(game)
    if why:
        raise RepertoireError(f"This game can't be imported: {why}")
    names = {n.strip().lower() for n in (user_names or []) if n.strip()}
    if side in ("w", "b"):
        final, guessed = side, False
    elif url_side:
        final, guessed = url_side[0], False
    else:
        s = _game_side(game, names)
        final, guessed = s or "w", s is None
    sans: list[str] = []
    board = chess.Board()
    node = game
    while node.variations and len(sans) < max_plies:
        child = node.variations[0]
        if child.move not in board.legal_moves:
            break
        sans.append(board.san(child.move))
        board.push(child.move)
        node = child
    sans = _trim(sans, final)
    if not sans:
        raise RepertoireError(f"No move for {SIDE_NAME[final]} in that game's opening.")
    return preview(final, [{"title": "", "moves": sans, "notes": {}}], side_guessed=guessed)


def build_from_games(side: str, max_plies: int = 16, min_games: int = 3, reply_share: float = 0.15) -> dict:
    """A repertoire from what you actually play: your most-played move at your turns, and at the opponent's turns
    every reply seen in at least reply_share of the games (and at least min_games games)."""
    if side not in ("w", "b"):
        raise RepertoireError("side must be w or b")
    max_plies = max(2, min(int(max_plies), 40))
    min_games = max(1, int(min_games))
    games = db.rows(
        "SELECT moves, user_score FROM games WHERE user_color = ? AND start_fen IS NULL AND moves != ''", (side,)
    )
    if len(games) < min_games:
        raise RepertoireError(f"You need at least {min_games} games as {SIDE_NAME[side]} to build a repertoire from them.")
    # prefix trie: tuple of UCI -> {uci: [games, wins, draws, losses]}
    stats: dict[tuple[str, ...], dict[str, list[int]]] = {}
    for g in games:
        mv = g["moves"].split()[:max_plies]
        s = g["user_score"]
        for k in range(len(mv)):
            row = stats.setdefault(tuple(mv[:k]), {}).setdefault(mv[k], [0, 0, 0, 0])
            row[0] += 1
            row[1] += s == 1
            row[2] += s == 0.5
            row[3] += s == 0
    mine = 0 if side == "w" else 1
    leaves: list[list[str]] = []
    record: dict[tuple[str, ...], list[int]] = {}

    def walk(path: list[str]) -> None:
        if len(leaves) >= MAX_CHAPTERS:
            return
        kids = stats.get(tuple(path), {})
        if len(path) >= max_plies or not kids:
            leaves.append(path)
            return
        total = sum(v[0] for v in kids.values())
        if len(path) % 2 == mine:
            uci, row = max(kids.items(), key=lambda kv: (kv[1][0], kv[0]))
            if row[0] < min_games:
                leaves.append(path)
                return
            record[tuple(path)] = row
            walk([*path, uci])
        else:
            replies = [u for u, v in sorted(kids.items(), key=lambda kv: -kv[1][0])
                       if v[0] >= min_games and v[0] >= reply_share * total]
            if not replies:
                leaves.append(path)
                return
            for u in replies:
                walk([*path, u])

    walk([])
    # Stockfish's stored best move, where the position was analysed.
    epds = set()
    for path in record:
        b = chess.Board()
        for u in path:
            b.push_uci(u)
        epds.add(b.epd())
    best: dict[str, str] = {}
    keys = sorted(epds)
    for i in range(0, len(keys), 500):
        batch = keys[i: i + 500]
        sql = f"SELECT epd, sf_best FROM positions WHERE sf_best IS NOT NULL AND epd IN ({','.join('?' * len(batch))})"
        best.update({r["epd"]: r["sf_best"] for r in db.rows(sql, batch)})
    chapters: list[dict] = []
    for path in leaves:
        b = chess.Board()
        sans: list[str] = []
        notes: dict[str, str] = {}
        for k, u in enumerate(path):
            mv = chess.Move.from_uci(u)
            san = b.san(mv)
            row = record.get(tuple(path[:k]))
            if row and k % 2 == mine:
                n, w, d, lo = row
                text = f"You played this {n} time{'s' * (n != 1)}: {w} win{'s' * (w != 1)}, {d} draw{'s' * (d != 1)}, {lo} loss{'es' * (lo != 1)}."
                sf = best.get(b.epd())
                if sf and sf != u:
                    try:
                        text += f" Stockfish prefers {b.san(chess.Move.from_uci(sf))}."
                    except (ValueError, AssertionError):
                        pass
                notes[_label(b) + san] = text
            sans.append(san)
            b.push(mv)
        chapters.append({"title": "", "moves": sans, "notes": notes})
    if not any(_trim(c["moves"], side) for c in chapters):
        raise RepertoireError(f"No move as {SIDE_NAME[side]} was played in at least {min_games} games yet.")
    out = preview(side, chapters, title=f"From my games as {SIDE_NAME[side]}",
                  summary=f"Built from {len(games)} of your games as {SIDE_NAME[side]}: your most-played moves, "
                          f"against every reply you met in at least {round(reply_share * 100)}% of them.")
    return out


# ------------------------------------------------------------------------------ talking to Lichess politely


class Unavailable(RuntimeError):
    """A Lichess service didn't answer usefully (network, status, or an unexpected shape)."""


class Throttle:
    """At most one request per `gap` seconds across threads."""

    def __init__(self, gap: float = 1.0) -> None:
        self.gap = gap
        self.lock = threading.Lock()
        self.last = 0.0

    def wait(self) -> None:
        """Reserve the next free slot under the lock, then sleep outside it, so one caller's wait never
        holds up the others (they each get their own later slot instead of queueing on the lock)."""
        with self.lock:
            now = time.monotonic()
            slot = max(now, self.last + self.gap)
            self.last = slot
        delay = slot - time.monotonic()
        if delay > 0:
            time.sleep(delay)


SEARCH_THROTTLE = Throttle()
EXPLORER_THROTTLE = Throttle()
SEARCH_TTL = 600
_search_cache: dict[tuple[str, int, str], tuple[float, dict]] = {}
_explorer_cache: dict[tuple[str, str], dict] = {}


def _get_json(url: str, params: dict[str, str], timeout: float, token: str | None = None) -> object:
    from coach.importers import UA

    headers = {"User-Agent": UA, "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with httpx.Client(timeout=timeout, follow_redirects=False) as c:
            r = c.get(url, params=params, headers=headers)
    except httpx.HTTPError as e:
        raise Unavailable(e.__class__.__name__) from e
    if r.status_code != 200 or len(r.content) > MAX_PGN_BYTES:
        raise Unavailable(f"HTTP {r.status_code}")
    try:
        return r.json()
    except ValueError as e:
        raise Unavailable("not JSON") from e


# ------------------------------------------------------------------------------ Lichess study search


SEARCH_ORDERS = ("popular", "relevance", "hot", "newest", "updated")


def search_lichess(q: str, page: int = 1, order: str = "popular") -> dict:
    """Public Lichess studies matching q. Uses lichess.org/study/search (what Lichess's own site calls; not a
    documented API), so every field is checked and anything unexpected raises Unavailable."""
    q = " ".join((q or "").split())
    if not 2 <= len(q) <= 80:
        raise RepertoireError("Search for 2 to 80 characters.")
    if order not in SEARCH_ORDERS:
        raise RepertoireError("order must be popular, relevance, hot, newest or updated")
    page = max(1, min(int(page), 50))
    key = (q.lower(), page, order)
    hit = _search_cache.get(key)
    if hit and time.monotonic() - hit[0] < SEARCH_TTL:
        return hit[1]
    SEARCH_THROTTLE.wait()
    params = {"q": q, "page": str(page)}
    if order != "relevance":
        params["order"] = order
    data = _get_json("https://lichess.org/study/search", params, 10.0)
    try:
        if not isinstance(data, dict):
            raise TypeError("not an object")
        pag = data["paginator"]
        rows = pag["currentPageResults"]
        if not isinstance(rows, list):
            raise TypeError("results")
        results = []
        for r in rows:
            sid = str(r["id"])
            if r.get("visibility", "public") != "public" or not STUDY_ID_RE.match(sid):
                continue
            owner = r.get("owner") or {}
            updated = r.get("updatedAt") or r.get("createdAt")
            results.append({
                "id": sid,
                "name": str(r.get("name") or "Untitled study")[:200],
                "owner": str(owner.get("name") or owner.get("id") or "") if isinstance(owner, dict) else "",
                "likes": int(r.get("likes") or 0),
                "chapters": len(r["chapters"]) if isinstance(r.get("chapters"), list) else 0,
                "topics": [str(t)[:40] for t in (r.get("topics") or []) if isinstance(t, str)][:10],
                "updated_at": int(updated) // 1000 if isinstance(updated, int | float) else None,
                "url": f"https://lichess.org/study/{sid}",
            })
        nxt = pag.get("nextPage")
        out = {"results": results, "page": int(pag.get("currentPage") or page),
               "next_page": int(nxt) if isinstance(nxt, int) else None}
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise Unavailable("unexpected search response") from e
    _search_cache[key] = (time.monotonic(), out)
    if len(_search_cache) > 500:
        _search_cache.pop(next(iter(_search_cache)))
    return out


# ------------------------------------------------------------------------------ opening names -> repertoire


def _fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()


@cache
def _opening_rows() -> tuple[tuple[str, str, str, tuple[str, ...], str], ...]:
    """(eco, name, pgn, sans, folded name) for every line in the bundled opening list."""
    out = []
    if OPENINGS_TSV.is_file():
        for row in OPENINGS_TSV.read_text(encoding="utf-8").splitlines():
            parts = row.split("\t")
            if row.startswith(("#", "eco\t")) or len(parts) != 3:
                continue
            sans = tuple(t for t in parts[2].split() if not t[0].isdigit())
            out.append((parts[0], parts[1], parts[2], sans, _fold(parts[1])))
    return tuple(out)


BLACK_WORDS = ("defense", "defence", "countergambit", "counter-gambit", "counterattack")


def side_hint(name: str, sans: tuple[str, ...] | list[str]) -> str:
    """Who usually 'owns' an opening name: defences are Black's, the rest White's."""
    family = _fold(name.split(":")[0])
    return "b" if any(w in family for w in BLACK_WORDS) else "w"


def search_openings(q: str, limit: int = 20) -> list[dict]:
    """Case- and accent-insensitive substring search over the opening names (or ECO code), best match first:
    whole name, then name start, then a word start, then anywhere; shorter lines first within each."""
    f = _fold(" ".join((q or "").split()))
    if len(f) < 2:
        return []
    scored = []
    for eco, name, pgn, sans, folded in _opening_rows():
        if eco.lower() == f:
            rank = 1
        elif folded == f:
            rank = 0
        elif folded.startswith(f):
            rank = 2
        elif re.search(r"(^|[\s:,'(-])" + re.escape(f), folded):
            rank = 3
        elif f in folded:
            rank = 4
        else:
            continue
        scored.append((rank, len(sans), len(name), name, eco, pgn, sans))
    scored.sort()
    return [{"eco": eco, "name": name, "pgn": pgn, "moves": list(sans), "side_hint": side_hint(name, sans)}
            for _, _, _, name, eco, pgn, sans in scored[:limit]]


OPENING_DEADLINE = 75.0  # seconds one opening build may spend asking Lichess, so a preview never hangs


def _explorer(ucis: list[str], token: str | None, budget: list[int], deadline: float | None = None) -> dict:
    """Masters explorer for the position after ucis (cached; one request per second; spends the budget and
    stops once the deadline, a time.monotonic() value, has passed)."""
    key = ("masters", ",".join(ucis))
    if key in _explorer_cache:
        return _explorer_cache[key]
    if budget[0] <= 0:
        raise Unavailable("budget")
    if deadline is not None and time.monotonic() >= deadline:
        raise Unavailable("deadline")
    budget[0] -= 1
    EXPLORER_THROTTLE.wait()
    data = _get_json("https://explorer.lichess.ovh/masters", {"play": ",".join(ucis)}, 10.0, token)
    if not isinstance(data, dict) or not isinstance(data.get("moves"), list):
        raise Unavailable("unexpected explorer response")
    _explorer_cache[key] = data
    if len(_explorer_cache) > 5000:
        _explorer_cache.pop(next(iter(_explorer_cache)))
    return data


def _total(row: dict) -> int:
    return int(row.get("white") or 0) + int(row.get("draws") or 0) + int(row.get("black") or 0)


def build_from_opening(side: str, eco_pgn: str = "", name: str = "", max_plies: int = 14,
                       token: str | None = None, budget: int | None = None, reply_share: float = 0.15,
                       max_replies: int = 3) -> dict:
    """A repertoire that starts with a named opening and continues with what masters play: their most-played move
    at your turns, and every reply with at least reply_share of the games (at most max_replies) at theirs. The tree
    is walked breadth-first so the request budget is spent evenly across lines, not on the first deep one."""
    if side not in ("w", "b"):
        raise RepertoireError("Choose White or Black.")
    if eco_pgn.strip():
        sans = [t for t in eco_pgn.split() if not t[0].isdigit() and t not in ("*", "1-0", "0-1", "1/2-1/2")]
        hit = opening_name(sans) if sans else None
        title = hit[1] if hit else _notation(sans)
    else:
        found = search_openings(name, 1)
        if not found:
            raise RepertoireError(f"No opening called {name!r}.")
        sans, title = found[0]["moves"], found[0]["name"]
    b = chess.Board()
    root: list[str] = []
    for san in sans[:MAX_PLIES]:
        try:
            mv = b.parse_san(san)
        except ValueError as e:
            raise RepertoireError(f"{san} is not a legal move in that line.") from e
        root.append(mv.uci())
        b.push(mv)
    max_plies = max(len(root), min(int(max_plies), 40))
    if budget is None:
        budget = min(150, 12 * max_plies)
    mine = 0 if side == "w" else 1
    warnings: list[str] = []
    left = [budget]
    deadline = time.monotonic() + OPENING_DEADLINE
    failed = []
    leaves: list[tuple[list[str], dict[str, str]]] = []

    def expand(path: list[str], notes: dict[str, str]) -> list[tuple[list[str], dict[str, str]]]:
        """A node's children; records it as a leaf and returns [] when it can't be expanded further."""
        if len(leaves) >= MAX_CHAPTERS or len(path) >= max_plies:
            leaves.append((path, notes))
            return []
        try:
            data = _explorer(path, token, left, deadline)
        except Unavailable as e:
            failed.append(str(e))
            leaves.append((path, notes))
            return []
        moves = [m for m in data["moves"] if isinstance(m, dict) and m.get("uci") and _total(m) > 0]
        total = sum(_total(m) for m in moves)
        if not moves or total == 0:
            leaves.append((path, notes))
            return []
        board = chess.Board()
        for u in path:
            board.push_uci(u)
        if len(path) % 2 == mine:
            m = max(moves, key=_total)
            n = _total(m)
            mover_wins = int(m.get("white" if side == "w" else "black") or 0)
            score = (mover_wins + int(m.get("draws") or 0) / 2) / n
            try:
                mv = chess.Move.from_uci(m["uci"])
                san = board.san(mv)
            except (ValueError, AssertionError):
                leaves.append((path, notes))
                return []
            text = f"Masters: {round(100 * n / total)}% of {total:,} games, scores {round(100 * score)}%."
            return [([*path, mv.uci()], {**notes, _label(board) + san: text})]
        replies = [m for m in sorted(moves, key=_total, reverse=True) if _total(m) >= reply_share * total][:max_replies]
        if not replies:
            leaves.append((path, notes))
            return []
        out = []
        for m in replies:
            try:
                mv = chess.Move.from_uci(m["uci"])
                if mv not in board.legal_moves:
                    continue
            except ValueError:
                continue
            out.append(([*path, mv.uci()], notes))
        return out

    queue = [(root, {})]
    while queue:
        next_queue: list[tuple[list[str], dict[str, str]]] = []
        for path, notes in queue:
            next_queue.extend(expand(path, notes))
        queue = next_queue
    if failed:
        if "budget" in failed or "deadline" in failed:
            warnings.append("Stopped early to keep the number of requests to Lichess small; some lines are shorter.")
        if any(f not in ("budget", "deadline") for f in failed):
            warnings.append("The Lichess masters explorer couldn't be reached for some positions, so some lines "
                            "stop early (just the opening's main moves if none could be fetched).")
    chapters = []
    for path, notes in leaves:
        board = chess.Board()
        out = []
        for u in path:
            mv = chess.Move.from_uci(u)
            out.append(board.san(mv))
            board.push(mv)
        if not _trim(out, side):
            continue
        chapters.append({"title": "", "moves": out, "notes": notes})
    if not chapters:
        raise RepertoireError(f"{title} has no move for {SIDE_NAME[side]} yet. Pick a longer line or the other side.")
    return preview(side, chapters, title=title, warnings=warnings,
                   summary=f"{title}, continued with the moves masters play most (Lichess masters database).")


# ------------------------------------------------------------------------------ merging into a repertoire


def mark_against(p: dict, existing: list[list[str]]) -> dict:
    """Mark each preview chapter new / duplicate / extends against an existing repertoire's chapters (SAN lists),
    and report conflicts between the two. Chapters already covered by an existing longer line count as duplicates;
    an existing chapter that is a prefix of a new one gets replaced in place (extends, with its index)."""
    side = p["side"]
    claimed: set[int] = set()
    for ch in p["chapters"]:
        mv = ch["moves"]
        if any(e[: len(mv)] == mv for e in existing):
            ch["status"] = "duplicate"
            continue
        prefix = next((i for i, e in enumerate(existing) if mv[: len(e)] == e and i not in claimed), None)
        if prefix is None:
            ch["status"] = "new"
        else:
            claimed.add(prefix)
            ch["status"], ch["extends"] = "extends", prefix
    n = len(p["chapters"])
    together = [*p["chapters"], *({"moves": e} for e in existing)]
    found = []
    for c in conflicts(side, together):
        mine = [i for i in c["chapters"] if i < n]
        if mine:
            found.append({**c, "chapters": mine, "existing": [i - n for i in c["chapters"] if i >= n]})
    p["conflicts"] = found
    p["stats"] = {**p["stats"], "conflicts": len(found),
                  "new": sum(c["status"] == "new" for c in p["chapters"]),
                  "extends": sum(c["status"] == "extends" for c in p["chapters"]),
                  "duplicates": sum(c["status"] == "duplicate" for c in p["chapters"])}
    return p
