# Opening plan implementation contract

Agreed before implementation, December 28, 2026. Use the existing vanilla JS/FastAPI/SQLite architecture.

## API

- `GET /api/lessons/{lesson_id}/plan?chapter=N` never calls a model. Response: `{plan: Plan|null, source: "builtin"|"saved"|"author"|"notes"|"none", source_hash: str, notes: string[], teacher_ready: bool, stale: bool, author_diagrams: Diagram[]}`. `author_diagrams` may be empty; expose it even when a plan exists so the author source is not lost.
- `POST /api/lessons/{lesson_id}/plan/draft?chapter=N` explicitly generates for ONE chapter. Response `{plan: Plan, draft_id: str, source_hash: str, note: str}`. No hidden model calls during GET/import/save. Failure is a clear HTTP error, not fabricated fallback strategy.
- `PUT /api/lessons/{lesson_id}/plan?chapter=N` body `{draft_id: str, source_hash: str}` keeps the actual server-held draft. Recheck chapter hash; reject stale drafts and replacement of built-in/authored plans. Response same as GET. AI source/model cannot be spoofed through a client Plan body.
- Optional DELETE of a saved generated plan allows returning to the offline notes source.

## Plan

`{version:1, goal:str, side:"w"|"b", anchor:{ply:int,fen:str}, beats:[Beat], watch:str, origin:"builtin"|"ai_draft", model:str|null, created_at:int, source_hash:str}`

AI beats may also include server-computed `warnings: string[]` for immediate routes into enemy pawn coverage; these persist through Keep and are shown beside the step. They do not certify the other routes as safe.

Beat: `{actor:"w"|"b", title:str, text:str, routes:[{piece:"P"|"N"|"B"|"R"|"Q"|"K",path:[square,...]}], squares:[square,...], support:[[square,square],...]}`.

Anchor must be on the actual chapter, default its final position. A route is schematic multi-turn intent, not alternating legal play. Validate bounds, origin piece/actor and piece geometry; do not insert null moves. No engine-certified-plan badges. Optional example lines are deferred unless thoroughly verified and clearly separate.

Sources: authored pilot data (Italian White and one Caro-Kann Black chapter), saved accepted draft for unchanged content, author annotations, existing notes, none. Built-in plans work offline. Notes are not turned into invented routes.

Hash covers chapter moves/notes, lesson side/ideas, author annotations and schema version; rename alone does not invalidate. AI draft is explicitly labeled until kept; kept AI content still identifies its source. Use configured teacher model and usage limits, exclude personal teacher memory, treat PGN content as untrusted. Bound inputs and serialize generation; count generated requests, including failures, toward teacher's daily cap. Drafts expire; keep tokens are scoped to lesson/chapter/hash. DB backup carries all new storage automatically.

## Imported diagrams

Chapter optional `annotations` is a list of `{ply:int, arrows:[{from:square,to:square,color:"green"|"red"|"yellow"|"blue"}], squares:[{square:square,color:same}]}`. Ply is number of moves applied, matching python-chess node comments. Preserve root and branch-specific author annotations within the retained chapter. Never shift annotations when trimming. Validate at most chapter size/limited marks. Store JSON in new `rep_chapters.annotations` column with default `[]`. Expose via `lessons.user_lesson`. Preserve through preview/create/merge/export/reimport. Empty annotations must not discard existing ones on merge. Generated plans are not exported as author prose.

Import agent, as built: `lessons.user_lesson` always returns `chapter["annotations"]` (a list sorted by ply, one entry per position, both `arrows` and `squares` present; `[]` for legacy rows). Built-in chapters have no such key, so read it with `.get("annotations") or []`. Limits: 64 arrows per diagram, 500 marks per chapter. Bad client input is a 400. When two lines have different diagrams for one position, the first (or the already saved one) is kept whole; diagrams are never mixed. Reimporting an existing line fills positions with missing diagrams without changing moves or practice progress. Saved diagrams win conflicts; merge reports added diagrams and conflicts to the UI.

Diagram in plan GET: `{ply:int,fen:str,arrows:[...],squares:[...],note:str}` derived from real chapter moves and annotations. Treat these as author's diagrams, not inferred ordered strategic beats. UI can show them as a distinct source with their true anchor and source label, no grading.

## Frontend

Secondary What's the plan? button in chapter/personal exploration; separate main-board mode and side panel with stepper and side toggles. Dashed/cased intent arrows, support lines without arrowheads, programmatic square rings separate from user drawings. Pieces stay fixed. Preserve exact chapter/ply/free variation/scroll/focus on return. No plan controls or hidden answers during branch recall; use existing branch-practice takeover/hiding. Off-line variation shouldn't reuse a chapter plan as if position-specific: show anchor/source and teacher follow-up.

Prototype: `docs/proposals/opening-plan.html`. Responsive Study styling, accessible controls, Escape returns, plan arrow keys are local to mode, no leaked listeners on route changes. Network actions use cancellation/sequence guards on navigation, close and chapter changes. Escape user/model text before HTML. Newly imported openings can open the same button; no import-time generation.

## File ownership for parallel implementation

- Backend agent: `coach/plans.py`, `coach/plans_api.py`, `coach/data/opening_plans.json`, `coach/db.py`, `coach/teacher.py`, `coach/app.py`, `tests/test_opening_plans.py`. Include annotations column/migration for import agent.
- UI agent: `coach/static/app.js`, `coach/static/board.js`, `coach/static/openingplans.js`, `coach/static/style.css`, `coach/static/workspace.css`, UI tests.
- Import agent: `coach/repertoire.py`, `coach/repertoire_api.py`, `coach/lessons.py`, `coach/static/repertoire.js`, import/export tests. Do not edit db.py; backend adds annotations column.

Do not commit/push until integration; do not alter unrelated files or other agents' changes.
