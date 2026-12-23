from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from coach import db
from coach.analysis import Analyser, Service


@pytest.fixture(autouse=True)
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "coach.db")
    monkeypatch.setattr(db._local, "conn", None, raising=False)
    db.init()


@pytest.fixture
def client() -> TestClient:
    from coach.app import app

    return TestClient(app)  # no `with`: the lifespan (workers, sync thread) stays off


def test_spec_covers_every_default_setting() -> None:
    assert set(db.SETTING_SPEC) == set(db.DEFAULT_SETTINGS)


@pytest.mark.parametrize(
    "values",
    [
        {"sf_depth": "12"},
        {"sf_depth": 12},
        {"sf_depth": 12.0},
        {"workers": 2, "auto_sync_hours": 1.5, "teacher_thinking": "high", "drill_backlog": "all"},
    ],
)
def test_valid_settings_are_stored_normalised(client: TestClient, values: dict[str, Any]) -> None:
    r = client.post("/api/settings", json=values)
    assert r.status_code == 200, r.text
    stored = client.get("/api/settings").json()
    for k, v in values.items():
        assert stored[k] == (str(int(v)) if isinstance(v, float) and v.is_integer() else str(v))


def test_valid_float_and_int_forms() -> None:
    clean, errors = db.validate_settings({"sf_depth": " 12 ", "auto_sync_hours": "6.0", "workers": 3.0})
    assert errors == {}
    assert clean == {"sf_depth": "12", "auto_sync_hours": "6", "workers": "3"}


@pytest.mark.parametrize(
    "bad",
    [
        {"workers": "abc"},
        {"workers": 0},
        {"workers": True},
        {"workers": 17},
        {"sf_depth": 99},
        {"sf_depth": 7},
        {"sf_depth": "12.5"},
        {"sf_depth": "nan"},
        {"auto_sync_hours": "nan"},
        {"auto_sync_hours": "inf"},
        {"auto_sync_hours": -1},
        {"auto_sync_hours": 9999},
        {"drill_backlog": "weird"},
        {"teacher_thinking": "bogus"},
        {"teacher_memory": "yes"},
        {"teacher_questions": 1},
        {"teacher_daily_cap": -1},
        {"drill_recent_games": 4},
        {"teacher_notes": "x" * 4001},
        {"pgn_names": 123},
        {"sf_hash_mb": 15},
    ],
)
def test_invalid_settings_rejected_and_nothing_persisted(client: TestClient, bad: dict[str, Any]) -> None:
    before = db.get_settings()
    r = client.post("/api/settings", json={**bad, "stockfish_path": "/should/not/stick"})
    assert r.status_code == 422, r.text
    errors = r.json()["detail"]["errors"]
    assert set(errors) == {next(iter(bad))}, r.text
    assert db.get_settings() == before


def test_unknown_keys_ignored_and_token_set_passthrough(client: TestClient) -> None:
    assert client.post("/api/settings", json={"nonsense": "x", "sf_depth": "18"}).status_code == 200
    stored = client.get("/api/settings").json()
    assert "nonsense" not in stored and stored["sf_depth"] == "18"

    assert client.post("/api/settings", json={"lichess_token": "tok123"}).status_code == 200
    r = client.post("/api/settings", json={"lichess_token": "set", "sf_depth": "16"})
    assert r.status_code == 200, r.text
    assert db.setting("lichess_token") == "tok123"
    assert db.setting("sf_depth") == "16"


def test_workers_change_note(client: TestClient) -> None:
    # Arrange a known starting value, independent of the host CPU count.
    set_stored("workers", "1")

    # Act
    r = client.post("/api/settings", json={"workers": 2})
    # Assert
    assert r.json()["note"]
    assert client.post("/api/settings", json={"workers": 2}).json()["note"] == ""


def set_stored(key: str, value: str) -> None:
    c = db.connect()
    c.execute("UPDATE settings SET value = ? WHERE key = ?", (value, key))
    c.commit()


@pytest.mark.parametrize(
    ("key", "stored", "expected_int", "expected_float"),
    [
        ("workers", "abc", int(db.DEFAULT_SETTINGS["workers"]), None),
        ("sf_depth", "", 14, None),
        ("sf_threads", "x", 1, None),
        ("sf_hash_mb", "nan", 32, None),
        ("workers", "999", 16, None),
        ("workers", "0", 1, None),
        ("sf_depth", "99", 30, None),
        ("sf_depth", "2", 8, None),
        ("sf_depth", "12.5", 14, None),
        ("drill_recent_games", "abc", 30, None),
        ("auto_sync_hours", "x", None, 6.0),
        ("auto_sync_hours", "9999", None, 168.0),
        ("auto_sync_hours", "-5", None, 0.0),
        ("auto_sync_hours", "1.5", None, 1.5),
    ],
)
def test_stored_garbage_reads_defensively(key: str, stored: str, expected_int: int | None, expected_float: float | None) -> None:
    set_stored(key, stored)
    if expected_int is not None:
        assert db.setting_int(key) == expected_int
    if expected_float is not None:
        assert db.setting_float(key) == expected_float


def test_worker_startup_survives_garbage_workers() -> None:
    set_stored("workers", "abc")
    svc = Service()
    try:
        svc.start()  # reads workers before spawning; must not raise
        assert len(svc.workers) >= 1
    finally:
        svc.shutdown()
        for t in svc.workers:
            t.join(timeout=5)


def test_engine_configure_survives_garbage_threads_and_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    import chess
    import chess.engine

    from coach import analysis

    set_stored("sf_threads", "many")
    set_stored("sf_hash_mb", "")
    configured: dict[str, int] = {}

    class FakeEngine:
        def configure(self, opts: dict[str, int]) -> None:
            configured.update(opts)

    monkeypatch.setattr(analysis, "stockfish_path", lambda: "/fake/stockfish")
    monkeypatch.setattr(chess.engine.SimpleEngine, "popen_uci", staticmethod(lambda path: FakeEngine()))

    Analyser(Service().pawn)._engine()
    assert configured == {"Threads": 1, "Hash": 32}


def test_sync_loop_survives_bad_settings_read(monkeypatch: pytest.MonkeyPatch) -> None:
    svc = Service()

    waits: list[float] = []

    def fake_wait(timeout: float) -> bool:
        waits.append(timeout)
        return len(waits) > 1  # one iteration, then stop

    monkeypatch.setattr(svc.stop, "wait", fake_wait)
    monkeypatch.setattr(db, "setting_float", lambda key: (_ for _ in ()).throw(RuntimeError("boom")))

    svc._sync_loop()  # must log and exit via stop, not raise
    assert svc.last_error.startswith("Auto-sync:")
