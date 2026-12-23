"""Bots on the Play page: pick a bot, play a move, and chat. Runs on the server without pi, so every line is canned,
and without Stockfish (none on the minimal PATH), so the bot's moves come from its book or Pawn."""

from __future__ import annotations

import re
import struct
import zlib
from collections.abc import Callable
from typing import Any

import pytest

pytest.importorskip("playwright")

from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def test_play_a_bot_and_chat(page: Page, no_pi_server: dict[str, Any], assert_no_errors: Callable[[Page], None]) -> None:
    base = no_pi_server["base"]
    page.goto(f"{base}/#/play", wait_until="load")
    # Every opponent is on show in one strip: the bots, then the engines, each with your record.
    expect(page.locator('.bot-card[data-opp="pawn"] .bot-name b')).to_have_text("Pawn engine")
    expect(page.locator('.bot-card[data-opp="sf"] .bot-rec')).to_have_text("Not played yet")
    cards = page.locator(".bot-card")
    expect(cards.first).to_be_visible()
    first = cards.first
    name = first.locator(".bot-name b").inner_text()
    first.click()
    expect(first).to_have_attribute("aria-pressed", "true")

    page.locator("#p-color").select_option("w")
    page.get_by_role("button", name="New game", exact=True).click()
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

    page.locator("#p-color").select_option("w")
    page.get_by_role("button", name="New game", exact=True).click()
    chat = page.locator(".bot-chat")
    expect(chat.locator(".bot-chat-head b")).to_have_text("Captain Barnacle")
    expect(chat.locator(".bot-msg.bot").first).to_be_visible(timeout=15000)  # the greeting
    page.locator('#pboard [data-sq="e2"]').click()
    page.locator('#pboard [data-sq="e4"]').click()
    expect(page.locator("#p-moves .mv[data-ply='2']")).to_be_visible(timeout=15000)

    # Its menu (the picker folds away during a game; the opponent in the setup sentence opens it): edit opens the
    # designer with everything filled in.
    expect(page.locator("#p-strip")).to_be_hidden()
    page.locator("#p-opp").click()
    page.locator(".bot-more").click()
    page.get_by_role("link", name="Edit").click()
    expect(page.get_by_role("heading", name="Edit Captain Barnacle")).to_be_visible()
    expect(page.locator("#bd-l-greet")).not_to_have_value("")
    assert_no_errors(page)


def test_resigning_counts_toward_the_record(page: Page, no_pi_server: dict[str, Any], assert_no_errors: Callable[[Page], None]) -> None:
    """Your record against a bot: on its card and in the chat header, updated as soon as a game ends."""
    base = no_pi_server["base"]
    page.goto(f"{base}/#/play", wait_until="load")
    card = page.locator(".bot-card").nth(2)  # one the other tests don't play
    expect(card).to_be_visible()
    name = card.locator(".bot-name b").inner_text()
    expect(card.locator(".bot-rec")).to_have_text("Not played yet")
    card.click()

    page.locator("#p-color").select_option("w")
    page.get_by_role("button", name="New game", exact=True).click()
    chat = page.locator(".bot-chat")
    expect(chat.locator("#bc-record")).to_have_text(f"Your first game against {name}")
    page.locator('#pboard [data-sq="e2"]').click()
    page.locator('#pboard [data-sq="e4"]').click()
    expect(page.locator("#p-moves .mv[data-ply='2']")).to_be_visible(timeout=15000)
    page.get_by_role("button", name="Resign", exact=True).click()  # asks first, in place (no browser dialog)
    expect(page.locator("#bc-record")).to_have_text(f"Your first game against {name}")
    page.get_by_role("button", name="Keep playing").click()
    expect(page.locator("#p-resign-ask")).to_be_hidden()
    page.get_by_role("button", name="Resign", exact=True).click()
    page.get_by_role("button", name="Yes, resign").click()

    expect(chat.locator("#bc-record")).to_have_text(f"You're 0–0–1 against {name}", timeout=15000)
    expect(chat.locator("#bc-record")).to_have_attribute("title", "0 wins, 0 draws, 1 loss")
    page.locator("#p-opp").click()
    expect(page.locator(f'.bot-card[data-bot="{card.get_attribute("data-bot")}"] .bot-rec')).to_have_text("You: 0W 0D 1L")
    assert_no_errors(page)


