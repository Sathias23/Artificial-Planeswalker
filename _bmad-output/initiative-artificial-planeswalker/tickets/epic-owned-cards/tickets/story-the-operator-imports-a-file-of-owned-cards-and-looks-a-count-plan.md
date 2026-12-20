---
title: 'The operator imports a file of owned cards and looks a count up'
type: feature
ticket: '2'
created: '2026-12-20'
status: review
baseline_revision: '85bdcd89307a8e7675c1db96c96f9248e453f125'
route: full
route_source: auto
risk: medium
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
context:
  - _bmad-output/initiative-artificial-planeswalker/tickets/epic-owned-cards/tickets/story-the-operator-imports-a-file-of-owned-cards-and-looks-a-count.md
  - _bmad-output/initiative-artificial-planeswalker/tickets/epic-owned-cards/epic-owned-cards.md
  - src/data/importers/scryfall.py
  - src/data/database.py
  - src/data/import_state.py
  - src/data/models/deck_card.py
  - src/data/repositories/card.py
  - src/data/schemas/card.py
  - src/mcp_server/server.py
  - src/mcp_server/tools/deck_import.py
  - src/mcp_server/tools/card_lookup.py
  - scripts/migrate_add_card_vec.py
  - tests/unit/companion/test_import_boundary.py
  - tests/integration/mcp_server/test_infrastructure_failures.py
  - README.md
  - .claude/skills/magic-deckbuilding/SKILL.md
  - .claude/skills/synergy-discovery/SKILL.md
  - .claude/skills/format-legality/SKILL.md
  - .claude/skills/mana-curve-analysis/SKILL.md
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** E14-REQ-01, E14-REQ-02, E14-REQ-03, E14-REQ-04, E14-REQ-05, E14-REQ-06, E14-REQ-07, E14-REQ-08, E14-REQ-09, E14-REQ-10, E14-REQ-11, E14-REQ-12, E14-REQ-13, E14-REQ-15, E14-REQ-17, E14-REQ-18; INV-1, INV-2, INV-3, INV-4, INV-5

**Problem:** The tools know every card and nothing about which ones the operator owns, so advice names cards the operator does not have.

**Approach:** A new `import_collection` tool reads a CSV by its `Count` and `Name` columns, resolves each name through the shared resolver with no filters, and replaces one stored collection (owned count per Oracle id plus the import time) in one transaction. `lookup_card_by_name` gains `include_owned`, which adds the found card's owned count and the import time.

## Boundaries & Constraints

**Always:** INV-1 (counts come only from an imported file), INV-2 (every fixture made up; Moxfield header from the epic Notes), INV-3 (a lookup without `include_owned`, or with it false, serializes exactly as before: no new keys), INV-4 (every answer carrying a count carries `collection_imported_at`), INV-5 (no README, skill or docstring text about getting a list out of a game client). AD-2: only `src/mcp_server/` writes the collection. A file whose rows are all skipped, or that holds no rows, keeps the old collection. Only a single-match lookup carries a count. No top count. Names: `import_collection`, `include_owned`, `collection_not_imported`.

