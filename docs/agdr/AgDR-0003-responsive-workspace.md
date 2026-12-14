---
id: AgDR-0003
timestamp: 2026-12-12T19:39:53Z
agent: codex
model: gpt-6.3-astra
trigger: user-prompt
status: executed
---

# Responsive chess workspace

> In the context of studying one position on desktop and mobile, facing duplicated controls and scroll jumps, I decided to keep one board per route and adapt the surrounding layout, accepting shared markup constraints.

## Context
- Existing pages use a board and a study panel. Board instances own move and pointer state.
- Navigation and teacher controls need to stay accessible without covering moves.

## Options Considered
| Option | Pros | Cons |
|---|---|---|
| Separate mobile routes | Independent layout | Duplicates listeners and game state |
| Shared board and responsive shell | Preserves positions and keyboard handlers | Requires consistent panel structure |

## Decision
Chosen: **Shared board and responsive shell**, because changing screen size should not restart a game.

## Consequences
- Store view preferences locally. Keep study actions separate from board touch events.
- The workspace stylesheet loads after the base theme.

## Artifacts
- `coach/static/workspace.js`, `coach/static/workspace.css`
