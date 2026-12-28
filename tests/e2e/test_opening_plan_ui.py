"""Opening plans in the lesson (openingplans.js): the written pilot plans, notes and authors' diagrams from the real API,
and drafts, errors and slow answers from a stubbed one. Leaving a plan must put the lesson back exactly as it was."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("playwright")

from _support import (
    ALLOWED_ERROR_SUBSTRINGS,
    attach_error_capture,
    http_json,
    page_errors,
    start_server,
    stop_server,
    write_fake_pi,
)
from playwright.sync_api import Browser, Page, Request, Route, expect

pytestmark = pytest.mark.e2e

Check = Callable[[Page], None]
PLAN_URL = re.compile(r"/api/lessons/[^/]+/plan(/draft)?\?")
PLACEMENT = """() => [...document.querySelectorAll('#lsboard .sq')].filter(s => s.querySelector('img'))
  .map(s => s.dataset.sq + s.querySelector('img').getAttribute('src')).sort().join()"""


def open_lesson(page: Page, base: str, lesson: str = "italian", ch: int = 0, pos: int = 0) -> None:
    page.goto(f"{base}/#/lesson/{lesson}?ch={ch}&pos={pos}", wait_until="load")
    expect(page.locator("#ls-plan-open")).to_be_visible()


def open_plan(page: Page) -> None:
    page.locator("#ls-plan-open").click()
    expect(page.locator("#ls-plan h2")).to_be_visible()


def record(page: Page, pattern: re.Pattern[str] = PLAN_URL) -> list[str]:
    seen: list[str] = []
    page.on("request", lambda r: seen.append(f"{r.method} {r.url.split('/api', 1)[1]}") if pattern.search(r.url) else None)
    return seen


def fulfill(route: Route, body: dict[str, Any], status: int = 200) -> None:
    route.fulfill(status=status, content_type="application/json", body=json.dumps(body))


def answer(plan: dict[str, Any] | None = None, **more: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"plan": plan, "source": "saved" if plan else "none", "source_hash": "h1", "notes": [], "teacher_ready": True,
            "stale": False, "author_diagrams": []} | more


def ai_plan(base: str, lesson: str = "italian", ch: int = 1, title: str = "Regroup the knight") -> dict[str, Any]:
    """A draft that fits the chapter's real last position, with text that must never become markup."""
    chapter = http_json(base, f"/api/lessons/{lesson}")["chapters"][ch]
    return {"version": 1, "goal": "Hold the centre <img src=x onerror=window.pwned=1>", "side": "w",
            "anchor": {"ply": len(chapter["plies"]), "fen": chapter["final_fen"]},
            "beats": [
                {"actor": "w", "title": title, "text": "<b id=injected>bold</b>", "squares": ["f5"], "support": [["f3", "e5"]],
                 "routes": [{"piece": "N", "path": ["b1", "d2", "f1"]}]},
                {"actor": "w", "title": "Then d4", "text": "Push.", "squares": [], "support": [],
                 "routes": [{"piece": "P", "path": ["d3", "d4"]}]},
                {"actor": "b", "title": "Black hits back", "text": "Break.", "squares": ["d5"], "support": [], "routes": []}],
            "watch": "The centre.", "origin": "ai_draft", "model": "prov/<i>m", "created_at": 1798416000, "source_hash": "h1"}


