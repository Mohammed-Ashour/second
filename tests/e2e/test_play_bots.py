"""Bots on the Play page: pick a bot, play a move, and chat. Runs on the server without pi, so every line is canned,
and without Stockfish (none on the minimal PATH), so the bot's moves come from its book or Pawn."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

pytest.importorskip("playwright")

from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def test_play_a_bot_and_chat(page: Page, no_pi_server: dict[str, Any], assert_no_errors: Callable[[Page], None]) -> None:
    base = no_pi_server["base"]
    page.goto(f"{base}/#/play", wait_until="load")
    page.locator("#p-opp").select_option("bot")
    cards = page.locator(".bot-card")
    expect(cards.first).to_be_visible()
    first = cards.first
    name = first.locator(".bot-name b").inner_text()
    first.click()
    expect(first).to_have_attribute("aria-pressed", "true")

    page.get_by_role("button", name="New game as White").click()
    chat = page.locator(".bot-chat")
    expect(chat).to_be_visible()
    expect(chat.locator(".bot-chat-head b")).to_have_text(name)
    expect(chat.locator(".bot-msg.bot").first).to_be_visible(timeout=15000)  # the greeting
    expect(chat.locator("#bc-offline")).to_be_visible()  # canned lines, no pi

    # A move: the bot answers on the board (book or Pawn, there's no Stockfish here).
    page.locator('#pboard [data-sq="e2"]').click()
    page.locator('#pboard [data-sq="e4"]').click()
    expect(page.locator("#p-moves .mv[data-ply='2']")).to_be_visible(timeout=15000)
    expect(page.locator("#p-status")).to_have_text("Your move")

    before = chat.locator(".bot-msg.bot").count()
    page.locator("#bc-in").fill("Hello there, how are you?")
    page.locator("#bc-in").press("Enter")
    expect(chat.locator(".bot-msg.you")).to_have_text("Hello there, how are you?")
    expect(chat.locator(".bot-msg.bot")).to_have_count(before + 1, timeout=15000)

    # The chat survives a reload.
    page.reload(wait_until="load")
    expect(page.locator(".bot-chat .bot-msg.you")).to_have_text("Hello there, how are you?")
    assert_no_errors(page)
