---
id: 10
type: bug
title: "Ability text in game reviews is cut off at 160 characters"
parent: none
covers: []
after: []
assignee: ""
refined: true
hitl: false
risk: low
severity: P2
---

# Ability text in game reviews is cut off at 160 characters

## Description

`read_game_state` cuts a trigger's or ability's text at 160 characters and ends it with "…". In six reviews on 0.9.1 the cut fell on the clause that mattered, so the reviewer had to look the card up. The full text should show.

## Reproduction

1. Call `read_game_state` on a finished game holding a long ability.
2. Actual (0.9.1, 2026-12-06 to 12-10): Andúril's trigger stops before "If that creature is legendary, instead create two of those…", the clause that decided the game (Danitha); Kotis's trigger stops at "You may cast any…", hiding "without paying its mana cost"; Appa's, Riku's and Comet's modal text and Acquisitions Expert's "that player discards that card" are cut the same way.
3. Expected: the ability's whole text.

## Cause Hypothesis

The snapshot caps ability text at a fixed 160 characters (`_ABILITY_TEXT_LIMIT`) to keep event lines short, and long modal and legendary-clause abilities run past it.

## Acceptance Criteria

1. **The whole ability reads**
   **Given** a log holding an ability longer than 160 characters
   **When** `read_game_state` reads it
   **Then** its event line holds the whole text, with no "…"
   **And** the size a whole-game result gains is measured on a real log and recorded in Notes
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
- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), the Kotis vs Thor, Avatar Aang, Riku, Comet, Alesha and Danitha lines

## Notes

- Decision: 2026-12-16, Brad: a standalone fix built before epic-arena-review-decisions.
- Behaviour is tested through `read_game_state` on a synthetic log (`tests/fixtures/arena.py`); a real `Player.log` is never committed.
- AC change: 2026-12-16, build: criterion 1 is tightened from "the event line, or the card's `card_text`" to the event line alone. `card_text` is opt-in (`include_card_text`), so the default call would still hide the clause, and it joins every ability on the card, so the reader can't tell which one fired. The draft's "the size the tool's description promises" is replaced by a measured figure, because the description bounds the result only by event count (0–500) and promises no byte size.
- Measured: 2026-12-16, the client's card database: of 22,140 abilities, 2,880 run past 160 characters; the median is 89, the 99th percentile 278 and the longest 612. On a real 89-event game (13 ability events, one cut), the whole-game JSON at `recent_events=500` went from 5,958 to 5,977 bytes. A 500-event game with 100 long ability lines at p99 length would gain about 12 KB.
- Decision: 2026-12-16, Brad, code review: the build's rewritten acceptance criteria are approved (`refined: true`).
