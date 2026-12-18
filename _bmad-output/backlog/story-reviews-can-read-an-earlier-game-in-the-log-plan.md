---
title: 'Reviews can read an earlier game in the log'
type: feature
ticket: '12'
created: '2026-12-18'
status: in-review
baseline_revision: 'fe8c677536a0b67f6173440c1e9a4b33477af852'
route: full
route_source: auto
risk: low
review: none
review_source: pinned
lenses_ran: []
review_loop_iteration: 0
context:
  - _bmad-output/backlog/story-reviews-can-read-an-earlier-game-in-the-log.md
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** ticket 12, requirements 1–5

**Problem:** `read_game_state` returns only the latest game in `Player.log`. When the operator plays several games before a review, the earlier ones are out of reach; the run folder had to cut copies of the log to read them (2026-12-17, 2026-12-18).

**Approach:** The log is replayed into one tracker per game instead of one tracker that resets. The tool gains `games_back` (0 = latest, the default; 1 = the one before), and every result from a log that was read carries `games_in_log`. A game the log does not hold answers `status="game_not_in_log"` with the count.

## Boundaries & Constraints

**Always:**
- A game starts at Arena's connect message (`GREMessageType_ConnectResp`), as the tracker resets today; a log that opens mid-game with no connect counts its first game too. Only a game with at least one state counts.
- With no `games_back`, the result is today's result plus `games_in_log`, with one deliberate exception: between a new game's connect and its first state (the same instant in real logs) the latest game with a state is returned instead of today's false "no game has been played".
- Nothing carries between games: board, seat, events, pending decision, summarized count, recorded annotation ids (`_recorded`) and timestamp are each game's own.
- An earlier game's match room is the last room that named its match, not a later match's room; its result is read the same way the latest game's is.
- Stay out of `src/logic/`. Never commit or quote a real log.

**Never:**
- No list or summary of every game in one call; one game per call.
- No tool `log_path` argument; `Player-prev.log` stays reachable only through `MTGA_LOG_PATH`.
- No reconnect detection: no reconnect has been seen in a real log (Notes of the ticket).

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| R1 | Latest by default | 3-game log, no `games_back` | game 3's board and events; `games_in_log == 3` | No error expected |
| R2 | Earlier game | same log, `games_back=1` | game 2 alone: its seat, board, events (none of game 1's or 3's), finished with its result | No error expected |
| R2 | Annotation ids repeat | game 2 and game 3 use the same annotation ids | each game lists its own events | No error expected |
| R2 | Earlier game's room | game 2's match completes, then game 3's match room is announced before its connect | game 2 reads its own event name | No error expected |
| R2 | Earlier Bo3 game ended in a summary | game 1 of a 3-game match, its end summarized; the match room completes after game 3 | game 1 finished with game 1's result from the room, room warning | No error expected |
| R3 | Out of range | 2-game log, `games_back=2` | `status="game_not_in_log"`, `games_in_log == 2`, message names the count | never raises |
| R3 | No game | log with no game | `no_game`, `games_in_log == 0` | No error expected |

</frozen-after-approval>

## Code Map