**Never:** owned counts or the owned-only filter on `search_cards`, `semantic_search_cards`, `find_similar_cards` (story 14.3); Arena ids; pasted text; any layout but `Count`+`Name` CSV; counts in the companion; an MCP resource; a diff against the previous collection; editing `reconcile_oracle_identities`.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E14-REQ-01/03/05/09, INV-4 | Happy path | Extra columns; two rows name one card | `ok`; rows_read, cards_stored, copies_stored, rows_skipped, `imported_at`; the card's count is the sum | — |
| E14-REQ-02 | Header variants | `name`, ` COUNT ` reversed; UTF-8 BOM; Moxfield's 13-column quoted header | imports | — |
| E14-REQ-07/08/10 | Bad rows | blank name, unknown name, several-card name, counts `0` `-1` `2.5` `x` | good rows stored; each bad row listed with row number and reason `blank_name`/`unknown_card`/`several_cards`/`bad_count` | skip row |
| E14-REQ-10 | Many bad rows | 60 bad rows; one 300-char name | 50 listed, limit 50 stated, 10 counted unlisted; name cut to 100 | skip rows |
| E14-REQ-06 | Replace | second import of another file | only the second file's cards | — |
| E14-REQ-06 | Nothing to store | all rows bad; header-only file | `nothing_stored`, reason given; old collection unchanged | keep old |
| E14-REQ-11 | Rejected | missing path; non-UTF-8; >10 MB; `Name` twice; header `Tradelist Count`+`Name` | `rejected`, `rejected_check` names the check; old collection unchanged; no file content in the answer | store nothing |
| E14-REQ-12 | Write fails partway | trigger aborts an insert | `error`; old collection as it was | rollback |
| — | Card database first | empty card database | `database_not_initialized` from both tools; nothing stored | — |
| — | Older database | collection tables dropped | first import creates them and stores | — |
| E14-REQ-13 | Refresh | collection imported, refresh moves the owned card's row | count unchanged; reconcile reports 1 row deleted, 1 deck ref repointed | — |
| E14-REQ-15, INV-4 | Lookup | `include_owned` on owned / unowned card | `found` with count (or 0) and `collection_imported_at` | — |
| E14-REQ-15 | Ambiguous | `include_owned`, `bolt` | `ambiguous`; no count | — |
| E14-REQ-17 | Nothing imported | `include_owned`, no collection | `collection_not_imported`, no card, message names `import_collection` | — |

</frozen-after-approval>

## Code Map

- `src/data/importers/scryfall.py:196` `reconcile_oracle_identities` -- moves a card's row when the canonical printing shifts; repoints only `deck_cards`. Not edited: the collection keys on `oracle_id` with no FK to `cards`, so the reconcile never sees it.
- `src/data/importers/transformers.py:240` -- every stored card row has a non-null `oracle_id` (rows without one are rejected), so the key is always present.
- `src/data/database.py:22-35` -- the `# noqa: F401` model imports; add the new models there so `create_all` makes the tables on fresh databases.
- `src/data/import_state.py`, `src/data/models/combo.py:115` `ComboSnapshotMetaModel` -- precedents: `sqlite_master` probe for a missing table; single-row meta table pinned `id = 1`.
- `src/data/repositories/card.py:209` `resolve_name` -- the one resolver; `NameResolution.status` is `found`/`ambiguous`/`not_found`.
- `src/data/repositories/__init__.py` -- export the new repository.
- `src/mcp_server/tools/card_lookup.py` -- `lookup_card` + `CardLookupResult`; extend, keep existing order (blank name, then database check).
- `src/mcp_server/tools/deck_import.py:117` `DeckImportResult` -- result-model style to follow.
- `src/mcp_server/tools/messages.py` -- shared copy; add `COLLECTION_NOT_IMPORTED_MESSAGE`.
- `src/mcp_server/server.py:234` -- register `import_collection` under `_in_session`; add `include_owned` to `lookup_card_by_name`.
- `tests/unit/companion/test_import_boundary.py:74,697,722` -- add the write method to `_REPO_WRITE_METHODS`, reads to `_REPO_READ_METHODS`, the class to `_PINNED_REPOSITORIES`.
- Tool inventories to extend (29 tools): `tests/integration/mcp_server/test_infrastructure_failures.py` (`_tool_calls` needs a real CSV path; counts 28→29), `tests/integration/test_mcp_tools.py:2180` `ROUND_TRIPPED` + a round trip, `tests/integration/test_build_plugin.py:280`.
- `tests/integration/data/test_scryfall_import_e2e.py:379-476` -- `_snapshot_b`, `_SHARED_ORACLE_ID`, `create_om1_spm_cards`, `import_through_orchestrator`: the refresh-moves-a-row harness.
- `tests/integration/conftest.py` `seeded_card_db` -- Lightning Bolt, Thunderbolt, Counterspell (`bolt` is several cards).
- `tests/integration/test_migrations.py` -- migration test precedent (default-path database under `tmp_path`).

## Tasks & Acceptance

