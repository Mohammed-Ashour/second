"""`second` command line: serve the app, download Stockfish, set up the teacher, check the install, run as a service.

Keep the top of this module free of coach.db / coach.app imports: `--data-dir` has to land in the environment
before coach.db resolves its database path.
"""

from __future__ import annotations

import argparse
import io
import os
import platform
import plistlib
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import webbrowser
from collections.abc import Callable, Sequence
from pathlib import Path

from coach import paths

STOCKFISH_RELEASE = os.environ.get("SECOND_STOCKFISH_VERSION", "sf_19")
STOCKFISH_URL = "https://github.com/official-stockfish/Stockfish/releases/download/{tag}/{asset}"
SYSTEMD_UNIT = Path.home() / ".config" / "systemd" / "user" / "second.service"
LAUNCHD_LABEL = "dev.second"
LAUNCHD_PLIST = Path.home() / "Library" / "LaunchAgents" / f"{LAUNCHD_LABEL}.plist"


def version() -> str:
    from importlib.metadata import PackageNotFoundError
    from importlib.metadata import version as dist_version

    try:
        return dist_version("my-second")
    except PackageNotFoundError:
        return "dev"


def _utf8() -> bool:
    return "utf" in (getattr(sys.stdout, "encoding", "") or "").lower()


def _color() -> bool:
    return sys.stdout.isatty() and "NO_COLOR" not in os.environ and os.getenv("TERM") != "dumb"


def _paint(text: str, color: int) -> str:
    return f"\033[38;5;{color}m{text}\033[0m" if _color() else text


def _mark(ok: bool) -> str:
    if _utf8():
        mark = "✓" if ok else "✗"
    else:
        mark = "OK     " if ok else "MISSING"
    return _paint(mark, 114 if ok else 179)


# ------------------------------------------------------------------------------ stockfish


def stockfish_asset(system: str | None = None, machine: str | None = None) -> str | None:
    """Release asset for this machine. sf_17+ ships "universal" builds that pick AVX2/BMI2 etc. at runtime."""
    system = system or platform.system()
    machine = (machine or platform.machine()).lower()
    if system == "Linux" and machine in ("x86_64", "amd64"):
        return "stockfish-linux-x86-64-universal.tar.gz"
    if system == "Linux" and machine in ("aarch64", "arm64"):
        return "stockfish-linux-arm64-universal.tar.gz"
    if system == "Darwin":
        return "stockfish-macos-universal.tar.gz"
    return None


def extract_stockfish(archive: bytes, dest: Path) -> Path:
    """Pull the engine binary (stockfish/stockfish-<platform>) out of a release tarball into dest/stockfish."""
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        member = next(
            (
                m
                for m in tar.getmembers()
                if m.isfile() and Path(m.name).name.startswith("stockfish-") and "." not in Path(m.name).name
            ),
            None,
        )
        if member is None:
            raise RuntimeError("no stockfish binary in the downloaded archive")
        src = tar.extractfile(member)
        if src is None:
            raise RuntimeError("could not read the stockfish binary from the archive")
        dest.mkdir(parents=True, exist_ok=True)
        target = dest / "stockfish"
        tmp = target.with_suffix(".part")
        tmp.write_bytes(src.read())
        tmp.chmod(0o755)
        tmp.replace(target)
        return target


