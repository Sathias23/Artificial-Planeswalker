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
- Code review patches (2026-12-16): two tests added, a reconnect's full state resending an annotation id lists its event once, and a new game records an annotation id the last game used; the freed-id test names the id through `_BEAR_CAST_ANNOTATION`.
- Proof (dedupe check planted out): `full suite (-m 'not integration'): 3833 collected, 2 failed, 0 errored, exit 1` / `RED tests/unit/arena/test_game_state.py::TestEveryStateArenaSends::test_an_undo_resending_the_restored_states_events_lists_them_once` / `RED tests/unit/arena/test_game_state.py::TestEveryStateArenaSends::test_a_full_state_that_resends_an_annotation_lists_its_event_once`.
- Proof (`_reset` keeping `_recorded` planted in): `full suite (-m 'not integration'): 3833 collected, 1 failed, 0 errored, exit 1` / `RED tests/unit/arena/test_game_state.py::TestEveryStateArenaSends::test_a_new_game_records_an_annotation_id_the_last_game_used`.
- Workflow's own review step skipped by standing ruling (builds stop at review; Brad runs the review and raises the PR).
- Ticket: tighten ACs (split the decline into an open question), record findings in Notes. CHANGELOG Unreleased entry under Fixed. Rebuild `plugin/`.

## Verification

**Commands:**
- `uv run pytest tests/unit/arena` -- expected: all pass; on the baseline the undo-resend and reconnect-resend tests fail (and the freed-id and new-game tests fail with their guard planted out, proof lines above), while the fires-twice test passes there by design
- `uv run ruff check . && uv run ruff format --check . && uv run mypy src/ && uv run mypy src/ --platform win32 && uv run pytest` -- expected: clean
- `uv run python -m scripts.build_plugin` -- expected: `plugin/` rebuilt, drift committed

## Code Review

### 2026-12-16

**Code review complete.** 2 `decision-needed`, 6 `patch`, 1 `defer`, 9 rejected.

- [x] [Review][Decision] The build rewrote its own acceptance criteria — AC 1 became "each event reads once" and the declined-trigger line became the open question in AC 3; no human signed the change off. Options: approve and set `refined: true`; send back. Recommended: approve — the rewrite follows from the undo finding in Notes and Brad's "don't guess" brief. Resolved: Brad approved, `refined: true`.
- [x] [Review][Decision] The ticket still describes the decline and the disproven cause — title, Description, Reproduction step 4 and Cause Hypothesis still promise a "declined" line and blame queued states; once the ticket closes, the decline leaves the backlog. Options: (a) file a new backlog bug for the decline, blocked on a captured log, and retitle this one to the repeats; (b) keep this ticket open after merge until a decline is captured; (c) leave as is. Recommended: (a) — the repeats fix can close while the decline stays tracked. Resolved: Brad chose (a); backlog bug 11 filed, this ticket retitled.
- [x] [Review][Patch] No test that a second game reusing annotation ids still records them (`_reset` clearing `_recorded`) [tests/unit/arena/test_game_state.py]
- [x] [Review][Patch] No test of a non-undo full state (reconnect) resending an annotation id [tests/unit/arena/test_game_state.py]
- [x] [Review][Patch] Notes don't say the 0.8.0 Tidus and Grave Researcher doubles were not re-checked against the undo cause [_bmad-output/backlog/bug-reviews-repeat-some-events-and-a-declined-trigger-shows-no-outcome.md]
- [x] [Review][Patch] The freed-id test hard-codes annotation id 81 from `_you_cast_a_bear` [tests/unit/arena/test_game_state.py]
- [x] [Review][Patch] Verification says "new tests fail on the baseline", but the trigger-twice test passes there by design [this plan, Verification]
- [x] [Review][Patch] CHANGELOG entry says "annotation", tracker jargon a release-notes reader won't know [CHANGELOG.md]
- [x] [Review][Defer] A new game with no logged ConnectResp would keep `_recorded`, and restarting ids would drop that game's events [src/arena/tracker.py:161] — deferred: unverified, high if true; all 7 games in Player.log and Player-prev.log open with a ConnectResp and neither log has a summarized batch. Settle with a log where a new matchID or gameNumber appears without a ConnectResp before it.

**Rejected**

- An annotation marked recorded though it emitted nothing (false: a mana ability never becomes an object, and an undo's resend carries the same objects the first send did).
- Id-less annotations still double (low: never seen; a content-key fallback adds complexity).
- The skip is id-only and silent (low: a content compare or log line adds complexity for an unseen case).
- `_recorded` trim and the event filter must stay in step (false: consistent today, a missing id maps to 0 in both).
- Two distinct-id triggers in one state untested (low: the guard is per id).
- No resend test for a trigger or loyalty change (low: the guard ignores event kind).