def _png(width: int, height: int) -> bytes:
    """A real RGB PNG (a colour gradient) for the file input."""

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)

    rows = b"".join(b"\x00" + b"".join(bytes((x * 255 // width, y * 255 // height, 160)) for x in range(width)) for y in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def test_upload_a_picture_for_your_bot(page: Page, no_pi_server: dict[str, Any], assert_no_errors: Callable[[Page], None]) -> None:
    """The designer's Upload… tile: crop in a circle, save, and the card shows the picture from the server; an edit
    that doesn't touch the picture keeps it."""
    base = no_pi_server["base"]
    page.goto(f"{base}/#/bot/new", wait_until="load")
    page.get_by_label("Name").fill("Pixel Pete")
    page.get_by_role("button", name="Write its voice").click()
    expect(page.locator("#bd-step2")).to_be_visible()

    # An SVG is refused with a reason; a PNG opens the cropper.
    page.locator("#bd-pic-file").set_input_files(files=[{"name": "x.svg", "mimeType": "image/svg+xml", "buffer": b'<svg xmlns="http://www.w3.org/2000/svg"/>'}])
    expect(page.locator("#bd-pic-st")).to_contain_text("SVG pictures can't be used")
    expect(page.locator("#bd-crop")).to_be_hidden()
    page.locator("#bd-pic-file").set_input_files(files=[{"name": "pete.png", "mimeType": "image/png", "buffer": _png(480, 320)}])
    crop = page.locator("#bd-crop")
    expect(crop).to_be_visible()
    expect(page.locator("#bd-pic-st")).to_have_text("")
    expect(page.locator('#bd-avatars input[value="upload:new"]')).to_be_checked()
    expect(page.locator("#bd-card .bot-av img")).to_have_attribute("src", re.compile(r"^blob:"))
    expect(page.locator("#bd-chat-head .bot-av img")).to_have_attribute("src", re.compile(r"^blob:"))

    # Keyboard: + zooms, arrows move, Reset goes back.
    stage = page.locator(".bd-stage")
    expect(stage).to_be_focused()
    zoom = crop.get_by_role("slider", name="Zoom")
    stage.press("+")
    stage.press("+")
    assert float(zoom.input_value()) > 1.15
    stage.press("ArrowLeft")
    crop.get_by_role("button", name="Reset").click()
    expect(zoom).to_have_value("1")
    stage.press("+")

    page.get_by_role("button", name="Save bot").click()
    page.wait_for_url("**/#/play**")
    img = page.locator(".bot-slot .bot-card .bot-av img")
    expect(img).to_have_attribute("src", re.compile(r"^/api/bots/u-pixel-pete-[0-9a-f]{4}/picture\?v=[0-9a-f]{12}$"))
    page.wait_for_function("document.querySelector('.bot-slot .bot-card .bot-av img')?.naturalWidth === 256")
    src = img.get_attribute("src") or ""
    got = page.request.get(f"{base}{src}")
    assert got.headers["content-type"] == "image/webp" and len(got.body()) < 100 * 1024
    assert got.headers["x-content-type-options"] == "nosniff"

    # Editing something else keeps the picture.
    page.locator(".bot-more").click()
    page.get_by_role("link", name="Edit").click()
    expect(page.get_by_role("heading", name="Edit Pixel Pete")).to_be_visible()
    expect(page.locator("#bd-card .bot-av img")).to_have_attribute("src", src)
    expect(page.locator("#bd-pic-rm")).to_be_visible()
    page.locator("#bd-tagline").fill("Every pixel counts.")
    page.get_by_role("button", name="Save changes").click()
    page.wait_for_url("**/#/play**")
    expect(page.locator(".bot-slot .bot-card .bot-tag")).to_have_text("Every pixel counts.")
    expect(page.locator(".bot-slot .bot-card .bot-av img")).to_have_attribute("src", src)

    # Remove picture: back to the initial once saved.
    page.locator(".bot-more").click()
    page.get_by_role("link", name="Edit").click()
    page.locator("#bd-pic-rm").click()
    expect(page.locator('#bd-avatars input[value=""]')).to_be_checked()
    page.get_by_role("button", name="Save changes").click()
    page.wait_for_url("**/#/play**")
    expect(page.locator(".bot-slot .bot-card .bot-av img")).to_have_count(0)
    expect(page.locator(".bot-slot .bot-card .bot-av > span")).to_have_text("P")
    assert_no_errors(page)
