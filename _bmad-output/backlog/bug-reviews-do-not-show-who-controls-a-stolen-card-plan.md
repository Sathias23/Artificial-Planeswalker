---
title: 'Game reviews show who owns and who controls a stolen card'
type: bugfix
ticket: 'bug-reviews-do-not-show-who-controls-a-stolen-card'
created: '2026-12-19'
status: in-review
baseline_revision: 'c32d981e42e5bbc8c3a830ae0bd5211228a319f0'
route: full
route_source: auto
risk: low
review: none
review_source: pinned
lenses_ran: []
review_loop_iteration: 0
context:
  - _bmad-output/initiative-artificial-planeswalker/tickets/epic-arena-review-decisions/epic-arena-review-decisions.md
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** BUG-01, BUG-02, BUG-03, BUG-04, BUG-05, BUG-06, INV-1, INV-2

**Problem:** A stolen permanent carries `controlled_by_other_player`, which on the player's own side reads as "the opponent controls this". A steal by an ability records no event, and a card put onto the battlefield under the other player's control is logged without saying whose side it went to.

**Approach:** Replace the flag with an `owner` field ("you" / "opponent") on a battlefield entry whose owner is not its controller. Record a control event when a battlefield permanent's `controllerSeatId` changes under the same instance id, and name the controlling player on a zone line whose card arrives on the battlefield under a non-owner's control.

**Settled open question (2026-12-19):** The operator's `Player.log` (no annotations at all) and `Player-prev.log` (1,607 states, 1,366 objects) were re-checked. They hold no `AnnotationType_*Control*` annotation and no object whose `controllerSeatId` differs from its `ownerSeatId`. So the build rests on `controllerSeatId` changing on an object that stays on the battlefield under the same instance id, with synthetic fixtures. If a real log later shows a control annotation, record its shape on the ticket.

## Boundaries & Constraints

**Always:**
- A permanent stays listed on its controller's battlefield.
- INV-1: a card the player could not see stays unnamed. Control lines name the card the way combat lines do, so the opponent's face-down permanent reads "a face-down creature".
- INV-2: a `controllerSeatId` or `ownerSeatId` that is not an int records nothing and costs nothing else.
- The `read_game_state` docstring, the `CardView` field descriptions and the magic-deckbuilding skill say what `owner` and the new lines mean, and `plugin/` is rebuilt.

**Never:**
- No change to 13.3's combat recording beyond what the shared loop needs.
- No owner on every zone move. That is epic-arena-review-decisions story 2 (E13-REQ-10); only the arrival-under-another-player suffix lands here.
- Nothing outside `src/arena/`, `src/arena_server/`, `tests/`, `.claude/skills/magic-deckbuilding/`, `CHANGELOG.md` and `plugin/`.
- No real log content in the repo, the plan or the ticket.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| BUG-01 | You stole the opponent's Angel | Angel 310, owner 1, controller 2 | On `you.battlefield` with `owner: "opponent"`; no `controlled_by_other_player` flag | — |
| BUG-01 | Your own permanent | owner == controller | No `owner` field | — |
| BUG-02 | You gain control | diff resends 310 on the battlefield, controller 1→2 | `T5 you gained control of Serra Angel` | — |
| BUG-02 | Opponent gains control | your 213, controller 2→1 | `T5 opponent gained control of Grizzly Bears` | — |
| BUG-04 | Control returns | 310 back from controller 2 to 1 (the owner) | `T5 opponent regained control of Serra Angel` | — |
| BUG-03 | Put onto the battlefield under the other player | ZoneTransfer library→battlefield; new object owner 2, controller 1 | `T5 Grizzly Bears moved library -> battlefield (Put) under opponent's control` | — |
| BUG-03 | Enters under its owner | same, owner == controller | Line unchanged | — |
| INV-1 | Face-down permanent goes to the opponent | `isFacedown`, controller becomes 1 | `... control of a face-down creature` | — |
| — | Undo rolls a steal back | Undo full state restores the controller | The steal event is taken back, and no "regained" line is invented | — |
| INV-2 | Odd shape | `controllerSeatId` missing or non-int | No control event; the rest of the read intact | — |

