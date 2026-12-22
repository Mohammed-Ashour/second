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

`coach/bots.py` loads the characters in `coach/data/bots.json`, picks a bot's move from Stockfish's candidates (book, margin, style, blunders) with the shared interactive engine, and writes its chat lines through pi. The server builds the facts for each line from the position; the browser (`coach/static/bots.js`) only reports what happened and falls back to canned lines.

`coach/teacher.py` builds a bounded profile from local records and settings. The browser previews it via `/api/teacher/memory`. Cross-chat context is opt-in. The browser keeps guided review reflections out of teacher prompts.

## Architecture Change Protocol
Keep the training API and browser client in sync. Exercise database changes with isolated tests. `sh scripts/check.sh` runs lockfile validation, Ruff, ty, pytest and JavaScript syntax checks.

## Future Clarifications
How to separate practice recommendations by time control remains open.