def test_written_plan_and_exact_return(page: Page, base_url: str, assert_no_errors: Check) -> None:
    seen = record(page)
    page.set_viewport_size({"width": 1280, "height": 600})  # short, so the page and the panel both scroll
    open_lesson(page, base_url, pos=13)
    note = page.locator("#ls-note").inner_text()
    # The user's own circle belongs to the lesson position.
    page.locator("#lsboard [data-sq='e4']").click(button="right")
    expect(page.locator("#lsboard svg.arrows circle")).to_have_count(1)
    page.evaluate("window.scrollTo(0, 60)")
    page.locator("#ls-plan-open").scroll_into_view_if_needed()
    before = {"board": page.evaluate(PLACEMENT), "overlay": page.locator("#lsboard svg.arrows").inner_html(),
              "y": page.evaluate("scrollY"), "panel": page.evaluate("document.querySelector('#ls-plan').parentElement.scrollTop")}
    page.locator("#ls-plan-open").focus()
    page.keyboard.press("Enter")

    panel = page.locator("#ls-plan")
    expect(panel.locator("h2")).to_contain_text("Keep e4 solid")
    expect(page.locator("#ls-study")).to_be_hidden()
    expect(page.locator(".lesson-step")).to_be_hidden()
    expect(page.locator("#ls-plan-caption")).to_contain_text("Plan anchor · after 10.")
    expect(panel).to_contain_text("Written for this lesson")
    expect(page.locator("#lsboard svg.arrows")).to_have_count(0)  # not the lesson's arrows, not the user's circle
    anchor = page.evaluate(PLACEMENT)
    assert anchor != before["board"]

    # Support lines have no head; a route is dashed, with one, and the pieces never move.
    marks = page.locator("#lsboard svg.plan-marks")
    expect(marks.locator(".plan-support.core")).to_have_count(3)
    expect(marks.locator(".plan-head")).to_have_count(0)
    expect(panel.locator(".plan-detail")).to_contain_text("Pawn d3, rook e1 and knight d2 cover e4")
    page.keyboard.press("ArrowRight")
    expect(panel.locator("[data-step='1']")).to_have_attribute("aria-pressed", "true")
    expect(panel.locator(".plan-detail")).to_contain_text("Knight: d2 → f1 → g3")
    expect(marks.locator(".plan-head")).to_have_count(1)
    assert page.evaluate("getComputedStyle(document.querySelector('.plan-route.core')).strokeDasharray") != "none"
    expect(marks.locator(".plan-ring.core")).to_have_count(2)
    expect(page.locator("#lsboard [data-sq='f5']")).to_have_attribute("aria-label", "f5, empty, marked")
    assert page.evaluate(PLACEMENT) == anchor

    # Drawing and clicking on the board leaves the plan's marks and pieces alone.
    page.locator("#lsboard [data-sq='a4']").click(button="right")
    expect(page.locator("#lsboard svg.arrows circle")).to_have_count(1)
    page.locator("#lsboard [data-sq='d3']").click()
    page.locator("#lsboard [data-sq='d4']").click()
    expect(page.locator("#lsboard svg.arrows circle")).to_have_count(0)
    expect(marks.locator(".plan-ring.core")).to_have_count(2)
    assert page.evaluate(PLACEMENT) == anchor

    panel.get_by_role("button", name="Their plan · Black").click()
    expect(panel.get_by_role("button", name="Their plan · Black")).to_be_focused()
    expect(panel.locator(".plan-step")).to_have_count(2)
    expect(panel.locator(".plan-detail")).to_contain_text("From e6, the bishop covers b3")

    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()
    expect(page.locator("#ls-plan-open")).to_be_focused()
    assert page.locator("#ls-note").inner_text() == note
    assert page.evaluate(PLACEMENT) == before["board"]
    assert page.locator("#lsboard svg.arrows").inner_html() == before["overlay"]
    assert page.evaluate("scrollY") == before["y"]
    assert page.evaluate("document.querySelector('#ls-plan').parentElement.scrollTop") == before["panel"]
    expect(page.locator("#lsboard svg.plan-marks")).to_have_count(0)
    # The lesson works again: its keys step through moves and its board takes the book move.
    page.keyboard.press("ArrowLeft")
    expect(page.locator("#ls-moves .cur")).to_have_attribute("data-pos", "12")
    page.locator("#lsboard [data-sq='f1']").click()
    page.locator("#lsboard [data-sq='e1']").click()
    expect(page.locator("#ls-moves .cur")).to_have_attribute("data-pos", "13")
    assert seen == ["GET /lessons/italian/plan?chapter=0"]  # looking at a plan never asks a model
    assert_no_errors(page)


def test_black_plan_is_the_learners_side(page: Page, base_url: str, assert_no_errors: Check) -> None:
    open_lesson(page, base_url, "caro-kann")
    open_plan(page)
    tabs = page.locator(".plan-sides button")
    expect(tabs).to_have_text(["Your plan · Black", "Their plan · White"])
    page.locator("[data-step='1']").click()
    # c6-d4 is both a route and a support: only the dashed route is drawn, the words keep both.
    expect(page.locator(".plan-marks .plan-route.core")).to_have_count(2)
    expect(page.locator(".plan-marks .plan-support.core")).to_have_count(1)
    expect(page.locator(".plan-detail")).to_contain_text("From c6, the knight covers d4")
    assert_no_errors(page)


def test_personal_variation_survives(page: Page, base_url: str, assert_no_errors: Check) -> None:
    open_lesson(page, base_url, pos=2)
    for a, b in (("e1", "e2"), ("a7", "a6")):
        page.locator(f"#lsboard [data-sq='{a}']").click()
        page.locator(f"#lsboard [data-sq='{b}']").click()
        expect(page.locator("#ls-free .rep-line")).to_contain_text({"e2": "2.", "a6": "a6"}[b])
    free, board = page.locator("#ls-free").inner_html(), page.evaluate(PLACEMENT)
    open_plan(page)
    expect(page.locator(".plan-back")).to_have_text("‹ Back to your variation")
    expect(page.locator(".plan-variation")).to_contain_text("may not fit yours")
    expect(page.locator("#ls-plan-caption")).to_contain_text("Plan anchor · after 10.")
    page.locator(".plan-back").click()
    assert page.locator("#ls-free").inner_html() == free
    assert page.evaluate(PLACEMENT) == board
    page.locator("#lsboard [data-sq='e2']").click()  # still playable from here
    page.locator("#lsboard [data-sq='e1']").click()
    expect(page.locator("#ls-free .rep-line")).to_contain_text("e1")
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("ArrowLeft")
    expect(page.locator("#ls-free .rep-line")).not_to_contain_text("a6")
    assert_no_errors(page)


