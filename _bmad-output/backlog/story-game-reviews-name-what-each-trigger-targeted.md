---
id: 8
type: story
title: "Game reviews name what each trigger and ability targeted"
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

# Game reviews name what each trigger and ability targeted

## Description

Event lines for a trigger or an activated ability print its rules text but not the target chosen, so a reviewer works out what was hit from the lines that follow, or cannot. Appending the targets, as the stack view already does, lets a review judge the choice. Seen on 0.9.0 (2026-12-04, Data vs Dathon): Old Fat Spider's hexproof target, the opponent Kiora Bests the Sea God's chapter II tapped, and Arni Slays the Troll's fight, clear only from the damage lines.

Verify: a synthetic log with a targeted trigger, a targeted activated ability and a targeted chapter ability reads through `read_game_state` with each event line naming its targets (a player as "you" or "opponent"), and an untargeted ability's line unchanged.

## References

- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), issue 22
- related — `_bmad-output/initiative-artificial-planeswalker/tickets/epic-arena-review-accuracy/epic-arena-review-accuracy.md`, Notes (Decision 2026-12-04)

## Notes

- Decision: 2026-12-04, Brad: a minor review gap found after epic-arena-review-accuracy's first spike game; kept out of that epic and parked here. Useful to the post-game "find the mistake" job (epic-companion-game-review).
- Risk low: wording added to event lines; no result field or verdict changes.
