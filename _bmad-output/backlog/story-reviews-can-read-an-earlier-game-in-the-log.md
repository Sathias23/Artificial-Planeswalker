---
id: 12
type: story
title: "Reviews can read an earlier game in the log"
parent: none
covers: []
sources: []
companions: []
after: []
assignee: ""
refined: true
hitl: false
risk: low
---

# Reviews can read an earlier game in the log

## Description

`read_game_state` only returns the latest game in `Player.log`. When the operator plays two or more games before a review, the earlier ones are out of reach: on 2026-12-17 and 2026-12-18 the run folder had to read them by handing the reader a cut-off copy of the log (its `tools/arena_read_game.py` script). This story lets the caller pick an earlier game and tells them how many games the log holds.

## Requirements

1. **The latest game reads as today, with a game count** (tool-issues §24, `arena_read_game.py`)
   **Given** a log holding three games
   **When** `read_game_state` is called with no game argument
   **Then** it returns the latest game exactly as today
   **And** the result says the log holds three games, as does every result read from a log, whatever its status
2. **An earlier game reads on request**
   **Given** a log holding three games
   **When** `read_game_state` is called for the game before the latest
   **Then** the result is that game alone: its board, its events and its result, with nothing from the game after it
   **And** a finished earlier game reads as finished, with its result, the same way the latest game would
3. **A game the log does not hold is reported, not guessed**
   **Given** a log holding two games
   **When** `read_game_state` is called for the game two before the latest
   **Then** it answers with a status that says the game is not in the log and how many games the log holds, and raises nothing
4. **The contract says so**
   **Given** the tool description, the magic-deckbuilding skill and the README's Arena section
   **When** an agent or a reader reads them
   **Then** each names the new argument and the game count, and `plugin/` is rebuilt to match
5. **Tests cover it**
   **Given** the test suite
   **When** it runs
   **Then** tests through `read_game_state` on a synthetic several-game log cover 1 to 3, including an earlier game whose annotation ids repeat a later game's

Verify: a synthetic log of three games, read through `read_game_state` with no argument, with the game before the latest, and with one past the first, gives the latest game and a count of three, the earlier game alone, and the not-in-the-log status.

## Boundaries

- Must not change: a call with no game argument returns what it returns today, plus the count.
- Not here: a previous session's log. `Player-prev.log` already reads by pointing the server's `MTGA_LOG_PATH` setting at it; the tool itself has no log-path argument.
- Not here: a list or summary of every game in one call; one game per call.

## References

- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), section 24 (`arena_read_game.py` row) and the 2026-12-17 Beverly Crusher and 2026-12-18 Borg Queen lines
- related — `_bmad-output/initiative-artificial-planeswalker/deferred-work.md`, "code review of bug-reviews-repeat-some-events-plan (2026-12-16)" (a game with no logged connect message)

## Notes

- Risk low: an optional argument on a read-only tool; the default call is unchanged.
- Decision: 2026-12-18, build: the argument is `games_back`, counting back from the latest game (0 or omitted for the latest, 1 for the one before), the operator's own name for it. The count is `games_in_log`, and a game the log does not hold answers `status="game_not_in_log"`.
- Decision: 2026-12-18, build: a game starts at Arena's connect message (`GREMessageType_ConnectResp`), where the reader already resets, so the count and the default read agree. Evidence, from the operator's two logs of 2026-12-18 reduced to message shapes: 3 games, each with exactly one connect message and exactly one full state at `GameStage_Start`, in the same batch or two batches apart, so the two rules mark the same games; the 2 undo full states in them are at `GameStage_Play` and start nothing. With the 7 games of 2026-12-16 (deferred-work.md), 10 of 10 games open with a connect. Neither log holds a mid-game reconnect, so whether a reconnect sends a connect message is still unseen. If it does, one game counts as two and the default read already starts afresh there today; that is a separate fix needing a captured reconnect, not built here.
- Change: 2026-12-18, build: requirement 1 now says every result read from a log carries the count (a `no_game` log holds 0); a missing or unreadable log has none to give. Why: the draft said only the default call carries it, and the brief asks for it on every result.
- Change: 2026-12-18, build: requirement 3's "a third game back" is now "the game two before the latest". Why: with `games_back` counting from 0, "third game back" read as `games_back=3`, one past the case the Verify line names.
- Change: 2026-12-18, build: the `Player-prev.log` boundary named a `log_path` argument the tool does not have. Why: `log_path` is a test seam on `build_server`; a user reaches `Player-prev.log` through `MTGA_LOG_PATH`.
- Change: 2026-12-18, build: one deliberate difference in the default call. Between a new game's connect message and its first state (the same instant in a real log), today's read says "No game has been played since Arena last started", which is false; it now returns the latest game with a state. Why: a connect with no state is not a game, so the count, `games_back` and the default read must agree on what the latest game is.
- Note: 2026-12-18, build: an earlier game reads its own match room (event name, and its result when Arena summarized its end), not the next match's room announced before the next game's connect; an earlier game of a best-of-three takes its own game's result from the completed match room.
- Behaviour is tested through `read_game_state` on a synthetic log (`tests/fixtures/arena.py`); a real `Player.log` is never committed.
- Decision: 2026-12-18, Brad: picked from the tool-issues review after 0.9.2, to be built next in its own thread.
- Decision: 2026-12-18, Brad, code review: approved the build's requirement edits and the default-call difference (a connect with no state no longer hides the game before it); refined. Review patches: a game a later game has superseded never reads as in progress; a bad message cannot stop a game split.
