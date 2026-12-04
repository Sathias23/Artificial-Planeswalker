---
title: "A game Arena summarized at the end still reads as finished"
type: 'bugfix'
ticket: 5
created: '2026-12-04'
status: 'in-review'
baseline_revision: '61fe5c76717fcd6509236d6a0f3aae7e92cfa9ad'
route: 'full'
route_source: 'auto'
risk: 'medium'
review: 'quick'
review_source: 'pinned'
lenses_ran: ['quick']
review_loop_iteration: 0
context: []
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** When a game state is over Arena's 50-object or 50-annotation log limit, Arena writes a plain-text `[Message summarized ...]` block in place of that batch's JSON. If the game-over state is in that batch, `gameInfo` never says the game is over, so `read_game_state` reports a finished game as `in_progress: true` with no `result`, frozen at the last logged state (tool-issues #20). Earlier summaries in the same game drop their events without saying so.

**Approach:** When `gameInfo` does not say the game is over but the kept match room is `MatchGameRoomStateType_MatchCompleted` for this game's match, end the game with the last game-scope entry of `finalMatchResult.resultList`, worded exactly as a `gameInfo` result. Count the summary lines the log holds for the latest game, and add a warning when there are any. Add a second warning when the result came from the match room.

## Boundaries & Constraints

**Always:** keep `read_game_state` read-only and stateless; a misshapen room or summary costs only that field or warning, never the read; `gameInfo` stays the first source of the result, so a normally ended game reads exactly as today; fixtures stay synthetic; test through `read_game_state`; the tool docstring, magic-deckbuilding skill, `CHANGELOG.md` and `plugin/` follow the change.

**Never:** take a result from a room whose match id differs from the game's or is unknown; count a summary line seen before the latest game's connect message; try to rebuild the events or board a summary left out; touch event naming or `_describe` (entry 4 is changing them in parallel); commit or quote a real `Player.log`.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Summarized end (#20) | opening state, summary block, `IntermissionReq`, room `MatchCompleted` for `match-1`, game result winner 1, `ResultReason_Game` | `in_progress` false, `result` "you lost", no `pending_decision`, both warnings | none |
| Room says you won | the same with winner 2, reason concede | "you won (concede)" | none |
| Normal end | `gameInfo` GameOver (concede), then room `MatchCompleted` | as today: "you lost (concede)", `warnings` empty | none |
| Mid-game summary | opening state, summary block, a later diff, no room | `in_progress` true, summary warning only | none |
| Room for another match | room `MatchCompleted` for `match-0`, game `match-1` | `in_progress` true, no result | none |
| Summary from an earlier game | summary block, then a new game's connect and opening | no warning | none |
| Misshapen room | `finalMatchResult` null, `resultList` not a list, or no game-scope entry | `in_progress` true, no result; no "unexpected shape" log | treated as absent |

</frozen-after-approval>

## Code Map

- `src/arena/log_reader.py:scan_log` -- the summary is a non-JSON line starting `[Message summarized`, between a `GreToClientEvent` header and `::: GameStateMessage` / `:: GameObject Count = N` lines. Add an `elif` that calls the tracker; leave the GRE and room branches as they are.
- `src/arena/tracker.py:GameTracker` -- `room` already holds the latest `gameRoomInfo` and survives `_reset`. Add a summary counter that `_reset` clears (so a connect starts it at 0) and a `note_summarized()` method. Don't touch `_record_events` or `_event`.
- `src/arena/snapshot.py:_game_result` (line ~639) -- the result comes only from `gameInfo`. Factor the outcome wording (team, draw, reason) into one helper that reads one result dict, so the room path can't word a result differently. Match-id guard: compare `finalMatchResult.matchId` (or `gameRoomConfig.matchId`) with `game_info["matchID"]`; real rooms carry both, and both equal the game's. Use `_list` for every container.
- `src/arena/snapshot.py:build` (line ~690) -- warnings are appended after the card-database ones; add the two new warnings the same way. `_board(in_progress)` already suppresses the pending decision once the game is over.
- Real-room shape (operator's logs, keys only): `matchGameRoomStateChangedEvent.gameRoomInfo` = `{gameRoomConfig: {reservedPlayers, matchId}, stateType: "MatchGameRoomStateType_MatchCompleted", finalMatchResult: {matchId, matchCompletedReason, resultList: [{scope: "MatchScope_Game", result: "ResultType_WinLoss", winningTeamId, reason}, {scope: "MatchScope_Match", ...}]}}`.
- `tests/fixtures/arena.py:room_line` -- extend it with optional keyword arguments for `stateType` and a `finalMatchResult` (game and match entries), plus a `summary_lines(*counts)` builder in the client's text form. Existing callers keep working.
- `tests/unit/arena/test_game_state.py` -- `TestTheEndOfTheGame` (line ~897) has the conceded game and the `IntermissionReq` case; add the new class beside it.
- `src/arena_server/server.py` (docstring, `Returns`), `.claude/skills/magic-deckbuilding/SKILL.md` (the `read_game_state` bullets, ~line 360) -- say what the two warnings mean: name the gap, and ask the user rather than reconstruct it.

## Tasks & Acceptance

**Execution:**
- [x] `tests/fixtures/arena.py` -- room `MatchCompleted` and summary-block builders.
- [x] `tests/unit/arena/test_game_state.py` -- `TestASummarizedGame`, one test per Matrix row (both room results parametrized, misshapen rooms parametrized), written first and proven red on the baseline with the probe harness -- R9.
- [x] `src/arena/log_reader.py`, `src/arena/tracker.py` -- count summary lines for the latest game.
- [x] `src/arena/snapshot.py` -- room fallback result through the shared wording helper; the two warnings -- R9.
- [x] `src/arena_server/server.py`, magic-deckbuilding `SKILL.md`, `CHANGELOG.md` (Unreleased, Fixed) -- describe the warnings and the room result.
- [x] `plugin/` -- `uv run python -m scripts.build_plugin`.

**Acceptance Criteria:**
- Given the baseline `src/` with the new tests planted, when the probe harness expects the bug tests red, then each one fails for the reported reason, and the normal-end, other-match, earlier-game and misshapen-room guards pass on both trees.
- Given the operator's `Player-prev.log` (latest game = #20's), when it is read on the baseline and on this branch, then the branch reads `in_progress` false, "you lost", and both warnings where the baseline read `in_progress` true with no result, and the board and event list are unchanged. Given `Player.log`, the branch keeps "you lost (concede)" and gains only the summary warning, if its latest game holds a summary.

## Implementation Notes

- The summary block's text form was read from the operator's `Player-prev.log` (keys and the
  client's fixed text only): the `GreToClientEvent` header, the `[Message summarized because one or
  more GameStateMessages exceeded the 50 GameObject or 50 Annotation limit.]` line, then
  `::: GameStateMessage` / `:: GameObject Count = N` / `:: Annotation Count = N` per state and
  `::: IntermissionReq` for the batch's other messages. `a.summary_lines(*counts, requests=())`
  writes that form; `a.match_result(match_id, winner, reason)` builds a `finalMatchResult` with a
  game and a match entry; `a.room_line` gained `state_type` and `final_match_result` (written as
  given, `None` included) and accepts `match_id=None` to leave the id out.
- Match-id guard: every `matchId` the room carries (`finalMatchResult`, `gameRoomConfig`) must equal
  the game's `matchID`, and at least one must be present; an unknown game id also refuses the room.
  The "unknown" half of the Never rule is covered by two extra parametrized cases (room without an
  id, game without an id) beside the matrix's other-match row.
- Misshapen rooms parametrized as: `finalMatchResult` null, a string, `resultList` null, a dict,
  a list of non-objects, and only a match-scope entry.
- The summary warning pluralizes ("1 batch" / "3 batches") rather than printing "batch(es)".
- Probe harness on baseline `src/` with the new tests planted (no unmet-expectation complaints;
  the harness exit status itself was not captured):
  `full suite (-m 'not integration'): 3823 collected, 3 failed, 0 errored, exit 1` with RED
  `TestASummarizedGame::test_the_match_rooms_result_ends_the_game[1-Game-you lost]`,
  `[2-Concede-you won (concede)]` and `test_a_summary_mid_game_warns_that_events_are_missing`;
  the normal-end, other-match, earlier-game and misshapen-room guards passed on baseline and pass
  on the branch.
- Re-run to capture the exit status, from a throwaway worktree at `baseline_revision` with only
  `tests/fixtures/arena.py` and `tests/unit/arena/test_game_state.py` copied in (`src/` untouched;
  worktree removed after), `uv run python -m scripts.probe_harness --expect-red ...` (the three
  node ids above), harness exit 0:
  ```
  full suite (-m 'not integration'): 3823 collected, 3 failed, 0 errored, exit 1
    RED    tests/unit/arena/test_game_state.py::TestASummarizedGame::test_the_match_rooms_result_ends_the_game[1-Game-you lost]
    RED    tests/unit/arena/test_game_state.py::TestASummarizedGame::test_the_match_rooms_result_ends_the_game[2-Concede-you won (concede)]
    RED    tests/unit/arena/test_game_state.py::TestASummarizedGame::test_a_summary_mid_game_warns_that_events_are_missing
  ```
- Fixed tree, gate re-run by the orchestrating session: `ruff check`, `ruff format --check`,
  `mypy src/`, `mypy src/ --platform win32` clean; `uv run pytest` 3848 passed, 2 skipped;
  `build_plugin` re-run changes nothing beyond the five mirrored files (manifests: line-ending
  stat dirt only, `git diff --ignore-cr-at-eol` empty).
- Real logs (read in scratch, nothing committed or quoted): `Player-prev.log` baseline
  `in_progress` true, no result; branch `in_progress` false, "you lost", both warnings ("3
  batches"); `you`, `opponent`, `stack`, `recent_events` (43) identical. `Player.log` keeps "you lost
  (concede)" and gains only the summary warning ("1 batch"; its one summary line follows the latest
  connect); every other field identical.
- `build_plugin` left content changes only in the four mirrored arena/server files and the skill;
  git also lists the four plugin manifests as modified with no content diff (rewritten, same bytes
  after normalization).

## Plan Change Log

## Review Triage Log

**Pass 1 (2026-12-04, lens: quick).** Verdicts: high 0, medium 0, low 2, false 0, maybe-false 0. Routes: patch 0, rejected 2, no loopback.

| # | Finding | Verdict | Route | Evidence |
|---|---------|---------|-------|----------|
| 1 | A non-final game of a best-of-three whose end Arena summarized still reads in progress until the next game connects: the room is not `MatchCompleted` yet | low | rejected | Real, and identical to the baseline: the change does not make it worse. The Intent's Approach scopes the fallback to a completed room, and neither local log holds a between-games room shape to read a result from (only best-of-one Brawl games). Fixing it needs a room shape nobody has seen, and the window lasts only until the next game connects (sideboarding). Raised with Brad in the hand-off. |
| 2 | Once the next match's room is logged and before its game connects, the completed room is overwritten and the summarized game reads in progress again | low | rejected | Real: `feed_room` keeps only the latest room, and the match-id guard then correctly refuses it. The window runs from the next match being found to its connect message, seconds in practice; `event` already behaves this way. The fix needs extra tracker state (keeping completed rooms by match), more than a direct correction, for a window a user rarely reads in. |

## Design Notes

The two warnings are separate because each is true on its own. A summary mid-game loses events and can leave the board stale even when the game ends normally. A result from the room means the final state is missing even if no summary line is found (a log cut short). In #20 both apply. Proposed wording:

- "Arena summarized N batch(es) of this game's messages instead of logging them, so the events they held are missing from recent_events and the board may be out of date."
- "Arena never logged this game's final state, so the result comes from its match summary and the board shows the last state it did log."

The room is used only when it names this game's match and has completed, because a wrong "finished" would end a live game in the agent's eyes. The last game-scope result is the latest game's: in a best-of-three, the room completes only after the final game.

## Verification

**Commands:**
- `uv run pytest tests/unit/arena -q` -- expected: pass
- `uv run python -m scripts.probe_harness --expect-red <the bug tests>` on baseline `src/` -- expected: harness exit 0
- `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src/`, `uv run mypy src/ --platform win32`, `uv run pytest` -- expected: all pass
- `uv run python -m scripts.build_plugin` then `git status --short plugin/` -- expected: only the mirrored arena files, the server and the skill
