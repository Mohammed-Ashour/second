# Guide

Everything Second does, page by page, and how it turns your games into training.

## What it does

| Page | What you get |
|---|---|
| **Home** | Preview the first position of today's session, resume a recent opening line, practise a recurring weakness or review a recent game. The session recap separates first attempts from retries and shows a missed position to explore. |
| **Review › Progress** | Training calendar, weekly comparison, activity history and six months of rating, accuracy and exercises. |
| **Train › Puzzles** | Your mistakes as puzzles on a spaced-repetition schedule, filterable by error type. Any move within 3% of the best counts as correct. Mistakes from your last 30 games, repeated ones and your lines stay in the queue; older one-off mistakes are archived, with a switch to include them |
| **Train › Openings** | **My repertoire:** opening lessons for White and for Black, your repeated opening mistakes as short lines (*1.Nf3 e5 2.Nxe5*), and the lines you saved. Each line trains move by move, with the opponent's moves played for you. Colour-coded tags to filter by. **Explorer:** every position you reached in *your* games, the moves you chose, how they scored, how often they went wrong, Stockfish's best move and Pawn's instinct, and a report per opening |
| **Train › Board vision** | Timed drills to learn the board: find a named square, name a marked square, light or dark without a board, every knight move from a square, and whether a bishop reaches a square. Plays as White, Black or random; best scores are kept. Includes memory techniques for squares and colours |
| **Play** | Play Pawn at five levels, Stockfish at a depth you choose (1 to 20), or a bot with its own character (see [Play bots](#play-bots)), from any position. Click a move to look back through the game. Hints come from Stockfish. An optional **blunder check** asks you to look again before your move is played, or warns you only when it's a blunder |
| **Study › Analysis board** | Paste a PGN (variations included) or a FEN, or open one of your games. Explore lines with Stockfish's top 3 and Pawn's instinct, save the analysis, and turn any line into exercises with **Train this line** |
| **Study › Saved** | Positions you kept with **★ Save** (on any board page, or a teacher answer), with your notes, and your saved analyses. Any saved position can become a puzzle |
| **Study › Teacher chats** | Every conversation with the teacher. Opening one puts its position on the analysis board with the chat beside it, so you can carry on |
| **Review › Games** | Guided review picks up to three of your costliest decisions. Try a move before seeing the answer, step through both continuations and play from any position. Full game analysis keeps the evaluation graph and move list. |
| **Review › Patterns** | **Overview:** the position that costs you most often, your record, accuracy and rating by month, where in the game your errors happen, pattern vs calculation misses, top openings and recent games. **Repeated mistakes:** positions you reached more than once and got wrong, with the move(s) you keep playing and the better move |
| **Ask the teacher** | On any board page: a chat about the position, answered by a language model through [pi](https://github.com/earendil-works/pi), with Stockfish checking every line. On the Openings page it gets your lessons, opening results, habits and lines instead, for questions about what to play. See [The teacher](teacher.md) |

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
   bad, what the plan is, what to remember. See [The teacher](teacher.md).

## Understand an opening's plan

On a lesson page, **What's the plan?** opens a visual explanation on the same board. Select a step to
highlight the piece route or key squares, and switch between your plan and the opponent's counterplay.
The plan names its chapter and anchor position. Returning to the lesson keeps your chapter, move and
personal variation.

Dashed routes show ideas over several turns, such as a knight travelling from d2 through f1 to g3.
They do not predict the opponent's moves or tell you to ignore a threat. Support lines and square rings
have their own labels. Plans are separate from the moves you are asked to recall in practice.

Prepared plans are included for pilot Italian and Caro-Kann chapters and work without the teacher.
Other chapters show their existing notes. Imported PGN arrows and coloured squares keep their original
positions and are labeled as the author's diagrams. To add diagrams to a previously saved repertoire,
merge the PGN again: existing moves and practice progress stay intact, missing diagrams are added, and
your saved marks win any conflict.

For a chapter without a prepared plan, **Draft a visual plan** asks your configured teacher for one
chapter only. This sends the chapter moves and written notes to your provider; automatic game-frequency
notes are omitted. Review the draft, then use **Keep** to save it. A saved AI plan keeps its source label and
can be viewed again without another model call. Importing an opening never calls a model automatically.
Generated strategy is advice, even when its diagrams are structurally valid. A route into a square covered
by an enemy pawn gets an extra warning that remains visible after Keep. Ask the teacher a follow-up
when the opponent changes the position or you want the reason behind a step.

Changing a line or its notes can make a saved plan stale. The old arrows are hidden until you replace
that plan; renaming an opening alone does not invalidate it. If the teacher is unavailable, the original
lesson or PGN notes remain available.

## Your own repertoires

Use **Add repertoire** on the Openings page to turn lines you already have into lessons you can study and
drill, alongside the built-in ones. Pick a source with the tabs:

- **Search.** Type an opening's name, an ECO code or its moves. Matching openings appear as you type.
  Pick one, choose the side and depth (5, 7, 9 or 12 moves), then **Preview**. Second builds the lines from
  what masters play in the Lichess masters database: at your turns it takes the most-played move, and at
  your opponent's turns it keeps every reply played in at least 15% of games, up to three, stopping at the
  chosen depth. If the explorer can't be reached or the request budget runs out, the preview warns and some
  lines stop early.

  Press Enter in the same box to search public Lichess studies too. Each result has **Open on Lichess** and
  **Import**, and **More studies** loads the next page.

- **Lichess study.** Paste a study link or its 8-character id. Every chapter of the study is read. Public
  and unlisted studies work without a Lichess token; private studies need a Lichess token in Settings.

- **PGN.** Paste a PGN, choose `.pgn` files, or drop them on the box. Several files are joined into one
  repertoire. Variations become chapters, comments become notes, and author arrows and square highlights keep their board positions. Only standard chess from the standard
  starting position is supported; other games are skipped and named in a warning.

- **From my games.** Build a repertoire from games you have already played as White or Black: your
  most-played move at your turns (played at least 3 times), and every opponent reply you faced in at least
  15% of the games that reached that position (and at least 3 times). You need at least 3 games as that
  side, and can choose a depth of 6 to 20 moves. Notes show your record from each position and Stockfish's
  preferred move where the position has been analysed.

Lichess study search uses the same endpoint the Lichess website uses, not a documented API, so it can change
or fail. If it fails, paste the study link in the **Lichess study** tab instead.

Imports are capped at 300 lines and 60 moves per side (120 plies), and a PGN or study can be up to 2 MB.
Longer lines are cut, duplicate lines are dropped, and a line that is a prefix of a longer one is folded into
it so its notes are kept. Warnings in the preview list anything that was skipped or cut.

The preview suggests a title you can edit, shows the side you play and lists the chapters with their notes.
Your side is read from the PGN's headers and your account usernames. When it can't tell, it guesses White
and marks it **Guessed from the moves. Check it**; use **I play Black instead** (or White) to switch. If you
have more than one move in the same position, the **More than one move** section lists the moves and which
chapters they come from. That's fine for variety, but you'll be quizzed on all of them. You can add a
summary and style tags, and **Add all chapters to daily training** (on by default) saves the chapters into
your repertoire and the spaced-repetition queue.

To add lines to an existing repertoire, choose it under **Save as** before previewing. The import is read as
that repertoire's side. Each chapter is marked **New**, **Extends yours** or **Already have**: new lines are
appended, a line that continues one of yours replaces it, and lines you already have are skipped. Your
existing notes on an extended chapter are kept. The training checkbox becomes **Add the new chapters to
daily training**, and conflicts also count positions from the repertoire you are adding to.

**Share** on one of your repertoire cards, or on any lesson page including built-in lessons, offers
**Download .pgn** and **Copy PGN to clipboard**. The export keeps the title, side, tags, notes and author diagrams, with one
game per chapter, so a friend can import it with **Add repertoire → PGN** as a new repertoire or into one of
theirs.

On your own repertoire cards, **Rename** changes the title. **Delete** asks you to confirm (**Delete for
good**, with **Keep it** to cancel). It removes the repertoire, the training lines added from it and their
drills, and branches you saved under it. Lines you had saved yourself before adding a chapter stay, just
unlinked from the repertoire.

## Play bots

In Play, set the opponent to **Bots** and pick a character. Each one has a rough rating, a few favourite
openings and a style: one likes to grab material, another plays quiet moves, a third makes the odd wild
blunder. Stockfish plays their moves, tuned by those settings. Without Stockfish, a bot plays its book and
then Pawn at about its rating.

The chat beside the board is the bot talking. It greets you, reacts to blunders, checks and the end of the
game, and answers when you write to it, during or after the game. If pi is set up for the teacher, a small,
fast model speaks for the bot. The app tells it what happened from the position itself, and it won't give
advice; for that, ask the teacher. Without pi, or when Settings › Bots has chat off, the bots use lines
written for them, and the chat shows "offline lines".

Games against bots are saved like other games, with the bot's name as your opponent. Every finished one
counts toward your record with that bot: each card shows it ("You: 3W 1D 5L", or "Not played yet"), the
chat header says "You're 3–1–5 against Rico" (wins, draws, losses; hover for the streak), and both update as
soon as a game ends. The bot knows the record too, so it may bring it up when it greets you or when the game
ends. Unfinished games don't count.

The characters live in [`coach/data/bots.json`](../coach/data/bots.json).

### How strong are the bots?

A bot's rating is approximate, and it's measured, not a design target: each bot played fast games against
Stockfish's limited-strength levels (`UCI_Elo` 1320 to 3100; 1320 is the lowest Stockfish offers), Pawn's
beginner and casual levels and the other bots, and one Elo scale was fitted to all the results, rounded to
the nearest 50. Stockfish calibrates those levels against engine rating lists at longer time controls, so
the numbers won't line up exactly with your Lichess or Chess.com rating. The order and the gaps between the
bots are the reliable part. Private, Psyduk and Rico are firm to within about 30 to 40 points of the scale,
and Kowalski (who scores about 60% against the 2900 and 3100 levels) about 35. Skipper is the roughest: it
still wins about 90% of its games against 3100, the strongest level used, so its rating is an extrapolation
(about ± 60) and could be off by more. Psyduk is erratic on purpose: now and then it plays a full-strength
move, so single games swing more than its rating suggests.

To measure again after changing a bot's `play` numbers (needs Stockfish; a full run is about 500 games at the
default 20 per pairing, up to an hour on 8 cores):

```sh
uv run python scripts/calibrate_bots.py              # play the missing games, then fit and report
uv run python scripts/calibrate_bots.py --bots rico  # only one bot's games
uv run python scripts/calibrate_bots.py --help
```

Results go to `/tmp/second-bot-calibration`. Runs resume where they stopped, and only games whose players'
settings changed are played again.

### Design your own bot

The dashed **Create a bot** card at the end of the bot list opens the designer:

1. **Describe** it: a name, a few sentences about who it is ("a grumpy retired sailor who loves gambits and
   talks in sea metaphors"), a strength (Beginner about 1300 up to Expert about 3400, matching the built-in bots), a style (Balanced,
   Attacker, Solid or Chaotic), a colour and a picture.
2. **Write its voice.** With pi set up, the bots' chat model writes the character in one go: title, tagline,
   bio, the persona the chat model plays, catchphrases, every canned line and a few openings that suit the
   style. Without pi (or with bot chat off) Second builds it from templates, and says so; the lines are
   generic but friendly, so make them yours. The model never decides how the bot plays: the strength and
   style do, starting from the built-in bot nearest in strength. If you describe a character from a book or
   film, you get an original one inspired by it.
3. **Try it and save.** Every field is editable (one line per row). **Say hello** tries the greeting before
   you save. After saving, the new bot is selected in Play; start a game.

For the picture, pick its coloured initial, an emblem, or **Upload…** your own: a PNG, JPEG, WebP or GIF (its
first frame) of up to 5 MB. You can also paste a picture or drop it on the bot's card. Drag it inside the circle
to frame it and zoom with the slider, the mouse wheel or a pinch (on the keyboard: arrow keys move, + and −
zoom, 0 resets); the card and the chat header show the result as you go. Second keeps a 256×256 copy of the
circle (WebP, without the photo's metadata), never the original file. **Remove picture** goes back to the
initial. The picture travels with the bot when you export it, and `second backup` includes it.

Your bots get a ⋯ menu on their card: **Edit** (change anything, or have the voice written again),
**Export as a file** and **Delete**. To share one, send the exported `.second-bot.json` file; the other
person opens Create a bot › *Import it instead* and chooses the file or pastes it. A bot that clashes with
one they have gets a new id. Editing a built-in isn't possible, but importing its export gives you a copy
to change. Second keeps up to 50 bots of your own.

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
2. In Second, open **Settings → ChessUp and other PGN files** and paste the PGN or
   drop the `.pgn` files. One file can hold many games.

Your side is found from the names you enter there and your account usernames. If those don't settle it,
you are the side the ChessUp AI didn't play; failing that, choose White or Black. Importing the same game
twice does nothing. ChessUp's non-standard promotion notation (`g7xg8Q+`) is handled. Games without a time
control are labelled *over the board*, and **on ChessUp** in the filter bar shows only these games.
Any PGN works the same way, for example over-the-board tournament games or other apps.


## How the analysis works

```mermaid
flowchart LR
    A[Lichess · Chess.com · PGN] --> B[Stockfish<br>move analysis]
    A --> C[Pawn<br>first choice]
    B --> D{Your mistakes,<br>named and ranked}
    C --> D
    D --> E[Daily session<br>spaced repetition]
    D --> F[Opening lines]
    D --> G[Teacher<br>via pi + Stockfish]
```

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

1. **Ports the forward pass to plain NumPy** ([`coach/pawn_model.py`](../coach/pawn_model.py)). It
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

