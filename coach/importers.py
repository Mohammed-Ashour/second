"""Account parsing and game import from Lichess and Chess.com public APIs."""

from __future__ import annotations

import io
import json
import re
import sqlite3
import time
from collections.abc import Callable, Iterator, Sequence
from importlib import metadata

import chess
import chess.pgn
import httpx

from coach import db


def _version() -> str:
    try:
        return metadata.version("my-second")
    except metadata.PackageNotFoundError:
        return "dev"


UA = f"second/{_version()} (+https://github.com/Mohammed-Ashour/second)"
TIMEOUT = httpx.Timeout(30.0, read=120.0)
START_FEN = chess.STARTING_FEN

LICHESS_RE = re.compile(r"(?:https?://)?(?:www\.)?lichess\.org/@/([A-Za-z0-9_-]{2,30})", re.IGNORECASE)
CHESSCOM_RE = re.compile(
    r"(?:https?://)?(?:www\.)?chess\.com/(?:member|players|stats/[a-z/]+)/([A-Za-z0-9_-]{2,30})", re.IGNORECASE
)
HANDLE_RE = re.compile(r"^[A-Za-z0-9_-]{2,30}$")


class AccountError(ValueError):
    pass


def parse_account(text: str, platform: str = "auto") -> list[tuple[str, str]]:
    """Turn a profile link or handle into [(platform, username)].

    Links decide the platform. A bare handle uses `platform`, or with "auto" is looked up on
    both sites and every site where it exists is returned.
    """
    text = text.strip()
    if m := LICHESS_RE.search(text):
        return [("lichess", m.group(1))]
    if m := CHESSCOM_RE.search(text):
        return [("chesscom", m.group(1))]
    if ":" in text and not text.startswith("http"):
        p, _, h = text.partition(":")
        p = p.lower().replace(".", "").replace("chesscom", "chesscom")
        if p in ("lichess", "li", "lichessorg"):
            platform, text = "lichess", h.strip()
        elif p in ("chesscom", "chess", "cc"):
            platform, text = "chesscom", h.strip()
    text = text.lstrip("@")
    if not HANDLE_RE.match(text):
        raise AccountError("Paste a Lichess or Chess.com profile link, or a username.")
    if platform in ("lichess", "chesscom"):
        canonical = lookup_user(platform, text)
        if not canonical:
            raise AccountError(f"No {platform_name(platform)} user named '{text}'.")
        return [(platform, canonical)]
    found = [(p, u) for p in ("lichess", "chesscom") if (u := lookup_user(p, text))]
    if not found:
        raise AccountError(f"'{text}' was not found on Lichess or Chess.com.")
    return found


def platform_name(p: str) -> str:
    return {"lichess": "Lichess", "chesscom": "Chess.com", "chessup": "ChessUp", "pgn": "PGN", "local": "Local"}.get(p, p)


def profile_url(platform: str, username: str) -> str:
    return f"https://lichess.org/@/{username}" if platform == "lichess" else f"https://www.chess.com/member/{username}"


def _client() -> httpx.Client:
    return httpx.Client(headers={"User-Agent": UA}, timeout=TIMEOUT, follow_redirects=True)


def lookup_user(platform: str, username: str) -> str | None:
    """Canonical username if the account exists, else None."""
    with _client() as c:
        if platform == "lichess":
            r = c.get(f"https://lichess.org/api/user/{username}")
            if r.status_code == 200:
                d = r.json()
                return None if d.get("disabled") or d.get("closed") else d.get("username", username)
            return None
        r = c.get(f"https://api.chess.com/pub/player/{username.lower()}")
        if r.status_code == 200:
            url = r.json().get("url", "")
            return url.rstrip("/").rsplit("/", 1)[-1] or username
        return None


def add_account(platform: str, username: str) -> int:
    c = db.connect()
    existing = db.one("SELECT id FROM accounts WHERE platform = ? AND username = ? COLLATE NOCASE", (platform, username))
    if existing:
        return existing["id"]
    cur = c.execute(
        "INSERT INTO accounts(platform, username, profile_url, added_at) VALUES (?, ?, ?, ?)",
        (platform, username, profile_url(platform, username), int(time.time())),
    )
    if cur.lastrowid is None:
        raise RuntimeError("Account insert returned no id")
    c.commit()
    return cur.lastrowid