**Execution:**
- [x] `src/data/models/collection.py` -- `OwnedCardModel` (`owned_cards`: `oracle_id` String PK, `quantity` Integer NOT NULL, CHECK `quantity >= 1`) and `CollectionMetaModel` (`collection_meta`: `id` pinned 1 by CHECK, `imported_at` DateTime, `cards` Integer, `copies` Integer); `COLLECTION_TABLES` tuple. Register both in `src/data/database.py` with `# noqa: F401`.
- [x] `src/data/schemas/collection.py` -- `CollectionState` (imported_at aware UTC, naive coerced to UTC; cards; copies).
- [x] `src/data/repositories/collection.py` -- `CollectionRepository`: `ensure_collection_tables()` (create_all on `COLLECTION_TABLES`, checkfirst); `replace_collection(counts, imported_at) -> CollectionState` (ensure tables, delete all, bulk insert, replace meta row, commit; rollback and re-raise on `IntegrityError`/`DatabaseError`); `get_collection_state() -> CollectionState | None` (None when the meta table is absent or empty, via `sqlite_master` probe); `get_owned_count(oracle_id) -> int` (0 when absent). Export from `__init__.py`.
- [x] `src/mcp_server/tools/collection_import.py` -- `import_collection(session, path)` and `CollectionImportResult`. Order: database check; file checks (blank/missing path → `missing`; stat size >10,000,000 bytes (10 MB; 10 MiB before review F7) → `too_large`; OSError/ValueError → `unreadable`; decode `utf-8-sig` failure → `not_utf8`; `csv.Error` → `unreadable`; header → `bad_header`); rows; resolve (cached per stripped name); `nothing_stored` or replace. Statuses `ok`, `nothing_stored`, `rejected`, `database_not_initialized`, `error`.
- [x] `src/mcp_server/tools/card_lookup.py` + `messages.py` -- `include_owned` param; `collection_not_imported` status; `owned_count` and `collection_imported_at` fields excluded from serialization when None.
- [x] `src/mcp_server/server.py` -- register `import_collection(path)` (LLM-facing docstring: columns, rules, statuses; no game-client text) and the lookup option.
- [x] `scripts/migrate_add_owned_cards.py` -- async `migrate()` over `create_engine()` calling `ensure_collection_tables`; idempotent; logging configured only under `__main__`.
- [x] `tests/unit/companion/test_import_boundary.py` -- classify the new methods; pin the class. Prove the ban fires on `replace_collection` with `probe_harness --expect-red`.
- [x] `tests/integration/mcp_server/test_import_collection_tool.py` -- every matrix row except refresh and migration, through the MCP client; plus INV-3: a lookup without `include_owned` has exactly the keys `status`, `card`, `matches`, `message`, with and without a collection imported.
- [x] `tests/integration/data/test_scryfall_import_e2e.py` -- E14-REQ-13 refresh test.
- [x] `tests/integration/test_migrations.py` -- the collection migration on a pre-epic database, run twice.
- [x] Tool-inventory tests listed in the Code Map -- add `import_collection`.
- [x] Skills (`magic-deckbuilding`, `synergy-discovery`, `format-legality`, `mana-curve-analysis`) -- lookup row gains `include_owned?` and `collection_not_imported`; one `import_collection` row or line. Grep `companion` skill too.
- [x] `README.md` -- capability row and a short "Your collection" section: columns, `import_collection`, replace and skip rules, a Moxfield collection export imports as it is.
- [x] `CHANGELOG.md` -- Unreleased `### Added` entry.
- [x] `uv run python -m scripts.build_plugin` -- regenerate `plugin/`.

**Acceptance Criteria:**
- WHEN the Verify scenario runs (made-up Moxfield-shaped CSV, then `include_owned` lookup on a card named twice), the lookup shall answer the summed count and the import time.
- The full Python gate shall pass.

## Implementation Notes

