"""Finding and connecting pi, with a fake `pi` script on PATH (no network, no real pi)."""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from coach import db, pi_setup, teacher

FAKE_PI = r"""#!/bin/sh
# A stand-in for pi. FAKE_PI_MODE: models (logged in) | none (no providers) | fail (answers with an error)
case "$1" in
  --version) echo "1.10.0"; exit 0 ;;
  --list-models)
    if [ "$FAKE_PI_MODE" = none ]; then
      echo "Warning: No models available. Use /login to log into a provider via OAuth or API key. See:" >&2
      echo "No models available. Use /login to log into a provider via OAuth or API key. See:"
      exit 0
    fi
    echo "Warning: catalog refresh skipped" >&2
    echo "provider    model                context  max-out  thinking  images"
    echo "anthropic   claude-opus-9        1M       128K     yes       yes"
    echo "anthropic   claude-haiku-9       200K     64K      yes       yes"
    echo "openrouter  some-free-flash      128K     8K       no        no"
    echo ""
    exit 0 ;;
  auth) echo '{"status":"ready","provider":"anthropic","authType":"api_key"}'; exit 0 ;;
  -p)
    if [ "$FAKE_PI_MODE" = fail ]; then
      echo "Error: 401 invalid x-api-key" >&2
      exit 1
    fi
    echo "ready"; exit 0 ;;
esac
exit 3
"""


