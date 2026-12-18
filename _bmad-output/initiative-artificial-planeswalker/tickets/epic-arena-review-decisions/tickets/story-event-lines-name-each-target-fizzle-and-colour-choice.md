---
id: 1
type: story
title: "Event lines name each target, fizzle and colour choice"
parent: epic-arena-review-decisions
covers: [E13-REQ-05, E13-REQ-06, E13-REQ-07]
invariants: [INV-1, INV-2]
sources: []
companions: []
after: [5]
assignee: ""
refined: false
hitl: false
risk: low
---

# Event lines name each target, fizzle and colour choice

## Description

A cast or ability line prints its rules text but not what it targeted, so a review works out the target from the lines that follow, or cannot. The reader already collects targets for the stack view; this story puts them on the event lines, labels a spell that fizzled, and records a colour chosen for an effect. Seen in about 15 games on 0.9.0 and 0.9.1: equip, planeswalker abilities, triggers, removal, and Mother of Runes' protection colour.

Verify: a synthetic log with a targeted spell, a targeted activated ability, a targeted trigger, a spell whose target left before it resolved, and a colour chosen for an effect reads through `read_game_state` with each target named (a player as "you" or "opponent"), the fizzle labelled, and the colour named; an untargeted ability's line is unchanged.

## References

- parent — `_bmad-output/initiative-artificial-planeswalker/tickets/epic-arena-review-decisions/epic-arena-review-decisions.md`, Requirements
- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), issue 22 and its "Seen again" lines; fizzles in the Avatar Aang, Riku and Dina games
- evidence — `C:/Users/Sathias/Ideas/magic-the-gathering/tools/arena_targets.py` (outside the repo): targets are `AnnotationType_TargetSpec` in `persistentAnnotations`, `affectorId` to `affectedIds`; a colour is the `selectNResp` answer to a `StaticList_Colors` request (1 white, 2 blue, 3 black, 4 red, 5 green)

## Notes

- Decision: 2026-12-04, Brad: written as backlog story 8 after epic-arena-review-accuracy's first spike game. 2026-12-16, Brad: moved into epic-arena-review-decisions and widened to fizzles and colour choices.
- Risk low: wording added to event lines; no result field or verdict changes.
