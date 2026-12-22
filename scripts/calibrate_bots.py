"""Measure how strong the bots in coach/data/bots.json really play.

Each bot (coach.bots.choose_move on its own Stockfish) plays games against fixed anchors:

- Stockfish with UCI_LimitStrength at UCI_Elo 1320, 1500, 1700, 1900, 2100, 2300, 2500, 2700, 2900 and 3100 (about
  100 ms a move; UCI_Elo stops at 3190), the levels within ~450 of the bot's label (at least the two nearest);
- below 1500, Pawn's "beginner" and "casual" levels too (they are fitted like the bots, through games against
  Stockfish 1320), because Stockfish can't play weaker than 1320;
- the neighbouring bots in the file.

Games alternate colours and start from the standard position (where the bots' books apply) or from a few balanced
positions after mainstream openings. A fast adjudicator (Stockfish, depth 8) ends a game when one side is ahead by more
than 6 pawns for 8 plies in a row; standard draw rules apply and a game still going at move 150 is a draw.

All results are fitted at once with a Bradley-Terry (logistic Elo) model, the Stockfish levels held at their UCI_Elo
values. UCI_Elo is itself calibrated by Stockfish at longer time controls against CCRL-rated engines, so the absolute
numbers are approximate; the ordering and spacing of the bots is what this measures well.

Results are appended to <out>/games.jsonl as games finish, keyed by each player's settings, so a run can be stopped
and resumed, and after changing one bot's `play` numbers only that bot's games are played again. The fit is written
to <out>/summary.json.

    uv run python scripts/calibrate_bots.py                 # play what's missing, then fit and report
    uv run python scripts/calibrate_bots.py --bots private  # only Private's pairings
    uv run python scripts/calibrate_bots.py --fit-only      # report from the games played so far

Not used by the app.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import multiprocessing
import os
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import chess
import chess.engine
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from coach import bots  # noqa: E402
from coach.pawn_engine import LEVELS, PawnEngine  # noqa: E402

STOCKFISH = Path.home() / ".local/share/second/bin/stockfish"
OUT = Path("/tmp/second-bot-calibration")
ANCHORS = (1320, 1500, 1700, 1900, 2100, 2300, 2500, 2700, 2900, 3100)
PAWN_LEVELS = ("beginner", "casual")
ANCHOR_WINDOW = 450  # Stockfish levels this close to a bot's label are its anchors
RESIGN_CP = 600
RESIGN_PLIES = 8
MAX_MOVES = 150
ADJUDICATOR_DEPTH = 8

# Balanced starting points: (name, moves from the standard position). The start position is listed twice so that
# about one game in eight uses the bots' opening books from move one.
OPENINGS: tuple[tuple[str, str], ...] = (
    ("Start", ""),
    ("Ruy Lopez", "e4 e5 Nf3 Nc6 Bb5 a6"),
    ("Italian", "e4 e5 Nf3 Nc6 Bc4 Bc5"),
    ("Sicilian Open", "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6"),
    ("French", "e4 e6 d4 d5 Nc3 Nf6"),
    ("Caro-Kann Advance", "e4 c6 d4 d5 e5 Bf5"),
    ("Queen's Gambit Declined", "d4 d5 c4 e6 Nc3 Nf6"),
    ("Slav", "d4 d5 c4 c6 Nf3 Nf6"),
    ("Start", ""),
    ("King's Indian", "d4 Nf6 c4 g6 Nc3 Bg7 e4 d6"),
    ("Nimzo-Indian", "d4 Nf6 c4 e6 Nc3 Bb4"),
    ("English", "c4 e5 Nc3 Nf6 g3 d5"),
    ("Reti", "Nf3 d5 g3 Nf6 Bg2 e6"),
    ("Petrov", "e4 e5 Nf3 Nf6 Nxe5 d6"),
    ("London", "d4 Nf6 Bf4 d5 e3 c5"),
    ("Scandinavian", "e4 d5 exd5 Qxd5 Nc3 Qa5"),
)


# ------------------------------------------------------------------------------ players and schedule


@dataclass(frozen=True)
class Pairing:
    a: str  # player specs: "bot:<id>", "sf:<elo>" or "pawn:<level>"
    b: str
    games: int


def signature(spec: str, roster: dict[str, dict], movetime: float) -> str:
    """What a player's results depend on: a bot's play numbers, a Stockfish level and time, a Pawn level."""
    kind, name = spec.split(":", 1)
    if kind == "bot":
        raw = json.dumps(roster[name]["play"], sort_keys=True) + json.dumps(roster[name]["book"])
        return hashlib.sha1(raw.encode()).hexdigest()[:10]
    if kind == "sf":
        return f"elo{name}-{movetime:g}s"
    return f"{name}-{LEVELS[name]}"


def schedule(roster: dict[str, dict], only: set[str] | None, games: int, bot_games: int) -> list[Pairing]:
    ids = list(roster)
    out: list[Pairing] = []
    uses_pawn = False
    for i, bot_id in enumerate(ids):
        if only and bot_id not in only:
            continue
        r = roster[bot_id]["rating"]
        nearest = sorted(ANCHORS, key=lambda e: abs(e - r))[:2]
        near = sorted({e for e in ANCHORS if abs(e - r) <= ANCHOR_WINDOW} | set(nearest))
        out += [Pairing(f"bot:{bot_id}", f"sf:{e}", games) for e in near]
        if r < 1500:
            uses_pawn = True
            out += [Pairing(f"bot:{bot_id}", f"pawn:{lvl}", games) for lvl in PAWN_LEVELS]
        if i + 1 < len(ids):
            out.append(Pairing(f"bot:{bot_id}", f"bot:{ids[i + 1]}", bot_games))
        if i > 0 and only and ids[i - 1] not in only:
            out.append(Pairing(f"bot:{ids[i - 1]}", f"bot:{bot_id}", bot_games))
    if uses_pawn:
        out += [Pairing(f"pawn:{lvl}", f"sf:{ANCHORS[0]}", games) for lvl in PAWN_LEVELS]
        out.append(Pairing(f"pawn:{PAWN_LEVELS[0]}", f"pawn:{PAWN_LEVELS[1]}", bot_games))
    return out


def game_key(p: Pairing, index: int, sigs: dict[str, str]) -> str:
    return f"{p.a}={sigs[p.a]}|{p.b}={sigs[p.b]}|{index}"


# ------------------------------------------------------------------------------ playing (in worker processes)


@dataclass(frozen=True)
class Task:
    key: str
    a: str
    b: str
    index: int
    sig_a: str
    sig_b: str
    roster: dict[str, dict]
    stockfish: str
    movetime: float


class Worker:
    def __init__(self, stockfish: str) -> None:
        self.stockfish = stockfish
        self.engines: dict[str, chess.engine.SimpleEngine] = {}
        self.anchor_elo: int | None = None
        self.pawn: PawnEngine | None = None

    def engine(self, role: str) -> chess.engine.SimpleEngine:
        if role not in self.engines:
            e = chess.engine.SimpleEngine.popen_uci(self.stockfish)
            e.configure({"Threads": 1, "Hash": 16})
            self.engines[role] = e
        return self.engines[role]

    def anchor(self, elo: int) -> chess.engine.SimpleEngine:
        e = self.engine("anchor")
        if self.anchor_elo != elo:
            e.configure({"UCI_LimitStrength": True, "UCI_Elo": elo})
            self.anchor_elo = elo
        return e

    def move(self, spec: str, role: str, board: chess.Board, task: Task, rng: random.Random) -> chess.Move:
        kind, name = spec.split(":", 1)
        if kind == "bot":
            return bots.choose_move(board, task.roster[name], self.engine(role), rng)
        if kind == "sf":
            played = self.anchor(int(name)).play(board, chess.engine.Limit(time=task.movetime), game=task.key)
            if played.move is None:
                raise RuntimeError("Stockfish returned no move")
            return played.move
        if self.pawn is None:
            self.pawn = PawnEngine()
        return self.pawn.choose(board, name, np.random.default_rng(rng.getrandbits(32)))

    def play(self, task: Task) -> dict:
        started = time.monotonic()
        name, line = OPENINGS[(task.index // 2) % len(OPENINGS)]
        board = chess.Board()
        for san in line.split():
            board.push_san(san)
        a_white = task.index % 2 == 0
        white, black = (task.a, task.b) if a_white else (task.b, task.a)
        rng = random.Random(int(hashlib.sha1(task.key.encode()).hexdigest()[:12], 16))
        adjudicator = self.engine("adjudicator")
        streak = 0  # plies in a row beyond RESIGN_CP: positive for White, negative for Black
        result, reason = "1/2-1/2", "move limit"
        while True:
            outcome = board.outcome(claim_draw=True)
            if outcome is not None:
                result, reason = outcome.result(), outcome.termination.name.lower()
                break
            if board.fullmove_number > MAX_MOVES:
                break
            if board.move_stack:
                info = adjudicator.analyse(board, chess.engine.Limit(depth=ADJUDICATOR_DEPTH))
                cp = info["score"].white().score(mate_score=100_000) if "score" in info else 0
                cp = cp or 0
                streak = (max(streak, 0) + 1) if cp >= RESIGN_CP else (min(streak, 0) - 1) if cp <= -RESIGN_CP else 0
                if abs(streak) >= RESIGN_PLIES:
                    result, reason = ("1-0" if streak > 0 else "0-1"), "adjudicated"
                    break
            spec, role = (white, "white") if board.turn == chess.WHITE else (black, "black")
            board.push(self.move(spec, role, board, task, rng))
        score_white = {"1-0": 1.0, "0-1": 0.0}.get(result, 0.5)
        return {
            "key": task.key,
            "a": task.a,
            "b": task.b,
            "index": task.index,
            "sig_a": task.sig_a,
            "sig_b": task.sig_b,
            "white": white,
            "black": black,
            "opening": name,
            "result": result,
            "reason": reason,
            "score_a": score_white if a_white else 1.0 - score_white,
            "plies": len(board.move_stack),
            "seconds": round(time.monotonic() - started, 1),
            "moves": " ".join(m.uci() for m in board.move_stack),
        }


_worker: Worker | None = None


def run_task(task: Task) -> dict:
    global _worker
    if _worker is None:
        _worker = Worker(task.stockfish)
    return _worker.play(task)


# ------------------------------------------------------------------------------ fitting

K = math.log(10) / 400


def expected(ra: float, rb: float) -> float:
    return 1.0 / (1.0 + 10 ** ((rb - ra) / 400))


def fit(records: list[dict], prior_mean: float = 1200.0, prior_sd: float = 800.0) -> dict[str, tuple[float, float]]:
    """player -> (Elo, rough standard error). Stockfish levels are fixed at their UCI_Elo; everyone else is fitted by
    maximum likelihood (draws count half) with a very weak normal prior so a player who lost every game stays finite."""
    players = sorted({r["a"] for r in records} | {r["b"] for r in records})
    fixed = {p: float(p.split(":")[1]) for p in players if p.startswith("sf:")}
    free = [p for p in players if p not in fixed]
    idx = {p: i for i, p in enumerate(free)}
    x = np.full(len(free), prior_mean)
    hess = np.eye(len(free))
    for _ in range(100):
        grad = -(x - prior_mean) / prior_sd**2
        hess = np.eye(len(free)) / prior_sd**2
        for r in records:
            ra = x[idx[r["a"]]] if r["a"] in idx else fixed[r["a"]]
            rb = x[idx[r["b"]]] if r["b"] in idx else fixed[r["b"]]
            e = expected(ra, rb)
            g, h = K * (r["score_a"] - e), K * K * e * (1 - e)
            ia, ib = idx.get(r["a"]), idx.get(r["b"])
            if ia is not None:
                grad[ia] += g
                hess[ia, ia] += h
            if ib is not None:
                grad[ib] -= g
                hess[ib, ib] += h
            if ia is not None and ib is not None:
                hess[ia, ib] -= h
                hess[ib, ia] -= h
        step = np.linalg.solve(hess, grad)
        step = np.clip(step, -300, 300)
        x += step
        if np.abs(step).max() < 0.01:
            break
    errors = np.sqrt(np.diag(np.linalg.inv(hess)))
    out = {p: (e, 0.0) for p, e in fixed.items()}
    out.update({p: (float(x[i]), float(errors[i])) for p, i in idx.items()})
    return out


def performance(score: float, games: int, opponent: float) -> float:
    """The rating that would expect this score against this opponent (0% and 100% count as a quarter point off)."""
    s = min(max(score / games, 0.25 / games), 1 - 0.25 / games) if games else 0.5
    return opponent + max(-800.0, min(800.0, 400 * math.log10(s / (1 - s))))


def display(spec: str, roster: dict[str, dict]) -> str:
    """A player's name as the app shows it: the bot's name, "Stockfish 1500", "Pawn casual"."""
    kind, name = spec.split(":", 1)
    if kind == "bot":
        return roster[name]["name"] if name in roster else name
    return f"Stockfish {name}" if kind == "sf" else f"Pawn {name}"


def report(records: list[dict], roster: dict[str, dict], out: Path) -> None:
    ratings = fit(records)
    width = max(len(display(p, roster)) for p in ratings)
    print("\nAll Elo figures are anchored on Stockfish's UCI_Elo levels, which Stockfish calibrates at longer time")
    print("controls against CCRL-rated engines: treat the absolute numbers as approximate, the order and gaps as the")
    print("useful part.\n")
    summary: dict[str, dict] = {}
    for bot_id, bot in roster.items():
        spec = f"bot:{bot_id}"
        mine = [r for r in records if spec in (r["a"], r["b"])]
        if not mine:
            continue
        by_opp: dict[str, list[float]] = {}
        for r in mine:
            opp, s = (r["b"], r["score_a"]) if r["a"] == spec else (r["a"], 1 - r["score_a"])
            by_opp.setdefault(opp, []).append(s)
        elo, err = ratings[spec]
        print(f"{bot['name']} (label {bot['rating']}): {len(mine)} games, fitted Elo {elo:.0f} ± {err:.0f}")
        rows = {}
        for opp in sorted(by_opp, key=lambda o: ratings[o][0]):
            scores = by_opp[opp]
            pts, n = sum(scores), len(scores)
            opp_elo = ratings[opp][0]
            perf = performance(pts, n, opp_elo)
            name = display(opp, roster)
            print(f"    vs {name:<{width}} ({opp_elo:5.0f})  {pts:5.1f}/{n:<3} {100 * pts / n:5.1f}%  performance {perf:5.0f}")
            rows[name] = {"points": pts, "games": n, "opponent_elo": round(opp_elo), "performance": round(perf)}
        summary[bot["name"]] = {
            "id": bot_id,
            "label": bot["rating"],
            "games": len(mine),
            "elo": round(elo),
            "error": round(err),
            "vs": rows,
        }
    print("\nFitted table")
    print(f"    {'player':<{width}} {'Elo':>6} {'±':>5} {'games':>6}")
    for p, (elo, err) in sorted(ratings.items(), key=lambda kv: kv[1][0]):
        n = sum(1 for r in records if p in (r["a"], r["b"]))
        print(f"    {display(p, roster):<{width}} {elo:6.0f} {err:5.0f} {n:6d}{'  (anchor)' if p.startswith('sf:') else ''}")
    reasons: dict[str, int] = {}
    for r in records:
        reasons[r["reason"]] = reasons.get(r["reason"], 0) + 1
    print(f"\n{len(records)} games; endings: {', '.join(f'{k} {v}' for k, v in sorted(reasons.items()))}")
    fitted = {display(p, roster): {"elo": round(e), "error": round(s)} for p, (e, s) in ratings.items()}
    (out / "summary.json").write_text(json.dumps({"bots": summary, "fit": fitted, "games": len(records)}, indent=2))
    print(f"Saved {out / 'summary.json'}")


# ------------------------------------------------------------------------------ main


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bots", help="comma-separated bot ids to play (default: all); the fit uses every stored game")
    ap.add_argument("--bots-file", type=Path, default=bots.BOTS_FILE, help="character file (default: %(default)s)")
    ap.add_argument("--stockfish", default=str(STOCKFISH), help="Stockfish binary (default: %(default)s)")
    ap.add_argument("--out", type=Path, default=OUT, help="results directory (default: %(default)s)")
    ap.add_argument("--games", type=int, default=20, help="games per bot-vs-anchor pairing (default: %(default)s)")
    ap.add_argument("--bot-games", type=int, default=12, help="games per bot-vs-bot pairing (default: %(default)s)")
    ap.add_argument("--movetime", type=float, default=0.1, help="Stockfish anchors' seconds per move (default: %(default)s)")
    ap.add_argument("--workers", type=int, default=min(6, os.cpu_count() or 1), help="parallel games (default: %(default)s)")
    ap.add_argument("--fit-only", action="store_true", help="don't play, just fit and report the stored games")
    args = ap.parse_args()

    bots.BOTS_FILE = args.bots_file
    roster = bots.load()
    if not roster:
        sys.exit(f"No bots in {args.bots_file}")
    only = set(args.bots.split(",")) if args.bots else None
    if only and (unknown := only - set(roster)):
        sys.exit(f"Unknown bots: {', '.join(sorted(unknown))}")
    args.out.mkdir(parents=True, exist_ok=True)
    store = args.out / "games.jsonl"
    done: dict[str, dict] = {}
    if store.exists():
        for line in store.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                done[r["key"]] = r

    plan = schedule(roster, only, args.games, args.bot_games)
    specs = {s for p in plan for s in (p.a, p.b)} | {f"bot:{b}" for b in roster}
    specs |= {f"sf:{e}" for e in ANCHORS} | {f"pawn:{lvl}" for lvl in PAWN_LEVELS}
    sigs = {s: signature(s, roster, args.movetime) for s in specs}
    tasks = [
        Task(game_key(p, i, sigs), p.a, p.b, i, sigs[p.a], sigs[p.b], roster, args.stockfish, args.movetime)
        for p in plan
        for i in range(p.games)
        if game_key(p, i, sigs) not in done
    ]
    if tasks and not args.fit_only:
        if not Path(args.stockfish).exists():
            sys.exit(f"Stockfish not found at {args.stockfish}")
        print(f"Playing {len(tasks)} games on {args.workers} workers ({len(done)} stored in {store})", flush=True)
        started = time.monotonic()
        for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
            os.environ[var] = "1"  # Pawn's numpy in several processes at once: one thread each
        context = multiprocessing.get_context("spawn")
        # Leaving the pool terminates the workers (their engines' threads would keep them alive otherwise); each
        # Stockfish quits when its input closes.
        with context.Pool(args.workers) as pool, store.open("a") as f:
            for n, r in enumerate(pool.imap_unordered(run_task, tasks), 1):
                done[r["key"]] = r
                f.write(json.dumps(r) + "\n")
                f.flush()
                minutes = (time.monotonic() - started) / 60
                players = f"{display(r['white'], roster)} - {display(r['black'], roster)}"
                game = f"{r['result']} ({r['reason']}, {r['plies']} plies, {r['opening']})"
                print(f"[{n}/{len(tasks)} {minutes:4.1f} min] {players}: {game}", flush=True)

    records = [r for r in done.values() if sigs.get(r["a"]) == r["sig_a"] and sigs.get(r["b"]) == r["sig_b"]]
    if not records:
        sys.exit("No games with the current settings yet.")
    report(records, roster, args.out)


if __name__ == "__main__":
    main()