@pytest.fixture
def fake_pi(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    pi = bindir / "pi"
    pi.write_text(FAKE_PI)
    pi.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("FAKE_PI_MODE", "models")
    monkeypatch.delenv("SECOND_PI", raising=False)
    return pi


@pytest.fixture(autouse=True)
def fresh_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(db._local, "conn", None, raising=False)
    db.init()
    teacher.refresh_models()
    teacher._versions.clear()
    teacher._last_test = 0.0
    teacher._last_refresh = 0.0
    yield
    teacher.refresh_models()
    teacher._versions.clear()
    teacher._last_test = 0.0
    teacher._last_refresh = 0.0


def no_pi(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir(exist_ok=True)
    monkeypatch.setenv("PATH", str(empty))
    monkeypatch.setenv("HOME", str(empty))  # no ~/.local/bin/pi either
    monkeypatch.delenv("SECOND_PI", raising=False)


def test_parse_models_by_header() -> None:
    out = (
        "Warning: something\n"
        "model           provider  thinking  context\n"
        "deepseek-chat   deepseek  no        128K\n"
        "gpt-mini        openai    yes       400K\n"
    )
    assert pi_setup.parse_models(out) == [
        {"id": "deepseek/deepseek-chat", "provider": "deepseek", "model": "deepseek-chat", "thinking": False},
        {"id": "openai/gpt-mini", "provider": "openai", "model": "gpt-mini", "thinking": True},
    ]
    assert pi_setup.parse_models("No models available.\n") == []


def test_parse_models_empty_cell() -> None:
    out = "provider  model   context  max-out  thinking  images\nfoo       bar     1M                yes       no\n"
    assert pi_setup.parse_models(out) == [{"id": "foo/bar", "provider": "foo", "model": "bar", "thinking": True}]


def test_list_models_with_fake_pi(fake_pi: Path) -> None:
    models, err = pi_setup.list_models()
    assert err == ""
    assert [m["id"] for m in models] == ["anthropic/claude-opus-9", "anthropic/claude-haiku-9", "openrouter/some-free-flash"]
    assert pi_setup.ready_providers(models) == ["anthropic", "openrouter"]


def test_status_without_pi(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    no_pi(monkeypatch, tmp_path)
    s = teacher.status()
    assert s["ready"] is False
    assert s["code"] == "no_pi"
    assert s["pi_path"] is None
    assert s["install"]["wizard"] == "second setup teacher"
    assert "@earendil-works/pi-coding-agent" in s["install"]["npm"]
    assert s["models"] == []


def test_status_no_providers(fake_pi: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_PI_MODE", "none")
    s = teacher.status()
    assert s["ready"] is False
    assert s["code"] == "no_providers"
    assert s["pi_path"] == str(fake_pi)
    assert s["version"] == "1.10.0"
    assert s["list_error"] == "pi lists no models"
    assert s["ready_providers"] == []


def test_status_auto_picks_without_saving(fake_pi: Path) -> None:
    db.set_settings({"teacher_model": "opencode-go/gone-model"})
    s = teacher.status()
    assert s["ready"] is True and s["code"] is None
    assert s["model"] == "anthropic/claude-haiku-9"  # small and fast, not the "free" one, not the big one
    assert s["saved_model"] == "opencode-go/gone-model"
    assert s["auto_picked"] is True
    assert s["default_model_available"] is False
    assert db.setting("teacher_model") == "opencode-go/gone-model"  # status must not persist the pick
    assert {p["id"]: p["ready"] for p in s["providers"]}["anthropic"] is True
    assert teacher.status()["auto_picked"] is True  # still auto-picked: nothing was saved


def test_effective_model_saves_the_pick(fake_pi: Path) -> None:
    db.set_settings({"teacher_model": "opencode-go/gone-model"})
    assert teacher.effective_model() == "anthropic/claude-haiku-9"
    assert db.setting("teacher_model") == "anthropic/claude-haiku-9"  # a real ask persists the auto-pick


def test_empty_default_means_auto(fake_pi: Path) -> None:
    assert db.DEFAULT_SETTINGS["teacher_model"] == ""
    assert teacher.effective_model() == "anthropic/claude-haiku-9"


def test_pick_keeps_an_available_choice() -> None:
    ms = [{"id": "a/big", "provider": "a", "model": "big"}, {"id": "a/mini", "provider": "a", "model": "mini"}]
    assert pi_setup.pick_model(ms, "a/big") == "a/big"
    assert pi_setup.pick_model(ms, "") == "a/mini"
    assert pi_setup.pick_model([], "a/big") == ""


def test_test_connection_ok_and_error(fake_pi: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    r = pi_setup.test_connection("anthropic/claude-haiku-9")
    assert r["ok"] is True and r["reply"] == "ready"
    monkeypatch.setenv("FAKE_PI_MODE", "fail")
    r = pi_setup.test_connection("anthropic/claude-haiku-9")
    assert r["ok"] is False
    assert "401" in r["error"]
    assert isinstance(r["seconds"], float)


def test_test_connection_without_pi(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    no_pi(monkeypatch, tmp_path)
    r = pi_setup.test_connection("x/y")
    assert r["ok"] is False and "second setup teacher" in r["error"]


def test_pi_binary_env_override(fake_pi: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    other = tmp_path / "other-pi"
    other.write_text(FAKE_PI)
    other.chmod(0o755)
    monkeypatch.setenv("SECOND_PI", str(other))
    assert pi_setup.pi_binary() == str(other)
    monkeypatch.delenv("SECOND_PI")
    db.set_settings({"teacher_pi_path": str(other)})
    assert pi_setup.pi_binary() == str(other)
    db.set_settings({"teacher_pi_path": ""})
    assert pi_setup.pi_binary() == str(fake_pi)


def test_agent_dir_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("SECOND_PI_AGENT_DIR", str(tmp_path / "agent"))
    assert pi_setup.agent_dir() == str(tmp_path / "agent")
    assert pi_setup.pi_env()["PI_CODING_AGENT_DIR"] == str(tmp_path / "agent")


def test_refresh_and_test_endpoints(fake_pi: Path) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.include_router(teacher.router)
    c = TestClient(app)
    assert c.post("/api/teacher/refresh").json()["ready"] is True
    r = c.post("/api/teacher/test", json={}).json()
    assert r["ok"] is True and r["model"] == "anthropic/claude-haiku-9"


def test_test_endpoint_rejects_unknown_model(fake_pi: Path) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.include_router(teacher.router)
    c = TestClient(app)
    r = c.post("/api/teacher/test", json={"model": "no/such-model"})
    assert r.status_code == 400
    assert r.json()["detail"] == "Model not available in pi: no/such-model"


def test_test_endpoint_honors_daily_cap(fake_pi: Path) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.include_router(teacher.router)
    c = TestClient(app)
    now = int(time.time())
    db.connect().execute(
        "INSERT INTO teacher_chats(id, title, epd, fen, model, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
        ("c1", "t", "epd", "fen", "anthropic/claude-haiku-9", now, now),
    )
    db.connect().execute(
        "INSERT INTO teacher_messages(chat_id, role, content, created_at) VALUES (?,?,?,?)",
        ("c1", "assistant", "hi", now),
    )
    db.connect().commit()
    db.set_settings({"teacher_daily_cap": "1"})
    r = c.post("/api/teacher/test", json={})
    assert r.status_code == 429
    assert r.json()["detail"] == "Daily limit of 1 answers reached. Change it in Settings."


def test_test_endpoint_rate_limited(fake_pi: Path) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.include_router(teacher.router)
    c = TestClient(app)
    assert c.post("/api/teacher/test", json={}).status_code == 200
    r = c.post("/api/teacher/test", json={})
    assert r.status_code == 429
    assert r.json()["detail"] == "Wait a few seconds before testing again."


def test_refresh_is_throttled(fake_pi: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.include_router(teacher.router)
    c = TestClient(app)
    assert c.post("/api/teacher/refresh").json()["ready"] is True
    calls = 0
    real = teacher.refresh_models

    def counting() -> None:
        nonlocal calls
        calls += 1
        real()

    monkeypatch.setattr(teacher, "refresh_models", counting)
    r = c.post("/api/teacher/refresh").json()
    assert r["ready"] is True
    assert calls == 0  # throttled: cache kept, no pi spawn


def test_doctor_and_non_tty_setup(fake_pi: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lines = pi_setup.doctor()
    assert [label for _, label, _ in lines] == ["Node.js", "pi", "Providers", "Model"]
    assert all(ok for ok, _, _ in lines)
    assert pi_setup.setup_interactive() == 0  # pytest's stdin isn't a terminal: prints the checklist instead
    assert "✓ pi" in capsys.readouterr().out
