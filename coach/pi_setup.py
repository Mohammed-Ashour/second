"""Finding, installing and connecting `pi`, the agent CLI the teacher runs on.

No web framework here: the server's teacher API and the `second setup teacher` / `second doctor` commands share it.
pi keeps its logins in ~/.pi/agent (of the user running Second); `$SECOND_PI_AGENT_DIR` points it somewhere else.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

NPM_PACKAGE = "@earendil-works/pi-coding-agent"
NODE_MIN = (22, 19)
WIZARD = "second setup teacher"
INSTALL_CMD = f"npm i -g {NPM_PACKAGE}"
THINKING = ("off", "minimal", "low", "medium", "high", "xhigh", "max")

# (pi provider id, what it is, API-key variable). pi can't list its providers from the command line, so this is
# the short list we offer; any other provider pi knows works too (`pi auth login <id>`).
PROVIDERS: list[tuple[str, str, str]] = [
    ("anthropic", "Anthropic (Claude): Claude subscription or API key", "ANTHROPIC_API_KEY"),
    ("openai-codex", "ChatGPT Plus/Pro subscription", ""),
    ("openai", "OpenAI API key", "OPENAI_API_KEY"),
    ("google", "Google Gemini API key", "GEMINI_API_KEY"),
    ("openrouter", "OpenRouter: many models, one key", "OPENROUTER_API_KEY"),
    ("deepseek", "DeepSeek API key: cheap and good", "DEEPSEEK_API_KEY"),
    ("opencode-go", "OpenCode Go subscription", "OPENCODE_API_KEY"),
    ("github-copilot", "GitHub Copilot subscription", "COPILOT_GITHUB_TOKEN"),
]
PROVIDER_IDS = [p[0] for p in PROVIDERS]

# Auto-pick: a small, fast model is plenty for explaining a position (Stockfish does the calculating).
FAVOURITES = (
    "opencode-go/deepseek-v4.1-flash",
    "deepseek/deepseek-chat",
    "anthropic/claude-haiku",
    "google/gemini-flash",
    "openai/gpt-mini",
)
SMALL = ("flash", "haiku", "mini", "lite", "fast", "small", "nano", "air", "chat")
AVOID = ("free", "contributor", "preview", "exp", "embed", "image", "audio", "tts")


# ------------------------------------------------------------------------------ finding pi


def _setting(key: str) -> str:
    """A value from Second's settings, without creating a database that isn't there yet."""
    try:
        from coach import db

        if not Path(db.DB_PATH).is_file():
            return ""
        return db.setting(key).strip()
    except (sqlite3.Error, OSError, ImportError):
        return ""


def _usable(p: str) -> str | None:
    p = os.path.expanduser(p)
    if os.path.isfile(p) and os.access(p, os.X_OK):
        return p
    return shutil.which(p)


def pi_binary() -> str | None:
    """$SECOND_PI → the teacher_pi_path setting → `pi` on $PATH → the usual npm user-prefix locations."""
    for value in (os.environ.get("SECOND_PI", "").strip(), _setting("teacher_pi_path"), _setting("pi_path")):
        if value and (found := _usable(value)):
            return found
    if found := shutil.which("pi"):
        return found
    for p in ("~/.local/bin/pi", "~/.npm-global/bin/pi"):
        if found := _usable(p):
            return found
    return None


def agent_dir() -> str | None:
    """$SECOND_PI_AGENT_DIR: where pi keeps settings and logins, instead of ~/.pi/agent."""
    d = os.environ.get("SECOND_PI_AGENT_DIR", "").strip()
    return os.path.expanduser(d) if d else None


def agent_dir_display() -> str:
    return agent_dir() or "~/.pi/agent"


def pi_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Environment for every pi run. pi also takes --agent-dir, but only the main command does; PI_CODING_AGENT_DIR
    reaches `pi auth` too."""
    env = os.environ | {"PI_SKIP_VERSION_CHECK": "1"}
    if d := agent_dir():
        env["PI_CODING_AGENT_DIR"] = d
    return env | (extra or {})


def _run(args: list[str], timeout: float = 30) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL, env=pi_env())


