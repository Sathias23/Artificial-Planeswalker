---
id: 4
type: bug
title: "Reviews repeat some events, and a declined trigger shows no outcome"
parent: none
covers: []
after: []
assignee: ""
refined: false
hitl: false
risk: medium
severity: P2
---

# Reviews repeat some events, and a declined trigger shows no outcome

## Description

`read_game_state` sometimes lists one event twice: a trigger, a spell resolving, a loyalty change or a counter. A doubled counter makes a review's arithmetic wrong. Separately, when a player declines an optional trigger, nothing after it says so, and a reader cannot tell a declined trigger from a missed event. Each event should appear once, and a declined trigger should say it was declined.

## Reproduction

1. Play an Arena game in which a "may" trigger is declined, then call `read_game_state` on the finished game.
2. Actual (0.8.0, 2026-11-29): Tidus, Yuna's Guardian's beginning-of-combat trigger appears twice in a row on turn 7, with no counter move after either. Actual (0.9.0, 2026-12-04): one of two Rydia landfall triggers was declined on turn 10, and nothing says so.
3. Also seen on 0.8.0: "Grave Researcher resolved" listed twice for a single cast. On 0.9.1 (2026-12-05 to 12-13): "Fencing Ace resolved" twice; Ajani Steadfast's "resolved" and "got 4 Loyalty" twice; "Marwyn got 1 +1/+1 counter" twice for one trigger, which made the review's power arithmetic wrong (Shang-Chi game: logged counters total 5, Marwyn's 7 combat damage fits 4).
4. Expected: the trigger appears once, followed by its outcome ("declined" or its effect).

## Cause Hypothesis

The trigger's ability object is announced in more than one game state while the player is asked, and the decline leaves no annotation the tracker turns into an event. The doubled resolve may be a state logged both queued and in full; 0.9.0 applies queued states, so it may be gone or more common.

## Acceptance Criteria

1. **A declined trigger reads once, as declined**
   **Given** a log where an optional trigger is put on the stack and the player declines it
   **When** `read_game_state` reads it
   **Then** the trigger appears once, followed by a line saying it was declined
   **And** an accepted trigger and a spell resolving appear once each, as today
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
- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), issue 9 and the 0.9.0 re-read under issue 21
- related — `_bmad-output/initiative-artificial-planeswalker/tickets/epic-arena-review-accuracy/epic-arena-review-accuracy.md`, Notes (Decision 2026-12-04)

## Notes

- Decision: 2026-12-04, Brad: a minor review gap found after epic-arena-review-accuracy's first spike game; kept out of that epic and parked here.
- Open question: which message carries the decline (an annotation, the player's response, or only the ability leaving the stack); settle from a captured log reduced to message shapes before building. Behaviour is tested through `read_game_state` on a synthetic log (`tests/fixtures/arena.py`); a real `Player.log` is never committed.
- Decision: 2026-12-16, Brad: raised to P2 and risk medium after the 0.9.1 reviews; duplicates now break counts, not only readability. Built before epic-arena-review-decisions.
