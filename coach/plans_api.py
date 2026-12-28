"""Routes for a chapter's opening plan: read it, ask the teacher's model for a draft, keep or remove the draft."""

from __future__ import annotations

import threading
import time

import chess
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from coach import pi_setup, plans, teacher
from coach.bots import parse_json_object

router = APIRouter(prefix="/api/lessons/{lesson_id}/plan")

DRAFT_TIMEOUT = 120  # seconds for one draft
_draft_slot = threading.BoundedSemaphore(1)  # one draft at a time


def _chapter_or_404(lesson_id: str, chapter: int) -> plans.Chapter:
    ch = plans.chapter(lesson_id, chapter)
    if ch is None:
        raise HTTPException(404, "No such chapter.")
    return ch


def _view(ch: plans.Chapter) -> dict:
    # Never wait for pi here: a written plan must show at once, offline too. None means "ask /ready".
    return plans.describe(ch) | {"teacher_ready": teacher.ready_cached()}


def _refuse_builtin(ch: plans.Chapter) -> None:
    if plans.builtin(ch):
        raise HTTPException(409, "This chapter already has a written plan.")


@router.get("")
def get_plan(lesson_id: str, chapter: int = Query(ge=0)) -> dict:
    return _view(_chapter_or_404(lesson_id, chapter))


@router.get("/ready")
def ready(lesson_id: str) -> dict:
    """Whether the teacher can draft or answer. This one may run `pi --list-models` (cached afterwards)."""
    return {"teacher_ready": teacher.ready()}


@router.post("/draft")
def draft(lesson_id: str, chapter: int = Query(ge=0)) -> dict:
    """One model call for one chapter. The draft stays on the server until you keep it."""
    ch = _chapter_or_404(lesson_id, chapter)
    _refuse_builtin(ch)
    board = ch.board()
    if board.is_game_over():
        raise HTTPException(422, "This chapter ends the game, so there is no plan to draw.")
    if not teacher.pi_path():
        raise HTTPException(503, "The pi agent CLI isn't installed on the server.")
    model = teacher.effective_model()
    if not model or model not in {m["id"] for m in teacher.models()}:
        raise HTTPException(503, f"pi isn't logged in to any provider. Run `{pi_setup.WIZARD}` on the server.")
    if not _draft_slot.acquire(blocking=False):
        raise HTTPException(429, "Still drafting another plan. Try again in a moment.")
    try:
        usage = teacher.count_request("plan", model)
        moves = teacher._numbered(chess.Board(), board.move_stack)
        reply, cost, error = teacher.one_shot(
            model, plans.SYSTEM, plans.prompt(ch, moves, teacher._board_section(board)), DRAFT_TIMEOUT
        )
        teacher.record_cost(usage, cost)
    finally:
        _draft_slot.release()
    if error or not reply:
        raise HTTPException(502, f"The teacher couldn't draft a plan: {error or 'no answer'}")
    try:
        if len(reply) > plans.MAX_REPLY:
            raise plans.PlanError("the answer is too long")
        plan = plans.validate(parse_json_object(reply), ch, origin="ai_draft", model=model, created_at=int(time.time()))
    except (plans.PlanError, RecursionError) as e:
        reason = str(e) if isinstance(e, plans.PlanError) else "the answer is nested too deeply"
        raise HTTPException(502, f"The model's plan couldn't be used ({reason}). Nothing was saved. You can try again.") from e
    now = plans.chapter(lesson_id, chapter)
    if now is None or now.source_hash != ch.source_hash:
        raise HTTPException(409, "The chapter changed while the plan was being drafted. Draft it again.")
    return {
        "plan": plan,
        "draft_id": plans.hold(ch, plan),
        "source_hash": ch.source_hash,
        "note": f"Drafted by {model}. The app checked that the pieces and squares match the board, not that the advice is "
        "right. Read it through before you keep it.",
    }


class KeepIn(BaseModel):
    model_config = ConfigDict(extra="forbid")  # the plan itself is never accepted from the browser

    draft_id: str = Field(min_length=1, max_length=100)
    source_hash: str = Field(min_length=1, max_length=100)


@router.put("")
def keep(lesson_id: str, body: KeepIn, chapter: int = Query(ge=0)) -> dict:
    ch = _chapter_or_404(lesson_id, chapter)
    _refuse_builtin(ch)
    try:
        plans.keep(ch, body.draft_id, body.source_hash)
    except plans.DraftError as e:
        raise HTTPException(409, str(e)) from e
    return _view(ch)


@router.delete("")
def remove(lesson_id: str, chapter: int = Query(ge=0)) -> dict:
    """Remove a kept draft. Written plans and the chapter's notes stay."""
    ch = _chapter_or_404(lesson_id, chapter)
    plans.forget(ch)
    return _view(ch)
