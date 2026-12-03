---
id: 7
type: bug
title: "The first \"turn begins\" line of a game has no turn number"
parent: none
covers: []
after: []
assignee: ""
refined: false
hitl: false
risk: low
severity: P3
---

# The first "turn begins" line of a game has no turn number

## Description

A review's first event reads "turn begins (you)" with no T1 tag, while every later "turn begins" line carries its turn. The first line should read as turn 1 like the rest.

## Reproduction

1. Call `read_game_state` with enough `recent_events` to reach the start of a finished game (0.9.0, 2026-12-04, Data vs Dathon, His Heart Open).
2. Actual: the first event is "turn begins (you)" with no turn tag.
3. Expected: "T1 turn begins (you)".

## Cause Hypothesis

Since 0.9.0, events that precede a turn's start in the same message take the turn that was ending; at the start of a game no turn has ended, so the first turn's own line may be taking that empty value. Whether 0.8.0 showed the same is not known.

## Acceptance Criteria

1. **The first turn is tagged**
   **Given** a log whose first game state starts turn 1
   **When** `read_game_state` reads it
   **Then** its "turn begins" line carries turn 1
   **And** a cleanup discard before a later turn's start keeps the turn that ended
2. **Tests cover the condition found and fixed**
   **Given** the test suite
   **When** it runs
   **Then** a test that fails on the defect and passes on the fix covers the reproduction, and one covers each related case the fix touched
3. **Or: no change is needed, with proof**
   **Given** the reproduction
   **When** it is run on the current code
   **Then** the expected behavior already holds, or the report was mistaken, with the evidence recorded in Notes — this supersedes 1 and 2

## References

- parent — none
- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), the 0.9.0 re-read under issue 21
- related — `_bmad-output/initiative-artificial-planeswalker/tickets/epic-arena-review-accuracy/epic-arena-review-accuracy.md`, Notes (Decision 2026-12-04)

## Notes

- Decision: 2026-12-04, Brad: a minor review gap found after epic-arena-review-accuracy's first spike game; kept out of that epic and parked here.
- Behaviour is tested through `read_game_state` on a synthetic log (`tests/fixtures/arena.py`); a real `Player.log` is never committed.
