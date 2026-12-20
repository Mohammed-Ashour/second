"""Home dashboard: what you've been doing, read from the tables each activity already writes.

Puzzle answers and line runs go to `events` (see training.log_event). Games, vision rounds, saved positions,
lessons and teacher questions are read from their own tables, so the feed reaches back as far as they do.
"""

from __future__ import annotations

import json
import time
from collections import Counter
from collections.abc import Sequence
from datetime import date, datetime, timedelta

from fastapi import APIRouter

from coach import db
from coach.motifs import MOTIFS
from coach.training import streak

router = APIRouter(prefix="/api")

YEAR_WEEKS = 53
TREND_WEEKS = 26
SESSION_GAP = 45 * 60  # puzzle answers closer together than this are one sitting in the feed
FEED_SIZE = 40
VISION_NAMES = {
    "find": "Find the square",
    "name": "Name the square",
    "colour": "Square colour",
    "knight": "Knight routes",
    "bishop": "Bishop diagonals",
}
DAY = "date({col}, 'unixepoch', 'localtime')"


def _ts(d: date) -> int:
    return int(datetime.combine(d, datetime.min.time()).timestamp())


def _per_day(sql: str, args: Sequence[object] = ()) -> dict[str, int]:
    return {r["d"]: r["n"] for r in db.rows(sql, args)}


def _year(today: date) -> list[dict]:
    """One square per day for the last 53 weeks, Monday first, ending today."""
    start = today - timedelta(days=today.weekday() + (YEAR_WEEKS - 1) * 7)
    since = _ts(start)
    ex = {r["day"]: r for r in db.rows("SELECT * FROM activity WHERE day >= ?", (start.isoformat(),))}
    games = _per_day(f"SELECT {DAY.format(col='played_at')} AS d, COUNT(*) AS n FROM games WHERE played_at >= ? GROUP BY d", (since,))
    asks = _per_day(
        f"SELECT {DAY.format(col='created_at')} AS d, COUNT(*) AS n FROM teacher_messages WHERE role = 'user' AND created_at >= ? GROUP BY d",
        (since,),
    )
    out = []
    d = start
    while d <= today:
        k = d.isoformat()
        a = ex.get(k) or {}
        out.append({"day": k, "ex": a.get("exercises", 0), "ok": a.get("correct", 0), "games": games.get(k, 0), "asks": asks.get(k, 0)})
        d += timedelta(days=1)
    return out


def _window(a: date, b: date) -> dict:
    """Totals for the days a..b inclusive."""
    t0, t1 = _ts(a), _ts(b + timedelta(days=1))
    act = db.required(
        "SELECT COALESCE(SUM(exercises), 0) AS ex, COALESCE(SUM(correct), 0) AS ok FROM activity WHERE day BETWEEN ? AND ?",
        (a.isoformat(), b.isoformat()),
    )
    ev = {
        r["kind"]: r
        for r in db.rows(
            "SELECT kind, COUNT(*) AS n, COALESCE(SUM(ok), 0) AS ok FROM events WHERE at >= ? AND at < ? GROUP BY kind",
            (t0, t1),
        )
    }
    g = db.required(
        """SELECT COUNT(*) AS n, COALESCE(SUM(user_score = 1), 0) AS won, COALESCE(SUM(user_score = 0.5), 0) AS drawn,
                  COALESCE(SUM(user_score = 0), 0) AS lost, AVG(CASE WHEN analysed = 1 THEN accuracy END) AS accuracy,
                  AVG(CASE WHEN analysed = 1 THEN n_blunder END) AS blunders
           FROM games WHERE played_at >= ? AND played_at < ?""",
        (t0, t1),
    )
    v = db.required("SELECT COUNT(*) AS n FROM vision WHERE at >= ? AND at < ?", (t0, t1))
    q = db.required("SELECT COUNT(*) AS n FROM teacher_messages WHERE role = 'user' AND created_at >= ? AND created_at < ?", (t0, t1))
    days = db.required("SELECT COUNT(*) AS n FROM activity WHERE exercises > 0 AND day BETWEEN ? AND ?", (a.isoformat(), b.isoformat()))
    pz, ln = ev.get("puzzle", {}), ev.get("line", {})
    return {
        "days": days["n"],
        "exercises": act["ex"],
        "correct": act["ok"],
        "puzzles": pz.get("n", 0),
        "puzzles_ok": pz.get("ok", 0),
        "lines": ln.get("n", 0),
        "lines_perfect": ln.get("ok", 0),
        "vision": v["n"],
        "games": g["n"],
        "won": g["won"],
        "drawn": g["drawn"],
        "lost": g["lost"],
        "accuracy": g["accuracy"],
        "blunders": g["blunders"],
        "questions": q["n"],
    }


