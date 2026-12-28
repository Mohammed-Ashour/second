<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/brand/banner-light.png">
    <img src="docs/brand/banner-dark.png" alt="Second" width="100%">
  </picture>
</p>

<p align="center">
  Second is a chess coach that runs on your computer and turns your mistakes into puzzles.
</p>

<p align="center">
  <a href="https://github.com/Mohammed-Ashour/second/actions/workflows/checks.yml"><img src="https://github.com/Mohammed-Ashour/second/actions/workflows/checks.yml/badge.svg" alt="Checks"></a>
  <img src="https://img.shields.io/badge/python-3.13%2B-e0a458?labelColor=231f1b" alt="Python 3.13+">
  <img src="https://img.shields.io/badge/engine-Stockfish%2019-e0a458?labelColor=231f1b" alt="Stockfish 19">
  <img src="https://img.shields.io/badge/self--hosted-yes-e0a458?labelColor=231f1b" alt="Self-hosted">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-e0a458?labelColor=231f1b" alt="MIT"></a>
</p>

## What it is

In chess, a second helps a player review games and prepare for the next opponent.
Second looks through your Lichess and Chess.com games for mistakes you keep making.
Say you left a bishop hanging yesterday. Today you get the same position as a puzzle,
just before you made the mistake. What would you play this time?
When you want a game, play one of the bots: five characters from about 1300 to 3400
who chat with you while they play, or one you design yourself.

<p align="center">
  <img src="docs/media/daily-session.gif" alt="Starting a daily session from Home, solving a puzzle from a public game and continuing to the next position" width="100%"><br>
  <a href="docs/media/daily-session.mp4">Watch as MP4</a>
</p>

## Get started

