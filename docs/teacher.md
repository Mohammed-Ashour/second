# The teacher

The teacher is a language model that explains positions, with Stockfish supplying the facts. It's optional:
everything else in Second works without it.

## Setting it up

The quickest way is the wizard:

```bash
second setup teacher
```

It walks through four steps, and you can also do each one by hand:

1. **Node 22.19 or newer.** pi runs on Node. Get it from [nodejs.org](https://nodejs.org/), your package
   manager, or a version manager such as `mise`, `fnm` or `nvm`.
2. **Install pi.** `npm i -g @earendil-works/pi-coding-agent`. If npm can't write to its global folder,
   run `npm config set prefix ~/.local` first.
3. **Sign in to a provider.** `pi auth login <provider>` (for example `anthropic`, `openai`, `google`,
   `openrouter`, `deepseek` or `opencode-go`) opens the provider's sign-in in your browser. Add
   `--api-key` to paste a key instead, or `--no-browser` on a headless server. Setting the provider's
   API key variable (such as `ANTHROPIC_API_KEY`) in the server's environment works too.
4. **Pick a model.** Second chooses a small, fast model from the providers you're signed in to. Change it in
   **Settings → Teacher** or in the panel, where you can switch even mid-chat.

**Settings → Teacher** shows a checklist (Node, pi, signed-in providers, model), copyable commands for
anything that's missing, and **Test connection** and **Refresh** buttons. `second doctor` prints the
same checks in a terminal.

Things to know:

- pi uses the `~/.pi/agent` folder of **the user that runs the server**. If Second runs as a service, sign in
  as that same user. Set `SECOND_PI_AGENT_DIR` to use a different folder (Docker does this).
- `SECOND_PI=/path/to/pi`, or the pi path field in Settings, points Second at a pi that isn't on the `PATH`.
- To check a provider by hand: `pi auth check --provider <provider>`.

## How it works

- **It runs through [pi](https://pi.dev).** The server calls the `pi` agent CLI, so
  any provider you're logged in to with `pi auth login` works. Pick the model in the panel, and switch in the middle of a chat if you
  like: the conversation carries over. Each chat is a pi session stored in the `teacher/` folder next to your database.
- **The app does the chess.** Every question about a new position is sent with the board, a list of what
  attacks and defends each piece, the material, Stockfish's top lines, the last move and how much it cost,
  the move you played there, and any lesson note. The chat follows the board: step to another move and
  ask again.
- **Lines are checked.** A pi extension ([`coach/teacher_ext.ts`](../coach/teacher_ext.ts)) gives the model
  a `stockfish` tool, which calls back into the app to check any line before the model talks about it,
  from the current board, an earlier position of the game, or any FEN. A `show_board` tool puts small
  boards into the answer, with a line you can step through.
  After each answer the app replays every line in it on the board ([`coach/teacher_check.py`](../coach/teacher_check.py)):
  it finds the position each line starts from (the board, earlier in the game, a Stockfish line, or an
  earlier line of the answer) and evaluates it. Checked moves are dotted: click one to replay its line on a
  small board; moves that couldn't be checked are underlined in orange, illegal ones in red.
- **Check every line with Stockfish** (a checkbox in the panel, on by default): when an answer has an
  illegal line or one that can't be placed, the app sends the check results back to the model and shows
  the corrected answer instead. That answer is slower and costs about twice as much.
- **Teacher memory** is off by default. In Study › Teacher chats, preview the profile and edit your goals. When enabled, new chats and position changes include notes, recent error counts, practice misses and up to five saved line names with training results. A separate switch adds up to 150 characters from each of the last four questions. This is shared across the installation. Clearing notes and disabling memory does not erase chats, practice data or earlier model sessions.
## Bots

The bots on the Play page use the same pi for their chat, with their own settings under Settings › Bots:
**Chat** (on or off), **Model** (empty picks a fast cheap one, like a "flash" or "haiku" model) and
**Lines per day** (300 by default, 0 for no limit; the count resets when the server restarts). Each line is
a single short call with no tools or session. Without pi, the bots use their own lines.

## What leaves your machine

The position, the moves, your question, relevant lesson or repertoire context and any enabled profile data go to the selected model provider. Avoid including private details in notes, questions and line names. Settings has a daily answer limit as a spending guard. A typical answer
costs well under a cent with a small model such as DeepSeek V4.1 Flash.

Language models still make mistakes in their explanations, even with the facts in front of them. Treat
the engine lines as the truth and the prose as a second opinion.