def test_lesson_actions_close_the_plan(page: Page, base_url: str, assert_no_errors: Check) -> None:
    """Engine replies that arrive behind the plan wait for the lesson; nothing listens after leaving the page."""
    held: list[Route] = []
    page.route("**/api/hint", held.append)
    open_lesson(page, base_url, pos=2)
    page.get_by_role("button", name="Show Stockfish alternatives").click()
    page.wait_for_function("() => document.querySelector('[data-engine-replies]').disabled")
    open_plan(page)
    marks = page.locator("#lsboard svg.plan-marks").inner_html()
    fulfill(held[0], {"best": [{"uci": "b1c3", "san": "Nc3", "loss": 0.0, "line": ["Nc3", "Nc6"]}]})
    expect(page.locator("#ls-options [data-move='b1c3']")).to_have_count(1)
    expect(page.locator("#lsboard svg.arrows")).to_have_count(0)
    assert page.locator("#lsboard svg.plan-marks").inner_html() == marks
    page.keyboard.press("Escape")
    drawn = page.locator("#lsboard svg.arrows line").count()
    assert drawn == page.locator("#ls-options .ls-choice").count() >= 2

    open_plan(page)
    page.evaluate("location.hash = '#/vision'")
    expect(page.locator("#lsboard")).to_have_count(0)
    page.keyboard.press("Escape")
    page.keyboard.press("ArrowRight")
    assert page.evaluate("location.hash") == "#/vision"
    assert_no_errors(page)


def test_notes_work_without_a_teacher(page: Page, no_pi_server: dict[str, Any], assert_no_errors: Check) -> None:
    seen = record(page)
    # The evaluation bar asks Stockfish, which a CI runner may not have; that 503 is handled and not what this test is about.
    page.route("**/api/lesson-score", lambda r: r.fulfill(json={"score": "+0.30", "white": 0.55}))
    open_lesson(page, no_pi_server["base"], ch=1, pos=3)
    board = page.evaluate(PLACEMENT)
    open_plan(page)
    panel = page.locator("#ls-plan")
    expect(panel.locator("h2")).to_have_text("Notes on this chapter")
    assert panel.locator(".plan-notes li").count() > 2
    expect(panel).to_contain_text("no visual plan yet")
    expect(panel).to_contain_text("Connect the teacher")
    expect(panel.get_by_role("button")).to_have_count(1)  # only Back
    expect(page.locator(".plan-marks")).to_have_count(0)  # notes never become invented routes
    assert page.evaluate(PLACEMENT) == board
    assert seen == ["GET /lessons/italian/plan?chapter=1"]
    assert_no_errors(page)


def test_draft_error_keep_and_remove(page: Page, base_url: str) -> None:
    plan = ai_plan(base_url)
    calls: list[tuple[str, Any]] = []
    fail = {"GET": 1, "POST": 1, "PUT": 1}
    saved: list[bool] = []

    def serve(route: Route, request: Request) -> None:
        calls.append((request.method, request.post_data_json if request.method == "PUT" else None))
        if fail.get(request.method):
            fail[request.method] -= 1
            fulfill(route, {"detail": f"{request.method} <u>failed</u>"}, 502)
        elif request.method == "POST":
            fulfill(route, {"plan": plan, "draft_id": "d-1", "source_hash": "h1", "note": "Read it through."})
        elif request.method == "PUT":
            saved.append(True)
            fulfill(route, answer(plan))
        elif request.method == "DELETE":
            saved.clear()
            fulfill(route, answer())
        else:
            fulfill(route, answer(plan if saved else None))

    page.route(PLAN_URL, serve)
    open_lesson(page, base_url, ch=1, pos=3)
    open_plan(page)
    panel = page.locator("#ls-plan")
    alert = panel.get_by_role("alert")
    expect(alert).to_have_text("GET <u>failed</u>")
    panel.get_by_role("button", name="Try again").click()
    expect(panel.locator("h2")).to_have_text("No plan written yet")
    assert [c[0] for c in calls] == ["GET", "GET"]

    panel.get_by_role("button", name="Draft a visual plan").click()
    expect(alert).to_have_text("POST <u>failed</u>")
    panel.get_by_role("button", name="Try again").click()
    expect(panel.locator("h2")).to_contain_text("Hold the centre <img")
    expect(panel.locator(".plan-source")).to_contain_text("AI draft · <i>m · not saved, not reviewed")
    expect(panel).to_contain_text("Read it through.")
    assert page.evaluate("window.pwned === undefined && !document.querySelector('#injected, #ls-plan img[src=x]')")

    # Closing keeps the draft that was already paid for; discarding can be undone.
    page.keyboard.press("Escape")
    open_plan(page)
    expect(panel.get_by_role("button", name="Keep this plan")).to_be_visible()
    panel.get_by_role("button", name="Discard").click()
    expect(panel.locator("h2")).to_have_text("No plan written yet")
    page.locator("#toast").get_by_role("button", name="Undo").click()

    panel.get_by_role("button", name="Keep this plan").click()
    expect(alert).to_have_text("PUT <u>failed</u>")
    panel.get_by_role("button", name="Keep this plan").click()
    expect(panel.locator(".plan-source")).to_contain_text("AI plan you kept")
    expect(panel.get_by_role("button", name="Keep this plan")).to_have_count(0)
    assert [c[1] for c in calls if c[0] == "PUT"] == [{"draft_id": "d-1", "source_hash": "h1"}] * 2
    assert sum(c[0] == "POST" for c in calls) == 2

    panel.get_by_role("button", name="Remove plan").click()
    page.keyboard.press("Escape")  # answers the question, not the plan
    expect(panel.get_by_role("button", name="Remove plan")).to_be_focused()
    panel.get_by_role("button", name="Remove plan").click()
    panel.get_by_role("button", name="Remove", exact=True).click()
    expect(panel.locator("h2")).to_have_text("No plan written yet")
    assert "DELETE" in [c[0] for c in calls]
    assert not [e for e in page_errors(page) if "http 502" not in e]