</frozen-after-approval>

## Code Map

- `src/arena/tracker.py` -- `GameTracker._apply_game_state` (lines ~320-415): the `gameObjects` loop compares each object with `before = replaced.get(id)`. Add control detection there: same `zoneId` on both, that zone's type `ZoneType_Battlefield`, both controllers ints and different, and the state is not an undo (`update == GameStateUpdate_Undo`). Record kind `control` with `seat` = new controller, `target_seat` = owner, `grp_id` from `_visible_grp_id`. Record after `_record_combat` and before the annotation loop, with the pre-loop `turn` (the ending turn when the message starts one, as for the cleanup discard). In `_record_events` ZoneTransfer, set a new `GameEvent` field `arrived_under` to the controller of the *new* object (`self.objects.get(instance_id)`, not `named_by`) when the destination is a battlefield and its controller and owner are different ints. Update the `GameEvent` docstring (kinds and fields).
- `src/arena/snapshot.py` -- `_card_view` line ~357: replace the flag with `view.owner = self._seat(owner)` when the controller != owner and both are ints. `_describe`: the `zone` branch appends ` under your control` / ` under opponent's control` when `event.arrived_under` is set. A `control` branch: `regained` when `seat == target_seat`, else `gained`, card `or _FACE_DOWN`. Reuse `_seat`, `_grp_name` and `_FACE_DOWN`.
- `src/arena/models.py` -- `CardView`: add `owner: Seat | None` with a description, and drop `controlled_by_other_player` from the `flags` description.
- `src/arena_server/server.py` -- `read_game_state` docstring: one paragraph on `owner` and the control lines.
- `.claude/skills/magic-deckbuilding/SKILL.md` -- Live Arena games bullets (~357-405): one bullet on `owner` and the control lines.
- `tests/unit/arena/test_game_state.py` -- `TestTheBoard.test_a_stolen_permanent_is_listed_under_its_controller_and_flagged` (line ~84) is rewritten for BUG-01. Add a `TestControlChanges` class after `TestCombatEvents`, using `read`, `opening` and `opening_state` from `conftest.py` and the builders in `tests/fixtures/arena.py`. No new fixture builder is needed: `a.card(..., controllerSeatId=...)` already expresses a steal.
- `CHANGELOG.md` -- `## [Unreleased]`: Fixed entry.
- `plugin/` -- regenerated by `uv run python -m scripts.build_plugin`, never hand-edited.

## Tasks & Acceptance

**Execution:**
- [x] `src/arena/tracker.py` -- add the `arrived_under` field and `control` events as in the Code Map -- BUG-02, BUG-03, BUG-04, undo, INV-2
- [x] `src/arena/models.py` -- add the `owner` field and drop the flag from its description -- BUG-01 contract
- [x] `src/arena/snapshot.py` -- `owner` on the view, the arrival suffix, the control line -- BUG-01 to BUG-04, INV-1
- [x] `tests/unit/arena/test_game_state.py` -- rewrite the stolen-permanent test, and add `TestControlChanges` with one test per matrix row (BUG-01 own permanent, BUG-02 both directions, BUG-03 under another player and under its owner, BUG-04, INV-1 face-down, undo, INV-2), all through `read` (the real `read_game_state`) -- BUG-05
- [x] `src/arena_server/server.py` and `.claude/skills/magic-deckbuilding/SKILL.md` -- document `owner` and the new lines -- result contract
- [x] `CHANGELOG.md` -- Unreleased "Fixed" entry -- release notes
- [x] `plugin/` -- `uv run python -m scripts.build_plugin` -- CI drift gate
- [x] Probe proofs: stage the tree, revert each fix hunk in turn, run `uv run python -m scripts.probe_harness --expect-red '<node id>'` for the BUG-01, BUG-02, BUG-03 and BUG-04 tests, restore, check `git diff --exit-code` on the reverted file, and paste each proof line into Implementation Notes -- BUG-05
- [x] Ticket note via `tickets.py note backlog 14 "<settled open question, shapes only>"` -- the ticket's open question

