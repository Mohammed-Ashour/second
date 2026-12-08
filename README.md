# Pawn Coach

A self-hosted chess coach for your own games. It imports everything you play on **Lichess** and
**Chess.com** (plus **ChessUp** board games and any PGN), analyses every move with **Stockfish** and the tiny **[Pawn](https://github.com/d3xvn/pawn)**
transformer, finds the positions you keep getting wrong, turns them into spaced-repetition drills,
and lets you play them out against Pawn.

It is one Python process, one SQLite file, a 2 MB model and the Stockfish binary. It runs
comfortably on a laptop or a small VPS.

![Dashboard: the position you most often get wrong, your record, trends and leaks](docs/screenshots/dashboard.png)

## Contents

- [What it does](#what-it-does)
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
| **Dashboard** | Opens with the position that costs you most often, then your record, accuracy and rating by month, where in the game your errors happen, pattern vs calculation misses, top openings and recent games |
| **Openings** | An explorer built from *your* games: every position you reached, the moves you chose, how they scored, how often they went wrong, Stockfish's best move and Pawn's instinct. Below it, a report per opening with early errors |
| **Repeated mistakes** | Positions you reached more than once and got wrong, with the move(s) you keep playing and the better move |
| **Drills** | Every mistake becomes a puzzle on a spaced-repetition schedule. Any move within 3% of the best counts as correct |
| **Play Pawn** | Play Pawn at five levels from any position: the start, a FEN, a mistake or an explorer node. Hints come from Stockfish, and Pawn's own instinct is shown with a verdict. Finished games are analysed like your other games |
| **Games** | Every game, with a review page: evaluation graph, move classifications, best-move arrows and Pawn's one-glance move |

### Pattern or calculation?

For every mistake, the coach checks whether Pawn finds the right move in a single glance, without
searching. If it does, the miss is a **pattern** you should learn to see. If Pawn misses it too, it
needed **calculation**. The dashboard shows how your mistakes split, and drills can be filtered by kind.

## Screenshots

The screenshots use 120 public Lichess games of a well-known player as demo data.

| | |
|---|---|
| ![Opening explorer](docs/screenshots/openings.png) | ![Repeated mistakes](docs/screenshots/mistakes.png) |
| **Opening explorer.** Your moves from each position, results, errors, and the engines' view. | **Repeated mistakes.** Positions you keep reaching and keep getting wrong. |
| ![Drills](docs/screenshots/drills.png) | ![Play Pawn with a hint](docs/screenshots/play.png) |
| **Drills.** Your own mistakes, scheduled for review. | **Play Pawn.** Stockfish hints, with Pawn's instinct checked. |
| ![Game review](docs/screenshots/game.png) | ![Accounts and settings](docs/screenshots/settings.png) |
| **Game review.** Evaluation graph, annotations and best moves. | **Accounts and settings.** Paste a link or a username. |

<img src="docs/screenshots/mobile.png" alt="Dashboard on a phone" width="300">

## Installation

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) and Python 3.11 or newer
(uv installs Python for you if needed). It runs on Linux and macOS, CPU only. No GPU or ML
framework is needed.

```bash
git clone git@github.com:Mohammed-Ashour/pawn-coach.git
cd pawn-coach
./scripts/setup_stockfish.sh   # downloads the official Stockfish 19 build into ./bin, no root needed
uv run coach                   # open http://127.0.0.1:8765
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

Open **Accounts & settings** and paste any of:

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
2. In Pawn Coach, open **Accounts & settings → ChessUp and other PGN files** and paste the PGN or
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
| Depth | 14 | Stockfish depth per position. 12 is quick, 18+ is slow but sharper |
| Parallel workers | half your cores, max 4 | Stockfish processes analysing games at once (restart to apply) |
| Threads / hash per worker | 1 / 32 MB | |
| Analyse only first N plies | 0 (whole game) | 40 analyses just the openings, much faster |
| Auto-sync every | 6 hours | 0 turns it off |
| Lichess API token | none | Optional, for faster Lichess downloads. Create one with no scopes |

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

```bash
uv run pytest                                      # tests
uv run ruff check coach                            # lint
COACH_DB=/tmp/test.db uv run coach --port 8799     # throwaway database
```

| Path | Contents |
|---|---|
| `coach/pawn_model.py` | NumPy Pawn forward pass and board encoding |
| `coach/pawn_engine.py` | Move choice, levels, lookahead, repetition handling |
| `coach/importers.py` | Link and username parsing, Lichess and Chess.com importers |
| `coach/pgn_import.py` | PGN import (ChessUp exports, over-the-board games) |
| `coach/analysis.py` | Stockfish + Pawn analysis workers, drill creation, sync scheduler |
| `coach/queries.py` | Dashboard, explorer, mistakes and games queries |
| `coach/app.py` | FastAPI routes: drills, play, hints, settings |
| `coach/static/` | Dependency-free single-page UI (board, charts, app) |
| `weights/` | Pawn weights (MIT, see `weights/LICENSE-pawn`) |
| `deploy/` | systemd user service |

## Credits

- [Pawn](https://github.com/d3xvn/pawn) by Deven Joshi, MIT.
- [Stockfish](https://stockfishchess.org/), GPLv3. It runs as a separate binary, downloaded at setup.
- Piece set "cburnett" by Colin M.L. Burnett, CC BY-SA 3.0, via Lichess.
- [Barlow](https://github.com/jpt/barlow) by Jeremy Tribby, SIL Open Font License.
- Classification thresholds and the accuracy formula follow Lichess.
