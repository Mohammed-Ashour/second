"""Boot smoke tests: the home page and a render pass over every hash route."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

pytest.importorskip("playwright")

from _support import ALLOWED_ERROR_SUBSTRINGS, ROUTES
from playwright.sync_api import Browser, Page, expect

pytestmark = pytest.mark.e2e

_VIEW_READY = (
    "() => { const v = document.getElementById('view');"
    " return v && v.textContent.trim().length > 20 && !v.textContent.includes('Loading…'); }"
)


def _capture(pg: Page) -> list[str]:
    errors: list[str] = []
    pg.on("console", lambda m: errors.append(f"console.error: {m.text}") if m.type == "error" else None)
    pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    return errors


def test_boot_home(page: Page, base_url: str, assert_no_errors: Callable[[Page], None]) -> None:
    page.goto(f"{base_url}/#/home", wait_until="load")
    expect(page.locator("#view")).not_to_be_empty()
    assert page.title() == "Second"
    brand = page.locator(".side .brand")
    expect(brand).to_be_visible()
    expect(brand).to_contain_text("Second")
    assert_no_errors(page)


def test_all_routes_render(browser: Browser, base_url: str, seed_games: dict[str, Any]) -> None:
    assert seed_games["added"] == 2
    ctx = browser.new_context(viewport={"width": 1280, "height": 800})
    try:
        for route in ROUTES:
            pg = ctx.new_page()
            errors = _capture(pg)
            try:
                pg.goto(f"{base_url}/#/{route}", wait_until="load")
                pg.wait_for_function(_VIEW_READY, timeout=20000)
                bad = [e for e in errors if not any(a in e for a in ALLOWED_ERROR_SUBSTRINGS)]
                assert not bad, f"{route}: browser errors:\n  " + "\n  ".join(bad)
            finally:
                pg.close()
    finally:
        ctx.close()
