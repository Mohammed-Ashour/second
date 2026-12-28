"""Repertoire API: search and preview imports (PGN, Lichess study, an opening + the masters explorer, your games),
save them as lessons, merge more lines in, list, edit, delete and export."""

from __future__ import annotations

import json
import re
import sqlite3
import time
from typing import Any

import chess
from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from coach import db, lessons, repertoire
from coach.repertoire import RepertoireError

router = APIRouter(prefix="/api")

SOURCES = ("pgn", "lichess", "games", "opening", "lichess_game")
UNAVAILABLE = "Lichess search is unavailable right now. Paste a study URL instead."


class PreviewIn(BaseModel):
    source: str
    text: str | None = None
    url: str | None = None
    side: str = "auto"
    max_plies: int | None = None
    eco_pgn: str | None = None  # source "opening": the opening's moves ("1. e4 c6 2. d4 d5") ...
    name: str | None = None  # ... or its name, looked up in the bundled list
    merge_into: int | None = None  # mark chapters new / duplicate / extends against this repertoire


class ChapterIn(BaseModel):
    title: str = ""
    moves: list[str]
    notes: dict[str, str] = {}
    annotations: list[dict[str, Any]] = []  # the author's arrows and squares, checked by repertoire.validate


class RepertoireIn(BaseModel):
    title: str
    side: str
    summary: str = ""
    ideas: list[str] = []
    tags: list[str] = []
    chapters: list[ChapterIn]
    source: str = "pgn"
    source_ref: str | None = None
    add_to_training: bool = False


class MergeIn(BaseModel):
    chapters: list[ChapterIn]
    add_to_training: bool = False


class RepertoirePatch(BaseModel):
    title: str | None = None
    summary: str | None = None
    tags: list[str] | None = None


def _bad(e: Exception) -> HTTPException:
    return HTTPException(400, str(e))


def _clean_tags(tags: list[str]) -> list[str]:
    return list(dict.fromkeys(t.strip()[:40] for t in tags if t and t.strip()))[:20]


@router.get("/repertoires/search/lichess")
def search_lichess(q: str = "", page: int = 1, order: str = "popular") -> dict:
    try:
        return repertoire.search_lichess(q, page, order)
    except RepertoireError as e:
        raise _bad(e) from e
    except repertoire.Unavailable as e:
        raise HTTPException(502, UNAVAILABLE) from e


@router.get("/repertoires/openings")
def search_openings(q: str = "") -> list[dict]:
    return repertoire.search_openings(q)


def _existing_moves(rid: int) -> tuple[dict, list[list[str]]]:
    lesson = lessons.get_lesson(f"u{rid}")
    if not lesson:
        raise HTTPException(404, "No such repertoire")
    return lesson, [ch["moves"].split() for ch in lesson["chapters"]]


@router.post("/repertoires/preview")
def preview(body: PreviewIn) -> dict:
    if body.merge_into is None:
        return _preview(body)
    target, existing = _existing_moves(body.merge_into)
    body.side = target["side"]  # lines merged into a repertoire are read from its side
    return repertoire.mark_against(_preview(body), existing)


def _preview(body: PreviewIn) -> dict:
    try:
        if body.source == "opening":
            if body.side not in ("w", "b"):
                raise RepertoireError("Choose White or Black.")
            if not (body.eco_pgn or body.name or "").strip():
                raise RepertoireError("Choose an opening.")
            return repertoire.build_from_opening(
                body.side, eco_pgn=body.eco_pgn or "", name=body.name or "", max_plies=body.max_plies or 14,
                token=db.setting("lichess_token").strip() or None)
        if body.source == "pgn":
            from coach.pgn_import import my_names

            if not (body.text or "").strip():
                raise RepertoireError("Paste a PGN or choose a .pgn file.")
            return repertoire.parse_pgn(body.text or "", body.side, sorted(my_names()))
        if body.source == "lichess":
            from coach.pgn_import import my_names

            repertoire.study_ref(body.url or "")  # only lichess.org study links, before any request
            text = repertoire.fetch_lichess_study(body.url or "", db.setting("lichess_token").strip() or None)
            return repertoire.parse_pgn(text, body.side, sorted(my_names()))
        if body.source == "lichess_game":
            from coach.pgn_import import my_names

            return repertoire.build_from_game(
                body.url or "", db.setting("lichess_token").strip() or None,
                max_plies=body.max_plies or 20, user_names=sorted(my_names()), side=body.side)
        if body.source == "games":
            if body.side not in ("w", "b"):
                raise RepertoireError("Choose White or Black.")
            return repertoire.build_from_games(body.side, max_plies=body.max_plies or 16)
    except RepertoireError as e:
        raise _bad(e) from e
    raise HTTPException(400, "source must be pgn, lichess, opening, lichess_game or games")