- Owned count and import time sit at the top level of `CardLookupResult` (`owned_count`, `collection_imported_at`), not on `Card`: `Card` is the companion's OpenAPI `response_model`, and the counts stay out of the companion (Never list). Both use `exclude_if`, so a lookup that does not ask serializes exactly `status`, `card`, `matches`, `message` (test pins it, with and without a collection).
- `collection_not_imported` is checked after the database check and before name resolution, so it answers with no card for any name.
- File read and CSV parse run in `asyncio.to_thread`; a rejection is a `_Rejection` value, never a string, so no file text can pass for a check name.
- Row numbering: records are numbered by position among all records, blank ones included (row 1 is the first record); blank records are not rows. `test_a_blank_line_shifts_no_row_number` pins it with a blank line above the header and one above a bad row.
- Only a regular file is read: after the `exists()` check, anything that is not `is_file()` (a directory, FIFO, device such as `/dev/stdin`) is `unreadable` without opening it (triage #1). No FIFO test: not portable to Windows; the directory test covers the branch.
- The failed-write arm re-raises `PROGRAMMING_ERRORS` first and words its message with `infrastructure_error_message(exc)` (driver reason, lock/retry hint) followed by "Nothing was stored. The stored collection is unchanged." (triage #4).
- `pydantic>=2.12` in `pyproject.toml` (the floor `exclude_if` needs); `uv.lock` changed only in the specifier (triage #2).
- A directory path reaches `unreadable`; an empty file (no records at all) is `bad_header`; a header-only file, or one whose records below the header are all blank, is `nothing_stored`.
- `csv.Error` is reached in the tests by a field past the stdlib's 131,072-character limit.
- `import_collection` carries `destructiveHint=True`, like the two other tools that replace local state.
- The migration test strips both collection tables from the current schema and asserts the script recreates the model's own DDL, leaves the three existing tables untouched, and keeps a stored row on the re-run.
- README, `docs/plugin-structure.md` and the infrastructure-failure test say 29 tools.
- Write-guard proof, with `await repo.replace_collection({}, None)` planted in `src/companion/app/deps.py` (tree staged first; reverted with `git checkout`, `git diff --exit-code` clean). Harness proof line:
  `full suite (-m 'not integration'): 4041 collected, 1 failed, 0 errored, exit 1` / `RED    tests/unit/companion/test_import_boundary.py::TestWriteGuard::test_companion_package_contains_no_write_path`

## Plan Change Log

- 2026-12-20, build: the count bound is applied to the collection's running total of copies, not only to the card's sum. `collection_meta.copies` is an INTEGER too, so a file whose per-card sums each fit could still overflow the total and fail the write with an `OverflowError` (an MCP `isError`, not a status). A row that would push the total past 2^63-1 is skipped as `bad_count`; this also covers the planned per-card rule, since a card's sum never exceeds the total.
- 2026-12-20, review fix (triage #3): "a wholly empty record is not a row and is not counted" is read as: such a record (every field blank, `,,` included) is not in `rows_read` and is never listed, but it keeps its position: every record is numbered by its position among all records the CSV reader yields, blank ones included, the first record being row 1, so a blank line shifts no row number. The header is the first record that is not wholly empty. (The first build dropped blank records before numbering, which shifted every later row number.)

## Review Triage Log

**Pass 1 (quick lens), 2026-12-20:** 4 findings: high 0, medium 1, low 3, false 0, maybe-false 0. All routed `patch`.

| # | Finding | Verdict | Route | Evidence / action |
|---|---------|---------|-------|-------------------|
| 1 | `_read_text` accepts non-regular files; a FIFO or `/dev/stdin` passes `exists()` and `st_size` 0, then blocks in `read()` | medium | patch | Confirmed: only `exists()` and size checks precede `open().read()`. On stdio, `/dev/stdin` is the protocol pipe. Fix: reject `not is_file()` as `unreadable`. |
| 2 | `exclude_if` needs pydantic 2.12; `pyproject.toml` declares `>=2.0.0` | low | patch | Confirmed: `pyproject.toml:31` reads `pydantic>=2.0.0`, and only `uv.lock` pins 2.12.0. A non-lock install on an older pydantic would break INV-3. Fix: raise the floor, relock, rebuild the plugin. |
| 3 | Blank records are filtered before numbering, so a blank line shifts the reported row numbers | low | patch | Confirmed: `_parse` filters, then `enumerate(records[1:], start=2)`. The Design Notes promise spreadsheet numbering. Fix: number by position among all records; blank ones are still not rows. |
| 4 | The failed-write arm returns a fixed message (no driver reason, no lock hint) and swallows `ProgrammingError` | low | patch | Confirmed: `except DatabaseError` catches SQLAlchemy's `ProgrammingError`, which `failures.py` re-raises on purpose. A WAL write lock during a refresh is reachable, and its message has no retry hint. The deck tools share the same pattern. Fix: re-raise `PROGRAMMING_ERRORS` and build the message with `infrastructure_error_message`. |

## Design Notes

**Refresh survival (E14-REQ-13):** counts key on `cards.oracle_id`, which a refresh never changes, with no foreign key to `cards`. A moved row leaves the count untouched and the reconcile's FK-guarded delete never meets a reference, so `reconcile_oracle_identities` stays as it is. The rejected alternative, a `card_id` FK repointed and summed inside the reconcile, adds a third merge path to a function that already has two.

**Row numbers** count CSV records with the header as row 1, so the first data row is row 2, as in a spreadsheet. A wholly empty record is not a row and is not counted. (Built as: numbered by position among all records, blank ones included; see Plan Change Log.)

**Count parsing:** strip, then `^\d+$`, then strip leading zeros, then at most 19 digits and ≤ 2^63−1, then ≥ 1. The digit bound is SQLite's INTEGER range: a longer count could not be stored. Leading zeros are stripped before both the bound and `int()`, because Python counts them toward its 4,300-digit limit on `int()` of a string; measuring the stripped string but converting the unstripped one let a zero-padded count crash the import (review F1). It is a storage limit, not a cap on counts. A row whose addition would push a card's sum past 2^63−1 is skipped as `bad_count`.

**No echo:** rejection messages are fixed strings. They never carry exception text, because `UnicodeDecodeError` quotes the offending bytes.

**INV-3 serialization:** `Field(default=None, exclude_if=lambda v: v is None)` (pydantic 2.12). FastMCP's `model_dump(mode="json")` then emits no new keys.

**Table creation on an old database:** `replace_collection` runs `create_all(tables=COLLECTION_TABLES)` before the delete. On SQLite the DDL autocommits ahead of the DML transaction, which is harmless: an empty table without a meta row reads as nothing imported.

## Verification

**Commands:**
- `uv run pytest tests/integration/mcp_server/test_import_collection_tool.py tests/integration/data/test_scryfall_import_e2e.py tests/integration/test_migrations.py tests/integration/mcp_server/test_infrastructure_failures.py tests/integration/test_mcp_tools.py tests/integration/test_build_plugin.py tests/integration/mcp_server/test_card_lookup_tool.py tests/unit/companion/test_import_boundary.py` -- expected: all pass
- `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src/`, `uv run mypy src/ --platform win32`, `uv run pytest -m "not integration"` -- expected: clean
- `uv run python -m scripts.probe_harness --expect-red '<companion write-guard node id>'` with a planted `replace_collection` call -- expected: red proof line; revert checked with `git diff --exit-code`

## Code Review

### 2026-12-20

**Code review complete.** 1 `decision-needed`, 8 `patch`, 2 `defer`, 17 rejected. Lenses: blind-hunter, edge-case-hunter, verification-gap, intent-alignment (all ran; the generated `plugin/` mirror was left out of the reviewed diff).

- [x] [Review][Decision] The coach is never told to use owned counts — the four skills name `import_collection` and `include_owned` but no workflow step tells the coach to use them when the user asks about cards they own. Options: (a) add one workflow line to `magic-deckbuilding` now; (b) leave usage guidance to story 3. Recommended: (a) — one line makes this story useful on its own, and story 3 extends it. Brad chose (a), 2026-12-20; applied.
- [x] [Review][Patch] A count padded with leading zeros past 4,300 digits gets past the 19-digit bound and `int()` fails the whole import; also correct this plan's claim about the bound [src/mcp_server/tools/collection_import.py:_parse_count]
- [x] [Review][Patch] No test covers a row too short to reach its `Name` or `Count` column [src/mcp_server/tools/collection_import.py:_cell]
- [x] [Review][Patch] No test pins that a failed write names the database's reason without echoing the SQL [tests/integration/mcp_server/test_import_collection_tool.py:test_a_write_that_fails_partway_leaves_the_old_collection]
- [x] [Review][Patch] `~` and relative paths answer `missing` with no hint to give the full path [src/mcp_server/tools/collection_import.py:_read_text]
- [x] [Review][Patch] The size limit is 10 MiB, but the requirement and all user text say 10 MB [src/mcp_server/tools/collection_import.py:MAX_FILE_BYTES]
- [x] [Review][Patch] `bad_header` doesn't say the file must be comma-separated [src/mcp_server/tools/collection_import.py]
- [x] [Review][Patch] User-facing `bad_count` descriptions leave out "too large to store" [src/data/schemas/collection.py, src/mcp_server/server.py, README.md, the four skills]
- [x] [Review][Patch] The CHANGELOG doesn't mention the raised pydantic minimum (2.12) [CHANGELOG.md]
- [x] [Review][Defer] Import speed at a realistic collection size is unmeasured [src/mcp_server/tools/collection_import.py] — deferred: maybe-false; if true, medium (a client timeout on a large collection). Settle by timing a made-up 5,000-name import.
- [x] [Review][Defer] The skills' lookup row omits `database_not_initialized` [.claude/skills/*/SKILL.md] — deferred: pre-existing.


Probe proofs for the patches (`uv run python -m scripts.probe_harness --expect-red '<node id>'`, tree staged, each plant reverted and checked with `git diff --exit-code`; harness exit 0 each time):

- F1, `_parse_count` measuring the stripped digits but converting the unstripped ones:
  `full suite (-m 'not integration'): 4049 collected, 2 failed, 0 errored, exit 1`
  RED `tests/integration/mcp_server/test_import_collection_tool.py::test_a_count_with_leading_zeros_is_stored_as_its_value[zeros-past-pythons-int-digit-limit]`, `tests/integration/mcp_server/test_import_collection_tool.py::test_a_count_sqlite_cannot_store_is_a_bad_count[zero-padded-past-sqlite-integer]`
- F2, `_cell` indexing without the length check:
  `full suite (-m 'not integration'): 4049 collected, 2 failed, 0 errored, exit 1`
  RED `tests/integration/mcp_server/test_import_collection_tool.py::test_a_row_that_ends_before_its_column_is_skipped_and_the_rest_stored[ends-before-name]`, `[ends-before-count]`
- F4, `Path(path)` without `expanduser()`:
  `full suite (-m 'not integration'): 4049 collected, 1 failed, 0 errored, exit 1`
  RED `tests/integration/mcp_server/test_import_collection_tool.py::test_a_path_starting_with_a_tilde_is_read_from_the_home_folder`
- F7, `MAX_FILE_BYTES` back at 10 MiB:
  `full suite (-m 'not integration'): 4049 collected, 1 failed, 0 errored, exit 1`
  RED `tests/integration/mcp_server/test_import_collection_tool.py::test_a_rejected_file_names_its_check_stores_nothing_and_echoes_nothing[over-10-mb]`

Rejected:
- Partial-name matches stored as that card (two lenses): settled by Brad's 2026-12-19 decision.
- The replace answer gives no sign of what it overwrote: a new feature, beyond intent.
- More `include_owned` test cases (not-found, format-hidden, blank name): no defect.
- Placeholder zeros in rejected answers: low; the fix adds complexity.
- An import landing between the lookup's two reads: low; the fix adds complexity.
- A path swapped for a pipe between the check and the read: low; the fix adds complexity and it doesn't apply on Windows.
- Counts over 2^63-1 skipped: a storage limit, already recorded in this plan.
- Owned count on the answer rather than the card: false; the ambiguous test pins the answer's keys.
- An empty file rejected rather than "nothing stored": a defensible reading.
- Refresh tested through the importer: the same path the refresh tool runs.
- Old-database and migration tests simulate the old schema: equivalent to a real pre-epic database.
- INV-3 pinned only for a found card: existing tests cover the other answers.
- Old-database write-failure path untested: low; leftover empty tables are invisible to readers.
- No permission-denied file test: low; hard to set up on Windows.
- `import_collection` rows in format-legality and mana-curve-analysis: false; E14-REQ-18 asks for them.
- Header case-folding and the resolver cache key: no defect.

### 2026-12-20 — Greptile review 1 (PR #153, 4/5)

- [x] [Greptile][Patch] An unclosed quote made the lenient CSV reader fold every later row into one cell, so the import reported success and dropped those cards. The reader is now `strict=True`, so broken quoting is rejected as `unreadable` and the old collection is kept [src/mcp_server/tools/collection_import.py:_parse]. New cases: `unclosed-quote` and `text-after-closing-quote` in `test_a_rejected_file_names_its_check_stores_nothing_and_echoes_nothing`.
  Probe proof: `full suite (-m 'not integration'): 4051 collected, 2 failed, 0 errored, exit 1` (RED `[unclosed-quote]`, RED `[text-after-closing-quote]`; harness exit 0, revert clean).
