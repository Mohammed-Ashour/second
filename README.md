# Pawn Coach

A self-hosted chess coach for your own games. It imports everything you play on **Lichess** and
**Chess.com** (plus **ChessUp** board games and any PGN), analyses every move with **Stockfish** and the tiny **[Pawn](https://github.com/d3xvn/pawn)**
transformer, finds the positions you keep getting wrong and *why* (hanging pieces, missed tactics, allowed
mates), and turns all of it into a ten-minute daily session: your own mistakes as puzzles and opening lines
to learn. A teacher you can ask about any position explains the ideas, with Stockfish checking every line.

It is one Python process, one SQLite file, a 2 MB model and the Stockfish binary. It runs
comfortably on a laptop or a small VPS.

![Home: today's session, your year at the board, this week and what you've been doing](docs/screenshots/home.png)

## Contents

- [What it does](#what-it-does)
- [How it trains you](#how-it-trains-you)
- [The teacher](#the-teacher)
- [Screenshots](#screenshots)
- [Installation](#installation)
- [Adding your accounts](#adding-your-accounts)
- [ChessUp and other PGN files](#chessup-and-other-pgn-files)
- [Running it permanently](#running-it-permanently)
- [Sharing it on your tailnet](#sharing-it-on-your-tailnet)
- [Settings](#settings)
- [How the analysis works](#how-the-analysis-works)
- [Changes to Pawn](#changes-to-pawn)
- [Development](#development)
- [Credits](#credits)

## What it does

| Page | What you get |
|---|---|
| **Home** | Preview the first position of today's session, resume a recent opening line, practise a recurring weakness or review a recent game. The session recap separates first attempts from retries and shows a missed position to explore. |
| **Review › Progress** | Training calendar, weekly comparison, activity history and six months of rating, accuracy and exercises. |
| **Train › Puzzles** | Your mistakes as puzzles on a spaced-repetition schedule, filterable by error type. Any move within 3% of the best counts as correct. Mistakes from your last 30 games, repeated ones and your lines stay in the queue; older one-off mistakes are archived, with a switch to include them |
| **Train › Openings** | **My repertoire:** opening lessons for White and for Black, your repeated opening mistakes as short lines (*1.Nf3 e5 2.Nxe5*), and the lines you saved. Each line trains move by move, with the opponent's moves played for you. Colour-coded tags to filter by. **Explorer:** every position you reached in *your* games, the moves you chose, how they scored, how often they went wrong, Stockfish's best move and Pawn's instinct, and a report per opening |
| **Train › Board vision** | Timed drills to learn the board: find a named square, name a marked square, light or dark without a board, every knight move from a square, and whether a bishop reaches a square. Plays as White, Black or random; best scores are kept. Includes memory techniques for squares and colours |
| **Play** | Play Pawn at five levels, or Stockfish at a depth you choose (1 to 20), from any position. Click a move to look back through the game. Hints come from Stockfish. An optional **blunder check** asks you to look again before your move is played, or warns you only when it's a blunder |
| **Study › Analysis board** | Paste a PGN (variations included) or a FEN, or open one of your games. Explore lines with Stockfish's top 3 and Pawn's instinct, save the analysis, and turn any line into exercises with **Train this line** |
| **Study › Saved** | Positions you kept with **★ Save** (on any board page, or a teacher answer), with your notes, and your saved analyses. Any saved position can become a puzzle |
| **Study › Teacher chats** | Every conversation with the teacher. Opening one puts its position on the analysis board with the chat beside it, so you can carry on |
| **Review › Games** | Guided review picks up to three of your costliest decisions. Try a move before seeing the answer, step through both continuations and play from any position. Full game analysis keeps the evaluation graph and move list. |
| **Review › Patterns** | **Overview:** the position that costs you most often, your record, accuracy and rating by month, where in the game your errors happen, pattern vs calculation misses, top openings and recent games. **Repeated mistakes:** positions you reached more than once and got wrong, with the move(s) you keep playing and the better move |
| **Ask the teacher** | On any board page: a chat about the position, answered by a language model through [pi](https://github.com/earendil-works/pi), with Stockfish checking every line. On the Openings page it gets your lessons, opening results, habits and lines instead, for questions about what to play. See [The teacher](#the-teacher) |

On desktop, collapse the sidebar or drag the divider beside a board. Double-click the divider to reset it. Press **Z** for focus mode and **T** to ask the teacher when available. In a game, use **← / →** to step, **F** to flip and **Home / End** for the first or last position. In Analysis, **↑ / ↓** switch between sibling variations.

On mobile, use the bottom navigation. In full game analysis, swipe across the move controls, switch between Coach, Moves and Engine, or tap **⋯** for game actions. Drag the teacher sheet by its handle or tap it to change height.

Every board supports **right-click drawing** as on Lichess: drag with the right button for an arrow,
right-click a square for a circle; hold Shift for red, Alt or Ctrl for blue, both for yellow. A left click clears them.

### Pattern or calculation?

For every mistake, the coach checks whether Pawn finds the right move in a single glance, without
searching. If it does, the miss is a **pattern** you should learn to see. If Pawn misses it too, it
needed **calculation**. Patterns shows how your mistakes split, and drills can be filtered by kind.

## How it trains you

1. **Every error gets a name.** Each mistake and blunder is labelled from Stockfish's lines with plain
   python-chess logic (no extra engine time):

   | Label | Meaning |
   |---|---|
   | Left material hanging | Your opponent's best reply simply takes something you left undefended |
   | Allowed a tactic | Their best reply is a check, a double attack or a combination that wins material |
   | Allowed a mate | After your move, they have a forced mate |
   | Missed a free piece / a double attack / a forcing move / a mate | You had a tactic and didn't play it |
   | Deeper tactic | No short tactic, but material changes hands three to five moves into Stockfish's line |
   | Let a won game slip | You were more than three pawns up before the move |
   | Weakened your king | A pawn push from in front of your castled king |
   | Endgame technique | Four or fewer pieces (not counting pawns and kings) left on the board |
   | Opening inaccuracy | In the first ten moves |
   | Strategic error | None of the above: a long-term concession |

   The rules are checked in that order, and the first that fits wins. Patterns shows how your errors split,
   while Home ranks non-positional errors across your last 30 analysed games. The error affecting the most games becomes your training focus, with ties broken by blunders and then total occurrences. In a game review, the
   label is shown under the move, and **Why? Ask the teacher** gets a full explanation of that move,
   checked with Stockfish. The analysis board has the same button for any move, graded or not.
2. **Review each game while it's fresh.** Guided review hides the evaluation until you try a move or choose Compare moves. Your plan stays on the page for the recap. Exploring a line doesn't grade a drill. Use **Quiz me on my mistakes** for scored practice.
3. **Practise your worst habit.** The rest of the session is drills tagged with your top habits, with
   repeated positions and pattern misses first. A missed position comes back once at the end of the session,
   then on the spaced-repetition schedule.
4. **Fix the openings you keep getting wrong.** Under Openings › Move tree, follow the board or select a move. The tree combines lessons and saved lines from the starting position. Game counts come from positions reached as the selected colour, including transpositions. Clean runs count completed line exercises without a mistake. Select an opponent reply outside the displayed book to practise your response with Stockfish. The Openings page turns repeated opening mistakes into
   lines from move one to the better move. Lines you build on the analysis board work the same way, and
   their positions join the daily session when due.
5. **Learn a repertoire.** Fifteen opening lessons, four for White and eleven for Black, each with chapters of
   main lines and the idea behind every key move:

   | As White | As Black |
   |---|---|
   | Italian Game (and Black's 2...d6 or 2...Nf6) | 1...e5 against the Italian, Ruy Lopez, Scotch, Four Knights and King's Gambit |
   | 1.e4 against the Scandinavian, French, Caro-Kann, Sicilian (2.c3) and Pirc | 1...Nf6 and ...d5 against the Queen's Gambit, the London and 2.Nf3 |
   | 1.Nf3 and the London setup | Pirc Defence (1...d6) |
   | Colle System (d4, Nf3, e3, Bd3, c3, Nbd2, then e4) | Against the Colle: bishop out before ...e6, or ...c5 against the classical setup |
   | | Sicilian (1...c5): the Najdorf against 6.Be3, 6.Be2 and 6.Bg5, plus 2.c3, 3.Bb5+, the Smith-Morra and 2.Nc3 with f4 |
   | | Sicilian Kan and Taimanov (2...e6), including the hedgehog and the King's Indian Attack |
   | | Sicilian Accelerated Dragon and Dragon: 5.Nc3, the Maroczy bind, the Rossolimo and the Yugoslav Attack |
   | | Sicilian Sveshnikov, Classical (Richter-Rauzer, Sozin) and Scheveningen (6.Be2, the Keres Attack) |
   | | Caro-Kann (1...c6): Advance, Classical, Exchange, Panov and Two Knights |
   | | Slav (1...d5 2...c6): 4.Nc3 dxc4, the slow 4.e3, the Exchange and the early Qb3 |
   | | The ...Bf5 system against 1.d4 (low theory): one setup against the London, Colle, Queen's Gambit and Trompowsky |

   Lessons, saved lines, opening habits and the opening report carry **colour-coded tags**: move tags
   such as *vs 1.e4* and *1...c5* (as Black) or *1.e4* and *vs 1...e5* (as White), coloured by the move, so
   *vs 1.e4* and *1.e4* match; and style tags such as *Solid*, *Sharp*, *System* or *Low theory*. Click
   any tag to filter by it, and combine tags to narrow down.

   Each lesson shows where **your** games left the book on your own move (e.g. "After 1.Nf3 d5 you played
   2.g3 12 times. The lesson plays 2.d4"). A move that is book in another of your lessons, like 2...Nc6
   in the Sicilian, doesn't count as leaving the book. **Practise this chapter** adds it to your repertoire, so it
   trains move by move, explanations included, and joins the daily session. Every line is checked by the
   tests for legality and was checked with Stockfish at depth 18: no move for your side gives up more than 4%.
   **Explore variations.** Follow a coloured arrow or select its matching move to see the plan. For example, after `1.e4 e5 2.Nf3 Nc6 3.Bc4`, compare `3...Bc5` with `3...Nf6`. The lesson follows named variations on both sides, even when a reply leads to a different opening. On your turn, **Show Stockfish alternatives** adds other close replies. Play off book and save a personal branch after your response.

   **Branch practice** quizzes individual positions and shares progress across move orders. **Real-game practice** weights known replies by how often you faced them. Arrows and evaluation stay hidden until you answer. Exploring a variation does not schedule a review or replace a daily drill.

6. **See the board.** Board vision drills train you to know every square by name and colour from either
   side, and to see knight and bishop moves without counting. Each run counts toward your streak.
7. **Build the habit at the board.** In Play, turn on the blunder check to stop and look for your opponent's
   checks, captures and threats before each move.
8. **Keep what matters.** **★ Save** any position, with a note, from any board page or from a teacher
   answer. Saved positions are listed under Study › Saved, and any of them can become a drill.
9. **Ask the teacher.** On a game, a lesson, the analysis board, the opening explorer, a game against Pawn, or a drill once
   you've answered, **Ask the teacher** opens a chat about the position on the board: why a move is good or
   bad, what the plan is, what to remember. See [The teacher](#the-teacher).

## The teacher

The teacher is a language model that explains positions, with Stockfish supplying the facts.

- **It runs through [pi](https://github.com/earendil-works/pi).** The server calls the `pi` agent CLI, so
  any provider you're logged in to with `pi auth login` works (for example OpenCode Go: DeepSeek, GLM,
  Kimi, Qwen, MiniMax and more). Pick the model in the panel, and switch in the middle of a chat if you
  like: the conversation carries over. Each chat is a pi session stored in `data/teacher/`.
- **The app does the chess.** Every question about a new position is sent with the board, a list of what
  attacks and defends each piece, the material, Stockfish's top lines, the last move and how much it cost,
  the move you played there, and any lesson note. The chat follows the board: step to another move and
  ask again.
- **Lines are checked.** A pi extension ([`coach/teacher_ext.ts`](coach/teacher_ext.ts)) gives the model
  a `stockfish` tool, which calls back into the app to check any line before the model talks about it,
  from the current board, an earlier position of the game, or any FEN. A `show_board` tool puts small
  boards into the answer, with a line you can step through.
  After each answer the app replays every line in it on the board ([`coach/teacher_check.py`](coach/teacher_check.py)):
  it finds the position each line starts from (the board, earlier in the game, a Stockfish line, or an
  earlier line of the answer) and evaluates it. Checked moves are dotted: click one to replay its line on a
  small board; moves that couldn't be checked are underlined in orange, illegal ones in red.
- **Check every line with Stockfish** (a checkbox in the panel, on by default): when an answer has an
  illegal line or one that can't be placed, the app sends the check results back to the model and shows
  the corrected answer instead. That answer is slower and costs about twice as much.
- **Teacher memory** is off by default. In Study › Teacher chats, preview the profile and edit your goals. When enabled, new chats and position changes include notes, recent error counts, practice misses and up to five saved line names with training results. A separate switch adds up to 150 characters from each of the last four questions. This is shared across the installation. Clearing notes and disabling memory does not erase chats, practice data or earlier model sessions.
- **What leaves your machine:** the position, the moves, your question, relevant lesson or repertoire context and any enabled profile data go to the selected model provider. Avoid including private details in notes, questions and line names. Settings has a daily answer limit as a spending guard. A
  typical answer costs well under a cent with DeepSeek V4.1 Flash.

Language models still make mistakes in their explanations, even with the facts in front of them. Treat
the engine lines as the truth and the prose as a second opinion.

## Screenshots

The screenshots use 120 public Lichess games of a well-known player as demo data.

| | |
|---|---|
| ![Patterns](docs/screenshots/dashboard.png) | ![Analysis board](docs/screenshots/analysis.png) |
| **Patterns.** The position you most often get wrong, your record, trends and the kinds of errors you make. | **Analysis board.** Variations, Stockfish's top lines, Pawn's instinct, and "Train this line". |
| ![The teacher](docs/screenshots/teacher.png) | ![Saved](docs/screenshots/saved.png) |
| **The teacher.** Ask about any position; every line in the answer is checked with Stockfish. | **Saved.** Positions and teacher answers you kept, with your notes. |
| ![Opening lesson](docs/screenshots/lesson.png) | ![Repertoire](docs/screenshots/repertoire.png) |
| **Opening lesson.** Key ideas, where your games left the book, and each line with explanations. | **Openings.** Lessons for White and Black, opening habits to fix, and your saved lines. |
| ![Opening explorer](docs/screenshots/openings.png) | ![Repeated mistakes](docs/screenshots/mistakes.png) |
| **Opening explorer.** Your moves from each position, results, errors, and the engines' view. | **Repeated mistakes.** Positions you keep reaching and keep getting wrong. |
| ![Puzzles](docs/screenshots/drills.png) | ![Play Pawn with the blunder check](docs/screenshots/play.png) |
| **Puzzles.** Your own mistakes, scheduled for review. | **Play.** Against Pawn or Stockfish; the blunder check stops you before a bad move. |
| ![Game review](docs/screenshots/game.png) | ![Save a position](docs/screenshots/save.png) |
| **Game review.** Evaluation graph, annotations and best moves. | **★ Save.** Keep a position with a note, and make it a drill. |
| ![Accounts and settings](docs/screenshots/settings.png) | |
| **Accounts and settings.** Paste a link or a username. | |

<img src="docs/screenshots/mobile.png" alt="Home on a phone" width="300">

## Installation

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) and Python 3.11 or newer
(uv installs Python for you if needed). It runs on Linux and macOS, CPU only. No GPU or ML
framework is needed.

```bash
git clone git@github.com:Mohammed-Ashour/pawn-coach.git
cd pawn-coach
./scripts/setup_stockfish.sh   # downloads the official Stockfish 19 build into ./bin, no root needed
uv run --locked --no-dev coach # open http://127.0.0.1:8765
```

If you already have Stockfish installed, skip the script. The app finds `stockfish` on your
`PATH`, or you can set its path in Settings.

Options: `uv run coach --host 127.0.0.1 --port 8765`. The database lives in `data/coach.db`;
set `COACH_DB=/path/to/file.db` to put it elsewhere.

### Docker

```bash
docker compose up -d --build   # http://127.0.0.1:8765, data kept in ./data
```

## Adding your accounts

Open **Settings** and paste any of:

- `https://lichess.org/@/yourname`
- `https://www.chess.com/member/yourname`
- `yourname` (with "Auto-detect", both sites are checked and every match is added)

The first import fetches your most recent games (500 by default; you can choose all). **Import older**
fetches earlier history. New games are synced automatically every 6 hours, and **Sync** does it on
demand. Analysis starts as soon as games arrive, newest first. Progress is shown at the bottom of
the sidebar.

## ChessUp and other PGN files

ChessUp has no public API, so its games are imported as PGN. Online games you play on a ChessUp board
go to your Chess.com or Lichess account and are already imported. Games against the board's AI and
two-player games stay in the ChessUp app:

1. In the ChessUp app, open **Your Games → View All** (on ChessUp 2, import new games from the board
   first under **Activity**), open a game and choose **Export PGN** or **Copy to clipboard**.
2. In Pawn Coach, open **Settings → ChessUp and other PGN files** and paste the PGN or
   drop the `.pgn` files. One file can hold many games.

Your side is found from the names you enter there and your account usernames. If those don't settle it,
you are the side the ChessUp AI didn't play; failing that, choose White or Black. Importing the same game
twice does nothing. ChessUp's non-standard promotion notation (`g7xg8Q+`) is handled. Games without a time
control are labelled *over the board*, and **on ChessUp** in the filter bar shows only these games.
Any PGN works the same way, for example over-the-board tournament games or other apps.

## Running it permanently

A systemd user service is included:

```bash
cp deploy/pawn-coach.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now pawn-coach
loginctl enable-linger "$USER"   # keep it running when you're logged out
```

The service expects the repo at `~/Projects/pawn-coach`; edit `WorkingDirectory` if yours is
elsewhere. Logs: `journalctl --user -u pawn-coach -f`.

## Sharing it on your tailnet

The app has **no login**, so don't expose it to the internet. [Tailscale Serve](https://tailscale.com/kb/1312/serve)
makes it available to your own devices only, over HTTPS:

```bash
tailscale serve --bg --https=8443 http://127.0.0.1:8765
# -> https://<machine>.<tailnet>.ts.net:8443
tailscale serve --https=8443 off   # to stop
```

Don't use `tailscale funnel` for this: that makes it public.

## Settings

| Setting | Default | Notes |
|---|---|---|
| Theme | Mocha | **Mocha** (cool dark), **Frappé** (softer dark), **Everforest** (warm greens, less blue light, for late nights), **Latte** (light, for daytime) or **Auto** (Latte or Mocha, following your system). Each has its own board colours. Saved per browser |
| Depth | 14 | Stockfish depth per position. 12 is quick, 18+ is slow but sharper |
| Parallel workers | half your cores, max 4 | Stockfish processes analysing games at once (restart to apply) |
| Threads / hash per worker | 1 / 32 MB | |
| Analyse only first N plies | 0 (whole game) | 40 analyses just the openings, much faster |
| Auto-sync every | 6 hours | 0 turns it off |
| Lichess API token | none | Optional, for faster Lichess downloads. Create one with no scopes |
| Teacher model, thinking, answers per day | DeepSeek V4.1 Flash, low, 150 | See [The teacher](#the-teacher). The model can also be switched in the panel |
| Drill queue | your last 30 games | Older one-off mistakes are archived. Switch it on the Puzzles page ("Include them") |

Resource use: Pawn takes about 9 ms per position on one core. Stockfish evaluations are cached per
position and shared across games, so openings you repeat are only analysed once. The database grows by
roughly 35 KB per analysed game (178 games ≈ 6 MB). The app uses about 250 MB of RAM when idle
and peaked around 650 MB while analysing with 4 workers. Stockfish processes exit when there
is nothing to analyse.

## How the analysis works

- Each position is evaluated by Stockfish and converted to a win probability with Lichess's curve.
- A move's **loss** is the drop in the mover's win probability. Like Lichess, it is an
  **inaccuracy** (?!) at 5%, a **mistake** (?) at 10% and a **blunder** (??) at 15%. Accuracy
  uses Lichess's formula, averaged over your moves.
- Pawn looks at each of your positions once. If its first choice is Stockfish's best move, a miss
  there counts as a pattern miss, otherwise as a calculation miss.
- Every mistake or blunder of yours, in a position that wasn't already lost, becomes a drill. A
  wrong answer brings it back in about 10 minutes. Each correct answer spaces it out further:
  1, 3, 7, 16, 35, then 90 days.

## Changes to Pawn

[Pawn](https://github.com/d3xvn/pawn) (MIT) is a 0.94M-parameter searchless chess transformer,
trained with MLX on Apple silicon. This project:

1. **Ports the forward pass to plain NumPy** ([`coach/pawn_model.py`](coach/pawn_model.py)). It
   reads the original safetensors directly, so it needs no MLX or GPU. It picks the same move as
   the MLX model in 99.25% of 2,000 puzzle positions. The remaining gap comes from MLX running in
   bfloat16, while this port runs in float32.
2. **Adds a lookahead mode** (the "Max" level): for the top 6 policy moves, it assumes Pawn's own
   most likely reply and scores the result with the value head. On a 1,000-puzzle sample of
   DeepMind's puzzle set, this raised the solve rate from **76.7% to 83.2%**.
3. **Uses the real game history to avoid repetitions**; the original model only sees the current position.
4. **Adds strength levels** through sampling temperature and top-k.
5. **Handles under-promotion** when promoting to a queen would stalemate.

Pawn's instinct is shown as a second opinion, never as the answer. Hints, drill checking and the
win bar all use Stockfish.

## Development

Run the same checks as CI from the project root. Install `uv` and Node.js (for JavaScript syntax checks). The tests use temporary databases and do not require a Stockfish binary, teacher credentials or a chess account.

```bash
sh scripts/check.sh
```

For individual checks:

```bash
uv sync --locked
uv run --locked ruff check .
uv run --locked ty check --error-on-warning
uv run --locked pytest -q
COACH_DB="$(mktemp -d)/coach.db" uv run --locked coach --port 8799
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
| `coach/lessons.py` | Opening lessons: lines and the idea behind each key move |
| `coach/activity.py` | Home and Progress: year board, weekly totals, activity feed and trends (`/api/home`) |
| `coach/training.py` | Today's session, habits, lines, lessons, analysis board, blunder check API |
| `coach/saved.py` | Saved positions and turning them into drills |
| `coach/teacher.py`, `coach/teacher_ext.ts`, `coach/teacher_check.py` | The teacher: position context, pi runs, the Stockfish tool, checking answers |
| `coach/queries.py` | Patterns, explorer, mistakes and games queries |
| `coach/app.py` | FastAPI routes: drills, play, hints, settings |
| `coach/static/` | Dependency-free single-page UI (board, charts, app, analysis board, teacher panel) |
| `weights/` | Pawn weights (MIT, see `weights/LICENSE-pawn`) |
| `deploy/` | systemd user service |

## Credits

- [Pawn](https://github.com/d3xvn/pawn) by Deven Joshi, MIT.
- [Stockfish](https://stockfishchess.org/), GPLv3. It runs as a separate binary, downloaded at setup.
- [pi](https://github.com/earendil-works/pi), the agent CLI the teacher runs its models through (optional, installed separately).
- Piece set "cburnett" by Colin M.L. Burnett, CC BY-SA 3.0, via Lichess.
- [Barlow](https://github.com/jpt/barlow) by Jeremy Tribby, SIL Open Font License.
- Classification thresholds and the accuracy formula follow Lichess.
