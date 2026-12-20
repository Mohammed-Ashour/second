"""PGN import through the Settings UI, then the Games list shows the games."""

from __future__ import annotations

from collections.abc import Callable

import pytest

pytest.importorskip("playwright")

from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e

UI_PGN = """[Event "UI game 1"]
[Site "?"]
[Date "2024.02.01"]
[Round "1"]
[White "UIAlice"]
[Black "UIBob"]
[Result "1/2-1/2"]

1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 1/2-1/2

[Event "UI game 2"]
[Site "?"]
[Date "2024.02.02"]
[Round "2"]
[White "UICarol"]
[Black "UIDave"]
[Result "1-0"]

1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 1-0
"""


def test_pgn_import_and_games_list(page: Page, base_url: str, assert_no_errors: Callable[[Page], None]) -> None:
    page.goto(f"{base_url}/#/settings", wait_until="load")
    page.locator("#p-text").fill(UI_PGN)
    page.locator("#p-color").select_option("w")
    page.locator("#p-go").click()

    out = page.locator("#p-out")
    expect(out).to_contain_text("2 new games imported", timeout=20000)

    page.goto(f"{base_url}/#/games", wait_until="load")
    expect(page.locator("#view")).to_contain_text("UIBob", timeout=15000)
    expect(page.locator("#view")).to_contain_text("UIDave")
    assert_no_errors(page)
