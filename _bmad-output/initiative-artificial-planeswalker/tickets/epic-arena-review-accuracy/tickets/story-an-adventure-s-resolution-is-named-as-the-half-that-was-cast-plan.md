---
title: "An adventure's resolution is named as the half that was cast"
type: 'bugfix'
ticket: 4
created: '2026-12-04'
status: 'built'
baseline_revision: '61fe5c76717fcd6509236d6a0f3aae7e92cfa9ad'
route: 'oneshot'
route_source: 'auto'
risk: 'low'
review: 'quick'
review_source: 'pinned'
lenses_ran: ['quick']
review_loop_iteration: 0
context: []
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** On 0.9.0 a review reads "you cast Capsizing Wave" then "Sword Coast Serpent resolved" (R8, tool-issues #10). Confirmed on the operator's local `Player.log` (shapes only): the `CastSpell` transfer names the stack object, which carries the adventure half's grpId; the `Resolve` transfer's affected id is the new exile object, which carries the main card's grpId. The same message holds `ObjectIdChanged` stack id → exile id, and the stack object (half's grpId) is still in the tracker when the annotation is read.

**Approach:** In the tracker's `ZoneTransfer` branch, a card leaving the stack is named, and seated, from the object it was on the stack (the `ObjectIdChanged` original, when the tracker holds it with a visible grpId). This covers a resolve and, by the same rule, a counter. Anything else keeps today's naming, including entry 2's hidden-new-id fallback.

</frozen-after-approval>

## Implementation Notes

Oneshot: one branch condition in `src/arena/tracker.py` (`_record_events`, `ZoneTransfer`), reusing entry 2's per-message `renames` map; a synthetic adventure card pair in `tests/fixtures/arena.py`; tests in `tests/unit/arena/test_game_state.py` beside `TestEventsCarryTheRightTurnAndName`; a CHANGELOG Unreleased/Fixed line. The magic-deckbuilding skill and the tool docstring describe neither event names nor resolve lines: unchanged. Entry 5 runs in parallel on game-result and log-reading code; this change stays inside the `ZoneTransfer` naming.

- Cause, confirmed on the operator's `Player.log` before any change (card ids looked up in the client's card database; message shapes only): the half and the creature carry separate grpIds (`LinkedFaceType` 7 and 8). Cast message: `ObjectIdChanged` hand id → stack id, `ZoneTransfer` `CastSpell` of the stack id, whose object carries the half's grpId. Resolve message: `ResolutionComplete` (grpid = half), `ObjectIdChanged` stack id → exile id, `ZoneTransfer` `Resolve` stack → exile of the exile id, whose object carries the creature's grpId; the stack object is re-sent in Limbo, not deleted.
- `src/arena/tracker.py`: in the `ZoneTransfer` branch, the `ObjectIdChanged` original names (and seats) the event when it has a visible grpId and either the card leaves the stack or the new id has none (entry 2's rule, unchanged). Seat for a stack exit now comes from the stack object; the `Resolve`, `Countered` and generic "moved" templates do not print it.
- `tests/fixtures/arena.py`: `ADVENTURER` (109, Bonecrusher Giant) and `ADVENTURE` (110, Stomp) in the synthetic card database.
- `tests/unit/arena/test_game_state.py`: `TestASpellLeavesTheStackUnderTheNameItWasCast`, which covers an adventure resolved into exile, the same spell countered into the graveyard, an ordinary spell's resolve, the creature cast from exile after its adventure, and (review patch) a spell hidden on the stack. The resolve message re-sends the stack object in Limbo, as the real one does (review patch; `LIMBO = 30` in the fixtures).
- Baseline proof, first run (tests planted, `src/` untouched). Superseded by the re-run below, because its harness exit code was not captured:
  ```
  full suite (-m 'not integration'): 3813 collected, 2 failed, 0 errored, exit 1
    RED    tests/unit/arena/test_game_state.py::TestASpellLeavesTheStackUnderTheNameItWasCast::test_an_adventure_is_named_as_the_half_that_was_cast[resolved-into-exile]
    RED    tests/unit/arena/test_game_state.py::TestASpellLeavesTheStackUnderTheNameItWasCast::test_an_adventure_is_named_as_the_half_that_was_cast[countered-into-the-graveyard]
  ```
  The baseline read "T5 Bonecrusher Giant resolved" and "T5 Bonecrusher Giant was countered". The ordinary-spell and cast-from-exile guards pass on both trees.
- Baseline proof re-run after the review patches (the staged tree, with `src/arena/tracker.py` replaced by the baseline's and then restored from the index; `git diff --exit-code` clean). `uv run python -m scripts.probe_harness --expect-red ...` (two node substrings), harness exit 0:
  ```
  full suite (-m 'not integration'): 3814 collected, 2 failed, 0 errored, exit 1
    RED    tests/unit/arena/test_game_state.py::TestASpellLeavesTheStackUnderTheNameItWasCast::test_an_adventure_is_named_as_the_half_that_was_cast[resolved-into-exile]
    RED    tests/unit/arena/test_game_state.py::TestASpellLeavesTheStackUnderTheNameItWasCast::test_an_adventure_is_named_as_the_half_that_was_cast[countered-into-the-graveyard]
  ```
- Hidden-stack guard proof (review patch). The `self._grp_id(original)` clause was removed from the fix, then restored the same way. `uv run python -m scripts.probe_harness --expect-red 'test_a_spell_hidden_on_the_stack_is_named_as_it_lands'`, harness exit 0:
  ```
  full suite (-m 'not integration'): 3814 collected, 1 failed, 0 errored, exit 1
    RED    tests/unit/arena/test_game_state.py::TestASpellLeavesTheStackUnderTheNameItWasCast::test_a_spell_hidden_on_the_stack_is_named_as_it_lands
  ```
- Fixed tree before review: `uv run pytest` (integration included) 3838 passed, 2 skipped. After the review patches: 3839 passed, 2 skipped; `ruff check`, `ruff format --check`, `mypy src/` and `mypy src/ --platform win32` are clean.
- Real-log check (the operator's machine, from frozen copies in the session scratchpad; nothing committed). Baseline `src/` from `git archive 61fe5c7` against the branch, `recent_events=500`. `Player.log`: the resolve line went from "Sword Coast Serpent resolved" to "Capsizing Wave resolved"; the cast and draw lines are unchanged; 273 events on both trees. `Player-prev.log` (no adventure): 43 events on both. On both logs the whole result except `recent_events` is identical apart from `seconds_since_last_update`.
- `plugin/`: only `plugin/server/src/arena/tracker.py` changed in content; the four plugin JSON files showed line-ending dirt only, which staging cleared.

## Plan Change Log

## Review Triage Log

**Pass 1 (2026-12-04, lens: quick).** Verdicts: high 0, medium 0, low 4, false 0, maybe-false 0. Routes: patch 4, rejected 0, no loopback.

| # | Finding | Verdict | Route | Evidence |
|---|---------|---------|-------|----------|
| 1 | The ordinary-spell and cast-from-exile guards cannot fail under the new rule (`spell == lands_as`); dropping the `self._grp_id(original)` clause would read "a card resolved" for a spell hidden on the stack, and no test pins that | low | patch | Real: both guards pin unchanged output only. Patch: `test_a_spell_hidden_on_the_stack_is_named_as_it_lands` (stack object with grpId 0, landing as Grizzly Bears). Proven red with the clause removed (Implementation Notes). |
| 2 | The synthetic resolve message omits the stack object's Limbo re-send, which the tracker applies before reading annotations | low | patch | Real: the confirmed shape re-sends it with the same grpId. Patch: the helper re-sends the stack object in `LIMBO` in the leave message. An opponent's adventure is unverified on a real log; the rule takes no seat into account, so this is left to the spike's next games. |
| 3 | The recorded baseline proof does not show the harness's own exit code | low | patch | Real: the first run was piped through `tail`. Re-run with the exit code captured: harness exit 0 (Implementation Notes). |
| 4 | The tracker comment and the CHANGELOG say "resolved or countered", but the rule covers any exit from the stack | low | patch | Real: the condition is the source zone. Both texts were reworded to say a card leaving the stack, whether it resolves, is countered or is exiled. |

## Verification

**Commands:**
- `uv run python -m scripts.probe_harness --expect-red <the adventure tests>` on baseline `src/` -- expected: harness exit 0, the adventure resolve (and countered) cases red, the ordinary-spell and cast-from-exile guards green
- `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src/`, `uv run mypy src/ --platform win32`, `uv run pytest` -- expected: all pass
- `uv run python -m scripts.build_plugin` then `git status --short plugin/` -- expected: only the mirrored `src/arena/tracker.py`

**Manual checks:**
- Replay the operator's `Player.log` on baseline and branch (scratchpad script, nothing committed): the adventure's resolve line names the half; event count and board unchanged.