def pi_version(pi: str | None = None) -> str | None:
    pi = pi or pi_binary()
    if not pi:
        return None
    try:
        r = _run([pi, "--version"], timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = (r.stdout or r.stderr).strip()
    return out.splitlines()[-1] if r.returncode == 0 and out else None


def node_version() -> tuple[int, ...] | None:
    node = shutil.which("node")
    if not node:
        return None
    try:
        out = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.match(r"v?(\d+)\.(\d+)", out.strip())
    return (int(m[1]), int(m[2])) if m else None


def node_ok(v: tuple[int, ...] | None) -> bool:
    return v is not None and tuple(v[:2]) >= NODE_MIN


# ------------------------------------------------------------------------------ models


def parse_models(out: str) -> list[dict]:
    """Parse `pi --list-models`: a header line naming the columns, then one model per line. Lines before the header
    (warnings) are skipped, and columns are found by name so reordered or added columns don't matter."""
    lines = out.splitlines()
    for i, line in enumerate(lines):
        head = line.lower().split()
        if "provider" in head and "model" in head:
            break
    else:
        return []
    starts = [m.start() for m in re.finditer(r"\S+", lines[i])]
    found = []
    for line in lines[i + 1 :]:
        if not line.strip():
            continue
        cols = line.split()
        if len(cols) != len(head):  # an empty cell: fall back to cutting at the header's column positions
            cols = [line[a:b].strip() for a, b in zip(starts, [*starts[1:], len(line) + 1], strict=True)]
        row = dict(zip(head, cols, strict=False))
        provider, model = row.get("provider", ""), row.get("model", "")
        if not provider or not model:
            continue
        found.append({"id": f"{provider}/{model}", "provider": provider, "model": model, "thinking": row.get("thinking") == "yes"})
    return found


def list_models(pi: str | None = None) -> tuple[list[dict], str]:
    """(models pi can use right now, pi's complaint if there are none). Only providers with credentials are listed."""
    pi = pi or pi_binary()
    if not pi:
        return [], "pi isn't installed."
    try:
        r = _run([pi, "--list-models"], timeout=30)
    except subprocess.TimeoutExpired:
        return [], "pi --list-models took longer than 30 seconds."
    except OSError as e:
        return [], f"Couldn't run pi: {e}"
    found = parse_models(r.stdout)
    if found:
        return found, ""
    err = "\n".join(x for x in (r.stderr.strip(), r.stdout.strip()) if x) or f"pi --list-models exited with code {r.returncode}"
    return [], "pi lists no models" if "No models available" in err else err[:600]


def ready_providers(models: list[dict]) -> list[str]:
    return sorted({m["provider"] for m in models})


def pick_model(models: list[dict], preferred: str = "") -> str:
    """The saved model if pi can use it, else a small fast one, else the first. '' when there are none."""
    ids = [m["id"] for m in models]
    if preferred in ids:
        return preferred
    if not ids:
        return ""

    def score(m: dict) -> tuple[int, int, int]:
        name = m["id"].lower()
        fav = next((i for i, f in enumerate(FAVOURITES) if all(part in name for part in re.split(r"[/-]", f))), len(FAVOURITES))
        small = next((i for i, w in enumerate(SMALL) if w in m["model"].lower()), len(SMALL))
        return (any(w in name for w in AVOID), fav, small)

    return min(models, key=score)["id"]


def auth_check(provider: str) -> dict:
    """pi's own readiness check for one provider: {"status": "ready" | "not_ready" | "invalid", ...}."""
    pi = pi_binary()
    if not pi:
        return {"status": "not_ready", "provider": provider, "reason": "pi_not_installed"}
    try:
        r = _run([pi, "auth", "check", "--provider", provider, "--json", "--no-refresh"], timeout=20)
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (OSError, subprocess.TimeoutExpired, ValueError, IndexError):
        return {"status": "not_ready", "provider": provider, "reason": "check_failed"}


def test_connection(model: str) -> dict:
    """One tiny answer from `model`: no session, tools, extensions or context files. {ok, reply | error, seconds}."""
    t0 = time.monotonic()
    pi = pi_binary()

    def done(**kw: object) -> dict:
        return {"model": model, "seconds": round(time.monotonic() - t0, 1), **kw}

    if not pi:
        return done(ok=False, error=f"pi isn't installed. Run `{WIZARD}`.")
    if not model:
        return done(ok=False, error="No model to test: log in to a provider first.")
    cmd = [
        pi, "-p", "--no-session", "--offline", "--model", model, "--thinking", "off",
        "--no-tools", "--no-extensions", "--no-skills", "--no-prompt-templates", "--no-context-files", "--no-mcp",
        "--no-themes", "--", "Reply with exactly one word: ready",
    ]  # fmt: skip
    try:
        with tempfile.TemporaryDirectory() as cwd:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL, env=pi_env(), cwd=cwd)
    except subprocess.TimeoutExpired:
        return done(ok=False, error="No answer within 30 seconds.")
    except OSError as e:
        return done(ok=False, error=f"Couldn't run pi: {e}")
    reply = r.stdout.strip()
    if r.returncode == 0 and reply:
        return done(ok=True, reply=reply[:200])
    err = (r.stderr.strip() or reply or f"pi exited with code {r.returncode}").splitlines()
    return done(ok=False, error=next((x for x in err if x.lower().startswith("error")), err[-1])[:500])


