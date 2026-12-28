# Changelog

All notable changes to Second are documented here. The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

## [0.4.0] - 2026-12-28

### Added

- Visual opening-plan mode with step-by-step piece routes, key squares, both sides' ideas and a return to the same lesson position.
- Offline pilot plans for Italian and Caro-Kann chapters, plus existing notes for other chapters.
- Optional one-chapter AI plan drafts with explicit Keep, source labels, usage limits and stale-content detection.
- Preservation of PGN author arrows and square highlights through repertoire preview, saving, merging and export.

## [0.3.1] - 2026-12-24

### Fixed

- Game review shows a labeled best-reply arrow for the side to move, including when that reply matches the move played. Alternatives to the selected move are labeled separately in the coach panel.
- Restored the current-position evaluation bar beneath the review board, with White/Black winning chances, an explicit unavailable state for missing analysis, and controls that remain visible on phones.
- Play ignores stale board responses after a new game or page change. Board input pauses during setup, and bot greetings arrive once the board is ready.

### Changed

- Updated the README, all seven GIF/MP4 demo pairs and all seven screenshots for the 0.3.0 interface, using public demo games and a fresh Linux installation recording.

## [0.3.0] - 2026-12-23

### Added

- Keyboard controls for every chessboard, with square names and move announcements for screen readers.
- Home session strip with mistake marks, puzzle source links, recent training-focus history and week-over-week stats.
- Opponent strip with bots, custom bots, engines and your record against each.
- Chat beside the moves in Play, random colour selection and inline confirmations for destructive actions.

### Changed

- Refined Study design with shared spacing, buttons, clearer navigation and readable board coordinates across themes.
- Analysis and Board vision put the board higher on the page; mobile Home puts training first.
- Puzzle labels use plain language and removed puzzles can be restored with Undo.

### Fixed

- Games played here store their real opening for filters and statistics; existing games are backfilled.
- Reanalysis keeps puzzle source games, positions and move numbers together; Undo keeps retired puzzles retired.
- Home focus and engine-record queries avoid scanning imported game histories unnecessarily.
- Bot strip overflow, clipped custom-bot menus, capture counts for custom starting positions, and keyboard handling behind dialogs.

## [0.2.2] - 2026-12-22

### Added

- The installer installs the latest release. Set `SECOND_REF=main` for the newest code, or a tag such as `SECOND_REF=v0.2.2` to pin a version.
- A security policy with private reporting through GitHub, and issue templates for bugs and ideas.
- A macOS CI job, run on release tags and by hand. It runs the real installer, `second doctor` and the server, plays a bot move, checks a Stockfish hint, and installs and removes the launchd service.

### Changed

- `second doctor` says the parts marked ✗ are optional, instead of printing "Ready." next to them with no explanation.
- The installer is quieter: uv no longer lists every package, and the skipped teacher step says how to set it up later.
- `second serve` says at startup when Stockfish is missing, instead of failing only on the first hint.
- `second service install` leaves temporary and missing directories from the installing shell out of the service's PATH.

### Fixed

- A custom `SECOND_DATA_DIR` (a second instance, or `second service install` with one) now finds the Stockfish the installer downloaded. Before, it reported "Stockfish not found" and bots played without it.
- `second service uninstall` on macOS no longer leaves a "disabled" entry for the service in launchd.

## [0.2.1] - 2026-12-22

### Added

- Your record against each bot: wins, draws and losses on the bot cards and in the chat header, updated when a game ends. Bots know the record and may bring it up.
- Upload your own picture for a bot you design: crop it in the designer, or paste or drag it in. Exported bots carry the picture, and backups include it.
- The calibration script measures against Stockfish levels up to 3100.

### Changed

- Bot ratings measured against stronger opponents: Rico 2200, Kowalski 3050 and Skipper 3400. The designer's strength choices match them, and new bots default to Casual (1500).
- Games against a bot remember which bot it was, including games played before the bots were renamed.

## [0.2.0] - 2026-12-22

### Added

- Rebrand to Second: new name, Study and Study Light themes, knight logo, favicons and banners, and the `second` command with a `coach` alias.
- One-line installer for Linux and macOS that installs Second and Stockfish and prints the next steps.
- `second setup stockfish` and `second setup teacher` to install the engine and connect the teacher.
- `second doctor` to check Python, Stockfish, the Pawn weights and pi.
- `second service install` to start Second at login with systemd on Linux or launchd on macOS.
- `second backup` and `second restore` to move your games, drills and teacher chats to another computer.
- Import repertoires from PGN files and Lichess studies, including Lichess study search.
- Paste Lichess study, opening and game links to add them to a repertoire.
- Opening builder with merge preview, plus share, export and import for repertoires.
- Teacher through pi: ask about a position, replay Stockfish-checked lines, correct failed answers and analyse earlier positions.
- Teacher context on the Repertoire page, and optional teacher memory.
- Guide to reaching Second from your phone over Tailscale.
- Five bots to play and chat with: Private, Psyduk, Rico, Kowalski and Skipper.
- Bots play through Stockfish in their own style, with their own openings and chat lines.
- Bots chat through a fast model when pi is set up, with built-in lines when it is not.
- Measured bot ratings from 1300 to 3100, and `scripts/calibrate_bots.py` to measure them again.
- Bot designer to create your own bot with a name, strength, style, colour, emblem and voice, with export and import.
- CI jobs for engine tests, the installed wheel, a backup and restore round trip, and browser end-to-end tests.

### Changed

- Second now needs Python 3.13 or newer.
- Guided review explains costly moves in plain language and lets you try another move first.
- Branching opening practice and lessons for more openings.
- Play page: play Pawn at five levels or Stockfish at a chosen depth, with a blunder check.
- Six themes, including Study Light and Auto.
- Rewritten README and guide, with screenshots and short demos.
- Docker image and compose setup for self-hosting.

### Fixed

- Sync keeps a completed-through checkpoint so an interrupted sync cannot skip games.
- Restore validates the database before swapping files and rolls back a partial restore.
- Settings validate and bound values on save and tolerate bad stored values.
- Drills reconcile after reanalysis and account removal, and a retired game drill returns when the position qualifies again.
- Teacher reserves chats before streaming, counts in-flight answers toward the daily cap, and re-verifies corrected answers.
- Empty charts no longer draw NaN coordinates, and the analysis board stops updating after you leave it.

## [0.1.0] - 2026-12-07

- First version (Pawn Coach), before the rebrand.
