---
id: 5
type: bug
title: "Emblems, boons and delayed triggers show as unknown cards"
parent: none
covers: []
after: []
assignee: ""
refined: false
hitl: false
risk: low
severity: P3
---

# Emblems, boons and delayed triggers show as unknown cards

## Description

When an earthbent permanent leaves the battlefield, the review shows its return trigger as "unknown card #5 ability", with the warning that some cards are not in Arena's card database. The trigger should be named from its source, for example the earthbend card that created it.

## Reproduction

1. On 0.9.1, three more objects with no card of their own read the same way: Sephiroth's Super Nova emblem ("unknown card #2" in the opponent's command zone and as the source of its drains, 2026-12-12), Professor Dellian Fel's emblem (the operator's command zone, 2026-12-13) and Tenacious Pup's boon ("unknown card #6 ability", 2026-12-10). On 2026-12-17 and 18, in three Sauron games, the Ring emblem read "unknown card #2", so its loot, sacrifice and 3-life triggers read "unknown card #2 ability", and the Ring-bearer was never named, in the events or on the battlefield.
2. Play a game where an earthbent land or artifact is removed (2026-12-03: Swords to Plowshares on an earthbent Sunpetal Grove, Atraxa vs Toph, the First Metalbender), then call `read_game_state`.
3. Actual: "unknown card #5 ability (you): Return that land to the battlefield tapped under your control", the same for the opponent's earthbent Solemn Simulacrum, The Great Henge and The Mightstone and Weakstone.
4. Expected: the line names the source, such as "Solid Ground (earthbend) ability: return Sunpetal Grove…".

## Cause Hypothesis

The delayed trigger carries a grpId of its own that Arena's card database, which the reader names cards from, does not list; the reader then falls back to the number. The object that created it, or the permanent it returns, is probably on the same message.

## Acceptance Criteria

1. **A delayed trigger is named from its source**
   **Given** a log where a delayed trigger's own id is not in the card database but its source or the card it affects is known
   **When** `read_game_state` reads it
   **Then** the line, and an emblem in a command zone, names that card ("Sephiroth's emblem", "Tenacious Pup's boon") instead of "unknown card #N", and no unknown-card warning is raised for it
   **And** a hidden card, such as a face-down card, stays hidden
2. **The Ring and its bearer are named**
   **Given** a log where a player is tempted by the Ring
   **When** `read_game_state` reads it
   **Then** the emblem reads as "The Ring" in the command zone and as the source of its triggers
   **And** an event names the creature that became the Ring-bearer, and the battlefield marks it as the Ring-bearer
3. **Tests cover the condition found and fixed**
   **Given** the test suite
   **When** it runs
   **Then** a test that fails on the defect and passes on the fix covers the reproduction, and one covers each related case the fix touched
4. **Or: no change is needed, with proof**
   **Given** the reproduction
   **When** it is run on the current code
   **Then** the expected behavior already holds, or the report was mistaken, with the evidence recorded in Notes — this supersedes 1 to 3

## References

- parent — none
- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), issue 17, and the 2026-12-17 Dark Leo & Shredder and Inspirit lines; section 24, the `arena_ring.py` row
- related — `_bmad-output/initiative-artificial-planeswalker/tickets/epic-arena-review-accuracy/epic-arena-review-accuracy.md`, Notes (Decision 2026-12-04)

## Notes

- Decision: 2026-12-04, Brad: a minor review gap found after epic-arena-review-accuracy's first spike game; kept out of that epic and parked here.
- Not a bug (issue 17): "unknown card #3 was exiled" in the same game was a face-down card, hidden information. Behaviour is tested through `read_game_state` on a synthetic log (`tests/fixtures/arena.py`); a real `Player.log` is never committed.
- Decision: 2026-12-16, Brad: widened to emblems and boons, the same unknown-card fallback.
- Decision: 2026-12-18, Brad: widened to the Ring emblem and the Ring-bearer. From the operator's `tools/arena_ring.py`: the choice comes as `GREMessageType_SelectNReq` with `SelectionContext_Resolution` from the tempting card, and the pick shows as `AnnotationType_Designation` with `DesignationType` 14, logged only when the bearer changes (amass choices use the same request and are not Ring choices). The Ring's level is not settled: count the temptations, or find it in the log.