def test_draft_and_keep_with_the_real_server(page: Page, tmp_path: Path, assert_no_errors: Check) -> None:
    """The whole path, with a `pi` that answers with a plan for the Two Knights chapter."""
    pi = write_fake_pi(tmp_path)
    beats = [{"actor": "w", "title": "Reroute the knight", "text": "Over a few turns.", "squares": ["f5"], "support": [],
              "routes": [{"piece": "N", "path": ["b1", "d2", "f1", "g3"]}]},
             {"actor": "w", "title": "Play d4", "text": "When ready.", "squares": ["d4"], "support": [["c3", "d4"]], "routes": []},
             {"actor": "b", "title": "Take space", "text": "Black pushes.", "squares": ["c4"], "support": [], "routes": []}]
    reply = json.dumps({"goal": "Play for d4.", "beats": beats, "watch": "Check e4."})
    event = {"type": "message_end", "message": {"role": "assistant", "content": [{"type": "text", "text": reply}]}}
    (tmp_path / "event.json").write_text(json.dumps(event) + "\n")
    pi.write_text(pi.read_text().replace('  *) echo "ready" ;;', f'  --mode) cat "{tmp_path}/event.json" ;;\n  *) echo "ready" ;;'))
    info = start_server(tmp_path, {"SECOND_PI": str(pi)})
    try:
        open_lesson(page, info["base"], ch=1, pos=3)
        open_plan(page)
        page.get_by_role("button", name="Draft a visual plan").click()
        expect(page.locator("#ls-plan h2")).to_have_text("Play for d4.")
        expect(page.locator(".plan-marks .plan-head")).to_have_count(1)
        assert http_json(info["base"], "/api/lessons/italian/plan?chapter=1")["source"] == "notes"  # nothing saved yet
        page.get_by_role("button", name="Keep this plan").click()
        expect(page.locator(".plan-source")).to_contain_text("AI plan you kept")
        page.reload(wait_until="load")
        open_plan(page)
        expect(page.locator("#ls-plan h2")).to_have_text("Play for d4.")
        page.get_by_role("button", name="Remove plan").click()
        page.get_by_role("button", name="Remove", exact=True).click()
        expect(page.locator("#ls-plan h2")).to_have_text("Notes on this chapter")
        assert_no_errors(page)
    finally:
        stop_server(info)


def test_late_answers_are_ignored(page: Page, base_url: str) -> None:
    held: list[Route] = []

    def serve(route: Route, request: Request) -> None:
        if request.method == "POST" or "chapter=2" in request.url:
            held.append(route)
        else:
            fulfill(route, answer(notes=["Only a note."]))

    def late(body: dict[str, Any]) -> None:
        try:
            fulfill(held.pop(0), body)
        except Exception:  # noqa: BLE001 - the page cancelled the request, which is the point
            pass
        page.wait_for_timeout(150)

    page.route(PLAN_URL, serve)
    open_lesson(page, base_url, ch=1, pos=3)
    open_plan(page)
    draft = {"plan": ai_plan(base_url), "draft_id": "d", "source_hash": "h1", "note": ""}
    panel, heading = page.locator("#ls-plan"), page.locator("#ls-plan h2")

    page.get_by_role("button", name="Draft a visual plan").click()
    expect(panel.locator(".plan-wait")).to_contain_text("still counts toward the daily limit")
    panel.get_by_role("button", name="Stop waiting").click()
    late(draft)
    expect(heading).to_have_text("Notes on this chapter")

    page.get_by_role("button", name="Draft a visual plan").click()
    expect(panel).to_contain_text("Drafting a plan")
    board = page.evaluate(PLACEMENT)
    page.keyboard.press("Escape")
    late(draft)
    expect(panel).to_be_hidden()
    assert page.evaluate(PLACEMENT) == board

    # A slow first load for one chapter must not land in another.
    page.locator("#ls-picker summary").click()
    page.locator("#ls-chs [data-ch='2']").click()
    page.locator("#ls-plan-open").click()
    expect(panel).to_contain_text("Loading the plan")
    page.keyboard.press("Escape")
    page.locator("#ls-picker summary").click()
    page.locator("#ls-chs [data-ch='1']").click()
    open_plan(page)
    late(answer(ai_plan(base_url, ch=2)))
    expect(heading).to_have_text("Notes on this chapter")
    expect(page.locator(".plan-marks")).to_have_count(0)
    bad = [e for e in page_errors(page) if not any(a in e for a in ALLOWED_ERROR_SUBSTRINGS)]
    assert not bad


