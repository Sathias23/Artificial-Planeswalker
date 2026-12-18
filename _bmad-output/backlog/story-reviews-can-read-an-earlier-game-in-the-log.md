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
refined: false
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
   **And** the result says the log holds three games
2. **An earlier game reads on request**
   **Given** a log holding three games
   **When** `read_game_state` is called for the game before the latest
   **Then** the result is that game alone: its board, its events and its result, with nothing from the game after it
   **And** a finished earlier game reads as finished, with its result, the same way the latest game would
3. **A game the log does not hold is reported, not guessed**
   **Given** a log holding two games
   **When** `read_game_state` is called for a third game back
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
- Not here: a previous session's log. `Player-prev.log` already reads through the existing `log_path` argument.
- Not here: a list or summary of every game in one call; one game per call.

## References

- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), section 24 (`arena_read_game.py` row) and the 2026-12-17 Beverly Crusher and 2026-12-18 Borg Queen lines
- related — `_bmad-output/initiative-artificial-planeswalker/deferred-work.md`, "code review of bug-reviews-repeat-some-events-plan (2026-12-16)" (a game with no logged connect message)

## Notes

- Risk low: an optional argument on a read-only tool; the default call is unchanged.
- Assumption: the argument counts back from the latest game (0 or omitted for the latest, 1 for the one before), as the operator's suggested `games_back` does; the build may name it, and records the name as a Decision.
- Open question: what starts a game. The reader starts one at Arena's connect message today; the operator's script starts one at a full game state with `GameStage_Start`. Settle from a real log reduced to message shapes during the build, including whether a reconnect mid-game sends a connect message (which would split one game in two).
- Behaviour is tested through `read_game_state` on a synthetic log (`tests/fixtures/arena.py`); a real `Player.log` is never committed.
- Decision: 2026-12-18, Brad: picked from the tool-issues review after 0.9.2, to be built next in its own thread.
