"""Keyboard play on the shared board (board.js): one tab stop, arrow keys between squares, Enter to pick up and put
down, Escape to cancel, page shortcuts kept out while the board has focus, and moves announced in a live region.
Also the Games list for games played here: their real opening and "Played here", never "vs Pawn"."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

pytest.importorskip("playwright")

from _support import http_json
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def focused_square(page: Page) -> str | None:
    return page.evaluate("document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.sq || null : null")


def tab_into_board(page: Page, board: str, limit: int = 80) -> None:
    for _ in range(limit):
        page.keyboard.press("Tab")
        if page.evaluate(f"!!document.activeElement.closest('{board}')"):
            return
    raise AssertionError(f"Tab never reached {board}")


def test_keyboard_move_on_the_analysis_board(page: Page, base_url: str) -> None:
    page.goto(f"{base_url}/#/analysis", wait_until="load")
    grid = page.locator("#an-board [role=grid]")
    expect(grid).to_have_attribute("aria-label", "Chess board, White at the bottom")
    expect(page.locator("#an-board [data-sq][tabindex='0']")).to_have_count(1)  # one tab stop for the whole board
    expect(page.locator("#an-board [data-sq='e2']")).to_have_attribute("aria-label", "e2, white pawn")
    expect(page.locator("#an-moves")).to_contain_text("No moves yet")

    tab_into_board(page, "#an-board")
    assert focused_square(page) == "a1"  # bottom-left from White's side
    page.keyboard.press("ArrowUp")
    for _ in range(4):
        page.keyboard.press("ArrowRight")
    assert focused_square(page) == "e2"
    page.keyboard.press("ArrowLeft")  # inside the board this moves focus; it must not step back through the moves
    page.keyboard.press("ArrowRight")
    assert focused_square(page) == "e2"

    # Escape puts a picked-up piece back.
    e2 = page.locator("#an-board [data-sq='e2']")
    page.keyboard.press("Enter")
    expect(e2).to_have_attribute("aria-label", "e2, white pawn, picked up")
    page.keyboard.press("Escape")
    expect(e2).to_have_attribute("aria-label", "e2, white pawn")

    page.keyboard.press("Enter")
    expect(page.locator("#an-board [data-sq='e4']")).to_have_attribute("aria-label", "e4, empty, can move here")
    page.keyboard.press("ArrowUp")
    page.keyboard.press("ArrowUp")
    assert focused_square(page) == "e4"
    page.keyboard.press("Enter")

    expect(page.locator("#an-board [data-sq='e4']")).to_have_attribute("aria-label", "e4, white pawn, last move")
    expect(page.locator("#an-moves .an-mv")).to_have_count(1)
    expect(page.locator("#an-moves")).to_contain_text("e4")
    expect(page.locator("#board-live")).to_have_text("You played white pawn e2 to e4")
    assert focused_square(page) == "e4"  # focus survives the re-render

    # Leave the board: the page's arrow keys work again (back to the start position).
    page.locator("#an-flip").focus()
    page.keyboard.press("ArrowLeft")
    expect(page.locator("#an-board [data-sq='e2']")).to_have_attribute("aria-label", "e2, white pawn")


def test_games_list_for_games_played_here(page: Page, no_pi_server: dict[str, Any],
                                          assert_no_errors: Callable[[Page], None]) -> None:
    base = no_pi_server["base"]
    saved = http_json(base, "/api/play/save", "POST",
                      {"moves": ["e2e4", "e7e5", "g1f3", "b8c6", "f1b5"], "color": "w", "level": "club", "result": "*"})
    assert saved["saved"]
    games = http_json(base, "/api/games?platform=local")["games"]
    assert games[0]["opening"] == "Ruy Lopez" and games[0]["black"] == "Pawn (club)"

    page.goto(f"{base}/#/games", wait_until="load")
    row = page.locator(".game-list tr.click").first
    expect(row).to_contain_text("Pawn (club)")
    expect(row).to_contain_text("Ruy Lopez")
    expect(row).to_contain_text("Played here")
    expect(page.locator(".game-list")).not_to_contain_text("vs Pawn")
    assert_no_errors(page)
