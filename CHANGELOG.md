# Changelog

All notable changes to Second are documented here. The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Fixed

- A custom `SECOND_DATA_DIR` (including `second service install` with one) now finds the Stockfish the installer downloaded, instead of reporting "Stockfish not found" and playing bots without it.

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