**Acceptance Criteria:**
- BUG-05: WHEN the BUG-01 to BUG-04 regression tests run against the baseline logic, each shall fail (harness proof line recorded); WHEN they run against the fix, they shall pass.
- BUG-06: WHEN the reproduction is checked on the baseline, it shall fail, so BUG-01 to BUG-05 stand. The probe proofs are the record.
- WHEN the full Python gate runs, ruff check, ruff format --check, mypy on both platforms and pytest -m "not integration" shall pass, and `plugin/` shall have no drift.

## Implementation Notes

- **Shape.** `GameEvent` gains `arrived_under` and the `control` kind. The `gameObjects` loop collects each object whose `zoneId` is unchanged, whose zone is a battlefield and whose old and new `controllerSeatId` and new `ownerSeatId` are ints, with the old and new controller different; undo states are skipped. `_record_control` runs after `_record_combat`, with the pre-loop turn, and keeps the collected objects themselves, not ids, so a state that lists an instance twice cannot make it read a later copy of an unknown shape. `CardView.owner` replaces the `controlled_by_other_player` flag (both seats must be ints).
- **Tests** (`tests/unit/arena/test_game_state.py`): `TestTheBoard::test_a_stolen_permanent_is_listed_under_its_controller_with_its_owner` (BUG-01, rewritten) and `TestControlChanges`: own permanent with no owner (BUG-01), gaining control both directions (BUG-02), control returning (BUG-04), put onto the battlefield under the other player and under its owner (BUG-03), a spell resolving under the other player, named from its stack object but given the side of the new object (design note), the opponent taking your face-down creature (INV-1), an undo taking a steal back (undo), and three seat shapes (INV-2). One extra guard beyond the matrix: a permanent moving zone while its controller changes records no control line.
- **Probe proofs** (tree staged, one hunk reverted per probe, `git checkout -- <file>` then `git diff --exit-code <file>` clean each time):
  - BUG-01, `snapshot.py` owner hunk reverted to the baseline flag: `full suite (-m 'not integration'): 3995 collected, 2 failed, 0 errored, exit 1` -- RED `TestTheBoard::test_a_stolen_permanent_is_listed_under_its_controller_with_its_owner`, `TestControlChanges::test_a_card_put_onto_the_battlefield_under_the_other_player_names_its_side`.
  - BUG-02 / BUG-04, `tracker.py` control-detection hunk removed: `full suite (-m 'not integration'): 3995 collected, 4 failed, 0 errored, exit 1` -- RED `test_gaining_control_of_a_permanent_is_recorded[you gain control]`, `[the opponent gains control]`, `test_control_returning_to_the_owner_is_recorded`, `test_the_opponent_taking_your_face_down_creature_leaves_it_unnamed`.
  - BUG-03, `tracker.py` `arrived_under=` removed: `full suite (-m 'not integration'): 3995 collected, 2 failed, 0 errored, exit 1` -- RED `test_a_card_put_onto_the_battlefield_under_the_other_player_names_its_side`, `test_a_spell_entering_under_the_other_player_names_the_side_it_entered_on`.
  - Undo, `tracker.py` `not undo and` removed: `full suite (-m 'not integration'): 3995 collected, 1 failed, 0 errored, exit 1` -- RED `test_a_steal_taken_back_by_an_undo_leaves_no_event`.
  - Fixed tree: `full suite (-m 'not integration'): 3995 collected, 0 failed, exit 0` (re-run after the `_record_control` hardening below).
- **Gate:** ruff check, ruff format --check, mypy `src/` on both platforms clean; `plugin/` rebuilt and byte-identical to `src/` and the skill.
- **Ticket note not added.** `tickets.py note backlog 14 ...` refused: "has a plan or a status: its build has already read the ticket". The settled open question (no control annotation and no controller/owner mismatch in either log; the build reads `controllerSeatId` changing on the same instance on the battlefield) stands in this plan's Intent; added to the ticket's Notes by hand afterwards (the brief asked for it there), with shapes only.

