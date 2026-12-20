"""Shared helpers for the Second Playwright e2e suite. Not collected as tests (no test_* names)."""

from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from playwright.sync_api import ConsoleMessage, Page, Request, Response

REPO = Path(__file__).resolve().parents[2]
CHROMIUM = "/usr/bin/chromium"

# Browser console/page errors that are harmless and ignored. Network 4xx/5xx are captured by URL (see
# attach_error_capture) and only favicon/static 404s are allowed, so an API error still fails the test.
# net::ERR_ABORTED is a navigation abort (in-flight requests cancelled on route change).
ALLOWED_ERROR_SUBSTRINGS = ("net::ERR_ABORTED",)

# A 4xx/5xx response for these URLs is harmless (Chromium probes /favicon.ico even though index.html
# links an SVG icon, and static assets are content-versioned so a stale page can 404 a moved asset).
ALLOWED_ERROR_URL_SUBSTRINGS = ("favicon", "/static/")

# Every hash route the app exposes (the task's canonical list).
ROUTES = ["home", "drills", "repertoire", "play", "analysis", "games",
          "insights", "progress", "settings", "saved", "chats", "vision"]

# A fake `pi` that answers just enough for Second's teacher setup to look fully
# configured: a version, one logged-in provider/model, and a one-word "ready"
# for the connection test. Keeps the e2e run offline and deterministic.
FAKE_PI_SCRIPT = """#!/bin/sh
# Fake `pi` for Second's e2e tests.
case "${1:-}" in
  --version) echo "pi 9.9.9" ;;
  --list-models)
    echo "provider  model  context  max-out  thinking  images"
    echo "fakeprov  fake-model-1  128K  8K  yes  no"
    ;;
  auth) echo '{"status":"ready"}' ;;
  *) echo "ready" ;;
esac
exit 0
"""

# Two short, legal games imported through the app's own PGN endpoint so pages
# have content without a network. colour="w" makes side detection unambiguous.
SEED_PGN = """[Event "Seed game 1"]
[Site "?"]
[Date "2024.01.01"]
[Round "1"]
[White "SeedPlayer"]
[Black "SeedOpponentA"]
[Result "1-0"]

1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7# 1-0

[Event "Seed game 2"]
[Site "?"]
[Date "2024.01.02"]
[Round "2"]
[White "SeedPlayer"]
[Black "SeedOpponentB"]
[Result "1/2-1/2"]

1. d4 d5 2. c4 e6 3. Nc3 Nf6 4. Bg5 Be7 1/2-1/2
"""

_PAGE_ERRORS: dict[int, list[str]] = {}


def attach_error_capture(pg: Page) -> Page:
    errors: list[str] = []

    def on_console(m: ConsoleMessage) -> None:
        if m.type != "error":
            return
        # Chromium logs failed network loads to the console without the URL; those are captured below
        # with the URL so we can allow only favicon/static 404s, not every 4xx/5xx.
        if m.text.startswith("Failed to load resource"):
            return
        errors.append(f"console.error: {m.text}")

    def on_response(r: Response) -> None:
        if r.status >= 400 and not any(a in r.url for a in ALLOWED_ERROR_URL_SUBSTRINGS):
            errors.append(f"http {r.status}: {r.url}")

    def on_request_failed(r: Request) -> None:
        if "ERR_ABORTED" not in (r.failure or ""):
            errors.append(f"requestfailed: {r.url} ({r.failure})")

    pg.on("console", on_console)
    pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    pg.on("response", on_response)
    pg.on("requestfailed", on_request_failed)
    _PAGE_ERRORS[id(pg)] = errors
    return pg


def page_errors(pg: Page) -> list[str]:
    return _PAGE_ERRORS.get(id(pg), [])


def write_fake_pi(dest: Path) -> Path:
    pi = dest / "fake-pi"
    pi.write_text(FAKE_PI_SCRIPT)
    pi.chmod(0o755)
    return pi


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def minimal_bin_dir(parent: Path) -> Path:
    """A bin dir with symlinks to the core tools the server needs, and no `pi`.

    Used by the missing-pi test so ``shutil.which("pi")`` returns None even when
    a real pi is installed at /usr/bin/pi.
    """
    d = parent / "bin"
    d.mkdir(exist_ok=True)
    for name in ("uv", "sh", "bash", "env", "python3", "dirname", "basename",
                 "uname", "mkdir", "cat", "cp", "rm", "mv", "ls", "ln",
                 "sleep", "cut", "grep", "sed", "sort", "head", "tail",
                 "tr", "true", "false", "echo", "pwd", "id", "chmod", "xargs", "awk"):
        p = shutil.which(name)
        if p and not (d / name).exists():
            try:
                (d / name).symlink_to(p)
            except OSError:
                pass
    return d


def http_json(base: str, path: str, method: str = "GET", body: dict[str, Any] | None = None, timeout: float = 20) -> dict[str, Any]:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = urllib.request.Request(base + path, data=data, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def wait_ready(base: str, timeout: float = 30) -> None:
    deadline = time.monotonic() + timeout
    last: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(base + "/api/setup/status", timeout=2) as r:
                if r.status == 200:
                    return
        except OSError as e:
            last = e
        time.sleep(0.2)
    raise RuntimeError(f"server at {base} did not answer in {timeout}s: {last}")


def start_server(data_dir: Path, extra_env: dict[str, str]) -> dict[str, Any]:
    port = free_port()
    log_path = data_dir / "server.log"
    log = open(log_path, "wb")
    env = os.environ.copy()
    env["SECOND_DATA_DIR"] = str(data_dir / "data")
    env.update(extra_env)
    proc = subprocess.Popen(
        ["uv", "run", "second", "serve", "--port", str(port)],
        cwd=REPO, env=env, stdout=log, stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    info: dict[str, Any] = {"proc": proc, "base": f"http://127.0.0.1:{port}", "port": port,
                            "log": log, "log_path": log_path, "data_dir": data_dir}
    try:
        wait_ready(info["base"])
    except Exception:
        stop_server(info, kill=True)
        raise
    return info


def stop_server(info: dict[str, Any], kill: bool = False) -> None:
    proc = info["proc"]
    try:
        os.killpg(proc.pid, signal.SIGKILL if kill else signal.SIGTERM)
    except OSError:
        pass
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
        proc.wait(timeout=5)
    info["log"].close()
