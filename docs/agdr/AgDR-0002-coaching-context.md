---
id: AgDR-0002
timestamp: 2026-12-12T19:00:00Z
agent: codex
model: gpt-6.3-astra
trigger: user-prompt
status: executed
---

# Coaching context

> In the context of personalised lessons, facing stale summaries and accidental disclosure, I decided to derive context locally and require consent before sharing it across chats, accepting a small query cost.

## Context
- Analysed games already contain moves and engine lines. Saved lines track runs.
- A free exploration should not reset a drill's review interval.

## Options Considered
| Option | Pros | Cons |
|---|---|---|
| Store model summaries | Can capture nuance | Extra calls and stale claims |
| Derive context and use editable notes | Inspectable, current, no new model calls | Needs explicit notes for subjective goals |

## Decision
Chosen: **Derived context and notes**, because game counts and practice history can be verified without inferring mastery. Keep question history separately optional.

## Consequences
- Reviews and opening branches read existing records without grading practice.
- Disabling memory cannot retract prior messages from existing sessions.

## Artifacts
- `coach/training.py`, `coach/teacher.py`, `coach/static/app.js`
