---
title: 'Arena reviews record each event once'
type: bugfix
ticket: '4'
created: '2026-12-16'
status: in-review
baseline_revision: '3df6ffa6feec605caff95fe8ab57ddcd2b5b3b56'
route: oneshot
route_source: auto
risk: medium
review: ''
review_source: ''
lenses_ran: []
review_loop_iteration: 0
context: []
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** `read_game_state` lists some events twice ("Fencing Ace resolved", Ajani Steadfast's resolve and "+4 loyalty", a Marwyn counter), which breaks a review's counts. Checked against the operator's real `Player-prev.log` (2026-12-15): the cause is an undo, not a queued state. An undo's full state (`update: GameStateUpdate_Undo`, gsid 188, `prevGameStateId` 186) re-sends every transient annotation of state 186 with the same ids and identical content, and the tracker records them a second time. None of the 25 queued states across both logs repeats an annotation id.

**Approach:** The tracker records each annotation's events once per game, keyed by annotation id; an annotation whose id it has already recorded adds nothing. An undo forgets the ids of the events it rolls back, so a later annotation reusing one still records. Legitimate repeats (two triggers, Isshin's doubling) carry distinct ids and are untouched.

The declined-trigger half stays open (Brad, 2026-12-16: don't guess): neither log holds a declined optional action. Findings go in the ticket's Notes.

</frozen-after-approval>

## Implementation Notes

Oneshot: one guard in `src/arena/tracker.py` (event recording only; bug 10's `snapshot.py` change is untouched) plus tests in `tests/unit/arena/test_game_state.py`, about 100 lines in all.

- `GameTracker` keeps `_recorded: dict[int, int]` (annotation id -> the game state it was read in), cleared in `_reset`, trimmed on an undo to the states at or before `prevGameStateId`, checked in `_apply_game_state` before `_record_events`. A first draft put `annotation_id` on `GameEvent`; the dict was simpler and leaves `GameEvent` untouched.
- Tests: an undo whose full state repeats the restored state's resolve and counter annotations lists each once; an event after the undo whose annotation id the rolled-back state used still records; a trigger firing twice (two states, two annotation ids) lists twice; the existing undo and queued tests stay green.
- Real log, after the fix: `Player-prev.log` game 2 goes from 89 events to 88, and its "resolved" at state 186 is no longer repeated at 188. The remaining back-to-back repeats in both logs are distinct annotations (real events).
- Proof (pytest harness, fix planted out): `full suite (-m 'not integration'): 3831 collected, 1 failed, 0 errored, exit 1` / `RED tests/unit/arena/test_game_state.py::TestEveryStateArenaSends::test_an_undo_resending_the_restored_states_events_lists_them_once`.
- Proof (rollback-forget planted out): `full suite (-m 'not integration'): 3831 collected, 1 failed, 0 errored, exit 1` / `RED tests/unit/arena/test_game_state.py::TestEveryStateArenaSends::test_an_annotation_id_freed_by_an_undo_is_recorded_when_reused`. `test_a_trigger_that_fires_twice_lists_twice` passes on both, guarding against over-deduplication.
- Gate: ruff check, ruff format --check, mypy (native and win32) clean; `uv run pytest` 3856 passed, 2 skipped.
- Workflow's own review step skipped by standing ruling (builds stop at review; Brad runs the review and raises the PR).
- Ticket: tighten ACs (split the decline into an open question), record findings in Notes. CHANGELOG Unreleased entry under Fixed. Rebuild `plugin/`.

## Verification

**Commands:**
- `uv run pytest tests/unit/arena` -- expected: all pass, new tests fail on the baseline
- `uv run ruff check . && uv run ruff format --check . && uv run mypy src/ && uv run mypy src/ --platform win32 && uv run pytest` -- expected: clean
- `uv run python -m scripts.build_plugin` -- expected: `plugin/` rebuilt, drift committed
