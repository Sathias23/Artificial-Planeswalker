---
id: 4
type: bug
title: "Reviews repeat some events"
parent: none
covers: []
after: []
assignee: ""
refined: true
hitl: false
risk: medium
severity: P2
---

# Reviews repeat some events

## Description

`read_game_state` sometimes lists one event twice: a trigger, a spell resolving, a loyalty change or a counter. A doubled counter makes a review's arithmetic wrong. Each event should appear once. (A declined optional trigger showing no outcome, first drafted here, is backlog bug 11.)

## Reproduction

1. Play an Arena game, cancel a cast partway (an undo), then call `read_game_state` on the finished game.
2. Actual (0.8.0, 2026-11-29): Tidus, Yuna's Guardian's beginning-of-combat trigger appears twice in a row on turn 7, with no counter move after either.
3. Also seen on 0.8.0: "Grave Researcher resolved" listed twice for a single cast. On 0.9.1 (2026-12-05 to 12-13): "Fencing Ace resolved" twice; Ajani Steadfast's "resolved" and "got 4 Loyalty" twice; "Marwyn got 1 +1/+1 counter" twice for one trigger, which made the review's power arithmetic wrong (Shang-Chi game: logged counters total 5, Marwyn's 7 combat damage fits 4).
4. Expected: each event appears once; an event that really happens twice still appears twice.

## Cause Hypothesis

Drafted: the trigger's ability object is announced in more than one game state, or a state is logged both queued and in full. Found at build (Notes, 2026-12-16): an undo's full state resends the restored state's annotations under their old ids, and the tracker recorded them again; the queued-state idea is not supported.

## Acceptance Criteria

1. **Each event reads once**
   **Given** a log where Arena sends a state's annotations a second time under the same ids (an undo's full state resends the annotations of the state it restores)
   **When** `read_game_state` reads it
   **Then** each event those annotations report appears once
   **And** the events of the states the undo rolls back are still dropped, and an annotation id they used is recorded again if a later annotation reuses it
   **And** an event that happens twice (a trigger firing twice, two annotations under two ids) still appears twice
2. **Tests cover the condition found and fixed**
   **Given** the test suite
   **When** it runs
   **Then** a test that fails on the defect and passes on the fix covers the reproduction, and one covers each related case the fix touched
3. **A declined trigger stays an open question**
   **Given** that no log captured so far holds a declined optional trigger
   **When** this ticket is built
   **Then** what the logs do show is recorded in Notes and no "declined" line is guessed at; a decline needs its own ticket once a log with one is captured

## References

- parent — none
- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), issue 9 and the 0.9.0 re-read under issue 21
- related — `_bmad-output/initiative-artificial-planeswalker/tickets/epic-arena-review-accuracy/epic-arena-review-accuracy.md`, Notes (Decision 2026-12-04)

## Notes

- Decision: 2026-12-04, Brad: a minor review gap found after epic-arena-review-accuracy's first spike game; kept out of that epic and parked here.
- Open question: which message carries the decline (an annotation, the player's response, or only the ability leaving the stack); settle from a captured log reduced to message shapes before building. Behaviour is tested through `read_game_state` on a synthetic log (`tests/fixtures/arena.py`); a real `Player.log` is never committed.
- Decision: 2026-12-16, Brad: raised to P2 and risk medium after the 0.9.1 reviews; duplicates now break counts, not only readability. Built before epic-arena-review-decisions.
- Decision: 2026-12-16, build: ACs tightened before building. AC 1 now asks for each event once, from the cause found below, instead of the declined-trigger line; the decline moves to AC 3 as an open question (Brad's brief: record findings, don't guess); the old AC 3 (no change needed) is dropped, since a defect was found.
- Finding: 2026-12-16, build, on the operator's `Player-prev.log` (2026-12-15, three games), reduced to message shapes: the repeats come from an undo, not from a queued state. An undo's full state (`type: GameStateType_Full`, `update: GameStateUpdate_Undo`, `gameStateId` 188, `prevGameStateId` 186) carried all 7 transient annotations of state 186 (`ResolutionStart`, `ResolutionComplete`, three `LayeredEffectCreated`, `ZoneTransfer` with category `Resolve`, `AttachmentCreated`) under the same ids with identical content, and the tracker recorded the `Resolve` a second time ("… resolved" twice). State 187 was never logged, and annotation ids continued from 511 after the undo, so this sample shows no id reuse. This fits every 0.9.1 report: the last state before a cancelled cast is resent, so a resolve, a planeswalker's entering loyalty (Ajani Steadfast's resolve and "+4" share one state) or a trigger's counter doubles. The 0.9.1 games' own logs had rotated away, so those exact games were not re-read.
- Finding: 2026-12-16, build: the queued-state hypothesis is not supported. None of the 25 `QueuedGameStateMessage` states across `Player.log` and `Player-prev.log` repeats an annotation id. The fix keys on annotation id in any message, so a queued repeat would also be caught.
- Open question: 2026-12-16, build, the declined trigger: neither log holds one. Both logs hold 8 `GREMessageType_OptionalActionMessage` prompts (`optionalActionMessage.sourceId`, `optionalActionTypes: [CardMechanicType_ZoneTransfer]`, `allowCancel: AllowCancel_No`), all commander moves, each answered by the client's outgoing `ClientMessageType_OptionalActionResp` with `optionalResp.response: OptionResponse_Allow_Yes`. The answer is only in that outgoing message, which is pretty-printed across lines and which the reader does not parse; whether a decline (presumably another `OptionResponse_*` value) leaves any trace in the engine's next state is unknown. Tidus's "may move a counter" may also ask through targets rather than an optional action. Capture a game with a declined "may" trigger before ticketing it.
- Note: 2026-12-16, code review: the 0.8.0 reports (Tidus's trigger twice, "Grave Researcher resolved" twice) were not re-checked against the undo cause; their logs had rotated away. If either recurs on a build with this fix, it has another cause.
- Decision: 2026-12-16, Brad, code review: the build's rewritten acceptance criteria are approved (`refined: true`). The declined trigger moves to its own ticket, backlog bug 11, and this ticket is retitled to the repeats; AC 3 stays as the record of what the logs showed.
