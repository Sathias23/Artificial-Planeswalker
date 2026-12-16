---
id: 11
type: bug
title: "A declined optional trigger shows no outcome"
parent: none
covers: []
after: []
assignee: ""
refined: false
hitl: false
risk: medium
severity: P3
blocked_reason: "needs a captured Arena log in which a player declines a \"may\" trigger"
---

# A declined optional trigger shows no outcome

## Description

When a player declines an optional ("may") trigger, `read_game_state` lists the trigger and nothing after it, so a reader cannot tell a declined trigger from a missed event. A declined trigger should say it was declined.

## Reproduction

1. Play an Arena game in which a "may" trigger is declined, then call `read_game_state` on the finished game.
2. Actual (0.9.0, 2026-12-04): one of two Rydia landfall triggers was declined on turn 10, and nothing says so.
3. Expected: the trigger, then a line saying it was declined.

## Cause Hypothesis

The decline's answer travels only in the client's outgoing message, which the reader does not parse, and the engine's next state may carry no trace of it. Unconfirmed: no captured log holds a decline yet.

## Acceptance Criteria

1. **A declined trigger reads as declined**
   **Given** a log where an optional trigger is put on the stack and the player declines it
   **When** `read_game_state` reads it
   **Then** the trigger appears once, followed by a line saying it was declined
   **And** an accepted trigger reads as today
2. **Tests cover the condition found and fixed**
   **Given** the test suite
   **When** it runs
   **Then** a test that fails on the defect and passes on the fix covers the reproduction, and one covers each related case the fix touched
3. **Or: the log cannot show it, with proof**
   **Given** a captured log holding a declined optional trigger, reduced to message shapes
   **When** it is examined
   **Then** if nothing the reader parses records the decline, that evidence is recorded in Notes and the ticket closes without a code change

## References

- parent — none
- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), issue 9 and the 0.9.0 re-read under issue 21
- related — `_bmad-output/backlog/bug-reviews-repeat-some-events.md` (backlog bug 4, where this was first drafted; its Notes hold the log findings)

## Notes

- Decision: 2026-12-16, Brad, code review of bug 4: split out of bug 4, which now covers only repeated events. Blocked until a log with a declined "may" trigger is captured.
- Finding: 2026-12-16, bug 4 build: neither `Player.log` nor `Player-prev.log` holds a decline. Both hold 8 `GREMessageType_OptionalActionMessage` prompts (`optionalActionMessage.sourceId`, `optionalActionTypes: [CardMechanicType_ZoneTransfer]`, `allowCancel: AllowCancel_No`), all commander moves, each answered by the client's outgoing `ClientMessageType_OptionalActionResp` with `optionalResp.response: OptionResponse_Allow_Yes`. That outgoing message is pretty-printed across lines and the reader does not parse it. Whether a decline (presumably another `OptionResponse_*` value) leaves a trace in the engine's next state is unknown. A "may move a counter" trigger such as Tidus's may ask through targets rather than an optional action.
- Behaviour is tested through `read_game_state` on a synthetic log (`tests/fixtures/arena.py`); a real `Player.log` is never committed.
