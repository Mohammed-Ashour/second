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
import shutil
import threading
import time
import traceback
from pathlib import Path

import chess
import chess.engine

from coach import db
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


def move_accuracy(loss: float) -> float:
    """Lichess's per-move accuracy from the win-percentage drop."""
    return max(0.0, min(100.0, 103.1668 * math.exp(-0.04354 * loss * 100) - 3.1669))


def epd(board: chess.Board) -> str:
    return board.epd()


def stockfish_path() -> str | None:
    p = db.setting("stockfish_path").strip()
    if p and Path(p).exists():
        return p
    local = db.ROOT / "bin" / "stockfish"
    if local.exists():
        return str(local)
    return shutil.which("stockfish")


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
    def __init__(self, pawn: PawnEngine):
        self.pawn = pawn
        self.engine: chess.engine.SimpleEngine | None = None

    def _engine(self) -> chess.engine.SimpleEngine:
        if self.engine is None:
            path = stockfish_path()
            if not path:
                raise RuntimeError("Stockfish not found. Run scripts/setup_stockfish.sh or set its path in Settings.")
            self.engine = chess.engine.SimpleEngine.popen_uci(path)
            self.engine.configure({"Threads": int(db.setting("sf_threads") or 1), "Hash": int(db.setting("sf_hash_mb") or 32)})
        return self.engine

    def close(self):
        if self.engine:
            try:
                self.engine.quit()
            except Exception:  # noqa: BLE001
                pass
            self.engine = None

    def eval_positions(self, boards: list[chess.Board], depth: int):
        """Stockfish-evaluate positions missing from the cache (at >= depth)."""
        c = db.connect()
        for b in boards:
            key = epd(b)
            row = c.execute("SELECT sf_depth FROM positions WHERE epd = ?", (key,)).fetchone()
            if row and row["sf_depth"] and row["sf_depth"] >= depth:
                continue
            info = self._engine().analyse(b, chess.engine.Limit(depth=depth, time=5.0))
            score = info["score"].white()
            pv = info.get("pv") or []
            c.execute(
                """INSERT INTO positions(epd, sf_cp, sf_mate, sf_best, sf_pv, sf_depth) VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(epd) DO UPDATE SET sf_cp=excluded.sf_cp, sf_mate=excluded.sf_mate,
                   sf_best=excluded.sf_best, sf_pv=excluded.sf_pv, sf_depth=excluded.sf_depth""",
                (
                    key,
                    score.score(),
                    score.mate(),
                    pv[0].uci() if pv else None,
                    " ".join(m.uci() for m in pv[:12]),
                    depth,
                ),
            )
            c.commit()  # never hold the write lock while Stockfish thinks

    def pawn_positions(self, boards: list[chess.Board]):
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

    def analyse_game(self, game_id: str):
        c = db.connect()
        g = db.one("SELECT * FROM games WHERE id = ?", (game_id,))
        depth = int(db.setting("sf_depth") or 14)
        max_ply = int(db.setting("analysis_max_ply") or 0)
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
        self._make_drills(g, before, rows, cache)
        for (_gid, ply, key, _u, _san, by_user, wpb, _wpa, _loss, cls, _pf, _motif), b in zip(rows, before):
            if by_user and cls == "blunder" and wpb >= CONVERT_MIN_WP:
                record_conversion(g, ply, b.fen(), key, wpb)
        c.commit()

    def _make_drills(self, g, before, rows, cache):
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
                       game_id = COALESCE(drills.game_id, excluded.game_id), motif = excluded.motif""",
                (key, b.fen(), u, best, loss, ply, "pattern" if pawn_found else "calculation", gid, missed, now, now, motif),
            )


def record_conversion(g: dict, ply: int, fen: str, key: str, wpb: float):
    """A position where you were clearly winning and then blundered: practise converting it."""
    db.connect().execute(
        """INSERT INTO conversions(epd, fen, side, game_id, ply, wp) VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT(epd) DO NOTHING""",
        (key, fen, g["user_color"], g["id"], ply, wpb),
    )


CONVERT_MIN_WP = 0.75


def backfill_motifs() -> int:
    """Label mistakes analysed before motifs existed, and collect won-then-lost positions. Cheap: no engine."""
    c = db.connect()
    todo = db.rows(
        """SELECT m.game_id, m.ply, m.epd, m.uci, m.class, m.wp_before, g.user_color FROM moves m JOIN games g ON g.id = m.game_id
           WHERE m.by_user = 1 AND m.class IN ('mistake', 'blunder') AND m.motif IS NULL"""
    )
    for r in todo:
        b = chess.Board(r["epd"] + " 0 1")
        after = b.copy(stack=False)
        after.push(chess.Move.from_uci(r["uci"]))
        before_row = db.one("SELECT * FROM positions WHERE epd = ?", (r["epd"],))
        after_row = db.one("SELECT * FROM positions WHERE epd = ?", (after.epd(),))
        motif = classify_error(b, r["uci"], before_row, after_row)
        c.execute("UPDATE moves SET motif = ? WHERE game_id = ? AND ply = ?", (motif, r["game_id"], r["ply"]))
        c.execute("UPDATE drills SET motif = ? WHERE epd = ? AND source = 'game'", (motif, r["epd"]))
        if r["class"] == "blunder" and r["wp_before"] >= CONVERT_MIN_WP:
            record_conversion({"user_color": r["user_color"], "id": r["game_id"]}, r["ply"], b.fen(), r["epd"], r["wp_before"])
    c.commit()
    return len(todo)


class Service:
    """Owns the analysis workers and the periodic sync loop."""

    def __init__(self):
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

    def start(self):
        db.init()
        c = db.connect()
        c.execute("UPDATE games SET analysed = 0 WHERE analysed = 2")
        c.commit()
        threading.Thread(target=backfill_motifs, daemon=True, name="motifs").start()
        n = int(db.setting("workers") or 1)
        for i in range(n):
            t = threading.Thread(target=self._work, args=(i,), daemon=True, name=f"analyser-{i}")
            t.start()
            self.workers.append(t)
        threading.Thread(target=self._sync_loop, daemon=True, name="sync").start()

    def shutdown(self):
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

    def _work(self, i: int):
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

    def kick(self):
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

    def _run_sync(self):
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

    def _sync_loop(self):
        while not self.stop.wait(60):
            hours = float(db.setting("auto_sync_hours") or 0)
            if hours <= 0:
                continue
            due = db.one(
                "SELECT COUNT(*) AS n FROM accounts WHERE last_sync_at IS NULL OR last_sync_at < ?",
                (int(time.time() - hours * 3600),),
            )["n"]
            if due:
                self.sync()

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
