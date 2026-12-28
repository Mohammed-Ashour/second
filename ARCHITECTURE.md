# Second Architecture

## Purpose
Turn the player's own chess games into analysis and practice.

## Scope and Assumptions
Local training flow verified December 20, 2026 against README.md, docs/ and source.

## System Overview
One Python service serves the browser client and reads SQLite.

## Architecture Diagram
```mermaid
flowchart LR
  Browser --> API --> Training --> SQLite
  API --> Activity --> SQLite
  API --> Teacher --> SQLite
  Teacher --> Pi
  API --> Bots --> Pi
```

## Runtime Entry Points
`pyproject.toml` maps the `second` command (and the older `coach` alias) to `coach.cli:main`, which starts `coach.app`.

## Architectural Layers
`coach/static/app.js` renders routes. `coach/training.py` selects drills. `coach/db.py` owns storage.

Brand and themes: `coach/static/style.css` holds the colour tokens. The default `:root` is Study (warm dark); `data-theme` blocks add Study Light, Mocha, Frappé, Everforest and Latte, listed in `THEMES` in `coach/static/app.js`. The original logo lives in `coach/static/logo.svg` and `favicon.svg`; README banners and the social card are in `docs/brand/`.

`coach/static/workspace.js` and `coach/static/workspace.css` adapt the same board pages to desktop and mobile. The first two children of `.boardpage` are the board column and the study panel. The shell adds a desktop divider and stores the rail state and preferred width in local storage. `coach/static/teacher.js` owns the teacher sheet and its open state.

## External Integrations
`coach/importers.py` reads Lichess and Chess.com games. Analysis uses Stockfish and Pawn (the built-in human-like opponent).

## Core Data Flow (Current)
Analysed moves supply recent error counts. `/api/today` returns the focus, session IDs and first position. `/api/home` supplies activity and trends.

`/api/review/{game_id}` replays stored moves and cached Stockfish continuations. `/api/branches` joins lesson paths and saved lines with position history. Both routes are read-only. The browser uses `/api/check-move` for alternatives and off-book replies.

## Module Ownership Boundaries
Lessons match played moves against the same-side chapter catalog in `coach/lessons.py`. Exact prefixes preserve notation when switching variations. `coach/training.py` caches up to 256 opening paths and 256 saved-line summaries per process. Each branch request assembles fresh nodes and batches review, game and score reads. Saved-line due counts come from live drills.

`coach/analysis.py` stores the depth Stockfish reports and prevents shallower searches replacing deeper entries in `positions`. The browser uses scores included in lesson branches before requesting `/api/lesson-score`. Unanswered practice hides evaluation and move hints.

Lesson branches use `opening_paths` for personal sequences and `opening_reviews` for preferences and spaced practice by EPD. `training.opening_nodes` merges chapter and personal paths, including transpositions. The lesson samples decisions without replacement, optionally by observed reply count. Only the answer endpoint schedules reviews. Daily drills remain independent.

The server ranks errors and schedules reviews. The browser tracks session retries and renders the recap.

Opening plans are separate from practice lines. `coach/plans.py` reads authored pilot data from `coach/data/opening_plans.json`, validates schematic routes against a chapter anchor and manages content hashes and kept drafts. `coach/plans_api.py` exposes read, explicit draft, Keep and remove routes under `/api/lessons/{id}/plan`. Reads never call a model. Kept drafts live in `opening_plans`, scoped to a lesson/chapter and content hash; short-lived server-held draft tokens prevent clients from supplying their own plan or provenance on Keep. Repertoire deletion removes its kept plans.

`coach/static/openingplans.js` temporarily takes over the lesson board and side panel, snapshots/restores study state and isolates asynchronous responses. Programmatic plan rings are separate from user drawings in `coach/static/board.js`. Dashed routes are strategic intent, not moves to replay or grade. The mode stays out of unanswered branch practice. Follow-ups use the teacher with the chapter anchor and plan text.

Repertoire chapters keep author arrows and square highlights in `rep_chapters.annotations`, anchored by the number of moves applied. `coach/repertoire.py` preserves these through PGN parsing, trimming, merging and export. Merging existing lines can fill missing diagrams without changing moves or practice progress; saved marks win conflicts. Generated plans are not exported as PGN-author comments.

Plan generation uses the configured teacher model through pi without personal chat memory. `teacher_usage` records plan calls before execution and reserves teacher calls, so plans and chats share the daily limit, including failed plan attempts. Validating diagrams checks structure and geometry; it does not certify strategic advice. Existing database backups include kept plans and author annotations.

`coach/bots.py` loads the characters in `coach/data/bots.json`, picks a bot's move from Stockfish's candidates (book, margin, style, blunders) with the shared interactive engine, and writes its chat lines through pi. The server builds the facts for each line from the position; the browser (`coach/static/bots.js`) only reports what happened and falls back to canned lines.

Bots you design are stored whole (the bots.json format) in the `user_bots` table, with ids `u-<slug>-<4 hex>` so they can't collide with built-ins. `bots.load()` merges them after the built-ins (marked `custom` in the public list), so `bot:<id>` levels, `/api/play`, `/api/play/save` and `/api/bots/say` treat both alike. `POST /api/bots/design` drafts a character without saving it: one pi call (60 s timeout, counted toward the bot daily cap) or templates; the answer is parsed, merged over the templates and passed through the same `validate()`. A designed bot's rating and `play` are recomputed from its `design.strength`/`design.style` on every load (from the built-in nearest in rating), never taken from the model or a file. CRUD, export (`{"second_bot": 1, "bot": ...}`) and import (64 KB cap, new id on conflict) are in the same router; the designer page is `coach/static/botdesigner.js` (`#/bot/new`, `#/bot/<id>`). For custom bots the system prompt repeats the generic rules after the persona, so a persona can't switch them off.

A custom bot's own picture is cropped in the browser (`coach/static/botpicture.js`) to a 256x256 WebP (PNG where the browser can't write WebP) and kept in the page until Save; then the designer saves the bot and POSTs the raw bytes to `/api/bots/{id}/picture`. `coach/bot_pictures.py` checks them by their headers only (PNG chunk walk with CRCs, or the WebP RIFF/VP8/VP8L/VP8X headers; 256x256, 256 KB, no animation), with no image library, and stores `<data dir>/bot-pictures/<id>.<png|webp>` (temp file + rename). The bot's `portrait` becomes `upload:<ext>:<12-hex sha256>`, which only the server sets: a create or import drops it, an edit keeps the current picture for any `upload:` value, and choosing an emblem removes the file. `public()` adds `portrait_url` (static SVG or `/api/bots/{id}/picture?v=<hash>`, served with `nosniff`, `default-src 'none'` and an immutable cache for the current version). Exports carry the picture as a data URL in `bot.picture`; import checks it like an upload (512 KB file cap only with a picture). `second backup`/`restore` carry `bot-pictures/` like `teacher/`.

`coach/teacher.py` builds a bounded profile from local records and settings. The browser previews it via `/api/teacher/memory`. Cross-chat context is opt-in. The browser keeps guided review reflections out of teacher prompts.

## Architecture Change Protocol
Keep the training API and browser client in sync. Exercise database changes with isolated tests. `sh scripts/check.sh` runs lockfile validation, Ruff, ty, pytest and JavaScript syntax checks.

## Future Clarifications
How to separate practice recommendations by time control remains open.
