---
title: 'validate_deck honours a card''s own copy exception'
type: bugfix
ticket: '13'
created: '2026-12-18'
status: in-review
baseline_revision: 'fe8c677536a0b67f6173440c1e9a4b33477af852'
route: full
route_source: auto
risk: medium
review: none
review_source: pinned
lenses_ran: []
review_loop_iteration: 0
context:
  - .claude/skills/format-legality/SKILL.md
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** `validate_deck` counts every non-basic card against 4 (1 in a singleton format) and never reads a card's own copy exception, so nine Nazgûl in a Brawl deck come back as a `singleton` violation with `is_legal: false`. The report admits the gap by listing `copy_exceptions` under `unchecked` for every format, and the format-legality skill tells agents to suppress the false positive by hand.

**Approach:** Read the exception from the card's Scryfall oracle text: "A deck can have any number of cards named <its name>." lifts the copy limit; "A deck can have up to <number word> cards named <its name>." sets it to that number. The card's own limit replaces both the 4-copy and the singleton limit; a restricted card stays at one copy and a banned card stays banned. `copy_exceptions` leaves the unchecked vocabulary in the same change, and every surface that names it (tool docstrings, two shipped skills, the companion's OpenAPI types and UI fixtures, `plugin/`) follows.

## Boundaries & Constraints

**Always:**
- The exception counts only when its line names the card itself (`card.name`, compared case-insensitively) and is one of the two wordings; anything else (an unknown number word, another card's name, "only one card named", "your deck may have", Arena's "conjure … cards named") keeps today's limit. A misread may only ever fall back to today's stricter behaviour.
- Basic lands, banned (`banned_card`), not-in-format (`format_legality`) and restricted (`restricted_card`, or `singleton` in a singleton format) behave exactly as today, whatever the card's text.
- A card still gets at most one copy-count violation.
- `src/logic/` stays framework-free; tests go through `validate_deck` (logic function, and the tool for the DB-backed reproduction).

**Never:**
- Touch `src/arena/` or `src/arena_server/` (backlog story 12 is building there).
- Change `validate_card_addition` (exported, no tool calls it) or the `format_check` pass sentences.
- Read Arena's card database (`AlternateDeckLimit`), or add deck size, commander or colour-identity checks (backlog story 3).
- Hand-edit `ui/src/api/openapi.json`, `ui/src/api/types.d.ts` or `plugin/`; regenerate them.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| AC1 | Any number, singleton | 30 Relentless Rats + 70 Wastes, `commander` | no copy-count violation, `is_legal` true | — |
| AC1 | Any number, 4-copy | 30 Relentless Rats + 30 Mountains, `standard` | no copy-count violation | — |
| AC2 | Up to N, at N (reproduction) | 9 Nazgûl + 91 Wastes, `brawl` | no violation, `is_legal` true | — |
| AC2 | Up to N, over N | 10 Nazgûl, `brawl` or `standard`; 8 Seven Dwarves, `standard` | one `copy_limit` violation, detail names the card's own limit (9 / 7) | — |
| AC2 | Up to N above 4 | 7 Seven Dwarves, `standard` | no violation | — |
| AC3 | Restricted with exception text | 2 copies of a restricted card whose text allows any number, `vintage` | `restricted_card` as today | — |
| AC3 | Banned with exception text | a banned card whose text allows any number, `modern` | `banned_card` as today | — |
| AC3 | Lookalike texts | "only one card named X", another card's name, "up to twelve", no text | today's `copy_limit` / `singleton` | falls back to format limit |
| AC4 | Unchecked list | any recognised format | `copy_exceptions` never listed; `message` no longer names copy exceptions | — |

</frozen-after-approval>

## Code Map

- `src/logic/deck_validator.py` -- `validate_deck` copy loop (L575-618) gains the exception; `UncheckedRuleName`, `UNCHECKED_ORDER`, `UNCHECKED_RULES`, `_UNCHECKED_DETAIL`, `UNCHECKED_PHRASES` lose `copy_exceptions` (formats left with nothing become `()`); module, `validate_deck`, `UNCHECKED_*` docstrings drop "out of scope" wording.
- `src/mcp_server/tools/deck_analysis.py:308-328`, `src/mcp_server/server.py:~1080-1095` -- LLM-facing `validate_deck` descriptions: drop `copy_exceptions` from the unchecked list, add one clause on copy exceptions.
- `tests/unit/logic/test_deck_validator.py` -- `_vd_card` gains `oracle_text`; new `TestValidateDeckCopyExceptions`.
- `tests/unit/logic/test_format_check.py:785-850`, `tests/unit/companion/test_routes_format_check.py:450-485`, `tests/integration/mcp_server/test_deck_analysis_tool.py:524-610` -- expectations that list `copy_exceptions`; update.
- `tests/integration/mcp_server/test_deck_analysis_tool.py` -- seed a Nazgûl card; reproduction through the tool (tmp DB, not marked integration, like the rest of the file).
- `tests/integration/logic/` -- new real-DB test, `pytestmark = pytest.mark.integration`, via `tests/fixtures/real_data.py` (`REAL_DATABASE_FILE`, `read_only_url`), as `test_assessment_benchmark.py` does.
- `ui/src/state/formatCheck.fixtures.ts` (+ `.test.ts`), `ui/src/App.test.tsx:~352,1193-1205`, `ui/src/api/client.test.ts:~852,926` -- drop the `copy_exceptions` entries; Standard/historic fixtures list `[]`.
- `.claude/skills/format-legality/SKILL.md` (L97-160, 245, 262-265, 355) and `.claude/skills/magic-deckbuilding/SKILL.md:97` -- unchecked table and suppress-by-hand advice.
- `CHANGELOG.md` -- `### Fixed` under `[Unreleased]`.

## Tasks & Acceptance

**Execution:**
- [x] `src/logic/deck_validator.py` -- add `_COPY_EXCEPTION` regex, a number-word map and `copy_exception(card)`; apply it in the copy loop; remove `copy_exceptions` from the unchecked vocabulary and its dicts; fix docstrings -- the fix.
- [x] `src/mcp_server/tools/deck_analysis.py`, `src/mcp_server/server.py` -- update the two tool descriptions -- the contract says so.
- [x] `tests/unit/logic/test_deck_validator.py` -- matrix rows AC1-AC3 through `validate_deck` -- unit coverage.
- [x] `tests/integration/mcp_server/test_deck_analysis_tool.py` -- reproduction (9 Nazgûl, `brawl`, legal, message) plus unchecked expectation updates -- the reported defect through the tool.
- [x] `tests/integration/logic/test_copy_exceptions_real_data.py` -- real DB: every card whose text holds "deck can have" is either one of the 13 known exception cards or a known lookalike; each exception card at its own limit passes `validate_deck` in a format where it is legal, one over fails -- pins the wording against the corpus.
- [x] `tests/unit/logic/test_format_check.py`, `tests/unit/companion/test_routes_format_check.py` -- drop `copy_exceptions` expectations.
- [x] `ui/` -- `npm run gen:api`; update fixtures and tests -- the wire vocabulary changed.
- [x] `.claude/skills/format-legality/SKILL.md`, `.claude/skills/magic-deckbuilding/SKILL.md` -- table, copy-limit rows, suppress advice -- skills are a ripple site.
- [x] `CHANGELOG.md`; `uv run python -m scripts.build_plugin` -- release note and plugin drift.

**Acceptance Criteria:**
- WHEN any test that proves AC1/AC2 runs on the baseline code, it shall fail (probe harness proof recorded below).
- WHEN the full Python and UI gates run, they shall pass.

## Design Notes

```python
_COPY_EXCEPTION = re.compile(
    r"^A deck can have (?:(any number) of|up to (\w+)) cards named (.+)\.$",
    re.IGNORECASE | re.MULTILINE,
)

def copy_exception(card: Card) -> int | Literal["any"] | None:
    """The copy limit the card's own text sets; None when it sets none."""
```

Copy loop: `restricted` keeps priority (1 copy, today's rule names); else an `int` exception replaces `max_copies` and an over-limit card is `copy_limit` with detail `"10 copies of 'Nazgûl'; its own text allows up to 9."` in every format, singleton included, because the card's own limit is what broke, not the singleton rule; `"any"` skips the card like a basic land. Only `oracle_text` is read: no exception card in the corpus is multi-faced (checked 2026-12-18), so faces are left out rather than guessed at.

## Verification

**Commands:**
- `uv run python -m scripts.probe_harness --expect-red '<node id>'` with the fix planted out (stage the tree first; revert and check with `git diff --exit-code <file>`) -- RED on the reproduction tests; paste each harness proof line into Implementation Notes verbatim. Do not commit; the orchestrator commits.
- `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src/`, `uv run mypy src/ --platform win32`, `uv run pytest` -- clean.
- `uv run pytest -m integration tests/integration/logic/test_copy_exceptions_real_data.py` -- passes on the local DB.
- From `ui/`: `npm run lint`, `npm run format:check`, `npm run typecheck`, `npm test`, `npm run test:gates`, `npm run build`, `npm run gen:types` -- clean, no drift.
- `uv run python -m scripts.build_plugin` -- `plugin/` regenerated and committed.

## Implementation Notes

- `copy_exception(card)` and its constants sit beside `_MAX_COPIES` in `src/logic/deck_validator.py`; the number-word map holds two to ten, so "up to twelve" falls back as the matrix asks. The copy loop checks basics first, then reads the exception only for a card that is not restricted, so a restricted card keeps today's rule names (`restricted_card`, or `singleton` in a singleton format). The ban check is untouched: a banned exception card is still `banned_card`.
- `UNCHECKED_RULES` values for commander-style formats are now `_COMMANDER_STYLE` itself; ten formats are `()`. `test_format_check.py` drops the "every entry is non-empty and ends with copy_exceptions" pin and pins instead that exactly the non-rotating, non-singleton formats are empty.
- The tool reproduction seeds a `card-nazgul` row and adds `brawl` to the seeded Wastes' legalities (no existing test validated Wastes in brawl).
- UI: `npm run gen:api` changed only the `UncheckedRuleName` enum in `openapi.json` / `types.d.ts`. With Standard's list now empty, the companion renders no "Not checked" list for a Standard deck, so `App.test.tsx`'s list count drops from 2 + 2 + 1 + 6 + 1 to 2 + 2 + 1 + 6 and asserts the list is absent. `client.test.ts`'s default body lists `[]`, so a new case keeps a non-empty `unchecked` (commander's `deck_size`) accepted. `npm run build` left `src/companion/app/static/` byte-identical.
- Probe harness, with `return None` planted as the first statement of `copy_exception` (file staged first, reverted with `git checkout`, `git diff --exit-code src/logic/deck_validator.py` clean):

```
full suite (-m 'not integration'): 3866 collected, 9 failed, 0 errored, exit 1
  RED    tests/integration/mcp_server/test_deck_analysis_tool.py::test_validate_deck_nine_nazgul_are_a_legal_brawl_deck
  RED    tests/integration/mcp_server/test_deck_analysis_tool.py::test_validate_deck_ten_nazgul_break_the_cards_own_limit
  RED    tests/unit/logic/test_deck_validator.py::TestValidateDeckCopyExceptions::test_any_number_in_a_singleton_format_is_legal
  RED    tests/unit/logic/test_deck_validator.py::TestValidateDeckCopyExceptions::test_any_number_in_a_four_copy_format_is_legal
  RED    tests/unit/logic/test_deck_validator.py::TestValidateDeckCopyExceptions::test_nine_nazgul_are_a_legal_brawl_deck
  RED    tests/unit/logic/test_deck_validator.py::TestValidateDeckCopyExceptions::test_ten_nazgul_are_one_copy_limit_violation_naming_nine[brawl]
  RED    tests/unit/logic/test_deck_validator.py::TestValidateDeckCopyExceptions::test_ten_nazgul_are_one_copy_limit_violation_naming_nine[standard]
  RED    tests/unit/logic/test_deck_validator.py::TestValidateDeckCopyExceptions::test_seven_dwarves_above_four_are_legal
  RED    tests/unit/logic/test_deck_validator.py::TestValidateDeckCopyExceptions::test_eight_seven_dwarves_name_seven
```

- `uv run pytest -m integration tests/integration/logic/test_copy_exceptions_real_data.py`: 14 passed on the local `cards.db` (16 "deck can have" cards: the 13 exceptions parse to their recorded limits, the 3 lookalikes to none; each exception card passes at its own limit in every format where it and Wastes are legal, and an "up to N" card at N + 1 is one `copy_limit`).
- Orchestrator check after the hand-back (2026-12-18): diff read in full; every matrix row has a covering test that ran and passed. Two UI comments corrected (historic leaves no rule unchecked; only Standard's rotation is dropped). Re-ran: ruff check, ruff format --check, mypy (native and win32) clean; `uv run pytest` 3905 passed, 2 skipped; real-DB test 14 passed; UI lint, format:check, typecheck, `npm test` 1852 passed, test:gates 39 passed, build and gen:types with no drift; `scripts.build_plugin` with no drift. The build's own review step was not run (Brad's brief); status `in-review` hands it to Brad's code review.

## Plan Change Log

- 2026-12-18, build: the Design Notes regex reads `(?:(any number)|up to (\w+)) cards named`, which never matches the real wording "any number **of** cards named"; the unit tests caught it on the first run. The shipped regex is `(?:(any number) of|up to (\w+)) cards named`. Intent unchanged.

## Review Triage Log

## Code Review

### 2026-12-18

**Code review complete.** 1 `decision-needed`, 9 `patch`, 0 `defer`, 11 rejected (lenses: Blind Hunter, Edge Case Hunter, Verification Gap (no gaps), Intent Alignment).

- [x] [Review][Decision] Approve the tightened acceptance criteria and the visible companion change — the build rewrote AC 1–4 (exact wordings, the line must name the card, `copy_limit` past N in every format, restricted and lookalike cases, the companion and second skill), and a Standard deck's companion panel no longer shows a "Not checked" list. Options: approve and set `refined: true`; ask for changes. Recommended: approve — AC 4 implies the panel change, and the corpus survey backs the two wordings. — resolved 2026-12-18: Brad approved; `refined: true`.
- [x] [Review][Patch] Both-boards test cannot fail (8 copies breaks 4 either way) [tests/unit/logic/test_deck_validator.py:1160]
- [x] [Review][Patch] Banned test cannot tell the fix from the baseline (2 copies) [tests/unit/logic/test_deck_validator.py:1184]
- [x] [Review][Patch] `copy_exception` docstring overstates the misread safety (holds only for limits above the format's) [src/logic/deck_validator.py:240]
- [x] [Review][Patch] magic-deckbuilding clause nests a dash aside inside a parenthetical [.claude/skills/magic-deckbuilding/SKILL.md:89]
- [x] [Review][Patch] Tool descriptions omit that the line must name the card itself [src/mcp_server/server.py, src/mcp_server/tools/deck_analysis.py]
- [x] [Review][Patch] Corpus guard ignores `card_faces` [tests/integration/logic/test_copy_exceptions_real_data.py:75]
- [x] [Review][Patch] Name match untested for case and near-miss names [tests/unit/logic/test_deck_validator.py]
- [x] [Review][Patch] `docs/future-ideas.md` still lists copy exceptions as work [docs/future-ideas.md:21]
- [x] [Review][Patch] Design Notes regex lacks "of" [this plan, Design Notes]

**Patches applied 2026-12-18.** The both-boards test is now 5 + 2 (clean) and 6 + 2 (one `copy_limit` naming seven); the banned test holds 5 copies; a case-insensitive name test and two near-miss names (`name-prefix`, `name-extension`) join the lookalike matrix; the corpus guard also searches `card_faces`.

Proof, `copy_exception` planted to `return None` (tree staged first, restored with `git checkout`, `git diff --exit-code` clean):
`uv run python -m scripts.probe_harness --expect-red 'test_copies_are_counted_across_both_boards' --expect-red 'test_banned_card_stays_banned_whatever_its_text' --expect-red 'test_the_name_in_the_line_is_matched_whatever_its_case'`
```
full suite (-m 'not integration'): 3872 collected, 13 failed, 0 errored, exit 1
  RED    tests/unit/logic/test_deck_validator.py::TestValidateDeckCopyExceptions::test_copies_are_counted_across_both_boards[5-2-expected0]
  RED    tests/unit/logic/test_deck_validator.py::TestValidateDeckCopyExceptions::test_copies_are_counted_across_both_boards[6-2-expected1]
  RED    tests/unit/logic/test_deck_validator.py::TestValidateDeckCopyExceptions::test_banned_card_stays_banned_whatever_its_text
  RED    tests/unit/logic/test_deck_validator.py::TestValidateDeckCopyExceptions::test_the_name_in_the_line_is_matched_whatever_its_case
```
(The other 9 RED are the build's original 9; the near-miss lookalike cases stay green, as a fallback should.)

**Rejected**
- Once More with Feeling's one-copy limit unenforced — false: legal in no format, so a deck with it already fails `format_legality`.
- The Wonderous Architect's grant unread — false: legal in no format.
- Companion pass sentence beside 30 Rats — low: the plan's Never list freezes the pass sentences.
- No companion-level exception-card test — low: the row is built from `validate_deck`'s violations.
- `validate_card_addition` still caps at 4 — low: pre-existing, no caller, kept by the Never list.
- Corpus guard never runs in CI — low: DB tests are integration by project policy.
- Corpus dict keeps one row per name — false: 16 rows, 16 distinct names.
- Multi-faced exception never parsed — low: no `card_faces` holds the wording (DB checked); the fallback is stricter.
- Survey could not see multi-faced cards — false: `card_faces` queried, 0 hits.
- Same-name rows (edge-case duplicate) — false, as above.
- No MCP-wrapper test — low: the wrapper is a pass-through; tool functions are tested directly by convention.
