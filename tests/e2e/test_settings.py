"""Settings tests: the Stockfish card and the Teacher card (with and without pi)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

pytest.importorskip("playwright")

from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def test_settings_stockfish_section(page: Page, base_url: str, assert_no_errors: Callable[[Page], None]) -> None:
    page.goto(f"{base_url}/#/settings", wait_until="load")
    card = page.locator(".card", has_text="Analysis engine")
    expect(card).to_be_visible()
    # Either Stockfish is found, or a download button is offered. Never click it
    # (it hits the network).
    assert (card.locator("text=Found:").count() > 0
            or card.get_by_role("button", name="Download Stockfish").count() > 0)
    assert_no_errors(page)


def test_settings_teacher_checklist_with_fake_pi(page: Page, base_url: str, assert_no_errors: Callable[[Page], None]) -> None:
    page.goto(f"{base_url}/#/settings", wait_until="load")
    check = page.locator("#t-check")
    expect(check).to_contain_text("9.9.9", timeout=15000)  # the fake version
    expect(check).to_contain_text("fakeprov")              # the logged-in provider
    expect(check).to_contain_text("fakeprov/fake-model-1")  # the picked model

    test_btn = page.locator("#t-test")
    expect(test_btn).to_be_enabled()
    test_btn.click()
    out = page.locator("#t-test-out")
    expect(out).to_contain_text("answered", timeout=15000)
    expect(out).to_contain_text("ready")
    assert_no_errors(page)


def test_teacher_missing_pi(page: Page, no_pi_server: dict[str, Any], assert_no_errors: Callable[[Page], None]) -> None:
    base = no_pi_server["base"]

    # Settings → Teacher card shows the setup command with a Copy button.
    page.goto(f"{base}/#/settings", wait_until="load")
    card = page.locator("#t-card")
    expect(card).to_contain_text("second setup teacher", timeout=15000)
    expect(card.locator("button:has-text('Copy')").first).to_be_visible()

    # The teacher panel (opened from a board page) shows the same command.
    page.goto(f"{base}/#/openings", wait_until="load")
    expect(page.locator("#teacher-btn")).to_be_visible(timeout=15000)
    page.locator("#teacher-btn").click()
    expect(page.locator("#tc-copy")).to_be_visible(timeout=15000)
    expect(page.locator("#tc-msgs")).to_contain_text("second setup teacher")
    assert_no_errors(page)