def stockfish_version(path: str, timeout: float = 10) -> str | None:
    """Engine name from `uci` (e.g. "Stockfish 17.1"), or None if it doesn't answer."""
    try:
        out = subprocess.run([path], input="uci\nquit\n", capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        if line.startswith("id name "):
            return line[len("id name ") :].strip()
    return None


def install_stockfish(dest: Path | None = None, progress: Callable[[str], None] | None = print) -> Path:
    """Download the official Stockfish release for this machine into dest (default <data dir>/bin)."""
    import httpx

    say = progress or (lambda _msg: None)
    asset = stockfish_asset()
    if asset is None:
        raise RuntimeError(
            f"No official Stockfish build for {platform.system()} {platform.machine()}. "
            "Install it with your package manager and set its path in Settings."
        )
    url = STOCKFISH_URL.format(tag=STOCKFISH_RELEASE, asset=asset)
    say(f"Downloading {STOCKFISH_RELEASE}/{asset} ...")
    buf = io.BytesIO()
    with httpx.stream("GET", url, follow_redirects=True, timeout=60) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length") or 0)
        last = -1
        for chunk in r.iter_bytes(1 << 16):
            buf.write(chunk)
            if total and progress is not None and sys.stdout.isatty():
                pct = buf.tell() * 100 // total
                if pct != last:
                    last = pct
                    print(f"\r  {pct:3d}%  {buf.tell() >> 20} / {total >> 20} MB", end="", flush=True)
        if last >= 0:
            print()
    return extract_stockfish(buf.getvalue(), dest or paths.bin_dir())


def cmd_setup_stockfish(args: argparse.Namespace) -> int:
    dest = Path(args.dest).expanduser() if args.dest else paths.bin_dir()
    existing = paths.find_stockfish()
    if existing and not args.force:
        print(f"Stockfish already available: {existing} ({stockfish_version(existing) or 'unknown version'})")
        print("Use --force to download the official build anyway.")
        return 0
    try:
        path = install_stockfish(dest)
    except Exception as e:  # noqa: BLE001
        print(f"Stockfish download failed: {e}", file=sys.stderr)
        return 1
    print(f"Installed {path}: {stockfish_version(str(path)) or 'did not answer `uci`'}")
    return 0


# ------------------------------------------------------------------------------ teacher


def cmd_setup_teacher(_args: argparse.Namespace) -> int:
    try:
        from coach import pi_setup
    except ImportError:
        print("Teacher setup isn't available in this version.", file=sys.stderr)
        return 1
    return int(pi_setup.setup_interactive())


# ------------------------------------------------------------------------------ doctor


def doctor_checks() -> tuple[list[tuple[bool, str, str]], bool]:
    """(checks, essentials_ok). Essentials are the weights and Stockfish; the teacher is optional."""
    checks: list[tuple[bool, str, str]] = []
    py_ok = sys.version_info >= (3, 13)
    checks.append((py_ok, "Python", f"{platform.python_version()} ({sys.executable})"))

    data = paths.data_dir()
    db_file = paths.db_path()
    checks.append((True, "Data dir", str(data)))
    checks.append((True, "Database", str(db_file) if db_file.exists() else f"{db_file} (created on first run)"))

    weights_ok = False
    try:
        from coach.pawn_model import PawnModel

        m = PawnModel()
        weights_ok = True
        checks.append((True, "Pawn weights", f"{m.n_params:,} parameters"))
    except Exception as e:  # noqa: BLE001
        checks.append((False, "Pawn weights", f"failed to load: {e}"))

    configured = ""
    if db_file.exists():
        try:
            from coach import db

            configured = db.setting("stockfish_path")
        except Exception:  # noqa: BLE001
            pass
    sf = paths.find_stockfish(configured)
    sf_ok = False
    if sf:
        ver = stockfish_version(sf)
        sf_ok = ver is not None
        checks.append((sf_ok, "Stockfish", f"{ver} ({sf})" if ver else f"{sf} does not answer `uci`"))
    else:
        checks.append((False, "Stockfish", "not found - run: second setup stockfish"))

    try:
        from coach import pi_setup

        for ok, label, detail in pi_setup.doctor():
            checks.append((bool(ok), str(label), str(detail)))
    except ImportError:
        checks.append((False, "Teacher", "teacher setup module not available"))
    except Exception as e:  # noqa: BLE001
        checks.append((False, "Teacher", f"check failed: {e}"))
    return checks, py_ok and weights_ok and sf_ok


def cmd_doctor(_args: argparse.Namespace) -> int:
    knight = _paint("♞  ", 179) if _color() and _utf8() else ""
    print(knight + _paint(f"Second {version()}", 230))
    checks, ok = doctor_checks()
    width = max(len(label) for _ok, label, _d in checks)
    for good, label, detail in checks:
        line = f"  {_mark(good)}  {label.ljust(width)}  {detail}"
        if not _utf8():  # e.g. LANG=C: don't crash on an arrow in a hint
            enc = getattr(sys.stdout, "encoding", None) or "ascii"
            line = line.encode(enc, "replace").decode(enc)
        print(line)
    print()
    if not ok:
        print("Some essentials are missing (see above).")
    elif all(good for good, _label, _detail in checks):
        print("Ready.")
    else:
        print("Ready. The parts marked " + _mark(False) + " are optional; set them up whenever you like.")
    return 0 if ok else 1


# ------------------------------------------------------------------------------ serve


def _wait_and_open(url: str, host: str, port: int, timeout: float = 30) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                webbrowser.open(url)
                return
        except OSError:
            time.sleep(0.2)


def _ask_yes(question: str) -> bool:
    try:
        answer = input(question).strip().lower()
    except EOFError:
        return False
    return answer in ("", "y", "yes")


# ------------------------------------------------------------------------------ running-process guard


def _pid_file() -> Path:
    return paths.data_dir() / "second.pid"


def _write_pid() -> None:
    pid_file = _pid_file()
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    pid_file.write_text(str(os.getpid()))


def _clear_pid() -> None:
    try:
        _pid_file().unlink(missing_ok=True)
    except OSError:
        pass


def _live_pid() -> int | None:
    """The pid Second is running under, or None if there is no pid file or the process is gone (stale)."""
    try:
        pid = int(_pid_file().read_text().strip())
    except (OSError, ValueError):
        return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return None
    except PermissionError:
        return pid
    return pid


def _port_open(port: int) -> bool:
    """Whether something is listening on 127.0.0.1:port (a hint only, never a reason to refuse)."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.3):
            return True
    except OSError:
        return False


def cmd_serve(args: argparse.Namespace) -> int:
    if args.data_dir:
        os.environ["SECOND_DATA_DIR"] = str(Path(args.data_dir).expanduser().resolve())
    os.environ["COACH_PORT"] = str(args.port)  # the teacher's pi extension calls back on this port

    from coach import analysis, db

    db.init()
    if analysis.stockfish_path() is None and sys.stdin.isatty() and sys.stdout.isatty():
        if _ask_yes("Stockfish not found. Download it now? [Y/n] "):
            try:
                install_stockfish()
            except Exception as e:  # noqa: BLE001
                print(f"Download failed ({e}). Game analysis stays off until Stockfish is installed.")
        else:
            print("Skipping. Run `second setup stockfish` later; game analysis stays off until then.")
    elif analysis.stockfish_path() is None:
        print("Stockfish not found: game analysis and hints are off and bots play without it. "
              "Run `second setup stockfish`.", flush=True)  # fmt: skip

    import uvicorn

    from coach.app import app

    browse_host = "127.0.0.1" if args.host in ("0.0.0.0", "::", "") else args.host
    url = f"http://{browse_host}:{args.port}"
    running = f"Second {version()} is running at {url}"
    data = f"(data: {paths.data_dir()})"
    if _color():
        knight = _paint("♞", 179) if _utf8() else " "
        print(f"  {knight}  {_paint(running, 230)}")
        print(f"     data: {paths.data_dir()}")
        print("     Ctrl+C to stop.", flush=True)
    else:
        print(f"{running}  {data}  Ctrl+C to stop.", flush=True)
    if args.open:
        threading.Thread(target=_wait_and_open, args=(url, browse_host, args.port), daemon=True).start()
    _write_pid()
    try:
        uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    finally:
        _clear_pid()
    return 0


# ------------------------------------------------------------------------------ service


def _executable() -> list[str]:
    """How to start this same install again: the `second` script we were launched from, else python -m coach.cli."""
    argv0 = Path(sys.argv[0])
    if argv0.name in ("second", "coach") and argv0.is_file():
        return [str(argv0.absolute())]
    found = shutil.which("second")
    if found:
        return [str(Path(found).absolute())]
    return [sys.executable, "-m", "coach.cli"]


def _service_path_env() -> str:
    """PATH for the service: ~/.local/bin first (pi, uv tools), then whatever this shell has (node from nvm/mise...)."""
    parts = [
        str(Path.home() / ".local" / "bin"),
        *os.environ.get("PATH", "").split(os.pathsep),
        "/usr/local/bin",
        "/usr/bin",
        "/bin",
    ]
    temp = {str(Path(t).resolve()) for t in (tempfile.gettempdir(), "/tmp", "/private/tmp", "/var/tmp")}
    always = (str(Path.home() / ".local" / "bin"), "/usr/local/bin", "/usr/bin", "/bin")
    seen: list[str] = []
    for p in parts:
        if not p or p in seen or not os.path.isabs(p):
            continue
        if p not in always:  # only this shell's own PATH is filtered
            real = str(Path(p).resolve())
            if any(real == t or real.startswith(t + os.sep) for t in temp):
                continue  # a temporary dir (a sandbox, a test) won't be there at the next login
            if not os.path.isdir(p):
                continue
        seen.append(p)
    return os.pathsep.join(seen)


def systemd_unit(cmd: Sequence[str], path_env: str, extra_env: dict[str, str] | None = None) -> str:
    def q(s: str) -> str:
        return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"' if any(c in s for c in ' "\\') else s

    env_lines = "".join(f'Environment="{k}={v}"\n' for k, v in {"PATH": path_env, **(extra_env or {})}.items())
    return (
        "[Unit]\n"
        "Description=Second - your personal chess second\n"
        "After=network-online.target\n\n"
        "[Service]\n"
        f"ExecStart={' '.join(q(c) for c in cmd)}\n"
        f"{env_lines}"
        "Restart=on-failure\n"
        "RestartSec=5\n"
        "Nice=5\n\n"
        "[Install]\n"
        "WantedBy=default.target\n"
    )


def launchd_plist(cmd: Sequence[str], path_env: str, log_file: Path, extra_env: dict[str, str] | None = None) -> bytes:
    return plistlib.dumps(
        {
            "Label": LAUNCHD_LABEL,
            "ProgramArguments": list(cmd),
            "EnvironmentVariables": {"PATH": path_env, **(extra_env or {})},
            "RunAtLoad": True,
            "KeepAlive": True,
            "StandardOutPath": str(log_file),
            "StandardErrorPath": str(log_file),
        }
    )


def _run(cmd: list[str]) -> bool:
    print(f"  $ {' '.join(cmd)}")
    try:
        return subprocess.run(cmd, check=False).returncode == 0
    except OSError as e:
        print(f"    {e}")
        return False


def cmd_service(args: argparse.Namespace) -> int:
    cmd = [*_executable(), "serve", "--host", args.host, "--port", str(args.port)]
    extra = {k: os.environ[k] for k in ("SECOND_DATA_DIR", "SECOND_DB", "SECOND_PI", "SECOND_PI_AGENT_DIR") if os.environ.get(k)}
    if sys.platform == "darwin":
        if args.action == "install":
            log = Path.home() / "Library" / "Logs" / "second.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            LAUNCHD_PLIST.parent.mkdir(parents=True, exist_ok=True)
            if LAUNCHD_PLIST.exists():
                _run(["launchctl", "unload", str(LAUNCHD_PLIST)])
            LAUNCHD_PLIST.write_bytes(launchd_plist(cmd, _service_path_env(), log, extra))
            print(f"Wrote {LAUNCHD_PLIST}")
            ok = _run(["launchctl", "load", "-w", str(LAUNCHD_PLIST)])
            print(f"Second starts at login on http://127.0.0.1:{args.port}. Logs: tail -f {log}")
            return 0 if ok else 1
        if LAUNCHD_PLIST.exists():
            _run(["launchctl", "unload", str(LAUNCHD_PLIST)])  # without -w: no "disabled" override left behind
            LAUNCHD_PLIST.unlink()
            print(f"Removed {LAUNCHD_PLIST}")
        else:
            print("No Second launch agent installed.")
        return 0

    if not sys.platform.startswith("linux"):
        print("`second service` supports Linux (systemd) and macOS (launchd).", file=sys.stderr)
        return 1
    has_systemctl = shutil.which("systemctl") is not None
    if args.action == "install":
        SYSTEMD_UNIT.parent.mkdir(parents=True, exist_ok=True)
        SYSTEMD_UNIT.write_text(systemd_unit(cmd, _service_path_env(), extra))
        print(f"Wrote {SYSTEMD_UNIT}")
        if not has_systemctl:
            print("systemctl not found: start `second serve` some other way.")
            return 1
        ok = _run(["systemctl", "--user", "daemon-reload"]) and _run(["systemctl", "--user", "enable", "--now", "second.service"])
        print(f"Second runs in the background on http://127.0.0.1:{args.port}.")
        print("  Logs:   journalctl --user -u second -f")
        print("  Status: systemctl --user status second")
        print(f"  Keep it running after logout: loginctl enable-linger {os.environ.get('USER', '$USER')}")
        return 0 if ok else 1
    if SYSTEMD_UNIT.exists():
        if has_systemctl:
            _run(["systemctl", "--user", "disable", "--now", "second.service"])
        SYSTEMD_UNIT.unlink()
        if has_systemctl:
            _run(["systemctl", "--user", "daemon-reload"])
        print(f"Removed {SYSTEMD_UNIT}")
    else:
        print("No Second user service installed.")
    return 0


# ------------------------------------------------------------------------------ backup / restore


def _set_data_dir(args: argparse.Namespace) -> None:
    if getattr(args, "data_dir", None):
        os.environ["SECOND_DATA_DIR"] = str(Path(args.data_dir).expanduser().resolve())


# The folders next to coach.db that a backup carries: the teacher's sessions and your bots' pictures.
BACKUP_DIRS = ("teacher", "bot-pictures")


def backup(dest: Path | None = None) -> Path:
    """A consistent copy of the database (SQLite online backup, safe while the server runs) plus the teacher's
    session folder and your bots' pictures, as second-backup-YYYY-MM-DD.tar.gz in dest (a directory, default the
    current one) or at dest."""
    import sqlite3
    import tempfile
    from datetime import date

    db_file = paths.db_path()
    if not db_file.is_file():
        raise FileNotFoundError(f"No database at {db_file}")
    name = f"second-backup-{date.today().isoformat()}.tar.gz"
    default_name = True
    if dest is None:
        out = Path.cwd() / name
    elif dest.is_dir() or str(dest).endswith(os.sep):
        out = dest / name
    else:
        out = dest
        default_name = False
    if default_name and out.exists():  # two backups the same day must not overwrite each other
        out = out.with_name(f"{out.name[:-len('.tar.gz')]}-{time.strftime('%H%M%S')}.tar.gz")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "coach.db"
        src = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
        dst = sqlite3.connect(copy)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        partial = out.with_name(out.name + ".partial")
        with tarfile.open(partial, "w:gz") as tar:
            tar.add(copy, arcname="coach.db")
            for name in BACKUP_DIRS:
                folder = db_file.parent / name
                if folder.is_dir():
                    tar.add(folder, arcname=name)
        partial.replace(out)
    return out


def _backup_members(tar: tarfile.TarFile) -> list[tarfile.TarInfo]:
    """Only coach.db, teacher/... and bot-pictures/<file> (flat), plain files and directories, no absolute paths or
    '..'. Symlinks and hard links inside the archive are skipped (not extracted) rather than rejecting the whole
    backup."""
    members = []
    for m in tar.getmembers():
        parts = Path(m.name).parts
        if m.name.startswith(("/", "\\")) or ".." in parts or not parts:
            raise ValueError(f"Unsafe path in backup: {m.name}")
        if m.issym() or m.islnk():
            print(f"Skipping {m.name} (a link).", file=sys.stderr)
            continue
        if not (m.isfile() or m.isdir()):
            raise ValueError(f"Unsupported entry in backup: {m.name}")
        if (
            parts[0] not in ("coach.db", *BACKUP_DIRS)
            or (parts[0] == "coach.db" and len(parts) > 1)
            or (parts[0] == "bot-pictures" and (len(parts) > 2 or (len(parts) == 2 and not m.isfile())))
        ):
            raise ValueError(f"Not a Second backup (unexpected {m.name})")
        members.append(m)
    if not any(m.name == "coach.db" and m.isfile() for m in members):
        raise ValueError("Not a Second backup (no coach.db inside)")
    return members


REQUIRED_TABLES = ("accounts", "games", "moves", "drills", "settings")


def _validate_restore_db(db_tmp: Path) -> None:
    """Reject a coach.db that is not a usable Second database, before anything live is touched."""
    import sqlite3

    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(f"file:{db_tmp}?mode=ro", uri=True)
        rows = conn.execute("PRAGMA quick_check").fetchall()
        if rows != [("ok",)]:
            raise ValueError(f"Not a valid Second database: quick_check reported {rows!r}")
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        missing = [t for t in REQUIRED_TABLES if t not in tables]
        if missing:
            raise ValueError(f"Not a valid Second database: missing tables {', '.join(missing)}")
    except sqlite3.DatabaseError as e:
        raise ValueError(f"Not a valid Second database: {e}") from e
    finally:
        if conn is not None:
            conn.close()
        # A read-only open of a WAL-mode file can leave -wal/-shm next to the temp copy; drop them.
        for suffix in ("-wal", "-shm"):
            db_tmp.with_name(db_tmp.name + suffix).unlink(missing_ok=True)


def restore(archive: Path, force: bool = False) -> Path:
    """Unpack a backup into the data dir. Refuses while Second is running. Everything is extracted to temp
    files first, the database is validated, and only then swapped in. If a swap step fails, the renames
    already completed are undone in reverse order (best-effort), so the current data is put back; replaced
    files from a successful swap are kept as *.bak-<timestamp>."""
    db_file = paths.db_path()
    live = _live_pid()
    if live is not None:
        raise RuntimeError(f"Second is running (pid {live}). Stop it first: systemctl --user stop second")
    port = int(os.environ.get("SECOND_PORT", "8765"))
    if _port_open(port):
        print(f"Hint: port {port} is in use but no live Second pid file was found.", file=sys.stderr)
    if db_file.exists() and not force:
        raise FileExistsError(f"A database already exists at {db_file}. Use --force to replace it.")
    db_file.parent.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    db_tmp = db_file.with_name(f"{db_file.name}.tmp-{stamp}")
    folders = {name: (db_file.parent / name, db_file.parent / f"{name}.tmp-{stamp}") for name in BACKUP_DIRS}
    present: list[str] = []  # the folders in the archive, in BACKUP_DIRS order
    try:
        with tarfile.open(archive, "r:gz") as tar:
            members = _backup_members(tar)
            present = [n for n in BACKUP_DIRS if any(Path(m.name).parts[0] == n for m in members)]
            for m in members:
                top = Path(m.name).parts[0]
                if m.name == "coach.db":
                    target = db_tmp
                elif top in folders:
                    target = folders[top][1] / Path(m.name).relative_to(top)
                else:  # pragma: no cover - _backup_members only allows coach.db and BACKUP_DIRS
                    continue
                if m.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                src = tar.extractfile(m)
                if src is None:
                    continue
                with src, open(target, "wb") as f:
                    shutil.copyfileobj(src, f)
                    f.flush()
                    os.fsync(f.fileno())
        if not db_tmp.exists():
            raise ValueError("Not a Second backup (no coach.db inside)")
        _validate_restore_db(db_tmp)
        # Everything is on disk and validated; now swap. Old files are kept, and a stale WAL/-shm is never
        # applied to the restored database, even when coach.db itself was missing. Every completed rename is
        # recorded so a failure part-way through can be undone in reverse order.
        done: list[tuple[Path, Path]] = []

        def swap(src: Path, dst: Path) -> None:
            src.replace(dst)
            done.append((src, dst))

        try:
            if db_file.exists():
                swap(db_file, db_file.with_name(f"{db_file.name}.bak-{stamp}"))
            for suffix in ("-wal", "-shm"):
                side = db_file.with_name(db_file.name + suffix)
                if side.exists():
                    swap(side, db_file.with_name(f"{db_file.name}{suffix}.bak-{stamp}"))
            swap(db_tmp, db_file)
            for name in present:
                live, tmp = folders[name]
                if live.exists():
                    swap(live, db_file.parent / f"{name}.bak-{stamp}")
                if tmp.exists():
                    swap(tmp, live)
        except Exception:
            for src, dst in reversed(done):
                try:
                    dst.replace(src)
                except Exception as e:  # noqa: BLE001 - best-effort rollback; report and keep unwinding
                    print(f"Warning: could not roll back {dst} -> {src}: {e}", file=sys.stderr)
            raise
    finally:
        db_tmp.unlink(missing_ok=True)
        for _live, tmp in folders.values():
            if tmp.exists():
                shutil.rmtree(tmp, ignore_errors=True)
    return db_file


def cmd_backup(args: argparse.Namespace) -> int:
    _set_data_dir(args)
    try:
        out = backup(Path(args.path).expanduser() if args.path else None)
    except (OSError, ValueError) as e:
        print(f"Backup failed: {e}")
        return 1
    print(f"Backed up {paths.db_path()} to {out}")
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    _set_data_dir(args)
    try:
        db_file = restore(Path(args.file).expanduser(), force=args.force)
    except RuntimeError as e:
        print(f"Restore failed: {e}")
        return 1
    except (OSError, ValueError, tarfile.TarError) as e:
        print(f"Restore failed: {e}")
        return 1
    print(f"Restored {args.file} into {db_file.parent}. Restart Second if it is running.")
    return 0


# ------------------------------------------------------------------------------ argparse


def _add_serve_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--host", default=os.environ.get("SECOND_HOST", "127.0.0.1"), help="interface to bind (default 127.0.0.1)")
    p.add_argument("--port", type=int, default=int(os.environ.get("SECOND_PORT", "8765")), help="port (default 8765)")
    p.add_argument(
        "--data-dir", help="where the database and downloads live (default: $SECOND_DATA_DIR or the platform data dir)"
    )
    p.add_argument("--open", action="store_true", help="open the browser once the server is up")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="second", description="Second - your personal chess second.")
    ap.add_argument("--version", action="version", version=f"second {version()}")
    sub = ap.add_subparsers(dest="command", metavar="COMMAND")

    serve = sub.add_parser("serve", help="run the web app (the default)")
    _add_serve_args(serve)
    serve.set_defaults(func=cmd_serve)

    setup = sub.add_parser("setup", help="download Stockfish or set up the AI teacher")
    setup_sub = setup.add_subparsers(dest="what", metavar="WHAT", required=True)
    sf = setup_sub.add_parser("stockfish", help="download the official Stockfish build")
    sf.add_argument("--force", action="store_true", help="download even if a Stockfish is already available")
    sf.add_argument("--dest", help="directory to put the binary in (default: <data dir>/bin)")
    sf.set_defaults(func=cmd_setup_stockfish)
    teacher = setup_sub.add_parser("teacher", help="set up the pi-powered teacher")
    teacher.set_defaults(func=cmd_setup_teacher)

    doc = sub.add_parser("doctor", help="check the install")
    doc.set_defaults(func=cmd_doctor)

    bk = sub.add_parser("backup", help="save the database, teacher sessions and bot pictures to a .tar.gz")
    bk.add_argument("path", nargs="?", help="file or directory (default: ./second-backup-YYYY-MM-DD.tar.gz)")
    bk.add_argument("--data-dir", help="data dir to back up (default: $SECOND_DATA_DIR or the platform data dir)")
    bk.set_defaults(func=cmd_backup)

    rs = sub.add_parser("restore", help="restore a backup made with `second backup`")
    rs.add_argument("file", help="the .tar.gz to restore")
    rs.add_argument("--force", action="store_true", help="replace an existing database (kept as coach.db.bak-<time>)")
    rs.add_argument("--data-dir", help="data dir to restore into (default: $SECOND_DATA_DIR or the platform data dir)")
    rs.set_defaults(func=cmd_restore)

    svc = sub.add_parser("service", help="run Second in the background at login (systemd / launchd)")
    svc.add_argument("action", choices=["install", "uninstall"])
    svc.add_argument("--host", default=os.environ.get("SECOND_HOST", "127.0.0.1"))
    svc.add_argument("--port", type=int, default=int(os.environ.get("SECOND_PORT", "8765")))
    svc.set_defaults(func=cmd_service)
    return ap


def main(argv: Sequence[str] | None = None) -> int:
    args_in = list(sys.argv[1:] if argv is None else argv)
    # Bare `second` or `second --open` means `second serve ...`.
    if not args_in or (args_in[0].startswith("-") and args_in[0] not in ("-h", "--help", "--version")):
        args_in.insert(0, "serve")
    args = build_parser().parse_args(args_in)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