def test_plans_for_another_version_draw_nothing(page: Page, base_url: str, assert_no_errors: Check) -> None:
    replies = [answer(stale=True, notes=["n"]), answer(ai_plan(base_url, ch=2))]  # the second is anchored in another chapter
    page.route(PLAN_URL, lambda route: fulfill(route, replies.pop(0)))
    open_lesson(page, base_url, ch=1, pos=3)
    board = page.evaluate(PLACEMENT)
    open_plan(page)
    expect(page.locator("#ls-plan")).to_contain_text("You kept a plan for an earlier version")
    expect(page.get_by_role("button", name="Draft a new plan")).to_be_visible()
    page.keyboard.press("Escape")
    open_plan(page)
    expect(page.locator("#ls-plan")).to_contain_text("its arrows are hidden")
    expect(page.locator(".plan-marks")).to_have_count(0)
    assert page.evaluate(PLACEMENT) == board
    assert_no_errors(page)


def test_author_diagrams_from_a_pgn(page: Page, base_url: str, assert_no_errors: Check) -> None:
    moves = "e2e4 e7e5 g1f3 b8c6 f1c4".split()
    http_json(base_url, "/api/repertoires", "POST", {"title": "Marked", "side": "w", "chapters": [{
        "title": "Marked line", "moves": moves, "notes": {"3.Bc4": "Eyes <f7>."}, "annotations": [
            {"ply": 0, "arrows": [{"from": "e2", "to": "e4", "color": "green"}], "squares": []},
            {"ply": 5, "arrows": [{"from": "c4", "to": "f7", "color": "red"}], "squares": [{"square": "d5", "color": "yellow"}]}]}]})
    lesson = next(x for x in http_json_list(base_url, "/api/lessons") if x["title"] == "Marked")
    open_lesson(page, base_url, lesson["id"], pos=2)
    open_plan(page)
    panel = page.locator("#ls-plan")
    expect(panel.locator("h2")).to_have_text("The author's diagrams")
    expect(panel.locator(".plan-num")).to_have_count(0)  # not a sequence of steps
    expect(panel.locator(".plan-step")).to_have_count(2)
    expect(page.locator("#ls-plan-caption")).to_contain_text("Author's diagram · the starting position")
    expect(page.locator("#lsboard [data-sq='e2'] img")).to_have_count(1)
    panel.locator("[data-step='1']").click()
    expect(page.locator("#lsboard [data-sq='c4'] img")).to_have_count(1)
    expect(page.locator("#lsboard svg.arrows line")).to_have_attribute("stroke", "var(--arrow-red)")
    expect(page.locator(".plan-marks .plan-ring.core")).to_have_count(1)
    expect(page.locator(".plan-marks .plan-route")).to_have_count(0)
    expect(panel.locator(".plan-detail")).to_contain_text("c4 → f7 (red)")
    expect(panel.locator(".plan-detail")).to_contain_text("Eyes <f7>.")
    expect(panel.locator(".plan-source")).to_contain_text("From the author of this repertoire")
    assert_no_errors(page)


def http_json_list(base: str, path: str) -> list[dict[str, Any]]:
    out: Any = http_json(base, path)
    return out


