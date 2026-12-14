---
id: AgDR-0006
timestamp: 2026-12-14
agent: codex
model: gpt-6.3-astra
trigger: user-prompt
status: proposed
---

# Server performance

> In the context of a personal chess coach, facing a potential server rewrite, I recommend retaining Python to avoid migration cost for small latency gains, accepting that CPU-heavy paths may need further profiling.

## Context
- Median of 11 sequential warm localhost requests each, 187 games: move 1.38 ms, Home 5.75 ms, Italian branches 20.83 ms. No Go or Rust implementation was benchmarked.
- The lesson score waits 240 ms in the browser before engine work. Phone latency and concurrent load were not measured.

## Options Considered
| Option | Pros | Cons |
|---|---|---|
| Keep Python | Reuse current engine and model integrations | Branch graph rebuilt on each request |
| Go server | Opportunity to redesign concurrent request handling | Port chess logic or keep a Python service |
| Rust server | Opportunity to optimise CPU-heavy chess routines | Port and validate integrations and data contracts |

## Decision
Keep Python for now because even halving the entire measured branch response saves only about 10 ms locally.

## Consequences
Measure phone latency, batch branch queries and profile cold engine searches before considering a port.

## Artifacts
- `coach/training.py`, `coach/static/app.js`
