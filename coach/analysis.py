"""Background services: game analysis (Stockfish + Pawn) and periodic account sync.

Each analysed move gets:
- wp_before / wp_after: the mover's win probability (Lichess curve) before and after the move,
- loss and a class (best / good / inaccuracy / mistake / blunder),
- pawn_found: whether Pawn's one-glance move equals Stockfish's best move. If you missed a move
  that a 1M-parameter model finds without calculating, it's a *pattern* miss; otherwise it's a
  *calculation* miss.
"""

from __future__ import annotations

import json
import math
import threading
import time
import traceback
from collections import OrderedDict
from collections.abc import Iterable

import chess
import chess.engine

from coach import db, paths
from coach.motifs import classify_error
from coach.pawn_engine import PawnEngine

INACCURACY, MISTAKE, BLUNDER = 0.05, 0.10, 0.15  # win-probability drops (Lichess thresholds)
DRILL_MIN_LOSS = MISTAKE


def classify(loss: float, is_best: bool) -> str:
    if is_best:
        return "best"
    if loss >= BLUNDER:
        return "blunder"
    if loss >= MISTAKE:
        return "mistake"
    if loss >= INACCURACY:
        return "inaccuracy"
    return "good"


def cp_to_wp(cp: float) -> float:
    return 1.0 / (1.0 + math.exp(-0.00368208 * cp))


def centipawns(score: chess.engine.Score) -> int:
    value = score.score()
    if value is None:
        raise ValueError("Mate scores have no centipawn value")
    return value


def win_probability(score: chess.engine.PovScore, color: chess.Color) -> float:
    relative = score.pov(color)
    mate = relative.mate()
    return float(mate > 0) if mate is not None else cp_to_wp(centipawns(relative))


def move_accuracy(loss: float) -> float:
    """Lichess's per-move accuracy from the win-percentage drop."""
    return max(0.0, min(100.0, 103.1668 * math.exp(-0.04354 * loss * 100) - 3.1669))


def epd(board: chess.Board) -> str:
    return board.epd()


def reconcile_drills(epds: Iterable[str]) -> None:
    """Reconcile game drills for these positions with the current moves (no commit; the caller commits).

    For each source='game' drill: refresh times_seen (and game_id when it no longer qualifies) from the moves
    that still qualify (by_user with loss >= DRILL_MIN_LOSS). When none qualify any more, delete drills with no
    learning history and no references, otherwise suspend them so the history is kept. Drills a saved position
    references (by id or by position) are never retired, and line/saved drills are never touched.
    """
    unique = list(dict.fromkeys(epds))
    if not unique:
        return
    c = db.connect()
    for start in range(0, len(unique), 500):
        chunk = unique[start : start + 500]
        marks = ",".join("?" * len(chunk))
        drills = c.execute(
            f"SELECT id, epd, fen, game_id, reps, lapses, times_seen, suspended FROM drills WHERE source = 'game' AND epd IN ({marks})", chunk
        ).fetchall()
        if not drills:
            continue
        ids = [d["id"] for d in drills]
        id_marks = ",".join("?" * len(ids))
        counts = {
            r["epd"]: r["n"]
            for r in c.execute(
                f"SELECT epd, COUNT(*) AS n FROM moves WHERE by_user = 1 AND loss >= ? AND epd IN ({marks}) GROUP BY epd",
                [DRILL_MIN_LOSS, *chunk],
            )
        }
        saved_ids = {
            r["drill_id"]
            for r in c.execute(f"SELECT drill_id FROM saved WHERE drill_id IN ({id_marks})", ids)
            if r["drill_id"] is not None
        }
        saved_epds = {r["epd"] for r in c.execute(f"SELECT epd FROM saved WHERE epd IN ({marks})", chunk)}
        event_refs = {
            r["ref"]
            for r in c.execute(f"SELECT DISTINCT ref FROM events WHERE kind = 'puzzle' AND ref IN ({id_marks})", ids)
            if r["ref"] is not None
        }
        qualifying: dict[str, dict[str, int]] = {}  # epd -> {game_id: ply of the position in that game}
        latest: dict[str, tuple[str, int]] = {}
        for r in c.execute(
            f"""SELECT m.epd, m.game_id, m.ply FROM moves m JOIN games g ON g.id = m.game_id
                WHERE m.by_user = 1 AND m.loss >= ? AND m.epd IN ({marks})
                ORDER BY g.played_at DESC, m.game_id DESC, m.ply""",
            [DRILL_MIN_LOSS, *chunk],
        ):
            qualifying.setdefault(r["epd"], {}).setdefault(r["game_id"], r["ply"])
            latest.setdefault(r["epd"], (r["game_id"], r["ply"]))
        for d in drills:
            count = counts.get(d["epd"], 0)
            if count > 0:
                games_here = qualifying.get(d["epd"], {})
                if d["game_id"] in games_here:
                    gid, ply = d["game_id"], games_here[d["game_id"]]
                else:
                    gid, ply = latest[d["epd"]]
                start_fen = c.execute("SELECT start_fen FROM games WHERE id = ?", (gid,)).fetchone()[0]
                start_board = chess.Board(start_fen or chess.STARTING_FEN)
                fullmove = start_board.fullmove_number + (ply + int(start_board.turn == chess.BLACK)) // 2
                fen_parts = d["fen"].split()
                fen_parts[5] = str(fullmove)
                source_fen = " ".join(fen_parts)
                # times_seen = 0 on a suspended drill means reconcile retired it (not the user): bring it back
                revive = d["suspended"] and d["times_seen"] == 0
                c.execute(
                    """UPDATE drills SET times_seen = ?, game_id = ?, ply = ?, fen = ?,
                           suspended = CASE WHEN ? THEN 0 ELSE suspended END WHERE id = ?""",
                    (count, gid, ply, source_fen, int(revive), d["id"]),
                )
            elif d["id"] in saved_ids or d["epd"] in saved_epds:
                continue  # a saved position keeps its drill, however the analysis moved
            elif d["reps"] == 0 and d["lapses"] == 0 and d["id"] not in event_refs:
                c.execute("DELETE FROM drills WHERE id = ?", (d["id"],))
            else:
                c.execute("UPDATE drills SET suspended = 1, times_seen = 0 WHERE id = ?", (d["id"],))


