<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/brand/banner-light.png">
    <img src="docs/brand/banner-dark.png" alt="Second — your personal chess second" width="100%">
  </picture>
</p>

<p align="center">
  <b>A chess coach that learns from the only games that matter: yours.</b><br>
  Self-hosted · private · runs on a laptop
</p>

<p align="center">
  <a href="https://github.com/Mohammed-Ashour/second/actions/workflows/checks.yml"><img src="https://github.com/Mohammed-Ashour/second/actions/workflows/checks.yml/badge.svg" alt="Checks"></a>
  <img src="https://img.shields.io/badge/python-3.13%2B-e0a458?labelColor=231f1b" alt="Python 3.13+">
  <img src="https://img.shields.io/badge/engine-Stockfish%2019-e0a458?labelColor=231f1b" alt="Stockfish 19">
  <img src="https://img.shields.io/badge/self--hosted-yes-e0a458?labelColor=231f1b" alt="Self-hosted">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-e0a458?labelColor=231f1b" alt="MIT"></a>
</p>

---

In chess, a **second** is the trainer who sits with a player after the game, goes through every move,
and prepares them for the next one. **Second** does that for you.

It pulls in every game you play on **Lichess** and **Chess.com** (plus any PGN), analyses each move
with **Stockfish** and the tiny **[Pawn](https://github.com/d3xvn/pawn)** transformer, works out *which*
mistakes you keep making and *why*, and turns them into a ten-minute daily session. When you want to
understand a position, ask the **teacher**: a language model of your choice that checks every line it
gives you with Stockfish.

Everything stays on your machine: one Python process, one SQLite file and the Stockfish binary.

<p align="center">
  <img src="docs/media/daily-session.gif" alt="Starting a daily session, finding Rxe8 and moving to the next puzzle" width="100%"><br>
  <sub>Your mistakes become daily puzzles. Spaced repetition brings back the ones you miss. · <a href="docs/media/daily-session.mp4">▶ MP4</a></sub>
</p>

## Quick start

**One command** (Linux and macOS):

```bash
curl -LsSf https://raw.githubusercontent.com/Mohammed-Ashour/second/main/install.sh | sh
second --open
```

The installer sets up [uv](https://docs.astral.sh/uv/) if you don't have it, installs Second, and downloads the
official Stockfish build for your machine. Run it again any time to upgrade. Your data is never touched.

Then open **Settings**, paste your Lichess or Chess.com profile link (or just your username) and press
**Add & import**. Analysis starts as soon as the first games arrive.

<details>
<summary><b>Docker</b></summary>

```bash
git clone https://github.com/Mohammed-Ashour/second.git && cd second
docker compose up -d          # http://127.0.0.1:8765, data kept in ./data
```

Stockfish is included in the image. To include the teacher too, set `WITH_TEACHER: "1"` in
`compose.yaml` and mount your pi login (see the comments in the file).
</details>

<details>
<summary><b>From source</b></summary>

```bash
git clone https://github.com/Mohammed-Ashour/second.git && cd second
uv run second setup stockfish   # skip if stockfish is already on your PATH
uv run second --open
```
</details>

<details>
<summary><b>Keep it running</b></summary>

```bash
second service install   # systemd user service on Linux, launchd agent on macOS
second doctor            # checks Python, Stockfish, the model weights, pi and your data folder
second backup            # database and teacher chats, to move to a new machine
second restore <file>    # restore a backup on the new machine
```

Second has no login, so keep it on localhost or your own private network. [Use Second from your phone and other devices](docs/remote-access.md)
covers reaching it over Tailscale; [self-hosting](docs/self-hosting.md) covers the settings and resource use.
</details>

## Connect the teacher

The teacher runs through [pi](https://pi.dev), an open-source agent CLI that handles provider logins.
You can use Anthropic, OpenAI, Google, OpenRouter, DeepSeek, OpenCode Go or any other provider pi supports.
One command walks you through it:

```bash
second setup teacher
```

It checks Node, installs pi if needed, signs you in to the provider you pick, chooses a fast model and
sends a test question. You can also do all of it from **Settings → Teacher**, which shows a checklist,
copyable commands and a **Test connection** button. A typical answer costs well under a cent.

<p align="center">
  <img src="docs/media/teacher.gif" alt="The teacher explains a knight move and replays the capture on e3" width="100%"><br>
  <sub>Ask why a move worked, then click a dotted move to replay the line Stockfish checked. · <a href="docs/media/teacher.mp4">▶ MP4</a></sub>
</p>

## What it does

<p align="center">
  <img src="docs/media/guided-review.gif" alt="Trying Be4 in guided review, comparing it with Nd1 and replaying the bishop trade" width="100%"><br>
  <sub>Guided review picks up to three costly decisions. Try your plan, then compare it with the game. · <a href="docs/media/guided-review.mp4">▶ MP4</a></sub>
</p>

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/insights.webp" alt="Patterns"></td>
    <td width="50%"><img src="docs/screenshots/repertoire.webp" alt="Openings"></td>
  </tr>
  <tr>
    <td><b>Patterns.</b> The position you keep getting wrong, and whether a miss was a pattern you should see or a calculation you have to do.</td>
    <td><b>Openings.</b> Fifteen lessons for White and Black, your repeated opening mistakes as short lines, and an explorer built from your own games.</td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/analysis.webp" alt="Analysis board"></td>
    <td><img src="docs/screenshots/play.webp" alt="Play"></td>
  </tr>
  <tr>
    <td><b>Analysis board.</b> PGNs with variations, Stockfish's top lines, Pawn's instinct, and <i>Train this line</i>.</td>
    <td><b>Play.</b> Against Pawn at five levels or Stockfish at any depth, with an optional blunder check before each move.</td>
  </tr>
</table>

**Every error gets a name**: left material hanging, allowed a tactic, missed a mate, let a won game
slip, weakened your king, and more. The one that costs you most becomes your **training focus**.
There are also board-vision drills, saved positions with notes, ChessUp and over-the-board PGN import,
and a mobile layout.

**Bring your own repertoire.** Search Lichess openings and studies, import PGN files, build lines from
your own games, and share a repertoire as PGN with friends. See [Your own repertoires](docs/guide.md#your-own-repertoires).

<p align="center">
  <img src="docs/media/add-repertoire.gif" alt="Searching openings and Lichess studies, previewing the London System and saving it as a lesson" width="100%"><br>
  <sub>Search for the London System, preview the lines masters play and save them for practice. · <a href="docs/media/add-repertoire.mp4">▶ MP4</a></sub>
</p>

<p align="center">
  <img src="docs/screenshots/home-light.webp" alt="Study Light theme" width="66%">
  <img src="docs/screenshots/mobile-game.webp" alt="Game review on a phone" width="22%">
</p>
<p align="center"><sub>Study Light, and game review on a phone.</sub></p>

## Themes

Six themes, each with its own board colours. Pick one in **Settings**, or choose **Auto** to follow your
system's light or dark mode.

<p align="center">
  <img src="docs/media/themes.gif" alt="The same endgame in Study, Study Light, Everforest and Mocha" width="100%"><br>
  <sub>Study, Study Light, Everforest and Mocha on the same board. · <a href="docs/media/themes.mp4">▶ MP4</a></sub>
</p>

<p align="center">
  <img src="docs/screenshots/themes.webp" alt="The same game in Study, Study Light, Everforest, Mocha, Frappé and Latte" width="100%">
</p>

| Theme | Feel |
|---|---|
| **Study** (default) | Warm ink on dark paper, a walnut board |
| **Study Light** | The same study by daylight: cream paper, dark ink |
| **Everforest** | Warm greens and sand, less blue light, good late at night |
| **Mocha** | Cool and dark, a lavender-grey board ([Catppuccin](https://catppuccin.com)) |
| **Frappé** | A softer dark, with less contrast between page and text (Catppuccin) |
| **Latte** | Light, for daytime and bright rooms (Catppuccin) |

## How it works

```mermaid
flowchart LR
    A[Lichess · Chess.com · PGN] --> B[Stockfish<br>every move]
    A --> C[Pawn<br>one glance]
    B --> D{Your mistakes,<br>named and ranked}
    C --> D
    D --> E[Daily session<br>spaced repetition]
    D --> F[Opening lines]
    D --> G[Teacher<br>via pi + Stockfish]
```

- A move's loss is the drop in your win chance, using Lichess's thresholds for inaccuracies, mistakes and blunders.
- If Pawn finds the best move at a glance, without searching, your miss was a **pattern** to learn; otherwise it needed **calculation**.
- Missed puzzles come back in ten minutes, then after 1, 3, 7, 16, 35 and 90 days.

The [guide](docs/guide.md) covers every page, the error labels, the opening lessons and how the
analysis works.

## Privacy

Your games, analysis and notes live in a single SQLite file on your machine. Only two things go out:
game downloads from Lichess and Chess.com, and, if you use the teacher, the position and your question
to the model provider you picked. Details are in [The teacher](docs/teacher.md#what-leaves-your-machine).

## Documentation

| | |
|---|---|
| [Guide](docs/guide.md) | Every page, how training works, error labels, opening lessons, PGN import |
| [The teacher](docs/teacher.md) | Setup, providers, how answers are checked, memory, cost |
| [Self-hosting](docs/self-hosting.md) | Running as a service, Docker, Tailscale, settings, resource use |
| [Remote access](docs/remote-access.md) | Use Second from your phone over Tailscale |
| [Contributing](CONTRIBUTING.md) | Development setup, checks, source map |
| [Architecture](ARCHITECTURE.md) | How the pieces fit together |

## Built on

- [Pawn](https://github.com/d3xvn/pawn) by Deven Joshi (MIT), a 0.94M-parameter searchless chess transformer. Second ports it to NumPy and adds a lookahead mode. See [Changes to Pawn](docs/guide.md#changes-to-pawn).
- [Stockfish](https://stockfishchess.org/) (GPLv3), run as a separate binary downloaded at setup.
- [pi](https://pi.dev), the agent CLI the teacher talks to models through (optional).
- Piece set "cburnett" by Colin M.L. Burnett (CC BY-SA 3.0), via Lichess. [Newsreader](https://github.com/productiontype/Newsreader) and [Barlow](https://github.com/jpt/barlow) fonts (SIL OFL).
- Classification thresholds and the accuracy formula follow Lichess.

<p align="center"><sub>MIT licensed · made for players who want to stop repeating the same mistakes</sub></p>
