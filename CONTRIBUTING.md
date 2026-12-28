# Contributing

## Development

Run the same checks as CI from the project root. Install `uv` 0.13.12 or newer (`uv self update`; `pyproject.toml` enforces it so an older uv cannot rewrite `uv.lock` in an older format) and Node.js (for JavaScript syntax checks). The tests use temporary databases and do not require a Stockfish binary, teacher credentials or a chess account.

```bash
sh scripts/check.sh
```

For individual checks:

```bash
uv sync --locked
uv run --locked ruff check .
uv run --locked ty check --error-on-warning
uv run --locked pytest -q
SECOND_DATA_DIR="$(mktemp -d)" uv run --locked second serve --port 8799
```

Ruff requires function annotations in the application and tests. `ty` checks Python types, including optional database results and engine scores. The development tools are in the `dev` group. Commit `uv.lock` with dependency changes.

### Opening performance

The first request for a line builds its legal moves or notation. Bounded in-memory caches reuse those calculations until eviction or a restart. Reviews, game counts and due dates are read from SQLite on each request. Lesson pages load existing Stockfish scores at depth 12 or higher alongside the branches; new scores are saved in the same `positions` table as game analysis. A shallower search cannot replace a deeper result. No cache service or warm-up job is needed.

### Source map

| Path | Contents |
|---|---|
| `coach/pawn_model.py` | NumPy Pawn forward pass and board encoding |
| `coach/pawn_engine.py` | Move choice, levels, lookahead, repetition handling |
| `coach/importers.py` | Link and username parsing, Lichess and Chess.com importers |
| `coach/pgn_import.py` | PGN import (ChessUp exports, over-the-board games) |
| `coach/analysis.py` | Stockfish + Pawn analysis workers, drill creation, sync scheduler |
| `coach/motifs.py` | Names each mistake: hanging material, allowed tactic, missed mate... |
| `coach/plans.py`, `coach/plans_api.py` | Chapter plan validation, saved drafts, explicit generation and Keep API |
| `coach/static/openingplans.js` | Lesson-board plan mode, source labels, AI draft preview and restoring study state |
| `coach/data/opening_plans.json` | Authored pilot plans, separate from practice lines |
| `coach/lessons.py` | Opening lessons: lines and the idea behind each key move |
| `coach/repertoire.py` | Imported repertoires: opening search, PGN and Lichess study parsing, masters lines, building from your games, merge, export |
| `coach/repertoire_api.py` | Repertoire API: previews, saving, merging, listing, rename, delete, PGN export |
| `coach/static/repertoire.js` | Add repertoire panel, search, preview, repertoire card actions, share menu |
| `coach/data/openings.tsv` | Opening names and ECO codes (CC0, from lichess-org/chess-openings) |
| `coach/activity.py` | Home and Progress: year board, weekly totals, activity feed and trends (`/api/home`) |
| `coach/training.py` | Today's session, habits, lines, lessons, analysis board, blunder check API |
| `coach/saved.py` | Saved positions and turning them into drills |
| `coach/teacher.py`, `coach/teacher_ext.ts`, `coach/teacher_check.py` | The teacher: position context, pi runs, the Stockfish tool, checking answers |
| `coach/queries.py` | Patterns, explorer, mistakes and games queries |
| `coach/cli.py` | The `second` command: serve, setup, doctor, service |
| `coach/paths.py` | Where data, the database and Stockfish live |
| `coach/pi_setup.py` | Finding pi, the teacher setup wizard, connection test |
| `coach/app.py` | FastAPI routes: drills, play, hints, settings, first-run setup |
| `coach/static/` | Dependency-free single-page UI (board, charts, app, analysis board, teacher panel) |
| `coach/weights/` | Pawn weights (MIT, see `coach/weights/LICENSE-pawn`) |
| `deploy/` | systemd user service template |
| `install.sh` | The one-line installer |
| `docs/brand/` | Logo, README banners and the social preview image |

### Adding a built-in lesson

Built-in lessons live in `coach/lessons.py` today as entries in `LESSONS`. Each chapter is a line of SAN
moves from the standard starting position, ending on your side's move, with notes keyed by move label. The
tests in `tests/test_core.py` check that every line is legal, every note matches a move, each line ends on
your move and the tags are valid style tags. Any lesson, built-in or your own, can be exported as PGN from
`/api/lessons/<id>/pgn` (add `?download=1` for a download), with one game per chapter carrying its title,
side, tags and notes.
