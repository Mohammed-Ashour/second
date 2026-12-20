"""Fixtures for Second's Playwright end-to-end tests.

Run:  uv run --locked pytest -q -m e2e tests/e2e

The normal ``uv run pytest -q`` run skips this folder via the ``e2e`` marker in
pyproject's pytest addopts, and every test module also has a module-level
``pytest.importorskip("playwright")``. Browser selection: PLAYWRIGHT_CHROMIUM if
set, else /usr/bin/chromium if present, else Playwright's bundled Chromium.

Every server runs on a random free port with a throwaway SECOND_DATA_DIR — never
the real data dir and never port 8765. SECOND_PI points at a fake `pi` so the
teacher setup can be exercised without a network or any real login.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from _support import (
    ALLOWED_ERROR_SUBSTRINGS,
    CHROMIUM,
    SEED_PGN,
    attach_error_capture,
    http_json,
    minimal_bin_dir,
    page_errors,
    start_server,
    stop_server,
    write_fake_pi,
)

if TYPE_CHECKING:
    from playwright.sync_api import Browser, Page


# `pytest.importorskip` at conftest *module level* aborts collection instead of
# skipping, so gate playwright here as an autouse session fixture (a clean skip).
@pytest.fixture(scope="session", autouse=True)
def _require_playwright() -> None:
    pytest.importorskip("playwright")


@pytest.fixture(scope="session")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    data_dir = tmp_path_factory.mktemp("second-e2e")
    fake_pi = write_fake_pi(data_dir)
    info = start_server(data_dir, {"SECOND_PI": str(fake_pi)})
    info["fake_pi"] = fake_pi
    yield info
    stop_server(info)


@pytest.fixture(scope="session")
def base_url(server: dict[str, Any]) -> str:
    return str(server["base"])


@pytest.fixture(scope="session")
def seed_games(base_url: str) -> dict[str, Any]:
    r = http_json(base_url, "/api/import/pgn", "POST",
                  {"pgn": SEED_PGN, "source": "pgn", "color": "w"})
    assert r["added"] == 2, f"seed import failed: {r}"
    return {"added": r["added"], "opponents": ["SeedOpponentA", "SeedOpponentB"]}


@pytest.fixture(scope="session")
def browser() -> Iterator[Browser]:
    from playwright.sync_api import sync_playwright

    executable = os.environ.get("PLAYWRIGHT_CHROMIUM")
    if not executable and os.path.isfile(CHROMIUM):
        executable = CHROMIUM
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=executable) if executable else p.chromium.launch()
        try:
            yield b
        finally:
            b.close()


def _attach_error_capture(pg: Page) -> Page:
    return attach_error_capture(pg)


@pytest.fixture()
def page(browser: Browser) -> Iterator[Page]:
    ctx = browser.new_context(viewport={"width": 1280, "height": 800})
    pg = _attach_error_capture(ctx.new_page())
    pg.set_default_timeout(15000)
    yield pg
    ctx.close()


@pytest.fixture()
def assert_no_errors() -> Callable[[Page], None]:
    def _check(pg: Page) -> None:
        errors = page_errors(pg)
        bad = [e for e in errors if not any(a in e for a in ALLOWED_ERROR_SUBSTRINGS)]
        assert not bad, "browser errors:\n  " + "\n  ".join(bad)
    return _check


# A second, function-scoped server where `pi` is missing entirely: SECOND_PI is a
# dead path, PATH is a minimal bin dir without `pi`, and HOME is a fresh dir so
# ~/.local/bin/pi and ~/.npm-global/bin/pi don't exist either.
@pytest.fixture()
def no_pi_server(tmp_path: Path) -> Iterator[dict[str, Any]]:
    data_dir = tmp_path / "no-pi"
    data_dir.mkdir()
    bin_dir = minimal_bin_dir(tmp_path)
    home = tmp_path / "home"
    home.mkdir()
    info = start_server(data_dir, {
        "SECOND_PI": str(data_dir / "missing-pi"),
        "PATH": str(bin_dir),
        "HOME": str(home),
    })
    yield info
    stop_server(info)
