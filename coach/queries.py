"""Read-side queries behind the dashboard, opening explorer, mistakes and games pages."""

from __future__ import annotations

import json
import time

import chess

from coach import db
from coach.analysis import MISTAKE, wp_white_from_row
from coach.motifs import MOTIFS
from coach.repertoire import opening_name
from coach.tags import move_tags, uci_to_san


def where(
    color: str | None = None, tc: str | None = None, days: int | None = None, platform: str | None = None, alias: str = "g"
) -> tuple[str, list]:
    cond, args = ["1=1"], []
    if color in ("w", "b"):
        cond.append(f"{alias}.user_color = ?")
        args.append(color)
    if tc:
        cond.append(f"{alias}.time_class = ?")
        args.append(tc)
    if platform:
        cond.append(f"{alias}.platform = ?")
        args.append(platform)
    if days:
        cond.append(f"{alias}.played_at >= ?")
        args.append(int(time.time()) - days * 86400)
    return " AND ".join(cond), args


def fen_of(epd: str) -> str:
    return epd + " 0 1"


def san_of(epd: str, uci: str | None) -> str | None:
    if not uci:
        return None
    try:
        b = chess.Board(fen_of(epd))
        return b.san(chess.Move.from_uci(uci))
    except (ValueError, AssertionError):
        return uci


def position_info(epd: str) -> dict | None:
    p = db.one("SELECT * FROM positions WHERE epd = ?", (epd,))
    if not p:
        return None
    out = {
        "sf_cp": p["sf_cp"],
        "sf_mate": p["sf_mate"],
        "sf_depth": p["sf_depth"],
        "sf_best": p["sf_best"],
        "sf_best_san": san_of(epd, p["sf_best"]),
        "wp_white": wp_white_from_row(p) if p["sf_depth"] else None,
        "pawn_top": [],
        "pawn_wp_white": p["pawn_wp"],
    }
    if p["pawn_top"]:
        out["pawn_top"] = [{"uci": u, "san": san_of(epd, u), "prob": pr} for u, pr in json.loads(p["pawn_top"])]
    return out


# ------------------------------------------------------------------------------ dashboard


def dashboard(color: str | None = None, tc: str | None = None, days: int | None = None, platform: str | None = None) -> dict:
    w, a = where(color, tc, days, platform)
    k = db.one(
        f"""SELECT COUNT(*) AS games, AVG(user_score) AS score, AVG(accuracy) AS accuracy,
               SUM(user_score = 1) AS wins, SUM(user_score = 0.5) AS draws, SUM(user_score = 0) AS losses,
               SUM(analysed = 1) AS analysed,
               AVG(CASE WHEN analysed = 1 THEN n_blunder END) AS blunders_per_game,
               AVG(CASE WHEN analysed = 1 THEN n_mistake END) AS mistakes_per_game
            FROM games g WHERE {w}""",
        a,
    )
    monthly = db.rows(
        f"""SELECT strftime('%Y-%m', played_at, 'unixepoch') AS month, COUNT(*) AS games,
               AVG(user_score) AS score, AVG(accuracy) AS accuracy,
               AVG(CASE WHEN user_color = 'w' THEN white_elo ELSE black_elo END) AS rating
            FROM games g WHERE {w} GROUP BY month ORDER BY month""",
        a,
    )
    by_tc = db.rows(
        f"""SELECT time_class, COUNT(*) AS games, AVG(user_score) AS score, AVG(accuracy) AS accuracy
            FROM games g WHERE {w} GROUP BY time_class ORDER BY games DESC""",
        a,
    )
    phases = db.rows(
        f"""SELECT CASE WHEN m.ply < 20 THEN 'Moves 1-10' WHEN m.ply < 60 THEN 'Moves 11-30' ELSE 'Moves 31+' END AS phase,
               COUNT(*) AS moves, SUM(m.class = 'inaccuracy') AS inaccuracies, SUM(m.class = 'mistake') AS mistakes,
               SUM(m.class = 'blunder') AS blunders, AVG(m.loss) AS avg_loss
            FROM moves m JOIN games g ON g.id = m.game_id
            WHERE {w} AND m.by_user = 1 AND m.class IS NOT NULL GROUP BY phase ORDER BY MIN(m.ply)""",
        a,
    )
    kinds = db.one(
        f"""SELECT SUM(m.pawn_found = 1) AS pattern, SUM(m.pawn_found = 0) AS calculation
            FROM moves m JOIN games g ON g.id = m.game_id
            WHERE {w} AND m.by_user = 1 AND m.loss >= ?""",
        a + [MISTAKE],
    )
    openings = db.rows(
        f"""SELECT COALESCE(opening, eco, 'Unknown') AS opening, user_color, COUNT(*) AS games,
               AVG(user_score) AS score, AVG(accuracy) AS accuracy,
               SUM(user_score = 1) AS wins, SUM(user_score = 0.5) AS draws, SUM(user_score = 0) AS losses
            FROM games g WHERE {w} GROUP BY 1, 2 ORDER BY games DESC LIMIT 12""",
        a,
    )
    recent = games(color, tc, days, platform, limit=8)["games"]
    return {
        "kpi": k,
        "monthly": monthly,
        "by_time_class": by_tc,
        "phases": phases,
        "kinds": kinds,
        "openings": openings,
        "recent": recent,
        "leaks": repeated_mistakes(color, tc, days, platform, limit=5),
    }


