---
id: AgDR-0007
timestamp: 2026-12-14
agent: codex
model: gpt-6.3-astra
trigger: user-prompt
status: executed
---

# Reuse lesson calculations

> In the context of repeated opening practice, facing repeated move generation and engine searches, I decided to cache only deterministic paths and reuse SQLite evaluations to reduce latency, accepting a small per-process memory budget.

## Context
- A branch response combines static chess calculations with per-position reviews and game counts.
- The existing positions table stores Stockfish depth and principal variations.

## Options Considered
| Option | Pros | Cons |
|---|---|---|
| Cache entire responses | Very cheap reads | Stale practice and import data |
| Cache paths and batch dynamic reads | Fresh results without invalidation hooks | Some response assembly remains |
| Background precomputation | Fast first view | Competes with active analysis |

## Decision
Use bounded path caching and batched reads because they preserve current results without background work. Load stored evaluations with the graph and evaluate misses on demand. Keep production dependencies unchanged; run ty through the uv dev group.

## Consequences
- Never attach user data to cached objects. Never replace deeper engine results with shallower ones.

## Artifacts
- `coach/training.py`, `coach/analysis.py`, `coach/static/app.js`, `pyproject.toml`