def _rep_or_404(rid: int) -> dict:
    r = db.one("SELECT * FROM repertoires WHERE id = ?", (rid,))
    if not r:
        raise HTTPException(404, "No such repertoire")
    return r


@router.post("/repertoires")
def create(body: RepertoireIn) -> dict:
    if body.source not in SOURCES:
        raise HTTPException(400, "source must be pgn, lichess, opening, lichess_game or games")
    title = body.title.strip()[:200]
    if not title:
        raise HTTPException(400, "Give the repertoire a name.")
    try:
        chapters = repertoire.validate(body.side, [c.model_dump() for c in body.chapters])
    except RepertoireError as e:
        raise _bad(e) from e
    ideas = [i.strip()[: repertoire.MAX_NOTE] for i in body.ideas if i.strip()][: repertoire.MAX_IDEAS]
    now = int(time.time())
    c = db.connect()
    with c:
        rid = c.execute(
            """INSERT INTO repertoires(side, title, summary, ideas, tags, source, source_ref, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (body.side, title, body.summary.strip()[:2000], json.dumps(ideas), json.dumps(_clean_tags(body.tags)),
             body.source, (body.source_ref or "")[:500] or None, now, now),
        ).lastrowid
        c.executemany(
            "INSERT INTO rep_chapters(rep_id, ord, title, moves, notes, annotations) VALUES (?, ?, ?, ?, ?, ?)",
            [(rid, i, ch["title"], " ".join(ch["moves"]), json.dumps(ch["notes"]), json.dumps(ch["annotations"]))
             for i, ch in enumerate(chapters)],
        )
    lessons.invalidate()
    out: dict = {"id": rid, "lesson_id": f"u{rid}", "chapters": len(chapters)}
    if body.add_to_training:
        from coach.training import LessonAdd, lesson_add

        out["lines"] = lesson_add(f"u{rid}", LessonAdd())["ids"]
    return out


@router.post("/repertoires/{rid}/merge")
def merge(rid: int, body: MergeIn) -> dict:
    """Add lines to a repertoire: new ones are appended, a line that extends an existing chapter replaces it at the
    same index (so lines in training that point at "u<id>:<index>" stay valid), duplicates are skipped."""
    _rep_or_404(rid)
    target, existing = _existing_moves(rid)
    try:
        chapters = repertoire.validate(target["side"], [c.model_dump() for c in body.chapters])
    except RepertoireError as e:
        raise _bad(e) from e
    marked = repertoire.mark_against({"side": target["side"], "chapters": chapters, "stats": {}}, existing)["chapters"]
    if len(existing) + sum(c["status"] == "new" for c in marked) > repertoire.MAX_CHAPTERS:
        raise HTTPException(400, f"At most {repertoire.MAX_CHAPTERS} lines per repertoire.")
    c = db.connect()
    new_idx: list[int] = []
    extended = 0
    diagrams_added = 0
    diagram_conflicts = 0
    grown: dict[int, list[str]] = {}  # chapter index -> its new, longer moves
    c.execute("BEGIN IMMEDIATE")
    try:
        row = c.execute("SELECT COALESCE(MAX(ord), -1) + 1 AS top FROM rep_chapters WHERE rep_id = ?", (rid,)).fetchone()
        top = row["top"]
        for ch in marked:
            if ch["status"] == "extends":
                old = target["chapters"][ch["extends"]]
                notes = {**ch["notes"], **old["notes"]}  # keep your existing notes where both have one
                marks, conflicts = repertoire.merge_annotations(old["annotations"], ch["annotations"])  # and your diagrams
                diagrams_added += len(marks) - len(old["annotations"])
                diagram_conflicts += conflicts
                c.execute("UPDATE rep_chapters SET moves = ?, notes = ?, annotations = ? WHERE rep_id = ? AND ord = ?",
                          (" ".join(ch["moves"]), json.dumps(notes), json.dumps(marks), rid, ch["extends"]))
                grown[ch["extends"]] = list(ch["moves"])
                extended += 1
            elif ch["status"] == "duplicate" and ch["annotations"]:
                # Reimporting an already-saved line can fill missing author diagrams without changing moves/progress.
                for idx, moves in enumerate(existing):
                    if moves[:len(ch["moves"])] != ch["moves"]:
                        continue
                    stored = c.execute("SELECT annotations FROM rep_chapters WHERE rep_id = ? AND ord = ?", (rid, idx)).fetchone()
                    old_marks = json.loads(stored["annotations"] or "[]")
                    marks, conflicts = repertoire.merge_annotations(old_marks, ch["annotations"])
                    diagrams_added += len(marks) - len(old_marks)
                    diagram_conflicts += conflicts
                    c.execute("UPDATE rep_chapters SET annotations = ? WHERE rep_id = ? AND ord = ?", (json.dumps(marks), rid, idx))
            elif ch["status"] == "new":
                c.execute("INSERT INTO rep_chapters(rep_id, ord, title, moves, notes, annotations) VALUES (?, ?, ?, ?, ?, ?)",
                          (rid, top, ch["title"], " ".join(ch["moves"]), json.dumps(ch["notes"]),
                           json.dumps(ch["annotations"])))
                new_idx.append(top)
                top += 1
        c.execute("UPDATE repertoires SET updated_at = ? WHERE id = ?", (int(time.time()), rid))
        c.commit()
    except BaseException:
        c.rollback()
        raise
    lessons.invalidate()
    if grown:
        # Training lines added from an extended chapter follow it to the longer line, keeping their progress.
        from coach.training import extend_line

        for idx, sans in grown.items():
            board = chess.Board()
            ucis = []
            for san in sans:  # chapters keep SAN; training lines keep UCI
                mv = board.parse_san(san)
                ucis.append(mv.uci())
                board.push(mv)
            for ln in db.rows("SELECT id FROM lines WHERE lesson = ?", (f"u{rid}:{idx}",)):
                extend_line(ln["id"], ucis)
    out: dict = {"added": len(new_idx), "extended": extended, "skipped": sum(ch["status"] == "duplicate" for ch in marked)}
    out["diagrams_added"] = diagrams_added
    out["diagram_conflicts"] = diagram_conflicts
    if body.add_to_training and new_idx:
        from coach.training import LessonAdd, lesson_add

        out["lines"] = [lesson_add(f"u{rid}", LessonAdd(chapter=i))["ids"][0] for i in new_idx]
    return out


@router.get("/repertoires")
def list_repertoires() -> list[dict]:
    counts = {r["rep_id"]: r["n"] for r in db.rows("SELECT rep_id, COUNT(*) AS n FROM rep_chapters GROUP BY rep_id")}
    return [
        {
            "id": r["id"], "lesson_id": f"u{r['id']}", "title": r["title"], "side": r["side"],
            "summary": r["summary"], "tags": json.loads(r["tags"] or "[]"), "source": r["source"],
            "source_ref": r["source_ref"], "chapters": counts.get(r["id"], 0),
            "created_at": r["created_at"], "updated_at": r["updated_at"],
        }
        for r in db.rows("SELECT * FROM repertoires ORDER BY created_at DESC, id DESC")
    ]


@router.patch("/repertoires/{rid}")
def update(rid: int, body: RepertoirePatch) -> dict:
    r = _rep_or_404(rid)
    title = r["title"] if body.title is None else body.title.strip()[:200]
    if not title:
        raise HTTPException(400, "Give the repertoire a name.")
    summary = r["summary"] if body.summary is None else body.summary.strip()[:2000]
    tags = r["tags"] if body.tags is None else json.dumps(_clean_tags(body.tags))
    c = db.connect()
    with c:
        c.execute("UPDATE repertoires SET title = ?, summary = ?, tags = ?, updated_at = ? WHERE id = ?",
                  (title, summary, tags, int(time.time()), rid))
    lessons.invalidate()
    return {"id": rid, "lesson_id": f"u{rid}", "title": title, "summary": summary, "tags": json.loads(tags)}


@router.delete("/repertoires/{rid}")
def delete(rid: int) -> dict:
    """Delete the repertoire, the lines added from it (and their drills) and the branches you saved under it.
    Lines you had saved yourself before adding the chapter are kept, just unlinked. A lesson line whose exact moves
    (side and start position included) are also a chapter of another lesson is re-linked to that lesson instead of
    deleted, so deleting one repertoire can't wipe the training lines another lesson shares."""
    from coach.training import _delete_line

    _rep_or_404(rid)
    lesson_id = f"u{rid}"
    others = [L for L in lessons.all_lessons() if L["id"] != lesson_id]
    c = db.connect()
    removed = 0
    c.execute("BEGIN IMMEDIATE")
    try:
        for line in c.execute("SELECT * FROM lines WHERE lesson LIKE ?", (f"{lesson_id}:%",)):
            if line["source"] == "lesson" and _relink_line(line, others, c):
                continue
            if line["source"] == "lesson":
                _delete_line(line["id"], c)
                removed += 1
            else:
                c.execute("UPDATE lines SET lesson = NULL WHERE id = ?", (line["id"],))
        c.execute("UPDATE lines SET lesson = NULL WHERE lesson LIKE ?", (f"{lesson_id}:%",))
        c.execute("DELETE FROM opening_paths WHERE lesson = ?", (lesson_id,))
        c.execute("DELETE FROM rep_chapters WHERE rep_id = ?", (rid,))
        c.execute("DELETE FROM repertoires WHERE id = ?", (rid,))
        c.commit()
    except BaseException:
        c.rollback()
        raise
    lessons.invalidate()
    return {"ok": True, "lines_removed": removed}


def _relink_line(line: dict, others: list[dict], c: sqlite3.Connection) -> bool:
    """Point a lesson line at another lesson that has an identical chapter, or leave it. True if re-linked."""
    if line["start_fen"] is not None:
        return False
    moves = line["moves"].split()
    for L in others:
        if L["side"] != line["side"]:
            continue
        for idx in range(len(L["chapters"])):
            if [p["uci"] for p in lessons.chapter_plies(L["id"], idx)] == moves:
                c.execute("UPDATE lines SET lesson = ? WHERE id = ?", (f"{L['id']}:{idx}", line["id"]))
                return True
    return False


def _filename(title: str) -> str:
    return (re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-").lower() or "repertoire")[:60] + ".pgn"


def _pgn_response(lesson: dict, download: bool) -> PlainTextResponse:
    kind = "attachment" if download else "inline"
    return PlainTextResponse(
        repertoire.export_pgn(lesson),
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'{kind}; filename="{_filename(lesson["title"])}"'},
    )


@router.get("/repertoires/{rid}/pgn")
def repertoire_pgn(rid: int, download: bool = False) -> PlainTextResponse:
    _rep_or_404(rid)
    lesson = lessons.get_lesson(f"u{rid}")
    if not lesson:
        raise HTTPException(404)
    return _pgn_response(lesson, download)


@router.get("/lessons/{lesson_id}/pgn")
def lesson_pgn(lesson_id: str, download: bool = False) -> PlainTextResponse:
    lesson = lessons.get_lesson(lesson_id)
    if not lesson:
        raise HTTPException(404)
    return _pgn_response(lesson, download)
