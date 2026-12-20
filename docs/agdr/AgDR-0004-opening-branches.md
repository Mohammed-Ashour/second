---
id: AgDR-0004
timestamp: 2026-12-13T09:22:30Z
agent: codex
model: gpt-6.3-astra
trigger: user-prompt
status: executed
---

# Opening branches

> In the context of opening practice, facing multiple good answers per position, I decided to store personal paths separately and group decisions by position to share progress across move orders, accepting a separate practice queue.

## Context
- Daily drills have one target per position. Lesson chapters start from the standard board.

## Options Considered
| Option | Pros | Cons |
|---|---|---|
| Save as daily lines | Existing scheduler | Can overwrite a drill target |
| Personal paths and position reviews | Multiple answers, safe exploration | Separate scheduling |

## Decision
Use personal paths. Replay legal moves on the server and group answers by EPD. Practise one decision at a time, prioritising due positions and optionally weighting by game frequency.

## Consequences
- Free exploration never records attempts. A preferred answer does not invalidate other learned moves.

## Artifacts
- `coach/training.py`, `coach/db.py`, `coach/static/app.js`