def test_teacher_gets_the_anchor(page: Page, base_url: str, assert_no_errors: Check) -> None:
    done = 'data: {"t": "done", "text": "", "today": {}}\n\n'
    page.route("**/api/teacher/ask", lambda route: route.fulfill(status=200, content_type="text/event-stream", body=done))
    open_lesson(page, base_url, pos=3)
    open_plan(page)
    page.locator("[data-step='1']").click()
    with page.expect_request("**/api/teacher/ask") as asked:
        page.get_by_role("button", name="Ask the teacher why").click()
    sent: Any = asked.value.post_data_json
    final = http_json(base_url, "/api/lessons/italian")["chapters"][0]["final_fen"]
    assert sent["context"]["fen"] == final and len(sent["context"]["moves"]) == 19
    assert "Bring the knight to g3" in sent["question"] and "after 10.Nbd2" in sent["question"]
    assert "Knight: d2 → f1 → g3" in sent["context"]["note"]
    # The first Escape closes the teacher, the second the plan.
    page.locator("#tc-close").focus()
    page.keyboard.press("Escape")
    expect(page.locator("body")).not_to_have_class(re.compile("teacher-open"))
    expect(page.locator("#ls-plan")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#ls-plan")).to_be_hidden()

    # From a personal variation the question is about that position.
    page.locator("#lsboard [data-sq='a7']").click()
    page.locator("#lsboard [data-sq='a6']").click()
    expect(page.locator("#ls-free")).to_be_visible()
    open_plan(page)
    with page.expect_request("**/api/teacher/ask") as asked:
        page.get_by_role("button", name="Ask the teacher about my position").click()
    about: Any = asked.value.post_data_json
    assert about["context"]["moves"] == ["e2e4", "e7e5", "g1f3", "a7a6"]
    expect(page.locator("#ls-plan")).to_be_hidden()
    assert_no_errors(page)


def test_practice_never_offers_the_plan(page: Page, base_url: str, assert_no_errors: Check) -> None:
    seen = record(page)
    open_lesson(page, base_url)
    page.locator("#ls-practice").click()
    expect(page.locator("#ls-fork")).to_contain_text("How do you respond")
    expect(page.locator("#ls-plan-open")).to_be_hidden()
    expect(page.locator("#ls-plan")).to_be_hidden()
    expect(page.locator(".plan-marks")).to_have_count(0)
    page.keyboard.press("Escape")
    page.keyboard.press("ArrowRight")
    expect(page.locator("#ls-fork")).to_contain_text("How do you respond")
    assert seen == []
    assert_no_errors(page)


@pytest.mark.parametrize("theme", ["study", "study-light", "mocha", "frappe", "everforest", "latte"])
def test_phone_layout_in_every_theme(browser: Browser, base_url: str, assert_no_errors: Check, theme: str) -> None:
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, reduced_motion="reduce")
    pg = attach_error_capture(ctx.new_page())
    pg.add_init_script(f"localStorage.setItem('theme', '{theme}')")
    try:
        open_lesson(pg, base_url, pos=13)
        pg.locator("#ls-plan-open").scroll_into_view_if_needed()
        y = pg.evaluate("scrollY")
        pg.locator("#ls-plan-open").tap()
        expect(pg.locator("#ls-plan h2")).to_be_visible()
        expect(pg.locator("#lsboard .board")).to_be_in_viewport()
        for tab in ("own", "other"):
            pg.locator(f"[data-tab='{tab}']").tap()
            assert pg.evaluate("document.scrollingElement.scrollWidth <= innerWidth + 1")
        # The core and its casing are told apart from each other and from both squares.
        ratios = pg.evaluate("""() => {
          const c = document.createElement('canvas').getContext('2d');
          const lum = v => { c.fillStyle = v; c.fillRect(0, 0, 1, 1); const [r, g, b] = [...c.getImageData(0, 0, 1, 1).data].map(x => {
            x /= 255; return x <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4; }); return .2126 * r + .7152 * g + .0722 * b; };
          const css = getComputedStyle(document.documentElement), v = n => lum(css.getPropertyValue(n).trim());
          const ratio = (a, b) => (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
          return [ratio(v('--plan'), v('--plan-case')), ratio(v('--sq-light'), v('--plan-case')), ratio(v('--sq-dark'), v('--plan-case'))];
        }""")
        assert min(ratios) >= 3, ratios
        pg.locator(".plan-back").tap()
        expect(pg.locator("#ls-plan-open")).to_be_visible()
        assert pg.evaluate("scrollY") == y
        assert_no_errors(pg)
    finally:
        ctx.close()


def test_duplicate_only_merge_can_add_author_diagrams(page: Page, base_url: str, assert_no_errors: Check) -> None:
    rep = http_json(base_url, "/api/repertoires", "POST", {"title": "Existing diagram test", "side": "w",
                    "chapters": [{"title": "One", "moves": ["e4", "e5", "Nf3"], "notes": {}}]})
    page.goto(f"{base_url}/#/repertoire?add=pgn", wait_until="load")
    page.locator("#rep-pgn").fill('[Event "Annotated"]\n\n1.e4 {[%cal Ge2e4]} e5 2.Nf3 *')
    page.locator("#rep-dest").select_option(str(rep["id"]))
    page.locator("#rep-preview").click()
    save = page.get_by_role("button", name="Add missing diagrams", exact=True)
    expect(save).to_be_enabled()
    save.click()
    page.wait_for_url(f"**/#/lesson/{rep['lesson_id']}")
    data = http_json(base_url, f"/api/lessons/{rep['lesson_id']}/plan?chapter=0")
    assert data["author_diagrams"][0]["ply"] == 1
    assert data["author_diagrams"][0]["arrows"][0]["from"] == "e2"
    assert_no_errors(page)


def test_route_warning_is_visible_for_kept_ai_plan(page: Page, base_url: str) -> None:
    plan = ai_plan(base_url)
    plan["beats"][0]["warnings"] = ["c4 is attacked by White's pawn on d3. Check captures before following this route."]
    page.route(PLAN_URL, lambda r: fulfill(r, answer(plan)))
    open_lesson(page, base_url, ch=1)
    open_plan(page)
    expect(page.locator("#plan-detail .plan-alert")).to_contain_text("attacked by White's pawn on d3")


IN_VIEW = """() => {
  const floor = innerHeight - document.querySelector('#bottom-nav').offsetHeight, box = s => document.querySelector(s).getBoundingClientRect();
  const board = box('#lsboard .board'), nav = box('#ls-plan-nav'), words = box('#plan-detail');
  const apart = words.top >= nav.bottom - 1 || words.left >= board.right;
  return { board: board.top >= 0 && board.bottom <= floor + 1, nav: nav.bottom <= floor + 1, words: apart && words.top >= 0 && words.top <= floor - 60,
    fits: document.scrollingElement.scrollWidth <= innerWidth + 1 };
}"""