# ------------------------------------------------------------------------------ games


def games(
    color: str | None = None, tc: str | None = None, days: int | None = None, platform: str | None = None,
    opening: str | None = None, result: str | None = None, limit: int = 50, offset: int = 0,
) -> dict:
    w, a = where(color, tc, days, platform)
    if opening:
        w += " AND COALESCE(g.opening, g.eco, 'Unknown') = ?"
        a.append(opening)
    if result in ("win", "draw", "loss"):
        w += " AND g.user_score = ?"
        a.append({"win": 1.0, "draw": 0.5, "loss": 0.0}[result])
    total = db.required(f"SELECT COUNT(*) AS n FROM games g WHERE {w}", a)["n"]
    rows = db.rows(
        f"""SELECT id, platform, url, played_at, white, black, white_elo, black_elo, user_color, result, user_score,
               time_class, time_control, opening, eco, ply_count, analysed, accuracy, n_inaccuracy, n_mistake, n_blunder,
               termination, start_fen, moves
            FROM games g WHERE {w} ORDER BY played_at DESC LIMIT ? OFFSET ?""",
        a + [limit, offset],
    )
    for r in rows:
        name_local_opening(r)
        r.pop("start_fen")
        r.pop("moves")
    return {"total": total, "games": rows}


def local_opening(start_fen: str | None, moves: str | None) -> tuple[str, str] | None:
    """(eco, name) of a game played here, from its moves; None from a set-up position or when no opening matches."""
    if start_fen or not moves:
        return None
    b = chess.Board()
    sans = []
    try:
        for u in moves.split()[:40]:
            m = chess.Move.from_uci(u)
            sans.append(b.san(m))
            b.push(m)
    except (ValueError, AssertionError):
        pass
    return opening_name(sans) if sans else None


def name_local_opening(g: dict) -> None:
    """Games played here are saved with their real opening (older ones are backfilled by db.init). A row that still
    has "vs <opponent>" as its opening gets the real one (or None) here, so the opponent only shows in its column."""
    if g.get("platform") != "local" or not str(g.get("opening") or "").startswith("vs "):
        return
    hit = local_opening(g.get("start_fen"), g.get("moves"))
    g["eco"], g["opening"] = hit if hit else (None, None)


def game_detail(game_id: str) -> dict | None:
    g = db.one("SELECT * FROM games WHERE id = ?", (game_id,))
    if not g:
        return None
    name_local_opening(g)
    moves = db.rows("SELECT * FROM moves WHERE game_id = ? ORDER BY ply", (game_id,))
    pos = {}
    if moves:
        keys = list({m["epd"] for m in moves})
        pos = {r["epd"]: r for r in db.rows(f"SELECT * FROM positions WHERE epd IN ({','.join('?' * len(keys))})", keys)}
    for m in moves:
        p = pos.get(m["epd"])
        m["fen"] = fen_of(m["epd"])
        m["best"] = p["sf_best"] if p else None
        m["best_san"] = san_of(m["epd"], m["best"]) if p else None
        m["pawn_best"] = p["pawn_best"] if p else None
        m["pawn_best_san"] = san_of(m["epd"], p["pawn_best"]) if p and p["pawn_best"] else None
        m["wp_white"] = wp_white_from_row(p) if p and p["sf_depth"] else None
        m["sf_cp"] = p["sf_cp"] if p else None
        m["sf_mate"] = p["sf_mate"] if p else None
        m["motif_label"], m["motif_advice"] = MOTIFS.get(m["motif"], (None, None))
    # Final position eval (white POV) for the graph.
    b = chess.Board(g["start_fen"] or chess.STARTING_FEN)
    for u in g["moves"].split():
        b.push_uci(u)
    final = db.one("SELECT * FROM positions WHERE epd = ?", (b.epd(),))
    if b.is_checkmate():
        g["final_wp_white"] = 0.0 if b.turn == chess.WHITE else 1.0
    elif final and final["sf_depth"]:
        g["final_wp_white"] = wp_white_from_row(final)
    else:
        g["final_wp_white"] = None
    g["moves_detail"] = moves
    return g


# ------------------------------------------------------------------------------ openings


def tree(
    epd: str, color: str | None = None, tc: str | None = None, days: int | None = None, platform: str | None = None,
) -> dict:
    w, a = where(color, tc, days, platform)
    moves = db.rows(
        f"""SELECT m.uci, m.san, MAX(m.by_user) AS by_user, COUNT(*) AS games, AVG(g.user_score) AS score,
               SUM(g.user_score = 1) AS wins, SUM(g.user_score = 0.5) AS draws, SUM(g.user_score = 0) AS losses,
               AVG(m.loss) AS avg_loss, SUM(m.loss >= ?) AS errors, MAX(m.class) AS any_class,
               SUM(m.class IS NOT NULL) AS analysed
            FROM moves m JOIN games g ON g.id = m.game_id
            WHERE m.epd = ? AND {w}
            GROUP BY m.uci ORDER BY games DESC""",
        [MISTAKE, epd] + a,
    )
    info = position_info(epd)
    best = info["sf_best"] if info else None
    for m in moves:
        m["is_best"] = best == m["uci"]
    reached = sum(m["games"] for m in moves)
    return {"epd": epd, "fen": fen_of(epd), "reached": reached, "moves": moves, "position": info}


