"""Where Second keeps its files: the data dir (database, teacher sessions, downloaded Stockfish) and the bundled weights.

Nothing here imports the rest of the app, so the CLI can set SECOND_DATA_DIR before coach.db reads it.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parent  # only meaningful when running from a source checkout
WEIGHTS_DIR = PACKAGE_DIR / "weights"


def _platform_data_dir() -> Path:
    home = Path.home()
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "Second"
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    return (Path(xdg) if xdg else home / ".local" / "share") / "second"


def legacy_data_dir() -> Path:
    """The pre-rename location: <checkout>/data."""
    return REPO_ROOT / "data"


def data_dir() -> Path:
    env = os.environ.get("SECOND_DATA_DIR", "").strip()
    if env:
        return Path(env).expanduser()
    legacy = legacy_data_dir()
    if (legacy / "coach.db").is_file():
        return legacy
    return _platform_data_dir()


def db_path() -> Path:
    second_db = os.environ.get("SECOND_DB", "").strip()
    if second_db:
        return Path(second_db).expanduser()
    data_env = os.environ.get("SECOND_DATA_DIR", "").strip()
    if data_env:
        return Path(data_env).expanduser() / "coach.db"
    coach_db = os.environ.get("COACH_DB", "").strip()
    if coach_db:
        return Path(coach_db).expanduser()
    return data_dir() / "coach.db"


def bin_dir() -> Path:
    return data_dir() / "bin"


def stockfish_candidates() -> list[Path]:
    """Files we look at (in order) before falling back to $PATH.

    The installer downloads Stockfish into the default data dir, so a custom SECOND_DATA_DIR (a test instance, a
    background service, a restored backup) still finds that copy when it has none of its own.
    """
    candidates = [bin_dir() / "stockfish", _platform_data_dir() / "bin" / "stockfish", REPO_ROOT / "bin" / "stockfish"]
    return list(dict.fromkeys(candidates))


def find_stockfish(configured: str = "") -> str | None:
    """Settings path -> <data>/bin/stockfish -> <default data dir>/bin/stockfish -> legacy <checkout>/bin/stockfish
    -> `stockfish` on $PATH."""
    configured = configured.strip()
    if configured and Path(configured).expanduser().exists():
        return str(Path(configured).expanduser())
    for p in stockfish_candidates():
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    return shutil.which("stockfish")


def weights_ok() -> bool:
    return all((WEIGHTS_DIR / f"pawn-1m{ext}").is_file() for ext in (".json", ".safetensors"))
