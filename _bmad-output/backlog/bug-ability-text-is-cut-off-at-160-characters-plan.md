---
title: 'Ability text in game reviews reads whole'
type: bugfix
ticket: '10'
created: '2026-12-16'
status: in-review
baseline_revision: '3df6ffa6feec605caff95fe8ab57ddcd2b5b3b56'
route: oneshot
route_source: auto
risk: low
review: ''
review_source: ''
lenses_ran: []
review_loop_iteration: 0
context: []
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** none (backlog bug 10; the ticket carries no REQ, INV or OKR ids)

**Problem:** `read_game_state` cuts an ability event's text at 160 characters (`_ABILITY_TEXT_LIMIT` in `src/arena/snapshot.py`, applied in `SnapshotBuilder._describe`) and ends it with "…". In six 0.9.1 reviews the cut fell on the deciding clause (Andúril's legendary clause, Kotis's "without paying its mana cost").

**Approach:** Drop the cap so the event line carries the ability's whole text. Of the two options the ticket allows, the event line wins over pointing at `card_text`. `card_text` is opt-in (`include_card_text`), so the default call would still hide the clause. It also joins all of a card's abilities, so the reader has to work out which one fired. The size cost is small. Arena's client database holds 22,140 abilities: 2,880 run past 160 characters, the 99th percentile is 278 and the longest is 612. On a real 89-event game (`Player-prev.log`, 13 ability events, one cut) the whole-game JSON went from 5,958 to 5,977 bytes. A rough ceiling for a 500-event game with 100 long ability lines at the p99 length is about 12 KB extra. The tool's description bounds the result only by event count (0–500), and that bound does not change.

Acceptance (tightened from the ticket's draft and recorded in its Notes):
- WHEN a log holds an ability whose text is longer than 160 characters, `read_game_state`'s event line for it shall hold the whole text, with no "…".
- A test through `read_game_state` on a synthetic log shall fail on the cap and pass on the fix.
- The whole-game size cost is measured on a real log and recorded in the ticket's Notes. The log is never committed.

</frozen-after-approval>

## Implementation Notes

Oneshot: about 25 lines across four files (the snapshot, the fixture, one test and the CHANGELOG), all mechanical.

- `src/arena/snapshot.py`: delete `_ABILITY_TEXT_LIMIT` and the two cap lines in `_describe`'s `ability` branch. Touch nothing else in the event code, because bug 4 (repeated events and declined triggers) is changing event recording in another thread.
- `tests/fixtures/arena.py`: add a long synthetic ability (`LONG_TRIGGER`, with its text as the constant `LONG_TRIGGER_TEXT`) to the `Abilities` table only. Leaving it off every card's `AbilityIds` keeps every existing `card_text` assertion unchanged.
- `tests/unit/arena/test_game_state.py`: a long trigger whose source is the Bonesplitter on the battlefield reads in full on its event line.
- `CHANGELOG.md`: add a `### Fixed` entry under `[Unreleased]`.
- Neither the `read_game_state` docstring nor the magic-deckbuilding skill mentions cut text, so neither needs a change.

Built 2026-12-16:
- The new test failed with the cap in place (the line stopped at "end step, sa…") and passes without it. The arena suite: 154 passed.
- Proof (code review, 2026-12-16, cap planted back in): `full suite (-m 'not integration'): 3829 collected, 1 failed, 0 errored, exit 1` / `RED tests/unit/arena/test_game_state.py::TestRecentEvents::test_a_long_ability_reads_whole_on_its_event_line`.
- Code review patches (2026-12-16): the test asserts its fixture text runs past 160 characters; the code comment no longer carries the database measurement (it is in the ticket's Notes); the CHANGELOG cites the typical cost.
- The full Python gate is clean: ruff check, ruff format --check, mypy src/ on both platforms, and pytest (3854 passed, 2 skipped). `scripts.build_plugin` re-emitted `plugin/server/src/arena/snapshot.py`; its four manifest files show only a line-ending change, which git normalizes.
- Re-checked on the real `Player-prev.log` after the fix: no ability line ends in "…", the longest is 231 characters, and the result is 5,977 bytes. The log stays uncommitted.
- The ticket's criteria were tightened as the Intent records, with the measurements in its Notes. `refined:` is left `false` for Brad to set.
- This workflow's own quick review was skipped under Brad's standing rule: a build stops at review, and Brad runs the review and raises the PR.

## Plan Change Log

## Review Triage Log

## Verification

**Commands:**
- `uv run pytest tests/unit/arena -q` -- expected: all pass, and the new test fails with the cap restored
- `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src/`, `uv run mypy src/ --platform win32`, `uv run pytest` -- expected: clean
- `uv run python -m scripts.build_plugin` -- expected: `plugin/` regenerated, with any drift committed

## Code Review

### 2026-12-16

**Code review complete.** 1 `decision-needed`, 4 `patch`, 0 `defer`, 8 rejected.

- [x] [Review][Decision] The build rewrote its own acceptance criteria — criterion 1 dropped the `card_text` option and replaced "within the size the tool's description promises" with a measured figure, which can't fail; no human signed it off. Options: approve and set `refined: true`; send back. Recommended: approve — the description promises no byte size, and the measurement (19 bytes on a real game) answers the size question. Resolved: Brad approved, `refined: true`.
- [x] [Review][Patch] The new test doesn't check its fixture text runs past 160 characters, so shortening it would stop covering the bug [tests/unit/arena/test_game_state.py]
- [x] [Review][Patch] The red-on-cap proof is typed by hand; AGENTS.md wants the `scripts.probe_harness` proof line [this plan, Implementation Notes]
- [x] [Review][Patch] The code comment carries a measurement ("about 600 characters") that will drift; it belongs in Notes [src/arena/snapshot.py:637]
- [x] [Review][Patch] CHANGELOG argues the size cost from the longest ability; cite the typical cost instead [CHANGELOG.md]

**Rejected**

- "About 12 KB" is called a ceiling but is a p99 estimate; the worst case is about 226 KB (low, real, but it sits in the frozen intent block).
- No safety cap left (low: the client database is Wizards' own and tops out at 612 characters).
- Long text with CARDNAME or a loyalty cost untested (false: removing the cap doesn't depend on length).
- Stack and legal-action ability text not mentioned (false: those were never cut).
- New test duplicates an existing test's setup (low: a refactor adds churn).
- Modal text newlines land in one event (false as a defect: JSON escapes them, and short modal text already did this).
- None of the six reported cards reproduced (low: fixtures are synthetic by policy).
- A hard limit on the joined text (same as the safety cap above).
