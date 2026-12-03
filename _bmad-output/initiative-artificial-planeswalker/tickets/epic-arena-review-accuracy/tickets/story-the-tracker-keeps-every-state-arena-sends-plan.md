---
title: "The tracker keeps every state Arena sends"
type: 'bugfix'
ticket: 1
created: '2026-12-03'
status: review
baseline_revision: '5e6aad0f69e57ea39e73e7a4ebf4b5bc526995b5'
route: 'full'
route_source: 'auto'
risk: 'medium'
review: ''
review_source: ''
lenses_ran: []
review_loop_iteration: 0
context:
  - _bmad-output/initiative-artificial-planeswalker/tickets/epic-arena-review-accuracy/arena-review-evidence.md
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Reviews of finished Arena games misreport what was played (operator's tool-issues log, plugin 0.8.0). The tracker applies only `GREMessageType_GameStateMessage` and drops `GREMessageType_QueuedGameStateMessage` whole, so the casts, abilities, objects and zone changes a queued state carries never reach the review and a spell "resolves" with no cast (#11). The client omits zero-valued fields, so a player at 0 life comes back with `life` missing (#2). A full state sent for an undo resets the board but keeps the event list, so a cast the player backed out of stays in the review (#14). Nothing in a result says which build produced it (Note).

**Approach:** Apply queued states exactly like ordinary ones. Read a player the client has described without `lifeTotal` as 0. Tag each event with the game state it came from; on a full state whose `update` is `GameStateUpdate_Undo`, drop the events from states after its `prevGameStateId` (epic Notes, Decision 2026-12-03). Add `server_version` to `GameStateResult` as a model default, so every status carries it.

## Boundaries & Constraints

**Always:** `src/arena/` stays framework-free and off the project database; fixtures stay synthetic in `tests/fixtures/arena.py`; behaviour is tested through `read_game_state` and the MCP tool; the magic-deckbuilding skill and `plugin/` follow the result-model and docstring change.

**Never:** commit or quote a real `Player.log`; de-duplicate states by id (the evidence shows every `gameStateId` is sent once); roll back on a full state that is not an undo; change what `recent_events` or `earlier_events` mean; touch event turn labels or post-move names (entry 2).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Queued cast and ability | a queued `CastSpell` state, a queued `AbilityInstanceCreated` state, then an ordinary `Resolve` | cast, ability and resolve each listed once, in order | none |
| Queued board change | queued states putting a spell and a trigger on the stack | both on `stack`; the caster's hand count drops | none |
| Life at 0 | a diff whose player entry has no `lifeTotal` | that player's `life` is 0, and 0 is serialized | a non-int `lifeTotal` reads as unknown (`None`), not an error |
| Undo | life gain at 2, cast at 3, full `GameStateUpdate_Undo` at 4 with `prevGameStateId` 2, land played at 5 | events: the gain and the land; the card back in hand; empty stack | an undo without an int `prevGameStateId` rolls nothing back |
| Full state, not an undo | the same, but the full state's `update` is `SendAndRecord` | every event kept | none |
| Server version | `ok`, `no_game`, `detailed_logs_disabled`, `log_not_found`, `error`; and `no_game` through the MCP tool | `server_version` equals `src.__version__` on each | none |

</frozen-after-approval>

## Code Map

- `src/arena/tracker.py` -- `_apply` accepted only `_GAME_STATE`; `_apply_game_state` resets the board on a full state; `_record_events` built `GameEvent`s at seven sites.
- `src/arena/snapshot.py:_player` -- `PlayerView(life=player.get("lifeTotal"))`.
- `src/arena/models.py:GameStateResult` -- the result model, built at five sites in `reader.py` and one in `snapshot.py`.
- `src/arena_server/server.py` -- the tool docstring (LLM-facing).
- `src/__init__.py` -- `__version__` from distribution metadata; the plugin's `uv run` installs the hatchling-built package, so the shipped server reports its real version.
- `.claude/skills/magic-deckbuilding/SKILL.md` -- the `read_game_state` table row and notes.

## Tasks & Acceptance

**Execution:**
- [x] `tests/fixtures/arena.py` -- `game_state(..., queued=True)` writes a `QueuedGameStateMessage`; `tests/unit/arena/conftest.py` -- `opening_state(game_state_id=...)` for an undo or reconnect full state.
- [x] `tests/unit/arena/test_game_state.py` -- `TestEveryStateArenaSends` (every Matrix row but the version) and `TestTheServerVersion` (every status, plus the tool), written first and proven red on the baseline -- R1, R2, R3, R6.
- [x] `src/arena/tracker.py` -- apply both state message types; `GameEvent.game_state_id`; one `_event` helper builds every event, so no branch can miss the tag; undo rollback before the undo state's own annotations are read -- R1, R3.
- [x] `src/arena/snapshot.py` -- a described player with no `lifeTotal` is at 0 -- R2.
- [x] `src/arena/models.py` -- `server_version` defaulting to `src.__version__` -- R6.
- [x] `src/arena_server/server.py`, magic-deckbuilding `SKILL.md`, `CHANGELOG.md` (Unreleased) -- describe `server_version`.
- [x] `plugin/` -- `uv run python -m scripts.build_plugin`.

**Acceptance Criteria:**
- Given the baseline code with the tests planted, when the probe harness runs expecting the ten new nodes red, then all ten are red; with the fix the full suite is green.
- Given the operator's two local logs, when each is read on the baseline and on this branch, then the branch shows no resolve without a cast and life 0 where the baseline showed none and `None`, with the board otherwise unchanged.

## Implementation Notes

- Baseline proof (tests planted, `src/` untouched), `uv run python -m scripts.probe_harness --expect-red ...` (nine substrings covering the ten nodes), harness exit 0:
  ```
  full suite (-m 'not integration'): 3802 collected, 10 failed, 0 errored, exit 1
    RED    tests/unit/arena/test_game_state.py::TestEveryStateArenaSends::test_a_queued_cast_and_ability_are_reviewed_like_any_other
    RED    tests/unit/arena/test_game_state.py::TestEveryStateArenaSends::test_a_queued_state_changes_the_board
    RED    tests/unit/arena/test_game_state.py::TestEveryStateArenaSends::test_a_player_at_zero_life_reads_as_zero
    RED    tests/unit/arena/test_game_state.py::TestEveryStateArenaSends::test_a_cast_taken_back_by_an_undo_leaves_no_event
    RED    tests/unit/arena/test_game_state.py::TestTheServerVersion::test_a_game_names_it
    RED    tests/unit/arena/test_game_state.py::TestTheServerVersion::test_a_result_without_a_game_names_it[lines0-True-no_game]
    RED    tests/unit/arena/test_game_state.py::TestTheServerVersion::test_a_result_without_a_game_names_it[lines1-False-detailed_logs_disabled]
    RED    tests/unit/arena/test_game_state.py::TestTheServerVersion::test_a_missing_log_names_it
    RED    tests/unit/arena/test_game_state.py::TestTheServerVersion::test_an_error_names_it
    RED    tests/unit/arena/test_game_state.py::TestTheServerVersion::test_the_tool_sends_it_with_no_game
  ```
  The baseline assertions failed for the reported reasons: the queued test read only "T5 Giant Growth resolved"; the undo test kept "T5 you cast Grizzly Bears"; the life test read `None`. `test_a_full_state_that_is_not_an_undo_keeps_every_event` passes on the baseline by design: it guards against over-rollback, not the bug.
- Fixed tree, `uv run python -m scripts.probe_harness --expect-green`, harness exit 0:
  ```
  full suite (-m 'not integration'): 3802 collected, 0 failed, exit 0
  ```
  Full `uv run pytest` (integration included): 3827 passed, 2 skipped. `ruff check`, `ruff format --check`, `mypy src/` and `mypy src/ --platform win32` clean.
- Real-log check (operator's machine, counts only; script in the session scratchpad, nothing committed). Each log's latest game, `recent_events=500`, baseline (`git archive master src`) vs. branch:
  - `Player-prev.log`: baseline 235 events, 20 casts, 34 abilities, 2 resolves with no cast, opponent life `None`; branch 239 events, 22 casts, 36 abilities, 0 resolves with no cast, opponent life 0. The +2 casts match the evidence file's two dropped queued `CastSpell`s.
  - `Player.log` (a game was in progress, so read from one frozen copy): baseline 1 resolve with no cast; branch 0, one more cast, board identical.
  - Neither log holds a `GameStateUpdate_Undo`, so the rollback rule rests on the epic's recorded Decision and the synthetic test, as planned.
- Queued messages in both logs carry the ordinary envelope and body (`gameStateMessage` with `GameStateType_Diff`, `update: GameStateUpdate_Send`, `prevGameStateId` = id - 1), interleaved in id order with ordinary states; applying them in log order needs no reordering.
- `plugin/`: the five mirrored files changed; the four plugin JSON files show only line-ending stat dirt, which staging clears.

## Plan Change Log

## Review Triage Log

## Design Notes

The undo rule keeps events whose state id is at most the undo's `prevGameStateId` and drops the rest; events with no state id (none today) are kept. The rollback runs before the undo message's own annotations are read, so anything the undo state itself reports survives. Per the epic's Decision, if a review shows a lost or surviving event around an undo, capture an undo log and revisit the rule.

`server_version` is a model default rather than a field the reader sets, so no future status path can leave it out. A source checkout that has not been `uv sync`ed reports `0.0.0`, as `src.__version__` already does.

Life reads 0 only for a player entry the client has sent; a seat never described stays unknown.

## Verification

**Commands:**
- `uv run pytest tests/unit/arena -q` -- expected: pass
- `uv run python -m scripts.probe_harness --expect-red <the ten nodes>` on the baseline `src/` -- expected: all ten red (recorded above)
- `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src/`, `uv run mypy src/ --platform win32`, `uv run pytest` -- expected: all pass
- `uv run python -m scripts.build_plugin` then `git status --short plugin/` -- expected: only the mirrored arena files and the skill
