---
id: 2
type: story
title: "Reviews show mulligans, opening hands and whose card moved"
parent: epic-arena-review-decisions
covers: [E13-REQ-08, E13-REQ-09, E13-REQ-10]
invariants: [INV-1, INV-2]
sources: []
companions: []
after: [1]
assignee: ""
refined: false
hitl: false
risk: low
---

# Reviews show mulligans, opening hands and whose card moved

## Description

A review starts at turn 1, so the operator's opening hands and either player's mulligans are missing, and the opponent's bottomed card reads "a card moved hand -> library" with no owner. In the Lady Octopus game that line was read as the operator's own mulligan, and the operator had to correct the review. Most games since show the same gap. This story records each mulligan and keep, lists the operator's opening hands, and names whose card every zone move is.

Verify: a synthetic log with a mulligan to six by the operator, a mulligan to five by the opponent and a keep of seven reads through `read_game_state` with both mulligans and the hand size each kept, the operator's hands before each mulligan, and every zone-move line naming whose card it is; the opponent's cards stay hidden.

## References

- parent — `_bmad-output/initiative-artificial-planeswalker/tickets/epic-arena-review-decisions/epic-arena-review-decisions.md`, Requirements
- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), issue 23 and the "Seen on 0.9.1" lines that cite it
- evidence — `C:/Users/Sathias/Ideas/magic-the-gathering/tools/arena_opening_hands.py` (outside the repo): the hand zone's `gameObjects` for each `gameStateId` before turn 1, `mulliganCount` on the player, and the `MulliganResp` answer (`MulliganOption_Mulligan` or `MulliganOption_AcceptHand`)

## Notes

- Decision: 2026-12-04, Brad: written as backlog story 9. 2026-12-16, Brad: moved into epic-arena-review-decisions with the owner on every zone move, the line that misled a review.
- The operator's script found that Player.log holds every game since Arena last started, and that a new game starts where `gameStateId` resets; a modal double-faced land shows its front name in hand and its played face on the battlefield.
- Risk low: events added before turn 1 and an owner added to move lines; nothing existing changes meaning.
