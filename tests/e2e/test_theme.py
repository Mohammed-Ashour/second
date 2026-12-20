"""Theme tests: the pre-paint default and persistence of picks made in Settings."""

from __future__ import annotations

from collections.abc import Callable

import pytest

pytest.importorskip("playwright")

from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def _theme(page: Page) -> str:
    return str(page.evaluate("document.documentElement.dataset.theme"))


def test_default_theme_is_study(page: Page, base_url: str, assert_no_errors: Callable[[Page], None]) -> None:
    # A fresh context (the page fixture provides one) has no saved theme.
    page.goto(f"{base_url}/#/home", wait_until="load")
    assert _theme(page) == "study"

    page.goto(f"{base_url}/#/settings", wait_until="load")
    expect(page.locator("#view")).to_contain_text("Theme")

    page.get_by_text("Study Light", exact=True).click()
    expect(page.locator("html")).to_have_attribute("data-theme", "study-light")
    assert page.evaluate("localStorage.getItem('theme')") == "study-light"

    page.reload(wait_until="load")
    assert _theme(page) == "study-light"
    expect(page.locator("#view")).to_contain_text("Theme")

    page.get_by_text("Mocha", exact=True).click()
    expect(page.locator("html")).to_have_attribute("data-theme", "mocha")
    assert page.evaluate("localStorage.getItem('theme')") == "mocha"
    assert_no_errors(page)
