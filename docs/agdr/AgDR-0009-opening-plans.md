---
id: AgDR-0009
timestamp: 2026-12-28T10:21:59Z
agent: codex
model: gpt-6.1-sol
session: c09fe847-8e1b-4b58-aa9f-eb4c176b825b
trigger: user-prompt
status: executed
---

# Visual opening plans

> In the context of learning built-in and imported openings, facing strategic notes separated from the board and a teacher that renders alternating move lines, I propose a dedicated chapter-plan mode backed by authored content and optional saved AI drafts, to explain strategic intent visually, accepting that strategic advice cannot be proved by checking one continuation.

## Context

- Reviewed v0.3.1, commit eee119a, with three read-only Opus explorations covering architecture, lesson UX and chess content.
- `coach/lessons.py` contains 15 built-in lessons and 68 chapters with summaries, ideas and move notes. The Italian main line ends at 10.Nbd2, before its described knight manoeuvre.
- `coach/static/app.js` renders the lesson board and branch-practice state. Plan graphics must stay out of graded recall and must not overwrite the current chapter, position or personal variation.
- `coach/teacher.py:show_board` and the teacher viewer replay alternating legal moves. They are suitable for an illustrative line, not a multi-turn route for one side.
- `coach/repertoire.py` retains PGN comments but currently strips author arrows and circles. Imports from statistics may have no strategic explanation.

## Options considered

| Option | Benefits | Costs and limits |
|---|---|---|
| Teacher shortcut | Smallest entry point; uses existing questions and replayable diagrams | Requires pi; repeated calls; prose and diagrams are not a persistent visual plan; manoeuvre notation can confuse line checking |
| Authored chapter plans | Instant and offline; consistent visuals and reviewed content | Content work for every chapter; no automatic coverage of arbitrary imports |
| Authored plans plus optional saved AI drafts | Same interface for built-ins and imports; repeated viewing is instant; source remains visible | A small new data contract and storage path; generated strategy still needs human review |

## Decision

Recommended: **authored chapter plans plus optional saved AI drafts**, because one board-based interaction can explain both built-in and imported material while keeping core lessons useful without AI.

Accepted and implemented on December 28, 2026. Runtime integration, pilot content, import annotations and draft/Keep tests follow this decision.

### User interaction

- A secondary **What's the plan?** control opens a separate mode on the existing board, with 2–4 short steps and a switch between the learner's plan and the opponent's counterplay.
- The plan identifies its chapter and anchor position. Pieces remain stationary. Dashed routes mean multi-turn intent; rings indicate key squares; support lines have no arrowheads. Every visual has matching text.
- Real example continuations, if included, use alternating legal moves and their own replay controls. They must be labeled separately from schematic routes.
- Closing restores the exact chapter, ply, personal variation, scroll and focus. Moving off the authored line hides the plan's arrows and offers a position-specific teacher follow-up.
- No plan or teacher hints are exposed during unanswered branch practice. A plan may be offered after a completed attempt.

### Content and generation

- Ship authored plans for a small pilot, including a White and Black repertoire. Expand after chess review, rather than producing 68 unreviewed plans at once.
- Use existing lesson/PGN notes as the offline fallback. Missing notes mean **No plan written yet**, not invented generic strategy.
- After importing an opening, offer **Draft a visual plan** for the selected chapter. Do not silently generate an entire repertoire or delay import while calling a model.
- An AI response is a structured, bounded draft, displayed with its source and kept only on an explicit **Keep** action. It must not replace authored or user-edited content.
- Follow-up questions reuse the teacher with the chapter, anchor and plan attached. The prototype's AI actions are illustrative and make no model calls.

### Correctness and reuse

- Validate the anchor against chapter moves, square names, route origin pieces, piece geometry and size limits. A blocked route can be a future goal; do not pretend to execute a plan by inserting null moves or alternating the turn artificially.
- Validate an example as a real line and optionally inspect its evaluation with Stockfish. Label only that example as checked. A legal line or good evaluation does not prove the strategic explanation or timing.
- Scope plans to a chapter and content hash covering side, anchor, moves, notes and schema/prompt version. EPD alone cannot select a plan reliably. Renaming does not invalidate content; substantive line changes mark generated plans stale and hide their arrows.
- Preserve source/model/time, distinguish drafts from user edits, and count model requests against the existing usage limits. Send opening content, not personal teacher memory, for reusable drafts. Treat imported comments as untrusted content.
- Do not silently export generated advice as PGN-author prose. Preserve provenance in a future explicit plan export. Preserving `%cal` and `%csl` on import is a follow-up that needs parser, merge, storage and export coverage.

## Consequences

- Plans and opening lines have different meanings and validation. Plan routes never enter `opening_paths`, graded answers or spaced repetition automatically.
- No new UI framework or image-generation dependency is needed. The existing board can be extended with dashed paths and programmatic square highlights.
- Dynamic generation is optional and user-triggered. Saved plans need invalidation and provenance; this addresses staleness but not correctness.
- `ARCHITECTURE.md` now documents the plan API/module, storage, teacher usage accounting, lesson mode and PGN annotations.

## Artifacts

- [Interactive proposal](../proposals/opening-plan.html)
- [Research and staged scope](../proposals/opening-plans.md)
