---
id: 10
type: bug
title: "Ability text in game reviews is cut off at 160 characters"
parent: none
covers: []
after: []
assignee: ""
refined: false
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
   **Then** its event line, or the card's `card_text` that the line points to, holds the whole text
   **And** the result for a whole game stays within the size the tool's description promises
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