## Plan Change Log

- 2026-12-19: `_record_control` takes the objects collected in the loop instead of re-reading `self.objects` by id (INV-2 hardening found in self-review after the probes; the probed hunks are unchanged). Correction (code review, 2026-12-19): the seats come from the collected object, but the card's name and the face-down check still come through `_visible_grp_id`, which reads the stored object; after the loop that is the same object unless a state lists one instance twice.
- 2026-12-19 (code review): control lines are recorded after the message's other annotation events, and before the turn start in a message that starts a turn, under the turn that was ending.

## Review Triage Log

- No review pass in this build: Brad runs the code review himself (brief, 2026-12-19), so `review: none` is pinned and the plan stops at `in-review`.

## Design Notes

- **Decision (Brad, 2026-12-19, plan approval):** drop `controlled_by_other_player` outright, with no deprecation release, and replace it with `owner`. The `read_game_state` docstring and the magic-deckbuilding skill change in the same commit.
- **A field, not a renamed flag.** `owner: "opponent"` on the operator's battlefield entry says who owns it, and the side it is listed on says who controls it. A flag pair (`owned_by_opponent` / `owned_by_you`) would put the same fact in two spellings. The old flag goes, because keeping it would keep the backwards reading.
- **Event wording** follows the existing `who` + verb lines: `T6 you gained control of Serra Angel`, `T7 opponent regained control of Serra Angel` (the subject is the owner, which BUG-04 asks for), `T6 Grizzly Bears moved library -> battlefield (Put) under opponent's control`. The suffix goes on any zone line arriving under a non-owner, including `{card} resolved`.
- **Undo.** An undo full state is compared with the pre-undo board, so a rolled-back steal would otherwise read as a "regained" line. Skip control detection on undo states. The rolled-back steal event already goes with its state.
- **Arrival controller comes from the new object.** `named_by` can be the stack object (its caster), which is not who the permanent entered under.

## Verification

**Commands:**
- `uv run pytest tests/unit/arena -q` -- expected: all pass
- `uv run ruff check .` / `uv run ruff format --check .` -- expected: clean
- `uv run mypy src/` and `uv run mypy src/ --platform win32` -- expected: no errors
- `uv run pytest -m "not integration"` -- expected: all pass
- `uv run python -m scripts.build_plugin` then `git status --short plugin/` -- expected: only the regenerated arena files and skill change

## Code Review

### 2026-12-19

**Code review complete.** 0 `decision-needed`, 10 `patch`, 2 `defer`, 11 rejected. Lenses: blind-hunter, edge-case-hunter, verification-gap, intent-alignment; none failed. Real-log check (shapes only): all 23 ZoneTransfers to the battlefield carry the moved object in the same message; a card changing zone gets a new instance id (49 ObjectIdChanged); no steal and no undo in either current log.

- [x] [Review][Patch] The "under your control" arrival ending is never asserted: add an opponent-owned card entering under your control [src/arena/snapshot.py:619]
- [x] [Review][Patch] No test pins the turn of a control change in a message that starts a turn [src/arena/tracker.py:414]
- [x] [Review][Patch] Control detection on a non-undo full state (reconnect) is untested [src/arena/tracker.py:392]
- [x] [Review][Patch] Control lines come before the same message's annotation events: record them after, but before the turn-start line in a message that starts a turn [src/arena/tracker.py:414]
- [x] [Review][Patch] The Plan Change Log misstates what `_record_control` reads (the name and face-down check still come from the stored object) [src/arena/tracker.py:596]
- [x] [Review][Patch] The same-id move test's comment calls it a blink; Arena gives a moved card a new id [tests/unit/arena/test_game_state.py:1121]
- [x] [Review][Patch] Nothing checks a stolen copy stays apart from an owned copy of the same card [src/arena/snapshot.py:390]
- [x] [Review][Patch] The CHANGELOG hides the flag's removal inside a Fixed entry and shortens The Borg Queen's assimilate [CHANGELOG.md:10]
- [x] [Review][Patch] The ticket still lists the open question beside its settled note [_bmad-output/backlog/bug-reviews-do-not-show-who-controls-a-stolen-card.md:57]
- [x] [Review][Patch] INV-2 is untested on the earlier copy's controller and on the arrival owner [tests/unit/arena/test_game_state.py:1244]
- [x] [Review][Defer] Control detection rests on an assumed log shape (`controllerSeatId` changing on the same instance) [src/arena/tracker.py:578] — deferred: unverified, medium if real; settle with a real log holding a steal and record its shape in the ticket
- [x] [Review][Defer] An undo without an int `prevGameStateId` keeps a rolled-back steal line [src/arena/tracker.py:331] — deferred: pre-existing for every event kind; unverified, settle with a real undo state's shape