# ------------------------------------------------------------------------------ doctor


def _saved_model() -> str:
    return _setting("teacher_model")


def doctor() -> list[tuple[bool, str, str]]:
    """Checklist lines (ok, label, detail or the command that fixes it)."""
    out: list[tuple[bool, str, str]] = []
    pi = pi_binary()
    nv = node_version()
    if node_ok(nv):
        out.append((True, "Node.js", "v" + ".".join(map(str, nv or ()))))
    elif pi:
        out.append((True, "Node.js", "not needed: pi is already installed"))
    else:
        have = f"v{'.'.join(map(str, nv))} is too old" if nv else "not found"
        out.append((False, "Node.js", f"{have}; pi needs Node 22.19+. Install it from https://nodejs.org (or `nvm install 22`)."))
    if not pi:
        out.append((False, "pi", f"not installed. Run `{WIZARD}`, or `{INSTALL_CMD}`."))
        return out
    version = pi_version(pi)
    out.append((version is not None, "pi", f"{pi} ({version})" if version else f"{pi} doesn't run. Reinstall: `{INSTALL_CMD}`."))
    models, err = list_models(pi)
    providers = ready_providers(models)
    if providers:
        out.append((True, "Providers", ", ".join(providers) + f" (logins in {agent_dir_display()})"))
    else:
        out.append((False, "Providers", f"none logged in ({err}). Run `{WIZARD}`, or `pi auth login <provider>`."))
        return out
    saved = _saved_model()
    if saved and saved in {m["id"] for m in models}:
        out.append((True, "Model", saved))
    else:
        pick = pick_model(models, saved)
        note = f"{saved} isn't available; " if saved else ""
        out.append((True, "Model", f"{note}will use {pick} (change it in Settings → Teacher)"))
    return out


# ------------------------------------------------------------------------------ the wizard

NODE_HELP = """pi needs Node.js 22.19 or newer. Install it one of these ways, then run `second setup teacher` again:
  Any system:     https://nodejs.org/en/download  (official installers)
  nvm:            nvm install 22                  (https://github.com/nvm-sh/nvm)
  macOS:          brew install node
  Debian/Ubuntu:  curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash - && sudo apt-get install -y nodejs
  Fedora:         sudo dnf install nodejs
  Arch:           sudo pacman -S nodejs npm
  Windows:        winget install OpenJS.NodeJS.LTS"""


def manual_steps() -> str:
    return f"""Set up the teacher by hand:
  1. Install Node.js 22.19+ (https://nodejs.org) if you don't have it.
  2. Install pi:            {INSTALL_CMD}
  3. Log in to a provider:  pi auth login <provider>     (e.g. {", ".join(PROVIDER_IDS[:6])})
     or set its API key, e.g. export ANTHROPIC_API_KEY=...  (in the environment Second runs in)
  4. Check:                 pi --list-models
  5. Pick the model in Second: Settings → Teacher → Test connection.
pi keeps logins in {agent_dir_display()} of the user that runs Second.
Or run `{WIZARD}` in a terminal for a guided setup."""


def _ask(prompt: str, default: str = "") -> str:
    try:
        answer = input(prompt).strip()
    except EOFError:
        return default
    return answer or default


def _yes(prompt: str) -> bool:
    return _ask(prompt + " [Y/n] ", "y").lower().startswith("y")


def _print_doctor() -> bool:
    lines = doctor()
    for ok, label, detail in lines:
        print(f"  {'✓' if ok else '✗'} {label}: {detail}")
    return all(ok for ok, _, _ in lines) and len(lines) >= 4


def _install_pi() -> str | None:
    npm = shutil.which("npm")
    if not npm:
        print("npm isn't on your PATH (it comes with Node.js). Install Node.js 22.19+ first.")
        return None
    print(f"$ {INSTALL_CMD}")
    r = subprocess.run([npm, "i", "-g", NPM_PACKAGE], stderr=subprocess.PIPE, text=True)
    if r.returncode != 0:
        sys.stderr.write(r.stderr[-2000:])
        if "EACCES" in r.stderr or "permission denied" in r.stderr.lower():
            print("\nnpm can't write to its global folder. Install into your home folder instead (no sudo needed):")
            print(f"  npm config set prefix ~/.local && {INSTALL_CMD}")
            print("  (and make sure ~/.local/bin is on your PATH)")
            if not _yes("Install into ~/.local now?"):
                return None
            prefix = os.path.expanduser("~/.local")
            print(f"$ npm i -g --prefix {prefix} {NPM_PACKAGE}")
            if subprocess.run([npm, "i", "-g", "--prefix", prefix, NPM_PACKAGE]).returncode != 0:
                return None
        else:
            return None
    pi = pi_binary()
    if not pi:
        try:
            prefix = subprocess.run([npm, "prefix", "-g"], capture_output=True, text=True, timeout=15).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            prefix = ""
        cand = Path(prefix) / "bin" / "pi"
        if cand.is_file():
            pi = str(cand)
            print(f"pi was installed to {cand}, which isn't on your PATH. Add {cand.parent} to PATH, or set SECOND_PI={cand}.")
            os.environ["SECOND_PI"] = pi
    return pi


