"""Game-review replies and the evaluation meter track the displayed position."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import chess
import pytest

pytest.importorskip("playwright")

from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def test_game_replies_and_evaluation(page: Page, base_url: str, assert_no_errors: Callable[[Page], None]) -> None:
    # Fool's mate supplies replies for both colours, a missing evaluation and a terminal position.
    board = chess.Board()
    moves: list[dict[str, Any]] = []
    for ply, uci in enumerate(["f2f3", "e7e5", "g2g4", "d8h4"]):
        moves.append({"ply": ply, "fen": board.fen(), "uci": uci, "san": board.san(chess.Move.from_uci(uci)),
                      "best": uci, "best_san": board.san(chess.Move.from_uci(uci)), "by_user": int(board.turn),
                      "class": "good", "loss": 0, "wp_white": [0.5, 0.3, None, 0.01][ply]})
        board.push_uci(uci)
    game = {"id": "test:eval", "white": "Alice", "black": "Bob", "result": "0-1", "user_color": "w",
            "user_score": 0, "analysed": 1, "moves": " ".join(m["uci"] for m in moves), "moves_detail": moves,
            "final_wp_white": 0, "time_class": "blitz", "platform": "pgn", "played_at": 0}
    page.route("**/api/games/test%3Aeval", lambda route: route.fulfill(json=game))
    page.goto(f"{base_url}/#/game/test%3Aeval?ply=0", wait_until="load")
    meter = page.locator("#g-evalbar")
    reply = page.locator("#g-reply")
    arrow = page.locator("#gboard .arrows line")
    expect(meter).to_be_visible()
    expect(meter).to_have_attribute("aria-valuenow", "50")
    expect(reply).to_have_text("White to move · Best reply: f3")
    expect(arrow).to_have_count(1)  # still shown when best == played
    expect(arrow).to_have_attribute("x1", "5.5")  # f2

    page.locator("#g-next").click()
    expect(reply).to_have_text("Black to move · Best reply: e5")
    expect(arrow).to_have_attribute("x1", "4.5")  # e7
    expect(arrow).to_have_attribute("y1", "1.5")
    expect(meter).to_have_attribute("aria-valuenow", "30")
    expect(page.locator("#g-eval-v")).to_have_text("Black 70%")

    page.locator("#g-next").click()
    expect(meter).to_be_hidden()
    expect(page.locator("#g-eval-v")).to_have_text("Not analysed")
    page.locator("#g-last").click()
    expect(reply).to_have_text("End of game")
    expect(arrow).to_have_count(0)
    expect(meter).to_be_visible()
    expect(meter).to_have_attribute("aria-valuenow", "0")
    expect(page.locator("#g-eval-v")).to_have_text("Black 100%")
    page.set_viewport_size({"width": 390, "height": 844})
    expect(meter).to_be_in_viewport()
    expect(page.locator("#g-next")).to_be_in_viewport()
    assert_no_errors(page)