def openings(
    color: str | None = None, tc: str | None = None, days: int | None = None, platform: str | None = None,
) -> list[dict]:
    w, a = where(color, tc, days, platform)
    rows = db.rows(
        f"""SELECT COALESCE(opening, eco, 'Unknown') AS opening, MIN(eco) AS eco, user_color, COUNT(*) AS games,
               AVG(user_score) AS score, SUM(user_score = 1) AS wins, SUM(user_score = 0.5) AS draws,
               SUM(user_score = 0) AS losses, AVG(accuracy) AS accuracy, MAX(played_at) AS last_played
            FROM games g WHERE {w} GROUP BY 1, user_color HAVING games >= 1 ORDER BY games DESC LIMIT 200""",
        a,
    )
    # First user error inside the first 15 moves, per opening.
    errs = db.rows(
        f"""SELECT COALESCE(g.opening, g.eco, 'Unknown') AS opening, g.user_color, COUNT(*) AS early_errors,
               AVG(m.ply) AS avg_ply
            FROM moves m JOIN games g ON g.id = m.game_id
            WHERE {w} AND m.by_user = 1 AND m.loss >= ? AND m.ply < 30 GROUP BY 1, 2""",
        a + [MISTAKE],
    )
    e = {(r["opening"], r["user_color"]): r for r in errs}
    # Most common first two moves per opening, for the move tags.
    starts = db.rows(
        f"""SELECT COALESCE(opening, eco, 'Unknown') AS opening, user_color, substr(moves, 1, 9) AS m2, COUNT(*) AS n
            FROM games g WHERE {w} AND start_fen IS NULL GROUP BY 1, 2, 3 ORDER BY n DESC""",
        a,
    )
    first: dict[tuple[str, str], str] = {}
    for s in starts:
        first.setdefault((s["opening"], s["user_color"]), s["m2"])
    for r in rows:
        m2 = first.get((r["opening"], r["user_color"]))
        r["tags"] = move_tags(r["user_color"], list(uci_to_san(tuple(m2.split())))) if m2 else []
    for r in rows:
        x = e.get((r["opening"], r["user_color"]))
        r["early_errors"] = x["early_errors"] if x else 0
        r["avg_error_move"] = (x["avg_ply"] // 2 + 1) if x else None
    return rows


def repeated_mistakes(
    color: str | None = None, tc: str | None = None, days: int | None = None, platform: str | None = None,
    max_ply: int | None = None, min_missed: int = 1, limit: int = 100,
) -> list[dict]:
    """Positions you keep reaching and keep getting wrong."""
    w, a = where(color, tc, days, platform)
    extra = ""
    if max_ply:
        extra = " AND m.ply < ?"
        a = a + [max_ply]
    rows = db.rows(
        f"""SELECT m.epd, COUNT(*) AS reached, SUM(m.loss >= ?) AS missed, MIN(m.ply) AS ply,
               AVG(CASE WHEN m.loss >= ? THEN m.loss END) AS avg_loss,
               SUM(CASE WHEN m.loss >= ? THEN m.pawn_found END) AS pattern_misses,
               MAX(g.played_at) AS last_seen,
               GROUP_CONCAT(CASE WHEN m.loss >= ? THEN m.san END, '|') AS bad_moves,
               GROUP_CONCAT(CASE WHEN m.loss >= ? THEN g.id END, '|') AS game_ids
            FROM moves m JOIN games g ON g.id = m.game_id
            WHERE {w} AND m.by_user = 1 AND m.class IS NOT NULL {extra}
            GROUP BY m.epd HAVING missed >= ?
            ORDER BY missed DESC, reached DESC, avg_loss DESC LIMIT ?""",
        [MISTAKE] * 5 + a + [min_missed, limit],
    )
    out = []
    for r in rows:
        info = position_info(r["epd"]) or {}
        played: dict[str, int] = {}
        for s in (r.pop("bad_moves") or "").split("|"):
            if s:
                played[s] = played.get(s, 0) + 1
        r["played"] = [{"san": s, "count": n} for s, n in sorted(played.items(), key=lambda x: -x[1])]
        r["game_ids"] = list(dict.fromkeys((r["game_ids"] or "").split("|")))[:5]
        r["fen"] = fen_of(r["epd"])
        r["move_no"] = r["ply"] // 2 + 1
        r["side"] = "w" if " w " in r["fen"] else "b"
        r["best_san"] = info.get("sf_best_san")
        r["best"] = info.get("sf_best")
        r["pawn_top"] = info.get("pawn_top", [])
        r["drill"] = db.one("SELECT id, box, due_at FROM drills WHERE epd = ?", (r["epd"],))
        out.append(r)
    return out
