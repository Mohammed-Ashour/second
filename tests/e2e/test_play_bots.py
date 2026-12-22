"""Bots on the Play page: pick a bot, play a move, and chat. Runs on the server without pi, so every line is canned,
and without Stockfish (none on the minimal PATH), so the bot's moves come from its book or Pawn."""

from __future__ import annotations

import re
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


def test_create_a_bot_and_play_it(page: Page, no_pi_server: dict[str, Any], assert_no_errors: Callable[[Page], None]) -> None:
    """Play > Bots > Create a bot: describe it, let the templates write it (no pi here), save, and play it."""
    base = no_pi_server["base"]
    page.goto(f"{base}/#/play", wait_until="load")
    page.locator("#p-opp").select_option("bot")
    page.get_by_role("link", name="Create a bot").click()
    expect(page.get_by_role("heading", name="Create a bot")).to_be_visible()

    page.get_by_label("Name").fill("Captain Barnacle")
    page.locator("#bd-desc").fill("A grumpy retired sailor who loves gambits and talks in sea metaphors.")
    page.locator("label.bd-opt", has_text="Attacker").click()
    page.get_by_role("button", name="Write its voice").click()
    expect(page.locator("#bd-step2")).to_be_visible()
    expect(page.locator("#bd-note")).to_contain_text("Written without a model")
    expect(page.locator("#bd-l-greet")).not_to_have_value("")
    expect(page.locator("#bd-persona")).to_have_value(re.compile("grumpy retired sailor"))

    page.get_by_role("button", name="Say hello").click()
    expect(page.locator("#bd-msgs .bot-msg.bot")).to_have_count(1)

    page.get_by_role("button", name="Save bot").click()
    page.wait_for_url("**/#/play")
    card = page.locator(".bot-slot .bot-card")
    expect(card).to_have_count(1)
    expect(card).to_have_attribute("aria-pressed", "true")
    expect(card.locator(".bot-name b")).to_have_text("Captain Barnacle")
    expect(card.locator(".bot-rating")).to_have_text("1500")  # Casual, the default strength

    page.get_by_role("button", name="New game as White").click()
    chat = page.locator(".bot-chat")
    expect(chat.locator(".bot-chat-head b")).to_have_text("Captain Barnacle")
    expect(chat.locator(".bot-msg.bot").first).to_be_visible(timeout=15000)  # the greeting
    page.locator('#pboard [data-sq="e2"]').click()
    page.locator('#pboard [data-sq="e4"]').click()
    expect(page.locator("#p-moves .mv[data-ply='2']")).to_be_visible(timeout=15000)

    # Its menu (the picker folds away during a game): edit opens the designer with everything filled in.
    page.locator("#p-bots-sum").click()
    page.locator(".bot-more").click()
    page.get_by_role("link", name="Edit").click()
    expect(page.get_by_role("heading", name="Edit Captain Barnacle")).to_be_visible()
    expect(page.locator("#bd-l-greet")).not_to_have_value("")
    assert_no_errors(page)


def test_resigning_counts_toward_the_record(page: Page, no_pi_server: dict[str, Any], assert_no_errors: Callable[[Page], None]) -> None:
    """Your record against a bot: on its card and in the chat header, updated as soon as a game ends."""
    base = no_pi_server["base"]
    page.goto(f"{base}/#/play", wait_until="load")
    page.locator("#p-opp").select_option("bot")
    card = page.locator(".bot-card").nth(2)  # one the other tests don't play
    expect(card).to_be_visible()
    name = card.locator(".bot-name b").inner_text()
    expect(card.locator(".bot-rec")).to_have_text("Not played yet")
    card.click()

    page.get_by_role("button", name="New game as White").click()
    chat = page.locator(".bot-chat")
    expect(chat.locator("#bc-record")).to_have_text(f"Your first game against {name}")
    page.locator('#pboard [data-sq="e2"]').click()
    page.locator('#pboard [data-sq="e4"]').click()
    expect(page.locator("#p-moves .mv[data-ply='2']")).to_be_visible(timeout=15000)
    page.get_by_role("button", name="Resign").click()

    expect(chat.locator("#bc-record")).to_have_text(f"You're 0–0–1 against {name}", timeout=15000)
    expect(chat.locator("#bc-record")).to_have_attribute("title", "0 wins, 0 draws, 1 loss")
    page.locator("#p-bots-sum").click()
    expect(page.locator(f'.bot-card[data-bot="{card.get_attribute("data-bot")}"] .bot-rec')).to_have_text("You: 0W 0D 1L")
    assert_no_errors(page)