On Linux or macOS, open a terminal and paste this line to install Second and the Stockfish chess engine.
On Windows, use the Docker setup below, or run the same line inside [WSL](https://learn.microsoft.com/windows/wsl/install).

```bash
curl -LsSf https://raw.githubusercontent.com/Mohammed-Ashour/second/main/install.sh | sh
```

<p align="center">
  <img src="docs/media/install.gif" alt="Running the installer on a fresh Linux machine: it installs uv, Second and Stockfish 19, then second doctor reports Ready" width="100%"><br>
  <a href="docs/media/install.mp4">Watch as MP4</a> · a real v0.3.0 run on a fresh Linux container
</p>

If your terminal says `second: command not found` afterwards, open a new terminal, or run
`export PATH="$HOME/.local/bin:$PATH"` as the installer suggests.

Then run this to open Second in your browser. Leave the terminal open while you play, or run
`second service install` once so it starts by itself in the background whenever you log in.

```bash
second --open
```

In **Settings**, paste your Lichess or Chess.com profile link, or enter your username and select the site.
Click **Add & import**. Second starts with your latest 500 games by default.
Once it finds a mistake to practise, go to **Home** and click **Start today's session**.

<details>
<summary>Docker</summary>

```bash
git clone https://github.com/Mohammed-Ashour/second.git && cd second
docker compose up -d
```

Open http://127.0.0.1:8765 in your browser. Docker keeps your games in `./data`.
See [Docker setup](docs/self-hosting.md#docker) to include the teacher.

</details>

<details>
<summary>Run from source</summary>

With [uv](https://docs.astral.sh/uv/) installed, run the following in a terminal.

```bash
git clone https://github.com/Mohammed-Ashour/second.git && cd second
uv run second setup stockfish
uv run second --open
```

</details>

## What you get

### Review your games

Guided review picks up to three moves that cost you the most. Try another move before you see
Stockfish's choice, then play through both lines. You can also [import a PGN file](docs/guide.md#chessup-and-other-pgn-files)
from ChessUp or a tournament.

<p align="center">
  <img src="docs/media/guided-review.gif" alt="Trying Be4 in guided review, comparing it with Nd1 and replaying the bishop trade" width="100%"><br>
  <a href="docs/media/guided-review.mp4">Watch as MP4</a>
</p>

Paste any PGN or FEN into the analysis board to explore lines with Stockfish's top three moves and Pawn's first instinct.

![The analysis board with Stockfish lines and Pawn's instinct](docs/screenshots/analysis.webp)

### Practise your mistakes

Second looks at your last 30 analysed games and suggests what to practise on Home.
If you often miss a double attack, you can work on those positions together.
Home shows up to ten positions with the marks from your games, a link to each source game,
and your recent training focus. A daily session has up to ten exercises. Miss a puzzle and you'll get another try at the end.
Solve it and the gap between reviews grows. Remove a puzzle with **Don't show again**,
or use **Undo** if you change your mind. You can play every board with the keyboard:
arrow keys move between squares, Enter or Space selects a piece and its destination, and Escape cancels.

**Patterns** shows the position you get wrong most often, your record and where in the game your errors happen.

![Patterns: the position you keep getting wrong, with your record and trends](docs/screenshots/insights.webp)

### Learn openings or bring your own

Start with one of 15 lessons for White and Black. See where you left the book in your own games
and practise the reply you wish you'd played. You can [build a repertoire](docs/guide.md#your-own-repertoires)
from those games, import a PGN or share your lines with a friend.

Use **What's the plan?** to see a chapter's strategic ideas as piece routes and key squares on the board.
Prepared plans work offline; imported openings retain author diagrams and notes. With the teacher set up,
you can draft and keep a visual plan for a chapter. See [opening plans](docs/guide.md#understand-an-openings-plan).

Lichess study search uses an undocumented endpoint and can stop working.
If it does, paste the study link into the Lichess study tab.

![The Openings page with your repertoire, move tree and explorer](docs/screenshots/repertoire.webp)

<p align="center">
  <img src="docs/media/add-repertoire.gif" alt="Searching openings and Lichess studies, previewing the London System and saving it as a lesson" width="100%"><br>
  <a href="docs/media/add-repertoire.mp4">Watch as MP4</a>
</p>

### Ask the teacher

"Why can't I take that knight?" Ask about the position on the board, then click a dotted move
in the answer to play through the line Stockfish checked. The teacher can still get the explanation wrong.

<p align="center">
  <img src="docs/media/teacher.gif" alt="The teacher explains a public game position and replays a Stockfish-checked line" width="100%"><br>
  <a href="docs/media/teacher.mp4">Watch as MP4</a>
</p>

### Play

Choose an opponent from the strip: one of the five bots, a bot you designed, Pawn at one of five levels,
or Stockfish at a depth you choose. Your record appears on each card. Set your colour and blunder check
in the setup sentence, or start from a FEN to try winning a position you drew.

![Playing Rico in the new Study layout, with chat beside the moves and Stockfish and Pawn hints](docs/screenshots/play.webp)

### Play the bots

Pick one of five opponents, each with a rating and favourite openings, or design your own bot.
Try bringing your queen out early and ask Rico what he thinks. With pi set up, the bots reply
in character, and without it they use stock lines. Chat stays beside the move it belongs to.
Your own bots can have an uploaded picture, and their exports include it.

<p align="center">
  <img src="docs/media/bots.gif" alt="Choosing Rico from the opponent strip and playing an early queen move, with bot chat beside the moves" width="100%"><br>
  <a href="docs/media/bots.mp4">Watch as MP4</a>
</p>

## The teacher (optional)

Everything else works without the teacher. This command connects Second to a language model
through [pi](https://pi.dev). You'll need [Node.js 22.19 or newer](docs/teacher.md#setting-it-up).

```bash
second setup teacher
```

A short answer can cost less than a cent with a small model. Prices vary by provider.
Your provider sees your question, the position and relevant notes, including any teacher memory you enable.

## Use it on your phone

Leave Second running on your computer and [connect over Tailscale](docs/remote-access.md).
Open the private address in your phone's browser to pick up where you left off.

<p align="center">
  <img src="docs/screenshots/mobile-game.webp" alt="Game review on a phone" width="300">
</p>

## Themes

Choose one of six themes in Settings, or use Auto to follow your device's light or dark mode.

<p align="center">
  <img src="docs/media/themes.gif" alt="Switching between Study, Study Light, Everforest and Mocha" width="100%"><br>
  <a href="docs/media/themes.mp4">Watch as MP4</a>
</p>

![The same game in Study, Study Light, Everforest, Mocha, Frappé and Latte](docs/screenshots/themes.webp)

<p align="center">
  <img src="docs/screenshots/home-light.webp" alt="Home in Study Light" width="100%">
</p>

## Privacy

**Second has no login. Keep it off the public internet.**

Your games, analysis and notes stay in a local database. Second contacts the chess sites to look up
accounts and download games. Study searches and opening previews can also send queries or moves to Lichess.
If you use the teacher, check [what your provider receives](docs/teacher.md#what-leaves-your-machine).

## Moving to a new computer

Run `second backup` and copy the resulting archive to the new computer.
Install Second there and run `second restore FILE`, replacing `FILE` with the [backup path](docs/self-hosting.md#backups-and-moving-to-a-new-machine).

## More docs

| Page | What's inside |
|---|---|
| [Guide](docs/guide.md) | Training, opening lessons and how Second grades moves |
| [Teacher](docs/teacher.md) | Setup, model costs and what your provider sees |
| [Self-hosting](docs/self-hosting.md) | Updates, starting at login and backups |
| [Remote access](docs/remote-access.md) | Private access from other devices |
| [Contributing](CONTRIBUTING.md) | Development setup and checks |
| [Security](SECURITY.md) | How to report a vulnerability privately |
| [Changelog](CHANGELOG.md) | What changed in each release |
| [Architecture](ARCHITECTURE.md) | How the code fits together |

## Credits

- [Pawn](https://github.com/d3xvn/pawn) by Deven Joshi (MIT). See [how Second adapts Pawn](docs/guide.md#changes-to-pawn).
- [Stockfish](https://stockfishchess.org/) (GPLv3) runs as a separate program.
- [pi](https://pi.dev) connects the teacher to your model provider.
- Colin M.L. Burnett's cburnett pieces (CC BY-SA 3.0) come via Lichess.
- [Newsreader](https://github.com/productiontype/Newsreader) and [Barlow](https://github.com/jpt/barlow) use the SIL Open Font License.
- Second follows Lichess's move classification thresholds and accuracy formula. Lichess also publishes the [opening names](https://github.com/lichess-org/chess-openings) under CC0.

Second uses the [MIT licence](LICENSE).
