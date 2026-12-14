---
id: AgDR-0005
timestamp: 2026-12-13
agent: codex
model: gpt-6.3-astra
trigger: user-prompt
status: executed
---

# Lesson variations

> In the context of studying an opening, facing replies that lead into other lessons, I decided to match the played prefix against same-side chapters to keep notation and explanations together, accepting that a new move order may require free exploration.

## Context
- Practice groups decisions by position. Lesson notes describe a particular move order.

## Options Considered
| Option | Pros | Cons |
|---|---|---|
| Position lookup | Recognises transpositions | May replace the moves the student just played |
| Chapter prefix lookup | Preserves notation and chapter notes | Only recognises known sequences |

## Decision
Use chapter prefixes because the student needs to see where two lines diverge. Keep the existing position lookup for practice. Use a single bounded Stockfish evaluation instead of running the multi-line analysis and Pawn models on every step.

## Consequences
- A cross-lesson choice changes the lesson URL. Unknown moves remain editable without adding chapters or changing practice.

## Artifacts
- `coach/lessons.py`, `coach/training.py`, `coach/static/app.js`