# ------------------------------------------------------------------------------ shared


def _score(result: str, color: str) -> float | None:
    if result == "1/2-1/2":
        return 0.5
    if result == "1-0":
        return 1.0 if color == "w" else 0.0
    if result == "0-1":
        return 1.0 if color == "b" else 0.0
    return None


def _san_to_uci(start_fen: str | None, sans: Sequence[str]) -> list[str]:
    b = chess.Board(start_fen or START_FEN)
    out = []
    for s in sans:
        try:
            m = b.parse_san(s)
        except ValueError:
            break
        out.append(m.uci())
        b.push(m)
    return out


def index_moves(game_id: str, start_fen: str | None, ucis: list[str], user_color: str) -> None:
    """Write un-analysed move rows so the opening tree works before engine analysis finishes."""
    b = chess.Board(start_fen or START_FEN)
    user_white = user_color == "w"
    rows = []
    for i, u in enumerate(ucis):
        m = chess.Move.from_uci(u)
        rows.append((game_id, i, b.epd(), u, b.san(m), int(b.turn == user_white)))
        b.push(m)
    db.connect().executemany("INSERT OR IGNORE INTO moves(game_id, ply, epd, uci, san, by_user) VALUES (?,?,?,?,?,?)", rows)


def store_game(game: dict) -> bool:
    if not game["moves"]:
        return False
    ucis = game["moves"]
    game["ply_count"] = len(ucis)
    game["moves"] = " ".join(ucis)
    cols = list(game)
    cur = db.connect().execute(
        f"INSERT OR IGNORE INTO games({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
        [game[k] for k in cols],
    )
    if cur.rowcount > 0:
        index_moves(game["id"], game.get("start_fen"), ucis, game["user_color"])
        return True
    return False


# ------------------------------------------------------------------------------ lichess


def _lichess_games(account: dict, since_ms: int | None, until_ms: int | None, max_games: int | None) -> Iterator[dict]:
    params = {"moves": "true", "opening": "true", "clocks": "false", "evals": "false", "finished": "true"}
    if since_ms:
        params["since"] = str(since_ms)
    if until_ms:
        params["until"] = str(until_ms)
    if max_games:
        params["max"] = str(max_games)
    headers = {"Accept": "application/x-ndjson"}
    if tok := db.setting("lichess_token").strip():
        headers["Authorization"] = f"Bearer {tok}"
    with _client() as c:
        with c.stream("GET", f"https://lichess.org/api/games/user/{account['username']}", params=params, headers=headers) as r:
            if r.status_code == 429:
                raise RuntimeError("Lichess rate limit hit; try again in a minute.")
            r.raise_for_status()
            for line in r.iter_lines():
                if line.strip():
                    yield json.loads(line)


