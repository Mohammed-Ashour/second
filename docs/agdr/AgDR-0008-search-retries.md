---
id: AgDR-0008
timestamp: 2026-12-19
agent: codex
model: gpt-6.3-astra
trigger: user-prompt
status: executed
---

# Bound shallow search retries

> In the context of time-limited Stockfish searches, facing repeated engine stalls, I decided to pause retries after two shallow searches to keep the engine available, accepting temporary reuse of incomplete results.

## Context
Stockfish 19 missed depth 40 on four consecutive 0.6 second searches of the initial position.

## Options Considered
| Option | Pros | Cons |
|---|---|---|
| Lower the depth requirement | Fewer retries | Changes which scores qualify |
| Per-engine cooldown | Preserves depth requirements | Resets on restart |

## Decision
Allow one immediate retry. After another shortfall, reuse the stored score for 60 seconds for the same position, target and time budget.

## Consequences
Keep at most 256 recent shortfalls per analyser. Read SQLite first so deeper results take effect immediately.

## Artifacts
- `coach/analysis.py`, `tests/test_coaching.py`