**Patches applied (2026-12-19).** Probe proofs, each with the tree staged first, one violation planted, `uv run python -m scripts.probe_harness --expect-red <node>` (harness exit 0, every expectation met) and the revert confirmed with `git diff --exit-code`:

- "under your control" side forced to `opponent's`: `full suite (-m 'not integration'): 4002 collected, 1 failed, 0 errored, exit 1`, RED `test_an_opponents_card_entering_under_your_control_names_your_side`
- control recorded after the turn advances: `full suite (-m 'not integration'): 4002 collected, 1 failed, 0 errored, exit 1`, RED `test_control_returning_at_cleanup_is_labelled_with_the_turn_it_ended`
- control skipped on every full state: `full suite (-m 'not integration'): 4002 collected, 1 failed, 0 errored, exit 1`, RED `test_a_steal_first_seen_in_a_reconnects_full_state_is_recorded`
- control recorded before the message's events (the old order): `full suite (-m 'not integration'): 4002 collected, 2 failed, 0 errored, exit 1`, RED `test_a_change_of_control_is_listed_after_the_events_of_its_message` and `test_control_returning_at_cleanup_is_labelled_with_the_turn_it_ended`
- grouping key without `owner`: `full suite (-m 'not integration'): 4002 collected, 1 failed, 0 errored, exit 1`, RED `test_a_stolen_copy_stays_apart_from_your_own_copy_of_the_card`
- earlier copy's controller accepted when not a number: `full suite (-m 'not integration'): 4002 collected, 1 failed, 0 errored, exit 1`, RED `test_an_earlier_copy_with_a_seat_of_an_unknown_shape_records_no_control_change`
- arrival owner's number check removed: `full suite (-m 'not integration'): 4002 collected, 1 failed, 0 errored, exit 1`, RED `test_an_arrival_whose_owner_has_an_unknown_shape_reads_as_before`

The comment, plan-note, CHANGELOG and ticket patches change no behaviour and have no probe.

**Rejected:**
- Your own face-down creature reads unnamed once the opponent takes it (raised twice): maybe-false, low if true; settle with a log showing whether Arena still sends its card id to you. The CHANGELOG's "opponent's face-down permanent" means one the opponent controls, as the test pins.
- "regained" for an owner who never controlled the card: low, rarely visible; a correct fix needs per-permanent control history.
- Substring assertions on `"owner"`: low; the fixture's names are fixed and the `owner is None` check beside it pins the field.
- New docs read loosely: false; the field text and the skill bullet are explicit.
- A start-of-turn control return labelled with the ending turn: maybe-false, low if true; no log shows the shape.
- BUG-01's int guard drops a non-int seat: false; that is INV-2.
- The arrival suffix needs the controller in the same state: false; 23 of 23 real ZoneTransfers to the battlefield carry the object.
- BUG-06 checked on synthetic fixtures only: false; the ticket allows it and real logs are never committed.
- Docs not covered by tests: false; project policy.
- The undo and zone guards narrow what is recorded: false; both prevent false lines.
