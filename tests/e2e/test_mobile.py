"""Mobile navigation: bottom nav visible, groups navigate, no horizontal overflow."""

from __future__ import annotations

from collections.abc import Callable

import pytest

pytest.importorskip("playwright")

from _support import ALLOWED_ERROR_SUBSTRINGS, attach_error_capture, page_errors
from playwright.sync_api import Browser, Locator, Page, expect

pytestmark = pytest.mark.e2e


def _nav_via_dialog(pg: Page, nav: Locator, group: str, link_name: str, expected_hash: str) -> None:
    nav.get_by_role("button", name=group).click()
    menu = pg.locator("#destinations")
    expect(menu).to_be_visible()
    menu.get_by_role("link", name=link_name).click()
    pg.wait_for_function(f"() => location.hash === '{expected_hash}'")


def test_mobile_navigation(browser: Browser, base_url: str, assert_no_errors: Callable[[Page], None]) -> None:
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    pg = ctx.new_page()
    attach_error_capture(pg)
    pg.set_default_timeout(15000)
    try:
        pg.goto(f"{base_url}/#/home", wait_until="load")
        nav = pg.locator("#bottom-nav")
        expect(nav).to_be_visible()

        # No horizontal-scroll overflow on home.
        fits = pg.evaluate("document.scrollingElement.scrollWidth <= window.innerWidth + 1")
        assert fits, (
            f"horizontal overflow: scrollWidth={pg.evaluate('document.scrollingElement.scrollWidth')} "
            f"innerWidth={pg.evaluate('window.innerWidth')}"
        )

        # Play is a direct link; Train/Study/Review open a destinations dialog.
        nav.get_by_role("link", name="Play").click()
        pg.wait_for_function("() => location.hash === '#/play'")

        _nav_via_dialog(pg, nav, "Train", "Puzzles", "#/drills")
        _nav_via_dialog(pg, nav, "Study", "Saved", "#/saved")
        _nav_via_dialog(pg, nav, "Review", "Games", "#/games")

        bad = [e for e in page_errors(pg) if not any(a in e for a in ALLOWED_ERROR_SUBSTRINGS)]
        assert not bad, "browser errors:\n  " + "\n  ".join(bad)
        assert_no_errors(pg)
    finally:
        ctx.close()