- `src/arena/tracker.py` -- `GameTracker` (one game's raw state). `_reset()` today runs on connect; `feed_gre` stamps `last_timestamp_ms` then `_apply`s each message; `feed_room` keeps the latest room (kept across resets). `_recorded` is bug 4's per-game annotation-id dict. Add the per-game router here, since it must split a batch at the connect message (`_CONNECT`).
- `src/arena/log_reader.py` -- `scan_log(path)` feeds `scan.tracker.feed_gre/feed_room/note_summarized`, catching `(AttributeError, KeyError, TypeError, ValueError)` per document; `LogScan(tracker, detailed_logs, install_dir)`.
- `src/arena/reader.py` -- `read_game_state(...)` builds statuses; `no_game` / `detailed_logs_disabled` when `not scan.tracker.has_game`.
- `src/arena/snapshot.py:680` `_room_game_result` -- takes `game_results[-1]`; `_event_name` (~705) checks the room's match id. Reuse both unchanged otherwise.
- `src/arena/models.py` -- `GameStateStatus` literal (line 16), `GameStateResult` (line 138). `CompactModel` drops `None` on the wire.
- `src/arena_server/server.py` -- the tool signature and its docstring (LLM-facing).
- `tests/unit/arena/test_game_state.py` -- tests through `read` (conftest) and `build_server(...).call_tool`; reuse `opening_state`, `a.connect`, `a.room_line`, `a.match_result`, `a.summary_lines`, `a.gre_line(timestamp_ms=)`. `test_an_event_the_tracker_cannot_apply_costs_only_that_event` monkeypatches `GameTracker.feed_room`: the router must route rooms through it.
- Docs: `README.md` "Live Arena game state" (line ~274) and tool table (line 30); `.claude/skills/magic-deckbuilding/SKILL.md:358` row; `CHANGELOG.md` `[Unreleased]` (a parallel branch also adds there; add a `### Added` block).

## Tasks & Acceptance

**Execution:**
- [x] `tests/unit/arena/test_game_state.py` -- add `TestAnEarlierGame` covering every matrix row through `read`, plus one `call_tool("read_game_state", {"games_back": 1})` test in `TestTheMcpTool`; give the three games different seats, life totals, timestamps and match ids -- tests first, so the baseline proof can run
- [x] Baseline proof -- with only the tests added, run `uv run python -m scripts.probe_harness --expect-red '<node id>'` once per new test node (or one run listing them, per the harness's CLI) and paste the proof lines into Implementation Notes
- [x] `src/arena/tracker.py` -- add `GameHistory`: `feed_gre` splits a batch at each connect message, starting a fresh `GameTracker` that inherits the latest room; it stamps the batch timestamp on the tracker each message goes to (a batch opening with a connect does not stamp the game it ends; a batch with no messages stamps the current one, as today); `feed_room` feeds the current game and every retained earlier game whose match id the room names; `note_summarized` feeds the current game; retains the last `keep` games with a state and counts them all. `GameTracker` keeps per-game state only: on being superseded it pins `room` to the last room naming its own match. Remove the then-dead reset-on-connect path and `GameTracker.feed_gre` if unused -- one tracker per game is what makes nothing bleed
- [x] `src/arena/snapshot.py` -- `_room_game_result`: pick the game-scope result at `gameNumber - 1` when `gameNumber` is an int in range, else the last -- an earlier Bo3 game's result; the latest game of a completed match is its last, so unchanged
- [x] `src/arena/log_reader.py` -- `scan_log(path, *, games_back=0)` returns `LogScan` with `games: int` and `tracker: GameTracker | None` (the game asked for)
- [x] `src/arena/models.py` -- add `"game_not_in_log"` to `GameStateStatus`; add `games_in_log: int | None` with a description
- [x] `src/arena/reader.py` -- `games_back` (clamped at 0); set `games_in_log` on every status whose log was read (render error included); `game_not_in_log` message names the count and what `games_back` counts
- [x] `src/arena_server/server.py` -- add `games_back: int = 0`; docstring: the argument, the count, the new status, and that `seconds_since_last_update` of an earlier game is the age of its last message
- [x] `.claude/skills/magic-deckbuilding/SKILL.md`, `README.md`, `CHANGELOG.md` -- the argument, count and status
- [x] Planted proof -- plant out the earlier-game room routing (or the pin) and record the harness RED line; restore and confirm `git diff --exit-code` on the file is clean against the implementation
- [x] `uv run python -m scripts.build_plugin` -- commit `plugin/`

**Acceptance Criteria:**
- WHEN `read_game_state` is called with no `games_back`, every existing test passes unchanged.
- WHEN the full gate runs, it is clean on both mypy platforms.

## Implementation Notes

Baseline proof (tests only, `src/` untouched; harness run with one `--expect-red` per new node):

```
full suite (-m 'not integration'): 3845 collected, 11 failed, 0 errored, exit 1
  RED    tests/unit/arena/test_game_state.py::TestAnEarlierGame::test_the_latest_game_is_read_by_default_and_the_games_are_counted
  RED    tests/unit/arena/test_game_state.py::TestAnEarlierGame::test_the_game_before_the_latest_is_read_alone
  RED    tests/unit/arena/test_game_state.py::TestAnEarlierGame::test_each_game_lists_its_own_events_when_annotation_ids_repeat
  RED    tests/unit/arena/test_game_state.py::TestAnEarlierGame::test_an_earlier_game_reads_its_own_match_room
  RED    tests/unit/arena/test_game_state.py::TestAnEarlierGame::test_an_earlier_game_of_three_ended_in_a_summary_takes_its_own_result_from_the_room
  RED    tests/unit/arena/test_game_state.py::TestAnEarlierGame::test_a_game_the_log_does_not_hold_is_reported
  RED    tests/unit/arena/test_game_state.py::TestAnEarlierGame::test_a_log_with_no_game_counts_none[nothing]
  RED    tests/unit/arena/test_game_state.py::TestAnEarlierGame::test_a_log_with_no_game_counts_none[a-connect-and-no-state]
  RED    tests/unit/arena/test_game_state.py::TestAnEarlierGame::test_a_game_that_has_connected_but_sent_no_state_is_not_yet_the_latest
  RED    tests/unit/arena/test_game_state.py::TestAnEarlierGame::test_a_log_that_opens_mid_game_counts_that_game
  RED    tests/unit/arena/test_game_state.py::TestTheMcpTool::test_the_tool_reads_an_earlier_game_on_request
```

Planted proof (implementation staged; `GameHistory.feed_room`'s loop feeding retained earlier games removed):

```
full suite (-m 'not integration'): 3845 collected, 1 failed, 0 errored, exit 1
  RED    tests/unit/arena/test_game_state.py::TestAnEarlierGame::test_an_earlier_game_of_three_ended_in_a_summary_takes_its_own_result_from_the_room
```

Restored with `git checkout -- src/arena/tracker.py` from the staged implementation; `git diff --exit-code src/arena/tracker.py` clean. Informal (arena tests only, not the harness): dropping `previous.pin_room()` turns `test_an_earlier_game_reads_its_own_match_room` red alone; restored and checked clean the same way.

Design as built: `GameTracker` is one game (no reset path, no `feed_gre`; `apply(message)` is the per-message entry, `pin_room()` the supersede hook, `match_id` the game's own match). `GameHistory(keep)` splits each batch at the connect message, stamps each tracker a message of the batch reaches (a message-less batch stamps the current one), routes a room to the current game plus every retained earlier game whose `match_id` the room names (config `matchId`, else `finalMatchResult.matchId`), and on a connect pins and retains the superseded game only if it had a state. A superseded game with no `matchID`, or no room naming it, pins to no room (no event name, no room result) rather than guess.

Gate: ruff check, ruff format --check, mypy (both platforms) clean; `uv run pytest` 3870 passed, 2 skipped; `scripts.build_plugin` rebuilt `plugin/` (the four plugin JSON manifests show as modified only by line endings).

Orchestrator checks (2026-12-18): read the diff against the baseline; reran the full gate (ruff check, ruff format --check, mypy on both platforms, `uv run pytest` 3870 passed, 2 skipped) and `scripts.build_plugin` (no drift). Matrix audit: every row has a covering test in `TestAnEarlierGame` that ran and passed. Real logs, read through `read_game_state` and printed as status and counts only: `Player.log` gives `games_in_log` 2, both games finished with their own results and events (106 and 149), and `games_back=2` answers `game_not_in_log`; `Player-prev.log` gives 1 game and `game_not_in_log` for `games_back=1`. The plan was taken as approved by Brad's orchestrator brief, which set its decisions; the workflow's own review step was skipped by that brief (builds stop at review; Brad runs the code review and raises the PR).

## Plan Change Log

## Review Triage Log

## Design Notes

Why a router and not one resetting tracker: an earlier game's state must survive the next game's start, and the split falls mid-batch (a real batch reads `ConnectResp DieRollResultsResp GameStateMessage[Full, GameStage_Start]`). Keeping whole trackers (bounded to `games_back + 1`) is simpler and safer than copying a tracker's state at a reset.

Room ordering seen in real logs: game ends → `MatchCompleted` room for its match → next match's `Playing` room → connect (sometimes the `Playing` room comes just after the connect). So a finished game saw the next match's room while it was still current; the pin undoes that.

```python
history = GameHistory(keep=games_back + 1)
# ...feed every document...
history.count            # games with a state
history.game(games_back) # GameTracker | None
```

## Verification

**Commands:**
- `uv run pytest tests/unit/arena` -- expected: all pass
- `uv run ruff check . && uv run ruff format --check . && uv run mypy src/ && uv run mypy src/ --platform win32 && uv run pytest` -- expected: clean
- `uv run python -m scripts.build_plugin` -- expected: `plugin/` rebuilt; drift committed

## Code Review

### 2026-12-18

**Code review complete.** 1 `decision-needed`, 8 `patch`, 2 `defer`, 13 rejected (lenses: Blind Hunter, Edge Case Hunter, Verification Gap, Intent Alignment).

- [x] [Review][Decision] Approve the build's requirement edits and the one default-call difference — the build rewrote requirement 1 (count on every status) and 3 ("two before the latest"), corrected the `Player-prev.log` boundary, and a log ending in a connect with no state now returns the previous game instead of `no_game`. Options: approve and set `refined: true`; revert the default-call difference (`no_game` again in that window); reword the requirements. Recommended: approve — `no_game` there is false, and the window is one batch wide in real logs. Resolved 2026-12-18: Brad approved; ticket `refined: true`.
- [x] [Review][Patch] A superseded game with no recorded end reads as still in progress, with a pending decision [src/arena/snapshot.py:646]
- [x] [Review][Patch] One malformed message aborts its batch, losing a connect and merging two games [src/arena/tracker.py:GameHistory.feed_gre]
- [x] [Review][Patch] `games_in_log` unasserted on `detailed_logs_disabled` (0) and the render error (1) [tests/unit/arena/test_game_state.py]
- [x] [Review][Patch] `games_back=1` in the connect-before-first-state window untested [tests/unit/arena/test_game_state.py]
- [x] [Review][Patch] Verify line's out-of-range shape (3 games, `games_back=3`) untested [tests/unit/arena/test_game_state.py]
- [x] [Review][Patch] Tool docstring still opens with "Read the latest MTG Arena game" [src/arena_server/server.py:38]
- [x] [Review][Patch] `game_not_in_log` described as "fewer games than `games_back` reaches" [src/arena_server/server.py, src/arena/reader.py, .claude/skills/magic-deckbuilding/SKILL.md]
- [x] [Review][Patch] Reconnect caveat absent at the split point [src/arena/tracker.py:GameHistory._start_game]
- [x] [Review][Defer] `resultList` assumed to list game-scope results in game order [src/arena/snapshot.py:_room_game_result] — deferred: unverified medium; settle with a real best-of-three `MatchCompleted` room reduced to shapes (both real logs are Bo1).
- [x] [Review][Defer] A connect inside a summarized batch merges two games, now also shifting `games_in_log` and `games_back` [src/arena/tracker.py:GameHistory.feed_gre] — deferred: pre-existing (2026-12-16 entry), unverified; settle with a log whose connect batch was summarized (10 of 10 real games log their connect).

**Patches applied 2026-12-18.** A superseded game (a later game has connected) that never logged its end now reads `in_progress` false with no result and a warning; `GameHistory.feed_gre` catches a bad message per message so the split at a connect survives; new tests for the connect-only window with `games_back=1`, the 3-games-3-back shape, the superseded game, the bad message, and `games_in_log` on `no_game`/`detailed_logs_disabled`/`error`; tool and reader docstrings and the skill row reworded; reconnect caveat at the split point; CHANGELOG qualified. Proofs, each fix planted back out:
- superseded check reverted to `return True, None, False`: `full suite (-m 'not integration'): 3849 collected, 1 failed, 0 errored, exit 1` — RED `tests/unit/arena/test_game_state.py::TestAnEarlierGame::test_an_earlier_game_whose_end_was_never_logged_is_over_with_no_result`
- per-message catch removed: `full suite (-m 'not integration'): 3849 collected, 1 failed, 0 errored, exit 1` — RED `tests/unit/arena/test_game_state.py::TestAnEarlierGame::test_a_bad_message_ahead_of_a_connect_still_starts_the_next_game`
- `GameHistory(keep=games_back)` in `scan_log`: `full suite (-m 'not integration'): 3849 collected, 1 failed, 0 errored, exit 1` — RED `tests/unit/arena/test_game_state.py::TestAnEarlierGame::test_the_game_before_the_latest_reads_while_a_new_game_has_only_connected`

**Rejected**
- plugin/ not regenerated — false: the review diff left plugin/ out; the commit carries it.
- Negative `games_back` clamped silently — low: `recent_events` has no schema bound either; the reader documents the clamp.
- Room announced after the connect untested — low: rooms route and pin by match id, so order does not matter.
- `GameHistory.game` returns `None` for an evicted game — low: one caller sizes `keep` from `games_back`; documented.
- `.env.example` omits `Player-prev.log` — low: outside the ticket; README covers `MTGA_LOG_PATH`.
- Plan housekeeping (duplicate matrix ids, status fields, anchors, frozen intent provenance) — low: process artefact.
- Summary line after the next connect lands on the wrong game — false: a summary replaces a batch in place, before the next connect.
- Latest game's room result can differ from before — false: a room completes after the match's last game, so its number is the count.
- Most tests use `src.arena.reader.read_game_state`, not MCP — low: the reader's established entry point; the tool is a pass-through tested once.