def _choose_provider(ready: list[str]) -> tuple[str, bool] | None:
    """(provider, use an API key) or None to keep the current logins."""
    print("\nWhich provider should the teacher use?")
    for i, (pid, label, _env) in enumerate(PROVIDERS, 1):
        print(f"  {i:>2}. {pid:<15} {label}{'  (logged in)' if pid in ready else ''}")
    key_n = len(PROVIDERS) + 1
    print(f"  {key_n:>2}. Paste an API key for one of these")
    if ready:
        print(f"   0. Keep what's already logged in ({', '.join(ready)})")
    print("  Or type any other pi provider id.")
    while True:
        a = _ask("Choice: ", "0" if ready else "")
        if a == "0" and ready:
            return None
        if a.isdigit() and 1 <= int(a) <= len(PROVIDERS):
            return PROVIDERS[int(a) - 1][0], False
        if a == str(key_n):
            p = _ask(f"Provider id for the key [{PROVIDER_IDS[0]}]: ", PROVIDER_IDS[0])
            return p, True
        if re.fullmatch(r"[a-z0-9][a-z0-9._-]*", a):
            return a, False
        print("Type a number from the list.")


def _choose_model(models: list[dict], suggested: str) -> str:
    print(f"\nModels you can use ({len(models)}):")
    for i, m in enumerate(models, 1):
        print(f"  {i:>3}. {m['id']}{'   ← suggested' if m['id'] == suggested else ''}")
    ids = {m["id"] for m in models}
    while True:
        a = _ask(f"Model for the teacher [{suggested}]: ", suggested)
        if a.isdigit() and 1 <= int(a) <= len(models):
            return models[int(a) - 1]["id"]
        if a in ids:
            return a
        print("Type a number from the list or a model id exactly as shown.")


def setup_interactive() -> int:
    """`second setup teacher`: install pi if needed, log in to a provider, pick and test a model."""
    print("Setting up the teacher (it talks to a language model through pi: https://pi.dev)\n")
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        ready = _print_doctor()
        print()
        print("All set." if ready else manual_steps())
        return 0 if ready else 1
    pi = pi_binary()
    if not pi:
        nv = node_version()
        if not node_ok(nv):
            print(f"Node.js: {'v' + '.'.join(map(str, nv)) + ' is too old' if nv else 'not found'}.")
            print(NODE_HELP)
            return 1
        if not _yes(f"pi isn't installed. Install pi with {INSTALL_CMD}?"):
            print("\n" + manual_steps())
            return 1
        pi = _install_pi()
        if not pi:
            print("\nInstalling pi failed. " + manual_steps())
            return 1
    print(f"✓ pi: {pi} ({pi_version(pi) or 'unknown version'})")

    models, err = list_models(pi)
    ready = ready_providers(models)
    print(f"✓ Logged in: {', '.join(ready)}" if ready else f"✗ No provider logged in yet ({err})")
    while True:
        choice = _choose_provider(ready)
        if choice is None:
            break
        provider, with_key = choice
        cmd = [pi, "auth", "login", provider] + (["--api-key"] if with_key else [])
        print(f"$ {' '.join(['pi', *cmd[1:]])}")
        rc = subprocess.run(cmd, env=pi_env()).returncode
        models, err = list_models(pi)
        ready = ready_providers(models)
        if rc == 0 and provider in ready:
            print(f"✓ Logged in to {provider}")
            break
        print(f"✗ {provider} isn't ready ({err or 'login failed or was cancelled'}).")
        if not _yes("Try again?"):
            break
    if not models:
        print("\nNo models available, so the teacher can't run yet.\n" + manual_steps())
        return 1

    from coach import db

    db.init()
    saved = db.setting("teacher_model")
    model = _choose_model(models, pick_model(models, saved))
    db.set_settings({"teacher_model": model})
    print(f"✓ Saved {model} as the teacher's model ({db.DB_PATH})")

    print("Testing it with a tiny question…")
    r = test_connection(model)
    if r["ok"]:
        print(f"✓ {model} answered in {r['seconds']}s: {r['reply']}")
        print("\nThe teacher is ready. Open a game or the analysis board and press “Ask the teacher”.")
        return 0
    print(f"✗ {model} failed: {r['error']}")
    print("Try another model in Settings → Teacher, or run this again.")
    return 1