@pytest.mark.parametrize(("width", "height"), [(360, 640), (320, 568), (844, 390), (568, 320)])
def test_board_and_words_stay_together_on_phones(browser: Browser, base_url: str, assert_no_errors: Check, width: int, height: int) -> None:
    ctx = browser.new_context(viewport={"width": width, "height": height}, has_touch=True, reduced_motion="reduce")
    pg = attach_error_capture(ctx.new_page())
    good = {"board": True, "nav": True, "words": True, "fits": True}
    try:
        open_lesson(pg, base_url, pos=13)
        pg.locator("#ls-plan-open").scroll_into_view_if_needed()
        y = pg.evaluate("scrollY")
        pg.locator("#ls-plan-open").tap()
        nav = pg.locator("#ls-plan-nav")
        expect(nav).to_contain_text("Step 1 of 3")
        after, before = nav.get_by_role("button", name="Next step"), nav.get_by_role("button", name="Previous step")
        expect(before).to_have_attribute("aria-disabled", "true")
        for k, words in ((1, "Knight: d2 → f1 → g3"), (2, "")):
            after.tap()
            expect(nav).to_contain_text(f"Step {k + 1} of 3")
            expect(nav.locator("b")).to_have_text(pg.locator(f"[data-step='{k}'] span").last.inner_text())
            expect(pg.locator(f"[data-step='{k}']")).to_have_attribute("aria-pressed", "true")
            expect(pg.locator("#plan-detail")).to_contain_text(words)
            assert pg.evaluate(IN_VIEW) == good
        expect(after).to_have_attribute("aria-disabled", "true")
        after.tap(force=True)  # Playwright waits for aria-disabled controls
        expect(nav).to_contain_text("Step 3 of 3")
        before.tap()
        expect(nav).to_contain_text("Step 2 of 3")
        # Choosing from the list, further down, does the same.
        pg.locator("[data-step='0']").tap()
        assert pg.evaluate(IN_VIEW) == good
        # The page still scrolls to its end, with the board in view and the bottom navigation on top.
        pg.evaluate("window.scrollTo(0, document.scrollingElement.scrollHeight)")
        assert {k: v for k, v in pg.evaluate(IN_VIEW).items() if k != "words"} == {"board": True, "nav": True, "fits": True}
        assert pg.evaluate("getComputedStyle(document.querySelector('#lsboard')).touchAction") == "manipulation"
        expect(pg.locator("#bottom-nav")).to_be_in_viewport()
        ask = pg.get_by_role("button", name="Ask the teacher why")
        assert ask.evaluate("e => { const r = e.getBoundingClientRect(); return e.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)); }")
        pg.locator(".plan-back").tap()
        expect(nav).to_be_hidden()
        expect(pg.locator("#ls-eval")).to_be_visible()
        assert pg.evaluate("scrollY") == y
        assert_no_errors(pg)
    finally:
        ctx.close()


def test_draft_again_after_the_draft_expired(page: Page, base_url: str) -> None:
    held: list[Route] = []
    posts: list[str] = []

    def serve(route: Route, request: Request) -> None:
        if request.method == "POST":
            posts.append(request.url)
            if len(posts) == 1:
                fulfill(route, {"plan": ai_plan(base_url, title="Old idea"), "draft_id": "d-1", "source_hash": "h1", "note": ""})
            else:
                held.append(route)
        elif request.method == "PUT":
            fulfill(route, {"detail": "This draft has expired. Draft the plan again."}, 409)
        else:
            fulfill(route, answer())

    page.route(PLAN_URL, serve)
    open_lesson(page, base_url, ch=1, pos=3)
    open_plan(page)
    panel = page.locator("#ls-plan")
    panel.get_by_role("button", name="Draft a visual plan").click()
    expect(page.locator("#ls-plan-status")).to_contain_text("Draft ready: Hold the centre")
    panel.get_by_role("button", name="Keep this plan").click()
    expect(panel.get_by_role("alert")).to_contain_text("expired")
    for stop in (True, False):
        panel.get_by_role("button", name="Draft again").click()
        expect(panel.get_by_role("status")).to_contain_text("Drafting another plan")
        expect(panel.get_by_role("button", name="Keep this plan")).to_have_count(0)
        expect(panel.locator(".plan-step").first).to_contain_text("Old idea")  # still there to read
        if stop:
            panel.get_by_role("button", name="Stop waiting").click()
            expect(panel.locator(".plan-wait")).to_have_count(0)
            expect(panel.get_by_role("button", name="Keep this plan")).to_be_enabled()
    page.wait_for_timeout(50)
    fulfill(held[-1], {"plan": ai_plan(base_url, title="New idea"), "draft_id": "d-2", "source_hash": "h1", "note": ""})
    expect(panel.locator(".plan-step").first).to_contain_text("New idea")
    expect(panel.get_by_role("button", name="Draft again")).to_have_count(0)
    assert len(posts) == 3
    assert not [e for e in page_errors(page) if "http 409" not in e and not any(a in e for a in ALLOWED_ERROR_SUBSTRINGS)]


