---
title: "Events carry the right turn and the right name"
type: 'bugfix'
ticket: 2
created: '2026-12-04'
status: 'built'
baseline_revision: 'aa1b0ccb7359cf0559567cd63812307f7e5d2b18'
route: 'full'
route_source: 'auto'
risk: 'low'
review: 'quick'
review_source: 'pinned'
lenses_ran: ['quick']
review_loop_iteration: 0
context:
  - _bmad-output/initiative-artificial-planeswalker/tickets/epic-arena-review-accuracy/arena-review-evidence.md
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The tracker applies a message's `turnInfo` before reading its annotations, so an event Arena lists before `NewTurnStarted` in the same message (a cleanup-step discard) is labelled with the next turn and reads before "turn begins" (#11/#16 turn labels). A zone transfer takes its name from the post-move instance id only; when that new object is not visible (a sacrificed token, a token that died from damage, a graveyard card returned to the opponent's hand) the event reads "a card" (#16).

**Approach:** Within one message, events recorded before its `NewTurnStarted` annotation carry the turn that was ending; the turn event and everything after it carry the new turn. Before recording a message's events, read its `ObjectIdChanged` annotations (`orig_id` → `new_id`); when a moved object's new id has no visible `grpId`, name the move (and its seat) from the original object.

## Boundaries & Constraints

**Always:** `src/arena/` stays framework-free; fixtures stay synthetic in `tests/fixtures/arena.py`; behaviour is tested through `read_game_state`; the fix lives in the tracker, so the snapshot's wording is unchanged.

**Never:** name a move from an original object that was itself hidden (a library card drawn stays "a card"); carry `ObjectIdChanged` mappings across messages; change the turn of events in a message with no `NewTurnStarted`; change the event list's order, `recent_events`, `earlier_events`, or entry 1's undo rollback; commit or quote a real `Player.log`.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Cleanup discard | one message: `turnInfo` turn 6, then `ObjectIdChanged` 202→420, `Discard` of 420 hand→graveyard, `NewTurnStarted`, a draw | "T5 you discarded Grizzly Bears", "T6 turn begins (opponent)", "T6 opponent drew a card" | none |
| Sacrificed token | `ObjectIdChanged` token→new id, `Sacrifice` of the new id, no object for it, both ids deleted | "T5 opponent sacrificed Bear" | none |
| Token dies from damage | the same with `SBA_Damage` | "T5 Bear died from damage" | none |
| Return to hidden hand | `ObjectIdChanged` 320→new id, `Return` graveyard→opponent's hand, no object | "T5 Giant Growth moved graveyard -> hand (Return)" | none |
| Hidden stays hidden | opponent draws: `ObjectIdChanged` from a library id with no object | "T5 opponent drew a card" | none |
| No turn info before | a `NewTurnStarted` in the first state the tracker sees | events take the message's own turn | none |

</frozen-after-approval>

## Code Map

- `src/arena/tracker.py:_apply_game_state` -- applies `turnInfo` (line ~211) before the annotation loop (~240); capture the ending `turnNumber` first. Deletions already run after the annotation loop, so the original object of an `ObjectIdChanged` is still in `self.objects` when the move is read (confirmed on both local logs).
- `src/arena/tracker.py:_event` -- every event's single builder (entry 1); gains the turn to record. Keep it the only builder.
- `src/arena/tracker.py:_record_events` -- the `ZoneTransfer` branch takes `seat` and `grp_id` from `self.objects[instance_id]`; give it the message's rename map. Reuse `annotation_details`, `_grp_id`, `_ints`, `_dicts`.
- `src/arena/snapshot.py:_describe` / `_ZONE_VERBS` -- unchanged; `Sacrifice`, `SBA_Damage` and the generic "moved" template already render a named card.
- `tests/fixtures/arena.py` -- `annotation(...)` already writes `orig_id`/`new_id` as `valueInt32`; `TOKEN` (grp 106, "Bear") exists. No fixture change expected.
- `tests/unit/arena/test_game_state.py` -- `TestRecentEvents._a_turn_of_play` already pins "NTS then draw = new turn"; add the new class beside `TestEveryStateArenaSends`.
- Real-log shapes (local logs, counts only): `ObjectIdChanged` has one affected id, no affector, details `orig_id`/`new_id`; invisible-new-id transfers with a visible original: `Sacrifice` and `SBA_Damage` of tokens, `Return` graveyard→hand, `Put` exile/library→hand/library; no chained renames. Cleanup `Discard`s (with their `ObjectIdChanged`) precede `NewTurnStarted`.
- `CHANGELOG.md` (Unreleased, Fixed) -- two entries. The magic-deckbuilding skill and the tool docstring describe neither turn labels nor event names: unchanged.

## Tasks & Acceptance

**Execution:**
- [x] `tests/unit/arena/test_game_state.py` -- `TestEventsCarryTheRightTurnAndName`: one test per Matrix row (the three named moves may be one parametrized test), written first and proven red on the baseline with the probe harness -- R4, R5.
- [x] `src/arena/tracker.py` -- ending-turn label for events before `NewTurnStarted`; per-message rename map naming an invisible moved object from its visible original -- R4, R5.
- [x] `CHANGELOG.md` -- Unreleased/Fixed: cleanup discard in its own turn; sacrificed or dead tokens and returned cards are named.
- [x] `plugin/` -- `uv run python -m scripts.build_plugin`.

**Acceptance Criteria:**
- Given the baseline `src/` with the new tests planted, when the probe harness runs expecting the bug tests red, then each is red for the reported reason; the hidden-stays-hidden and no-prior-turn guards pass on both trees.
- Given the operator's two local logs, when each latest game is read on the baseline and on this branch, then the branch shows no zone event before "turn begins" labelled with that new turn, fewer "a card" moves, and the board and event count unchanged.

## Implementation Notes

- Baseline proof (tests planted, `src/` untouched), `uv run python -m scripts.probe_harness --expect-red ...` (four node substrings), harness exit 0:
  ```
  full suite (-m 'not integration'): 3808 collected, 4 failed, 0 errored, exit 1
    RED    tests/unit/arena/test_game_state.py::TestEventsCarryTheRightTurnAndName::test_a_cleanup_discard_is_labelled_with_the_turn_it_ended
    RED    tests/unit/arena/test_game_state.py::TestEventsCarryTheRightTurnAndName::test_a_move_to_an_unseen_object_is_named_from_the_original[sacrificed-token]
    RED    tests/unit/arena/test_game_state.py::TestEventsCarryTheRightTurnAndName::test_a_move_to_an_unseen_object_is_named_from_the_original[token-dies-from-damage]
    RED    tests/unit/arena/test_game_state.py::TestEventsCarryTheRightTurnAndName::test_a_move_to_an_unseen_object_is_named_from_the_original[return-to-hidden-hand]
  ```
  The baseline assertions failed for the reported reasons: the discard read "T6 you discarded Grizzly Bears"; the three moves read "opponent sacrificed a card", "a card died from damage", "a card moved graveyard -> hand (Return)". `test_a_turn_start_in_the_first_state_seen_takes_that_states_turn` and `test_a_card_hidden_before_the_move_stays_hidden` pass on both trees, as guards.
- Fixed tree: `uv run pytest` (integration included) 3833 passed, 2 skipped; `ruff check`, `ruff format --check`, `mypy src/`, `mypy src/ --platform win32` clean.
- `_event(turn, kind, ...)` stays the only event builder; `_apply_game_state` picks the turn per annotation and passes it with the message's rename map (`_renames`) into `_record_events`. The rename fallback applies only when the new id has no visible `grpId` and the original does; seat then comes from the original object, then the zone-owner fallback.
- Real-log check (operator's machine, counts only; scripts and frozen log copies in the session scratchpad, nothing committed). Both logs had rotated since the evidence file: each now ends in a game with neither shape, so the latest-game read (the AC's literal form) is identical on baseline and branch (`Player-prev.log` 43 events, `Player.log` 141, same "a card" count, same board hash). Replaying every game in each log at the tracker level instead:
  - `Player-prev.log` (4 games, 712 events both trees): events before a turn start in the same message labelled with the new turn 6 -> 0 (all six are `Discard`s); unnamed zone events 54 -> 42. The twelve newly named: `Sacrifice` battlefield->graveyard 4, `SBA_Damage` battlefield->graveyard 2, `Put` exile->hand 2, library->hand 2, exile->library 2 -- the shapes the Code Map lists. Event count, per-kind counts, order and categories identical.
  - `Player.log` (1 game, 141 events): no shape present; identical on both trees.
- `plugin/`: only `plugin/server/src/arena/tracker.py` changed in content; the four plugin JSON files show line-ending stat dirt only, which staging clears.
- Review patch (triage row 3): `test_a_move_to_an_unseen_object_is_named_from_the_original` gains a `controller` parameter and a `stolen-token-sacrificed` case (the opponent's token controlled by you, sacrificed into their graveyard: "T5 you sacrificed Bear"), pinning that the seat follows the original object. Re-verified after the patch: `uv run pytest` 3834 passed, 2 skipped; ruff, format and both mypy passes clean; `build_plugin` unchanged.

## Plan Change Log

## Review Triage Log

**Pass 1 (2026-12-04, lens: quick).** Verdicts: high 0, medium 0, low 4, false 2, maybe-false 0. Routes: patch 1, rejected 5, no loopback.

| # | Finding | Verdict | Route | Evidence |
|---|---------|---------|-------|----------|
| 1 | AC 2 (each log's latest game shows fewer "a card" moves) not met in its literal form; the whole-log replay replaced it unrecorded | low | rejected | Real: both logs rotated, so neither latest game holds either shape (Implementation Notes). The only fix edits this plan; the AC sits outside the frozen block, and the replay evidence is already recorded above. Raised with Brad in the hand-off. |
| 2 | `test_a_card_hidden_before_the_move_stays_hidden` cannot fail if the fallback guard is removed | false | rejected | No hidden card can be named on any path: a hidden original has no visible `grpId`, so `_grp_id` returns `None` with or without the guard. The test pins the user-visible property the rule protects. |
| 3 | The event's seat now follows the original object, and no test tells that apart from the destination owner; a stolen nontoken creature sacrificed still reads "opponent sacrificed" | low | patch | Real: in every parametrized case the original's controller equals the destination owner. A stolen token sacrificed now reads "you sacrificed", which is right (the sacrificer controls it), and nothing pins that. Patch: a case with the token controlled by seat 2 and owned by seat 1. The nontoken reading predates this change, is rare, and needs new branching to fix: rejected. |
| 4 | The Return case also applies the token state, so token 330 sits on the board | low | rejected | Real, but only `recent_events` is asserted and nothing reads 330 in that case; no user or developer impact. |
| 5 | The `ObjectIdChanged` 202→420 line in the cleanup-discard test is inert | false | rejected | It mirrors the real message shape (an `ObjectIdChanged` precedes every logged cleanup `Discard`), as the frozen Matrix row requires; the test exists for the turn rule. |
| 6 | Renames are followed one step only (A→B→C in one message stays unnamed) | low | rejected | Real in principle; neither local log holds a chained rename (Code Map). The fix adds a loop with a cycle guard for a shape never seen. |

## Design Notes

The turn rule is positional within one message: until the `NewTurnStarted` annotation is read, events take the turn number held before this message's `turnInfo` (falling back to the new one when none was held); from it on, the new one. A message without `NewTurnStarted` is untouched, so a turn change Arena reports some other way keeps today's label.

The rename fallback applies only when the new id's `grpId` is not visible, and only from an original object the tracker holds with a visible `grpId`: what this player's client already showed it. Seat follows the same object (the token's controller), then the existing zone-owner fallback.

## Verification

**Commands:**
- `uv run pytest tests/unit/arena -q` -- expected: pass
- `uv run python -m scripts.probe_harness --expect-red <the bug tests>` on baseline `src/` -- expected: harness exit 0
- `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src/`, `uv run mypy src/ --platform win32`, `uv run pytest` -- expected: all pass
- `uv run python -m scripts.build_plugin` then `git status --short plugin/` -- expected: only the mirrored `src/arena/tracker.py`
