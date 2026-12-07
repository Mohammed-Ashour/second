# Pawn Coach

A small self-hosted chess coach. It imports your games from **Lichess** and **Chess.com**,
analyses them with **Stockfish** and the **Pawn** transformer, finds the opening positions where
you keep going wrong, turns your mistakes into spaced-repetition drills, and lets you play
against Pawn.

Everything is one Python process, one SQLite file, a 2 MB model and the Stockfish binary.

## What it does

| Page | What you get |
|---|---|
| **Dashboard** | Score, accuracy, mistakes and blunders per game, monthly trends, which part of the game your errors happen in, pattern vs calculation misses, top openings, biggest repeated leaks |
| **Openings** | An explorer over *your own* games: every position you reached, the moves you chose, your results and errors per move, Stockfish's best move and Pawn's instinct. Plus an opening report with early errors per opening |
| **Repeated mistakes** | Positions you reached more than once and got wrong, grouped, with the move(s) you keep playing and the fix |
| **Drills** | Each of your mistakes becomes a puzzle, scheduled with Leitner-box spaced repetition. Any move within 3% of the best counts as correct |
| **Play Pawn** | Play Pawn at five levels, from any position (your mistake positions, an explorer node, or a FEN). Finished games are saved and analysed like your other games |
| **Games** | Every game, with a review page: evaluation graph, move classifications, best-move arrows and Pawn's one-glance move |

### Pattern vs calculation

For every mistake, the coach checks whether Pawn finds the right move in a single forward pass,
without searching. If it does, the move is a **pattern** you should recognise on sight. If even
Pawn misses it, the move needed **calculation**. The dashboard shows how your mistakes split
between the two, and drills can be filtered by kind.

## Setup

Requires [uv](https://docs.astral.sh/uv/) and Python 3.11+. Runs on Linux and macOS, CPU only.

```bash
./scripts/setup_stockfish.sh   # downloads official Stockfish into ./bin (no root needed)
uv run coach                   # http://127.0.0.1:8765
```

Open **Accounts & settings** and paste a profile link or a username:

- `https://lichess.org/@/yourname`
- `https://www.chess.com/member/yourname`
- `yourname`: with "Auto-detect", both sites are checked and every match is added

The first import fetches your most recent games (500 by default). **Import older** backfills
history. New games sync automatically every 6 hours (configurable).

### Docker / small VPS

```bash
docker compose up -d --build   # binds to 127.0.0.1:8765, data in ./data
```

The app has **no authentication**. Keep it on localhost, or put it behind a reverse proxy with
auth (Caddy `basicauth`, Tailscale, Cloudflare Access) before exposing it.

### Resource use

- Pawn: NumPy only, about 9 ms per position on one CPU core, about 90 ms per move at "max".
- Stockfish: depth 14 by default. Evaluations are cached per position and shared across games,
  so repeated openings are only analysed once. Newest games are analysed first. Set *Analyse
  only first N plies* to 40 to analyse just the openings, which is much faster.
- SQLite: roughly 10–20 KB per analysed game.

## Changes to Pawn

[Pawn](https://github.com/d3xvn/pawn) (MIT) is a 0.94M-parameter searchless chess transformer
trained on MLX for Apple silicon. This project:

1. **Ports the forward pass to plain NumPy** ([`coach/pawn_model.py`](coach/pawn_model.py)). It
   reads the original safetensors directly, so it no longer needs MLX or a GPU. It picks the same
   move as the MLX model in 99.25% of 2,000 puzzle positions. The remaining gap comes from MLX
   running in bfloat16, while this port runs in float32.
2. **Adds a lookahead mode** ("max" level): for the top 6 policy moves, assume Pawn's own most
   likely reply and score the resulting position with the value head. On a 1,000-puzzle sample
   of DeepMind's puzzle set, this raised the solve rate from **76.7% to 83.2%**.
3. **Uses the real game history to avoid repetitions**: the original model only sees the current
   position.
4. **Adds strength levels** through sampling temperature and top-k.
5. **Handles under-promotion**: a knight, rook or bishop promotion is chosen when promoting to a
   queen would stalemate.

## Layout

| Path | Contents |
|---|---|
| `coach/pawn_model.py` | NumPy Pawn forward pass and board encoding |
| `coach/pawn_engine.py` | Move choice, levels, lookahead, repetition handling |
| `coach/importers.py` | Account link/handle parsing, Lichess and Chess.com importers |
| `coach/analysis.py` | Stockfish + Pawn analysis workers, drill creation, sync scheduler |
| `coach/queries.py` | Dashboard, explorer, mistakes and games queries |
| `coach/app.py` | FastAPI routes (drills, play, settings) |
| `coach/static/` | Dependency-free single-page UI (board, charts, app) |
| `weights/` | Pawn weights (MIT, see `weights/LICENSE-pawn`) |

## Development

```bash
uv run pytest
uv run ruff check coach
COACH_DB=/tmp/test.db uv run coach --port 8799   # throwaway database
```

## Credits

- [Pawn](https://github.com/d3xvn/pawn) by Deven Joshi, MIT.
- [Stockfish](https://stockfishchess.org/), GPLv3. It runs as a separate binary, downloaded at setup time.
- Piece set "cburnett" by Colin M.L. Burnett, CC BY-SA 3.0, via Lichess.
- Classification thresholds and the accuracy formula follow Lichess.
