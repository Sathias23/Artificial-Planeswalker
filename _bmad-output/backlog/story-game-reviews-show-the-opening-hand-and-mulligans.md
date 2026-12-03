---
id: 9
type: story
title: "Game reviews show the opening hand and mulligans"
parent: none
covers: []
sources: []
companions: []
after: []
assignee: ""
refined: false
hitl: false
risk: low
---

# Game reviews show the opening hand and mulligans

## Description

A review starts at the first turn, so the player's opening hand, each mulligan and the cards put on the bottom are missing. Keeps are one of the decisions a post-game review should judge. Noted in the 0.9.0 re-read of 2026-12-04 (Data vs Dathon).

Verify: a synthetic log with a mulligan to six and a card put on the bottom reads through `read_game_state` with the player's opening hands, the mulligan and the bottomed card before turn 1; the opponent's hand stays hidden, showing only their mulligan count.

## References

- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), the 0.9.0 re-read under issue 21
- related — `_bmad-output/initiative-artificial-planeswalker/tickets/epic-arena-review-accuracy/epic-arena-review-accuracy.md`, Notes (Decision 2026-12-04)

## Notes

- Decision: 2026-12-04, Brad: a minor review gap found after epic-arena-review-accuracy's first spike game; kept out of that epic and parked here. Useful to the post-game "find the mistake" job (epic-companion-game-review).
- Open question: which messages carry the opening hands, the mulligan choice and the bottomed cards; settle from a captured log reduced to message shapes at refinement.
- Risk low: events added before turn 1; nothing existing changes.
