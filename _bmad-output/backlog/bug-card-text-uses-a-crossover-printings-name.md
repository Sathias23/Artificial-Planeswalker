---
id: 6
type: bug
title: "Card text in game reviews uses a crossover printing's name"
parent: none
covers: []
after: []
assignee: ""
refined: false
hitl: false
risk: low
severity: P3
---

# Card text in game reviews uses a crossover printing's name

## Description

`read_game_state`'s `card_text` for Ragavan, Nimble Pilferer reads "Whenever Zidane Tribal deals combat damage to a player…", the name of an alternate (crossover) printing. The event log already uses Ragavan's own name. Card text should name the card the game is playing.

## Reproduction

1. Play a game against Ragavan, Nimble Pilferer (2026-12-03, Atraxa vs Toph, the First Metalbender) and call `read_game_state`.
2. Actual: `card_text["Ragavan, Nimble Pilferer"]` reads "Whenever Zidane Tribal deals combat damage…"; the event line reads "Whenever Ragavan, Nimble Pilferer deals combat damage…".
3. Expected: `card_text` names Ragavan.

## Cause Hypothesis

The reader takes card text from Arena's own card database, and for this grpId that text is the crossover printing's, with its printed name in place of the card's; the event line is built differently and is right. The project's card database holds the correct Oracle text, but `src/arena/` never touches it.

## Acceptance Criteria

1. **Card text names the card in play**
   **Given** a card whose Arena text names an alternate printing
   **When** `read_game_state` returns its `card_text`
   **Then** the text uses the card's own name, as its event lines do
   **And** a card whose text mentions another card by name is unchanged
2. **Tests cover the condition found and fixed**
   **Given** the test suite
   **When** it runs
   **Then** a test that fails on the defect and passes on the fix covers the reproduction, and one covers each related case the fix touched
3. **Or: no change is needed, with proof**
   **Given** the reproduction
   **When** it is run on the current code
   **Then** the expected behavior already holds, or the report was mistaken, with the evidence recorded in Notes — this supersedes 1 and 2

## Boundaries

- Must not change: `src/arena/` never touches the project database (`AGENTS.md`, Where things are).

## References

- parent — none
- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), issue 18
- related — `_bmad-output/initiative-artificial-planeswalker/tickets/epic-arena-review-accuracy/epic-arena-review-accuracy.md`, Notes (Decision 2026-12-04)

## Notes

- Decision: 2026-12-04, Brad: a minor review gap found after epic-arena-review-accuracy's first spike game; kept out of that epic and parked here.
- Behaviour is tested through `read_game_state` on a synthetic log (`tests/fixtures/arena.py`); a real `Player.log` is never committed.
