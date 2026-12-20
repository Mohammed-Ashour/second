---
id: AgDR-0001
timestamp: 2026-12-12T18:54:13Z
agent: codex
model: gpt-6.3-astra
trigger: user-prompt
status: executed
---

# Training focus

> In the context of daily practice, facing sparse recent play, I decided to rank errors in the latest 30 analysed games to keep recommendations relevant, accepting that those games may span months.

## Context
- Lifetime counts can hide changes. Calendar windows can exclude most games.
- Home and the session queue should use the same ranking.

## Options Considered
| Option | Pros | Cons |
|---|---|---|
| Last 30 days | Predictable dates | Empty after a break |
| Last 30 analysed games | Stable sample across breaks | Variable dates |

## Decision
Chosen: **Last 30 analysed games**, because recurring errors across games matter more than a single bad game. Break ties by blunders, then frequency.

## Consequences
- Show the actual sample size. Keep lifetime statistics separate.
- New game reviews and scheduled lines retain priority.

## Artifacts
- `coach/training.py`, `coach/static/app.js`