@pytest.mark.parametrize("leave", [False, True])
def test_teacher_question_keeps_its_position(page: Page, base_url: str, assert_no_errors: Check, leave: bool) -> None:
    """The teacher's status can be slow: closing the plan or leaving the page meanwhile must not change what was asked."""
    held: list[Route] = []
    done = 'data: {"t": "done", "text": "", "today": {}}\n\n'
    page.route("**/api/teacher/ask", lambda route: route.fulfill(status=200, content_type="text/event-stream", body=done))
    page.route("**/api/teacher/status", held.append)
    open_lesson(page, base_url, pos=3)
    open_plan(page)
    page.locator("[data-step='1']").click()
    with page.expect_request("**/api/teacher/status"):
        page.get_by_role("button", name="Ask the teacher why").click()
    page.locator("#tc-close").focus()
    page.keyboard.press("Escape")
    expect(page.locator("body")).not_to_have_class(re.compile("teacher-open"))
    page.keyboard.press("Escape")
    expect(page.locator("#ls-plan")).to_be_hidden()
    if leave:
        page.evaluate("location.hash = '#/saved'")
        expect(page.locator("#lsboard")).to_have_count(0)
    with page.expect_request("**/api/teacher/ask") as asked:
        for route in held:
            route.continue_()
    sent: Any = asked.value.post_data_json
    assert sent["context"]["fen"] == http_json(base_url, "/api/lessons/italian")["chapters"][0]["final_fen"]
    assert len(sent["context"]["moves"]) == 19
    assert "Bring the knight to g3" in sent["question"]
    assert 'They are on the step "Bring the knight to g3"' in sent["context"]["note"]
    assert_no_errors(page)


def test_stale_plan_is_mentioned_beside_author_diagrams(page: Page, base_url: str, assert_no_errors: Check) -> None:
    chapter = http_json(base_url, "/api/lessons/italian")["chapters"][1]
    diagram = {"ply": len(chapter["plies"]), "fen": chapter["final_fen"], "arrows": [], "note": "",
               "squares": [{"square": "e4", "color": "red"}]}
    page.route(PLAN_URL, lambda route: fulfill(route, answer(stale=True, author_diagrams=[diagram])))
    open_lesson(page, base_url, ch=1, pos=3)
    open_plan(page)
    expect(page.locator("#ls-plan h2")).to_have_text("The author's diagrams")
    expect(page.locator("#ls-plan .plan-old")).to_contain_text("You kept a plan for an earlier version")
    expect(page.get_by_role("button", name="Draft a new plan")).to_be_visible()
    expect(page.locator("#ls-plan-nav")).to_contain_text("Diagram 1 of 1")
    label = page.locator("#lsboard [data-sq='e4']").get_attribute("aria-label") or ""
    assert "marked" in label and "plan" not in label  # it is the author's circle
    assert_no_errors(page)


def test_unsaved_draft_survives_leaving_the_lesson(page: Page, base_url: str, assert_no_errors: Check) -> None:
    now = {"hash": "h1"}
    calls: list[str] = []

    def serve(route: Route, request: Request) -> None:
        calls.append(request.method)
        if request.method == "POST":
            fulfill(route, {"plan": ai_plan(base_url), "draft_id": "d-1", "source_hash": "h1", "note": ""})
        else:
            fulfill(route, answer(source_hash=now["hash"]))

    page.route(PLAN_URL, serve)
    open_lesson(page, base_url, ch=1, pos=3)
    open_plan(page)
    page.get_by_role("button", name="Draft a visual plan").click()
    keep = page.get_by_role("button", name="Keep this plan")
    expect(keep).to_be_visible()

    def away_and_back(lesson: str, ch: int) -> None:
        page.evaluate("location.hash = '#/vision'")
        expect(page.locator("#ls-plan")).to_have_count(0)
        page.evaluate(f"location.hash = '#/lesson/{lesson}?ch={ch}&pos=3'")
        expect(page.locator("#ls-plan-open")).to_be_visible()
        open_plan(page)

    for lesson, ch in (("italian", 2), ("caro-kann", 1)):  # not another chapter's draft, nor another lesson's
        away_and_back(lesson, ch)
        expect(keep).to_have_count(0)
    away_and_back("italian", 1)
    expect(keep).to_be_visible()
    assert "Hold the centre" not in page.evaluate("JSON.stringify([{...localStorage}, {...sessionStorage}])")
    now["hash"] = "h2"  # the chapter changed
    away_and_back("italian", 1)
    expect(page.locator("#ls-plan h2")).to_have_text("No plan written yet")
    now["hash"] = "h1"
    away_and_back("italian", 1)
    expect(keep).to_have_count(0)  # dropped, not only hidden
    assert calls.count("POST") == 1
    assert_no_errors(page)