def _lichess_row(account: dict, g: dict) -> dict | None:
    if g.get("variant") not in ("standard", "fromPosition"):
        return None
    me = account["username"].lower()
    pw, pb = g["players"].get("white", {}), g["players"].get("black", {})
    wname = pw.get("user", {}).get("name") or ("AI level %s" % pw.get("aiLevel") if pw.get("aiLevel") else "Anonymous")
    bname = pb.get("user", {}).get("name") or ("AI level %s" % pb.get("aiLevel") if pb.get("aiLevel") else "Anonymous")
    if wname.lower() == me:
        color = "w"
    elif bname.lower() == me:
        color = "b"
    else:
        return None
    winner = g.get("winner")
    result = "1-0" if winner == "white" else "0-1" if winner == "black" else "1/2-1/2"
    start_fen = g.get("initialFen") if g.get("variant") == "fromPosition" else None
    clock = g.get("clock") or {}
    tc = f"{clock.get('initial', 0) // 60}+{clock.get('increment', 0)}" if clock else ("daily" if g.get("daysPerTurn") else None)
    op = g.get("opening") or {}
    return {
        "id": f"lichess:{g['id']}",
        "account_id": account["id"],
        "platform": "lichess",
        "url": f"https://lichess.org/{g['id']}" + ("/black" if color == "b" else ""),
        "played_at": int(g.get("createdAt", 0) // 1000),
        "white": wname,
        "black": bname,
        "white_elo": pw.get("rating"),
        "black_elo": pb.get("rating"),
        "user_color": color,
        "result": result,
        "user_score": _score(result, color),
        "time_class": {"ultraBullet": "bullet", "correspondence": "daily"}.get(g.get("speed"), g.get("speed")),
        "time_control": tc,
        "rated": int(bool(g.get("rated"))),
        "termination": g.get("status"),
        "eco": op.get("eco"),
        "opening": op.get("name"),
        "start_fen": start_fen,
        "moves": _san_to_uci(start_fen, (g.get("moves") or "").split()),
    }


def _range(account_id: int) -> tuple[int | None, int | None]:
    r = db.required("SELECT MIN(played_at) AS lo, MAX(played_at) AS hi FROM games WHERE account_id = ?", (account_id,))
    return r["lo"], r["hi"]


def _checkpoint(account: dict) -> int | None:
    """Play through which this account is known complete, or None if never checkpointed."""
    vals = [v for v in (account.get("synced_through"),) if v is not None]
    r = db.one("SELECT synced_through FROM accounts WHERE id = ?", (account["id"],))
    if r and r["synced_through"] is not None:
        vals.append(r["synced_through"])
    return max(vals) if vals else None


def _floor(first: int | None, checkpoint: int | None) -> int | None:
    """Normal sync fetches games with played_at > floor. Without a checkpoint but with games, re-walk from MIN."""
    if checkpoint is not None:
        return checkpoint
    return first - 1 if first is not None else None


def _advance_checkpoint(c: sqlite3.Connection, account_id: int) -> None:
    hi = c.execute("SELECT MAX(played_at) AS hi FROM games WHERE account_id = ?", (account_id,)).fetchone()["hi"]
    if hi is not None:
        c.execute(
            "UPDATE accounts SET synced_through = ? WHERE id = ? AND (synced_through IS NULL OR synced_through < ?)",
            (hi, account_id, hi),
        )


def import_lichess(account: dict, max_games: int | None, progress: Callable[[str], None], backfill: bool = False) -> int:
    first, _last = _range(account["id"])
    checkpoint = _checkpoint(account)
    first_import = checkpoint is None and first is None
    if backfill:
        since = None
        until = first * 1000 - 1 if first else None
    else:
        floor = _floor(first, checkpoint)
        since = (floor + 1) * 1000 if floor is not None else None
        until = None
    n = seen = 0
    hit_max = False
    c = db.connect()
    for g in _lichess_games(account, since, until, max_games):
        seen += 1
        row = _lichess_row(account, g)
        if row and store_game(row):
            n += 1
        if seen % 50 == 0:
            c.commit()
            progress(f"Lichess {account['username']}: {n} new games")
        if max_games and seen >= max_games:
            hit_max = True
            break
    if not backfill and (not hit_max or first_import):
        _advance_checkpoint(c, account["id"])
    c.commit()
    return n


# ------------------------------------------------------------------------------ chess.com


def _cc_get(c: httpx.Client, url: str) -> dict | None:
    for attempt in range(4):
        r = c.get(url)
        if r.status_code == 429:
            time.sleep(2 + 3 * attempt)
            continue
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()
    raise RuntimeError("Chess.com rate limit hit; try again in a minute.")


CC_DRAWS = {"agreed", "repetition", "stalemate", "insufficient", "50move", "timevsinsufficient"}


def _chesscom_row(account: dict, g: dict) -> dict | None:
    if g.get("rules") != "chess" or not g.get("pgn"):
        return None
    me = account["username"].lower()
    w, b = g.get("white", {}), g.get("black", {})
    if w.get("username", "").lower() == me:
        color = "w"
    elif b.get("username", "").lower() == me:
        color = "b"
    else:
        return None
    pgn = chess.pgn.read_game(io.StringIO(g["pgn"]))
    if pgn is None:
        return None
    h = pgn.headers
    start_fen = h.get("FEN") if h.get("SetUp") == "1" and h.get("FEN") != START_FEN else None
    moves = [m.uci() for m in pgn.mainline_moves()]
    result = h.get("Result", "*")
    if result == "*":
        wr = w.get("result")
        result = "1-0" if wr == "win" else "0-1" if b.get("result") == "win" else "1/2-1/2" if wr in CC_DRAWS else "*"
    eco_url = h.get("ECOUrl") or g.get("eco") or ""
    opening = eco_url.rstrip("/").rsplit("/", 1)[-1].replace("-", " ") if "/openings/" in eco_url else None
    loser = w if b.get("result") == "win" else b if w.get("result") == "win" else w
    gid = (g.get("url") or "").rstrip("/").rsplit("/", 1)[-1] or g.get("uuid")
    return {
        "id": f"chesscom:{gid}",
        "account_id": account["id"],
        "platform": "chesscom",
        "url": g.get("url"),
        "played_at": int(g.get("end_time", 0)),
        "white": w.get("username"),
        "black": b.get("username"),
        "white_elo": w.get("rating"),
        "black_elo": b.get("rating"),
        "user_color": color,
        "result": result,
        "user_score": _score(result, color),
        "time_class": g.get("time_class"),
        "time_control": g.get("time_control"),
        "rated": int(bool(g.get("rated"))),
        "termination": loser.get("result") if result != "1/2-1/2" else w.get("result"),
        "eco": h.get("ECO"),
        "opening": opening,
        "start_fen": start_fen,
        "moves": moves,
    }


def import_chesscom(account: dict, max_games: int | None, progress: Callable[[str], None], backfill: bool = False) -> int:
    first, _last = _range(account["id"])
    checkpoint = _checkpoint(account)
    first_import = checkpoint is None and first is None
    floor = None if backfill else _floor(first, checkpoint)
    n = 0
    c = db.connect()
    with _client() as cl:
        data = _cc_get(cl, f"https://api.chess.com/pub/player/{account['username'].lower()}/games/archives")
        archives = list(reversed((data or {}).get("archives", [])))  # newest month first
        for url in archives:
            y, m = map(int, url.rstrip("/").split("/")[-2:])
            if floor is not None and (y, m) < time.gmtime(floor)[:2]:
                break
            if backfill and first and (y, m) > time.gmtime(first)[:2]:
                continue
            month = _cc_get(cl, url) or {}
            for g in sorted(month.get("games", []), key=lambda g: -g.get("end_time", 0)):
                if floor is not None and g.get("end_time", 0) <= floor:
                    continue
                if backfill and first and g.get("end_time", 0) >= first:
                    continue
                row = _chesscom_row(account, g)
                if row and store_game(row):
                    n += 1
                if max_games and n >= max_games:
                    if not backfill and first_import:
                        _advance_checkpoint(c, account["id"])
                    c.commit()
                    return n
            c.commit()
            progress(f"Chess.com {account['username']}: {n} new games ({y}-{m:02d})")
    if not backfill:
        _advance_checkpoint(c, account["id"])
        c.commit()
    return n


def sync_account(
    account_id: int, max_games: int | None = None, progress: Callable[[str], None] = lambda s: None, backfill: bool = False
) -> int:
    acc = db.one("SELECT * FROM accounts WHERE id = ?", (account_id,))
    if not acc:
        return 0
    c = db.connect()
    try:
        fn = import_lichess if acc["platform"] == "lichess" else import_chesscom
        n = fn(acc, max_games, progress, backfill)
        c.execute("UPDATE accounts SET last_sync_at = ?, last_sync_error = NULL WHERE id = ?", (int(time.time()), account_id))
        c.commit()
        return n
    except Exception as e:
        c.execute(
            "UPDATE accounts SET last_sync_at = ?, last_sync_error = ? WHERE id = ?", (int(time.time()), str(e)[:300], account_id)
        )
        c.commit()
        raise