def _opponent(g: dict) -> str:
    name, elo = (g["black"], g["black_elo"]) if g["user_color"] == "w" else (g["white"], g["white_elo"])
    return f"{name} ({elo})" if elo else (name or "?")


def _feed() -> list[dict]:
    items: list[dict] = []

    # puzzles: answers close together are one sitting
    pz = db.rows("SELECT at, ok, detail FROM events WHERE kind = 'puzzle' ORDER BY at DESC LIMIT 400")
    sit: list[dict] = []

    def flush() -> None:
        if not sit:
            return
        motifs = Counter(json.loads(e["detail"] or "{}").get("motif") for e in sit)
        motifs.pop(None, None)
        top = motifs.most_common(1)
        label, _ = MOTIFS.get(top[0][0] if top else None, (None, None))
        items.append(
            {
                "kind": "puzzles",
                "at": sit[0]["at"],
                "since": sit[-1]["at"],
                "n": len(sit),
                "ok": sum(e["ok"] or 0 for e in sit),
                "motif": label,
            }
        )
        sit.clear()

    for e in pz:
        if sit and sit[-1]["at"] - e["at"] > SESSION_GAP:
            flush()
        sit.append(e)
    flush()

    for r in db.rows(
        """SELECT e.at, e.ok, e.ref, e.detail, l.name, l.side FROM events e LEFT JOIN lines l ON l.id = e.ref
           WHERE e.kind = 'line' ORDER BY e.at DESC LIMIT 60"""
    ):
        d = json.loads(r["detail"] or "{}")
        items.append({"kind": "line", "at": r["at"], "ok": r["ok"], "id": r["ref"] if r["name"] else None,
                      "name": r["name"] or "A deleted line", "side": r["side"], "mistakes": d.get("mistakes")})

    for r in db.rows("SELECT mode, side, score, errors, at FROM vision ORDER BY at DESC LIMIT 60"):
        items.append({"kind": "vision", "at": r["at"], "mode": r["mode"], "name": VISION_NAMES.get(r["mode"], r["mode"]),
                      "score": r["score"], "errors": r["errors"]})

    for g in db.rows(
        """SELECT id, platform, played_at, white, black, white_elo, black_elo, user_color, user_score, result, time_class,
                  opening, analysed, accuracy, n_mistake, n_blunder FROM games ORDER BY played_at DESC LIMIT 60"""
    ):
        items.append({"kind": "game", "at": g["played_at"], "id": g["id"], "platform": g["platform"], "opponent": _opponent(g),
                      "color": g["user_color"], "score": g["user_score"], "result": g["result"], "time_class": g["time_class"],
                      "opening": g["opening"], "analysed": g["analysed"], "accuracy": g["accuracy"],
                      "mistakes": g["n_mistake"], "blunders": g["n_blunder"]})

    for r in db.rows(
        """SELECT c.id, c.title, c.fen, MAX(m.created_at) AS at, COUNT(*) AS n FROM teacher_messages m
           JOIN teacher_chats c ON c.id = m.chat_id WHERE m.role = 'user'
           GROUP BY c.id ORDER BY at DESC LIMIT 40"""
    ):
        items.append({"kind": "teacher", "at": r["at"], "id": r["id"], "title": r["title"], "fen": r["fen"], "n": r["n"]})

    for r in db.rows("SELECT id, title, kind AS what, created_at AS at FROM saved ORDER BY created_at DESC LIMIT 40"):
        items.append({"kind": "saved", "at": r["at"], "id": r["id"], "title": r["title"], "what": r["what"]})

    # chapters added from a lesson at the same time are one item
    lessons: dict[tuple, dict] = {}
    for r in db.rows("SELECT id, name, lesson, created_at AS at FROM lines WHERE source = 'lesson' ORDER BY created_at DESC LIMIT 80"):
        lid = (r["lesson"] or "").split(":")[0]
        key = (lid, r["at"] // 120)
        if key in lessons:
            lessons[key]["n"] += 1
        else:
            lessons[key] = {"kind": "lesson", "at": r["at"], "lesson": lid, "name": r["name"].split(":")[0], "n": 1}
    items.extend(lessons.values())

    items.sort(key=lambda x: x["at"] or 0, reverse=True)
    return items[:FEED_SIZE]


def _trends(today: date) -> dict:
    """Weekly series for the last 26 weeks. x = the Monday of the week."""
    start = today - timedelta(days=today.weekday() + (TREND_WEEKS - 1) * 7)
    since = _ts(start)
    wk = "date({col}, 'unixepoch', 'localtime', 'weekday 0', '-6 days')"
    # Ratings only compare within one site and speed: use the one you play most.
    main = db.one(
        """SELECT platform, time_class, COUNT(*) AS n FROM games
           WHERE platform IN ('lichess', 'chesscom') AND played_at >= ? AND (white_elo OR black_elo)
           GROUP BY platform, time_class ORDER BY n DESC LIMIT 1""",
        (since,),
    )
    games = db.rows(
        f"""SELECT {wk.format(col='played_at')} AS w, COUNT(*) AS games, AVG(CASE WHEN analysed = 1 THEN accuracy END) AS accuracy,
                   AVG(CASE WHEN analysed = 1 THEN n_blunder END) AS blunders
            FROM games WHERE played_at >= ? GROUP BY w ORDER BY w""",
        (since,),
    )
    rating = []
    if main:
        rating = db.rows(
            f"""SELECT {wk.format(col='played_at')} AS w, AVG(CASE WHEN user_color = 'w' THEN white_elo ELSE black_elo END) AS rating,
                       COUNT(*) AS games
                FROM games WHERE played_at >= ? AND platform = ? AND time_class = ? GROUP BY w ORDER BY w""",
            (since, main["platform"], main["time_class"]),
        )
    ex = db.rows(
        """SELECT date(day, 'weekday 0', '-6 days') AS w, SUM(exercises) AS ex, SUM(correct) AS ok
           FROM activity WHERE day >= ? GROUP BY w ORDER BY w""",
        (start.isoformat(),),
    )
    return {
        "since": start.isoformat(),
        "games": games,
        "rating": rating,
        "rating_of": {"platform": main["platform"], "time_class": main["time_class"]} if main else None,
        "exercises": ex,
    }


@router.get("/home")
def home() -> dict:
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    last_monday = monday - timedelta(days=7)
    totals = db.required(
        """SELECT (SELECT COUNT(*) FROM games) AS games, (SELECT COALESCE(SUM(exercises), 0) FROM activity) AS exercises,
                  (SELECT COUNT(*) FROM activity WHERE exercises > 0) AS days,
                  (SELECT COUNT(*) FROM teacher_messages WHERE role = 'user') AS questions,
                  (SELECT MIN(day) FROM activity WHERE exercises > 0) AS first_day"""
    )
    return {
        "now": int(time.time()),
        "today": today.isoformat(),
        "streak": streak(),
        "totals": totals,
        "week": _window(monday, today),
        "last_week": _window(last_monday, monday - timedelta(days=1)),
        "year": _year(today),
        "feed": _feed(),
        "trends": _trends(today),
    }