def stockfish_path() -> str | None:
    return paths.find_stockfish(db.setting("stockfish_path"))


def wp_white_from_row(row: dict) -> float:
    if row["sf_mate"] is not None:
        return 1.0 if row["sf_mate"] > 0 else 0.0
    return cp_to_wp(row["sf_cp"] or 0)


def terminal_wp_white(board: chess.Board) -> float | None:
    if board.is_checkmate():
        return 0.0 if board.turn == chess.WHITE else 1.0
    if board.is_stalemate() or board.is_insufficient_material():
        return 0.5
    return None


class Analyser:
    def __init__(self, pawn: PawnEngine) -> None:
        self.pawn = pawn
        self.engine: chess.engine.SimpleEngine | None = None
        self._retry_after: OrderedDict[tuple[str, int, float], float] = OrderedDict()

    def _engine(self) -> chess.engine.SimpleEngine:
        if self.engine is None:
            path = stockfish_path()
            if not path:
                raise RuntimeError("Stockfish not found. Run `second setup stockfish` or set its path in Settings.")
            self.engine = chess.engine.SimpleEngine.popen_uci(path)
            self.engine.configure({"Threads": db.setting_int("sf_threads"), "Hash": db.setting_int("sf_hash_mb")})
        return self.engine

    def close(self) -> None:
        if self.engine:
            try:
                self.engine.quit()
            except Exception:  # noqa: BLE001
                pass
            self.engine = None

    def eval_positions(self, boards: list[chess.Board], depth: int, *, seconds: float = 5.0) -> None:
        """Retry shallow results once immediately, then at most once per minute."""
        c = db.connect()
        for b in boards:
            key = epd(b)
            row = c.execute("SELECT sf_depth FROM positions WHERE epd = ?", (key,)).fetchone()
            request = (key, depth, seconds)
            if row and row["sf_depth"] and row["sf_depth"] >= depth:
                self._retry_after.pop(request, None)
                continue
            if row and row["sf_depth"] is not None and time.monotonic() < self._retry_after.get(request, 0):
                continue
            info = self._engine().analyse(b, chess.engine.Limit(depth=depth, time=seconds))
            score = info["score"].white()
            pv = info.get("pv") or []
            c.execute(
                """INSERT INTO positions(epd, sf_cp, sf_mate, sf_best, sf_pv, sf_depth) VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(epd) DO UPDATE SET sf_cp=excluded.sf_cp, sf_mate=excluded.sf_mate,
                   sf_best=excluded.sf_best, sf_pv=excluded.sf_pv, sf_depth=excluded.sf_depth
                   WHERE positions.sf_depth IS NULL OR positions.sf_depth < excluded.sf_depth""",
                (
                    key,
                    score.score(),
                    score.mate(),
                    pv[0].uci() if pv else None,
                    " ".join(m.uci() for m in pv[:12]),
                    info.get("depth", 0),
                ),
            )
            c.commit()  # never hold the write lock while Stockfish thinks
            previous = self._retry_after.pop(request, None)
            if info.get("depth", 0) < depth:
                self._retry_after[request] = 0 if previous is None else time.monotonic() + 60
                if len(self._retry_after) > 256:
                    self._retry_after.popitem(last=False)

    def pawn_positions(self, boards: list[chess.Board]) -> None:
        c = db.connect()
        todo = [
            b
            for b in boards
            if not (r := c.execute("SELECT pawn_best FROM positions WHERE epd = ?", (epd(b),)).fetchone())
            or r["pawn_best"] is None
        ]
        for b, (cands, v) in zip(todo, self.pawn.analyse(todo, top=3)):
            if not cands:
                continue
            c.execute(
                "UPDATE positions SET pawn_best = ?, pawn_top = ?, pawn_wp = ? WHERE epd = ?",
                (
                    cands[0].move.uci(),
                    json.dumps([[x.move.uci(), round(x.prob, 4)] for x in cands]),
                    v if b.turn == chess.WHITE else 1 - v,
                    epd(b),
                ),
            )

    def analyse_game(self, game_id: str) -> None:
        c = db.connect()
        g = db.one("SELECT * FROM games WHERE id = ?", (game_id,))
        if g is None:
            return
        depth = db.setting_int("sf_depth")
        max_ply = db.setting_int("analysis_max_ply")
        board = chess.Board(g["start_fen"] or chess.STARTING_FEN)
        ucis = g["moves"].split()
        if max_ply:
            ucis = ucis[:max_ply]
        before, sans = [], []
        for u in ucis:
            m = chess.Move.from_uci(u)
            before.append(board.copy(stack=False))
            sans.append(board.san(m))
            board.push(m)
        positions = before + [board.copy(stack=False)]
        live = [b for b in positions if terminal_wp_white(b) is None]
        self.eval_positions(live, depth)
        user_white = g["user_color"] == "w"
        self.pawn_positions([b for b in before if b.turn == user_white])
        c.commit()

        cache = {
            r["epd"]: r
            for r in db.rows(
                f"SELECT * FROM positions WHERE epd IN ({','.join('?' * len(positions))})", [epd(b) for b in positions]
            )
        }

        def wpw(b: chess.Board) -> float:
            t = terminal_wp_white(b)
            return t if t is not None else wp_white_from_row(cache[epd(b)])

        rows, accs = [], []
        counts = {"inaccuracy": 0, "mistake": 0, "blunder": 0}
        for i, (b, u, san) in enumerate(zip(before, ucis, sans)):
            white = b.turn == chess.WHITE
            by_user = white == user_white
            pos = cache[epd(b)]
            a, z = wpw(b), wpw(positions[i + 1])
            wpb, wpa = (a, z) if white else (1 - a, 1 - z)
            is_best = pos["sf_best"] == u
            loss = 0.0 if is_best else max(0.0, wpb - wpa)
            cls = classify(loss, is_best)
            pawn_found = None
            if by_user:
                accs.append(move_accuracy(loss))
                if cls in counts:
                    counts[cls] += 1
                if pos["pawn_best"]:
                    pawn_found = int(pos["pawn_best"] == pos["sf_best"])
            motif = None
            if by_user and cls in ("mistake", "blunder"):
                motif = classify_error(b, u, pos, cache.get(epd(positions[i + 1])))
            rows.append((game_id, i, epd(b), u, san, int(by_user), wpb, wpa, loss, cls, pawn_found, motif))

        old_epds = {
            r["epd"]
            for r in c.execute(
                "SELECT DISTINCT epd FROM moves WHERE game_id = ? AND by_user = 1 AND loss >= ?",
                (game_id, DRILL_MIN_LOSS),
            )
        }
        c.execute("DELETE FROM moves WHERE game_id = ?", (game_id,))
        c.executemany(
            """INSERT INTO moves(game_id, ply, epd, uci, san, by_user, wp_before, wp_after, loss, class, pawn_found, motif)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            rows,
        )
        acc = sum(accs) / len(accs) if accs else None
        c.execute(
            "UPDATE games SET analysed = 1, accuracy = ?, n_inaccuracy = ?, n_mistake = ?, n_blunder = ? WHERE id = ?",
            (acc, counts["inaccuracy"], counts["mistake"], counts["blunder"], game_id),
        )
        self._make_drills(before, rows, cache)
        new_epds = {row[2] for row in rows if row[5] and row[8] >= DRILL_MIN_LOSS}
        reconcile_drills(old_epds | new_epds)
        c.commit()

    def _make_drills(self, before: list[chess.Board], rows: list[tuple], cache: dict[str, dict]) -> None:
        c = db.connect()
        now = int(time.time())
        for (gid, ply, key, u, san, by_user, wpb, wpa, loss, cls, pawn_found, motif), b in zip(rows, before):
            if not by_user or loss < DRILL_MIN_LOSS or wpb < 0.25:
                continue
            best = cache[key]["sf_best"]
            if not best:
                continue
            missed = c.execute(
                "SELECT COUNT(*) FROM moves WHERE epd = ? AND by_user = 1 AND loss >= ?", (key, DRILL_MIN_LOSS)
            ).fetchone()[0]
            c.execute(
                """INSERT INTO drills(epd, fen, played, best, loss, ply, kind, game_id, times_seen, box, due_at, created_at, motif)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                   ON CONFLICT(epd) DO UPDATE SET times_seen = excluded.times_seen,
                       loss = MAX(drills.loss, excluded.loss), best = excluded.best,
                       played = CASE WHEN drills.source = 'line' THEN excluded.played ELSE drills.played END,
                       game_id = COALESCE(drills.game_id, excluded.game_id),
                       ply = CASE WHEN drills.game_id IS NULL THEN excluded.ply ELSE drills.ply END,
                       motif = excluded.motif""",
                (key, b.fen(), u, best, loss, ply, "pattern" if pawn_found else "calculation", gid, missed, now, now, motif),
            )


MOTIF_VERSION = "2"  # bump when the rules in motifs.py change: every label is worked out again


def backfill_motifs() -> int:
    """Label mistakes analysed before motifs existed, or under older rules. Cheap: no engine."""
    c = db.connect()
    if db.setting("motif_version") != MOTIF_VERSION:
        c.execute("UPDATE moves SET motif = NULL WHERE by_user = 1 AND class IN ('mistake', 'blunder')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('motif_version', ?)", (MOTIF_VERSION,))
        c.commit()
    todo = db.rows(
        """SELECT m.game_id, m.ply, m.epd, m.uci, m.class, m.wp_before, g.user_color, g.start_fen
           FROM moves m JOIN games g ON g.id = m.game_id
           WHERE m.by_user = 1 AND m.class IN ('mistake', 'blunder') AND m.motif IS NULL"""
    )
    for r in todo:
        b = chess.Board(r["epd"] + " 0 1")
        after = b.copy(stack=False)
        after.push(chess.Move.from_uci(r["uci"]))
        before_row = db.one("SELECT * FROM positions WHERE epd = ?", (r["epd"],))
        after_row = db.one("SELECT * FROM positions WHERE epd = ?", (after.epd(),))
        ply = r["ply"]
        if r["start_fen"]:  # a game from a set-up position: count from its move number
            s = chess.Board(r["start_fen"])
            ply += (s.fullmove_number - 1) * 2 + (s.turn == chess.BLACK)
        motif = classify_error(b, r["uci"], before_row, after_row, ply=ply)
        c.execute("UPDATE moves SET motif = ? WHERE game_id = ? AND ply = ?", (motif, r["game_id"], r["ply"]))
        c.execute("UPDATE drills SET motif = ? WHERE epd = ? AND source = 'game'", (motif, r["epd"]))
    c.commit()
    return len(todo)


class Service:
    """Owns the analysis workers and the periodic sync loop."""

    def __init__(self) -> None:
        self.pawn = PawnEngine()
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.workers: list[threading.Thread] = []
        self.sync_lock = threading.Lock()
        self.sync_message = ""
        self.sync_running = False
        self.sync_queue: list[tuple[int, int | None, bool]] = []
        self.last_error = ""
        self.current: dict[str, str] = {}

    def start(self) -> None:
        db.init()
        c = db.connect()
        c.execute("UPDATE games SET analysed = 0 WHERE analysed = 2")
        c.commit()
        threading.Thread(target=backfill_motifs, daemon=True, name="motifs").start()
        n = db.setting_int("workers")
        for i in range(n):
            t = threading.Thread(target=self._work, args=(i,), daemon=True, name=f"analyser-{i}")
            t.start()
            self.workers.append(t)
        threading.Thread(target=self._sync_loop, daemon=True, name="sync").start()

    def shutdown(self) -> None:
        self.stop.set()
        self.wake.set()

    # -------------------------------------------------------------- analysis
    def _claim(self) -> str | None:
        c = db.connect()
        r = c.execute(
            """UPDATE games SET analysed = 2 WHERE id = (
                   SELECT id FROM games WHERE analysed = 0 ORDER BY played_at DESC LIMIT 1)
               RETURNING id"""
        ).fetchone()
        c.commit()
        return r[0] if r else None

    def _work(self, i: int) -> None:
        an = Analyser(self.pawn)
        while not self.stop.is_set():
            try:
                gid = self._claim()
            except Exception:  # noqa: BLE001 - db busy; retry
                time.sleep(1)
                continue
            if not gid:
                an.close()
                self.wake.wait(10)
                self.wake.clear()
                continue
            self.current[str(i)] = gid
            try:
                an.analyse_game(gid)
            except Exception as e:  # noqa: BLE001
                self.last_error = f"{gid}: {e}"
                traceback.print_exc()
                an.close()
                c = db.connect()
                c.rollback()
                c.execute("UPDATE games SET analysed = -1 WHERE id = ?", (gid,))
                c.commit()
                if "Stockfish not found" in str(e):
                    c.execute("UPDATE games SET analysed = 0 WHERE analysed = -1")
                    c.commit()
                    self.wake.wait(30)
            finally:
                self.current.pop(str(i), None)
        an.close()

    def kick(self) -> None:
        self.wake.set()

    # -------------------------------------------------------------- sync
    def sync(self, account_ids: list[int] | None = None, max_games: int | None = None, backfill: bool = False) -> bool:
        """Queue imports. Returns False only if every requested account is already queued."""
        ids = account_ids or [a["id"] for a in db.rows("SELECT id FROM accounts")]
        with self.sync_lock:
            queued = {j[0] for j in self.sync_queue}
            new = [(i, max_games, backfill) for i in ids if i not in queued]
            self.sync_queue.extend(new)
            if not self.sync_running and self.sync_queue:
                self.sync_running = True
                threading.Thread(target=self._run_sync, daemon=True, name="sync-now").start()
        return bool(new)

    def _run_sync(self) -> None:
        from coach.importers import platform_name, sync_account

        total = 0
        while True:
            with self.sync_lock:
                if not self.sync_queue:
                    self.sync_running = False
                    self.sync_message = f"Imported {total} new games"
                    return
                aid, max_games, backfill = self.sync_queue.pop(0)
            acc = db.one("SELECT * FROM accounts WHERE id = ?", (aid,))
            if not acc:
                continue
            self.sync_message = f"Importing {platform_name(acc['platform'])} / {acc['username']}..."
            try:
                total += sync_account(aid, max_games, lambda s: setattr(self, "sync_message", s), backfill)
            except Exception as e:  # noqa: BLE001
                self.last_error = f"Sync {acc['username']}: {e}"
            self.kick()

    def _sync_loop(self) -> None:
        while not self.stop.wait(60):
            try:
                hours = db.setting_float("auto_sync_hours")
                if hours <= 0:
                    continue
                due = db.required(
                    "SELECT COUNT(*) AS n FROM accounts WHERE last_sync_at IS NULL OR last_sync_at < ?",
                    (int(time.time() - hours * 3600),),
                )["n"]
                if due:
                    self.sync()
            except Exception as e:  # noqa: BLE001 - one bad iteration must not kill the loop
                self.last_error = f"Auto-sync: {e}"
                traceback.print_exc()

    def status(self) -> dict:
        counts = {r["analysed"]: r["n"] for r in db.rows("SELECT analysed, COUNT(*) AS n FROM games GROUP BY analysed")}
        return {
            "games": sum(counts.values()),
            "analysed": counts.get(1, 0),
            "pending": counts.get(0, 0) + counts.get(2, 0),
            "failed": counts.get(-1, 0),
            "working_on": list(self.current.values()),
            "sync_running": self.sync_running,
            "sync_message": self.sync_message,
            "last_error": self.last_error,
            "stockfish": stockfish_path(),
        }
