---
title: 'Searches show and filter on owned counts'
type: feature
ticket: '3'
created: '2026-12-20'
status: review
baseline_revision: '106441c234bc230f487a848fe12f916e4e0f679a'
route: full
route_source: auto
risk: medium
review: ''
review_source: ''
lenses_ran: []
review_loop_iteration: 0
context:
  - _bmad-output/initiative-artificial-planeswalker/tickets/epic-owned-cards/tickets/story-searches-show-and-filter-on-owned-counts.md
  - _bmad-output/initiative-artificial-planeswalker/tickets/epic-owned-cards/epic-owned-cards.md
  - src/mcp_server/tools/card_search.py
  - src/mcp_server/tools/semantic_search.py
  - src/mcp_server/tools/find_similar.py
  - src/mcp_server/tools/card_lookup.py
  - src/mcp_server/tools/messages.py
  - src/mcp_server/server.py
  - src/data/repositories/card.py
  - src/data/repositories/collection.py
  - src/data/schemas/card.py
  - src/search/query.py
  - tests/integration/search/test_rag_eval.py
  - tests/integration/mcp_server/test_filtered_semantic_fill.py
  - .github/workflows/recall-eval.yml
  - ui/src/api/openapi.json
  - README.md
  - .claude/skills/magic-deckbuilding/SKILL.md
  - .claude/skills/synergy-discovery/SKILL.md
  - .claude/skills/format-legality/SKILL.md
  - .claude/skills/mana-curve-analysis/SKILL.md
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** E14-REQ-14, E14-REQ-16, E14-REQ-17, E14-REQ-18; INV-1, INV-2, INV-3, INV-4, INV-5

**Problem:** Story 14.2 stores owned counts but only `lookup_card_by_name` reads them, so a search can neither show what the operator owns nor keep to it.

**Approach:** `search_cards`, `semantic_search_cards` and `find_similar_cards` gain `include_owned` and `owned_only`. Asked, each reads the collection story 2 stores (keyed on Oracle id), puts `owned_count` on each `cards` entry and `collection_imported_at` once on the answer; `owned_only` filters inside the existing query (the relational WHERE, or the hybrid query's JOIN-side `passes` column, so the semantic widening and its cap note apply unchanged).

## Boundaries & Constraints

**Always:** INV-1 (counts only from the imported collection), INV-2 (every fixture made up; no real export or `Player.log` read, quoted or committed), INV-3 (a search that omits both options or sets both false serializes exactly as before, with or without a collection: no new keys), INV-4 (every answer that read the collection carries `collection_imported_at`, `empty` included), INV-5 (no README, skill or docstring text on getting a list out of a game client; README names Moxfield only). Names: `include_owned`, `owned_only`, `collection_not_imported`; `owned_only` alone also shows counts. Status order `invalid`, `database_not_initialized`, `index_unavailable`, `collection_not_imported`; the collection check precedes seed resolution. KNN stays inside `asyncio.to_thread` on its own connection, with `k` bound and `_MAX_LIMIT` 50. The companion's card schemas (`Card`, `CardSummary`) gain no field; `npm run gen:api` regenerates with no diff. Every existing tool test passes unchanged.

**Never:** owned counts on deck-reading tools (`load_deck`, `validate_deck`, analysis tools); any change to `import_collection`; anything under `src/companion/` reading the collection; ranking only owned cards or a second semantic query path; changing the cap-note wording; a game client, Arena ids, extraction guidance.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E14-REQ-14, INV-4 | Counts | made-up collection; each search with `include_owned`, results mixing owned and unowned | every `cards` entry has `owned_count` (unowned 0); `collection_imported_at` once | — |
| E14-REQ-14 | Seed | `find_similar_cards`, `include_owned`, owned seed; then an ambiguous seed name | seed carries `owned_count`; `ambiguous` `matches` carry none | — |
| E14-REQ-16 | Owned only | each search, `owned_only`, `include_owned` omitted | only owned cards, each with its count; import time on the answer | — |
| E14-REQ-16 | Owned totals | `search_cards`, `owned_only`, small `page_size` | `total_count` and `total_pages` count owned cards only | — |
| E14-REQ-16 | Unowned seed | `find_similar_cards`, `owned_only`, seed not owned | owned alternatives returned | — |
| E14-REQ-16 | Past the window | owned-only semantic search; owned matches past the nearest 200 | returned | — |
| E14-REQ-16 | Short at cap | fewer owned matches than `limit` within the nearest 4,096 | short `ok`; message ends with the cap note | — |
| E14-REQ-16, INV-4 | Empty owned | owned-only search whose filters leave no owned card | `empty`; message says the owned-only filter was on; import time on the answer | — |
| E14-REQ-17 | Nothing imported | each search with `include_owned`, then `owned_only`, no collection | `collection_not_imported`; no cards; no seed; message names `import_collection` | — |
| E14-REQ-17 | Status order | nothing imported plus an invalid filter; empty card database; unbuilt index | `invalid`; `database_not_initialized`; `index_unavailable` | — |
| INV-3 | Not asked | each search without the options, with and without a collection | exactly the keys it carried before | — |
| Recall | Owned eval case | recall eval with a made-up collection holding the expected card | the card is found among owned results; target hit rate unchanged | — |

</frozen-after-approval>

## Code Map

- `src/data/repositories/collection.py` -- `CollectionRepository` (`get_collection_state`, `get_owned_count`); add async `get_owned_counts(oracle_ids) -> dict[str, int]` and module-level sync `collection_state_on_connection(conn)` / `owned_counts_on_connection(conn, oracle_ids)` for the sqlite-vec tools (precedent: `resolve_name_on_connection` in `card.py`, `is_import_in_progress_sync` in `import_state.py`; same `sqlite_master` probe on `collection_meta`). `imported_at` is stored naive UTC text; `CollectionState` parses and makes it aware.
- `src/data/models/collection.py` -- `OwnedCardModel` (`owned_cards.oracle_id`, `quantity`); tables made by `init_database`.
- `src/data/repositories/card.py:455` `search_advanced` -- add `owned_only: bool = False` → `CardModel.oracle_id.in_(select(OwnedCardModel.oracle_id))` before `_apply_unique_oracle_filter`, so the count query counts owned cards only. Returns full `Card` (has `oracle_id`).
- `src/search/query.py:331` `hybrid_search` -- add `owned_only: bool = False` → an `outer_clauses` entry `c.oracle_id IN (SELECT oracle_id FROM owned_cards)` (no bind). The widening loop and `cap_reached` need no change. `CardHit.oracle_id` is already there.
- `src/mcp_server/tools/card_search.py` -- `CardSearchResult`; add `SearchCardSummary(CardSummary)` with `owned_count` excluded when None; `collection_imported_at` field; status literal; options.
- `src/mcp_server/tools/semantic_search.py` -- `SemanticCardHit` gains `owned_count` (excluded when None) beside `distance`; `SemanticSearchResult` gains `collection_imported_at` and the status.
- `src/mcp_server/tools/find_similar.py` -- `SimilarCardsResult.seed` becomes `SearchCardSummary | None`; `matches` stays `CardSummary`; collection check after the index guard, before `_resolve_seed`; `owned_only` into `hybrid_search` (seed exclusion unchanged).
- `src/mcp_server/tools/messages.py` -- reuse `COLLECTION_NOT_IMPORTED_MESSAGE`, `semantic_cap_note` (unchanged); add `owned_note(imported_at, owned_only)`.
- `src/mcp_server/tools/card_lookup.py` -- story 2's pattern to mirror (`exclude_if`, state read once, message wording).
- `src/mcp_server/server.py:314,1298,1373` -- the three registrations: params and LLM-facing docstrings.
- `tests/unit/companion/test_import_boundary.py:705` `_REPO_READ_METHODS` -- add `get_owned_counts`.
- `tests/integration/conftest.py` `seeded_vec_db` (four vec cards, `FakeEmbedder`), `seeded_card_db` (Bolt, Thunderbolt, Counterspell); `tests/fixtures/embedder.py` `seed_ranked_cards`/`RankedEmbedder` (window fixtures); `tests/integration/mcp_server/test_import_collection_tool.py` `_call` (MCP client round trip).
- `tests/integration/search/test_rag_eval.py` -- raw-SQL `cards` table in a module fixture; add the two collection tables and a made-up collection, plus one owned-only case; `TARGET_HIT_RATE` untouched.
- `.github/workflows/recall-eval.yml` -- add `src/data/repositories/collection.py` and `src/data/schemas/collection.py` to the search paths (the semantic tools now import them directly).
- Ui: `CardSummary` reaches the companion nested in `DeckCardSummary`; `SemanticCardHit` and the result models are not in `ui/src/api/openapi.json`.

## Tasks & Acceptance

**Execution:**
- [x] `src/data/repositories/collection.py` -- `get_owned_counts`, `collection_state_on_connection`, `owned_counts_on_connection` (empty input → `{}`; ≤50 ids bound as parameters).
- [x] `src/data/repositories/card.py` -- `search_advanced(owned_only=...)`.
- [x] `src/search/query.py` -- `hybrid_search(owned_only=...)`; docstring.
- [x] `src/mcp_server/tools/messages.py` -- `owned_note`.
- [x] `src/mcp_server/tools/card_search.py`, `semantic_search.py`, `find_similar.py` -- options, status, fields, check order, messages.
- [x] `src/mcp_server/server.py` -- params and docstrings (statuses, fields, the cap fallback to `search_cards` with `owned_only`).
- [x] `tests/unit/companion/test_import_boundary.py` -- classify `get_owned_counts`.
- [x] `tests/integration/mcp_server/test_owned_searches.py` -- every matrix row but Recall, through the MCP client (window rows on the sync helpers, as `test_filtered_semantic_fill.py`); INV-3 key pins per tool with and without a collection.
- [x] `tests/integration/search/test_rag_eval.py` -- owned-only case.
- [x] `.github/workflows/recall-eval.yml` -- paths.
- [x] Skills (`magic-deckbuilding`, `synergy-discovery`, `format-legality`, `mana-curve-analysis`) -- search rows name `include_owned?`, `owned_only?`, `collection_not_imported`, `database_not_initialized`; lookup row names `database_not_initialized`; the cap fallback line; `magic-deckbuilding` coaching line to set `owned_only`. Grep `companion`.
- [x] `README.md` -- collection section names the searches' two options.
- [x] `CHANGELOG.md` -- Unreleased `### Added`.
- [x] `uv run python -m scripts.build_plugin` -- regenerate `plugin/`.
- [x] Probe proofs for the new guards (owned filter in `hybrid_search`, in `search_advanced`, INV-3 exclusion on `SemanticCardHit.owned_count`).

**Acceptance Criteria:**
- WHEN the Verify scenario runs (made-up collection, `semantic_search_cards` with `owned_only` for a description of an owned card), the answer shall list that card among owned cards only, each with `owned_count`, and give `collection_imported_at`.
- The full Python gate, the relevant integration tests and the model-backed recall tests shall pass; `npm run gen:api` shall leave no diff.

## Implementation Notes

- `get_owned_counts` / `owned_counts_on_connection` return one entry per distinct id asked (0 when not held), so callers index them directly; ids are bound as parameters.
- `owned_note` goes before the cap note; the cap note is untouched (`test_owned_only_short_at_the_cap_says_so_after_the_owned_note` pins the order). On find-similar's seed-echoing `not_found` (nothing searched) the note is the plain counts sentence even with `owned_only`.
- `find_similar`'s `_summary_from_row` takes the summary class: the seed is built as `SearchCardSummary`, `matches` stay `CardSummary`.
- `recall-eval.yml` also lists `src/data/models/collection.py`: the eval test now imports it directly (it creates the collection tables from the model's DDL), which the file's own path rule covers. Small addition beyond the Code Map's two paths.
- The `import_collection` docstring still says only the lookup reads counts back; left as is under "Never: any change to `import_collection`".
- Verification, 2026-12-20: plan command 1 249 passed; model-backed recall run 6 passed (`TARGET_HIT_RATE` unchanged at 0.9); full `uv run pytest` 4133 passed, 2 skipped; ruff, ruff format, mypy (both platforms) clean; pre-commit on the changed files clean; `npm run gen:api` left `ui/src/api` with no diff.
- Probe proofs (each revert checked with `git diff --exit-code` on the staged file):
  - `hybrid_search` owned clause removed: `full suite (-m 'not integration'): 4090 collected, 8 failed, 0 errored, exit 1` (all eight in `test_owned_searches.py`, both semantic tools and both window cases).
  - `search_advanced` owned clause removed: `full suite (-m 'not integration'): 4090 collected, 3 failed, 0 errored, exit 1` (the three `search_cards` owned-only cases).
  - `SemanticCardHit.owned_count` without `exclude_if`: `full suite (-m 'not integration'): 4090 collected, 4 failed, 0 errored, exit 1` (the four INV-3 key-pin cases).
  - Baseline: `full suite (-m 'not integration'): 4090 collected, 0 failed, exit 0`.

## Plan Change Log

## Review Triage Log

## Design Notes

**Where the count goes.** `search_cards` cards and the find-similar seed become `SearchCardSummary`, a `CardSummary` subclass with `owned_count: int | None = Field(default=None, exclude_if=lambda v: v is None)`. Subclassing leaves `CardSummary` (which the companion serves inside `DeckCardSummary`) unchanged, and `exclude_if` keeps INV-3's serialized keys exact. `SemanticCardHit` takes the same field beside `distance`. `collection_imported_at` sits at each result's top level, set on every answer past the collection check that read the collection (`ok`, `empty`, and find-similar's seed-echoing `not_found`); `ambiguous`/unresolved answers carry neither.

**Counts after the query, not in it.** The page or hit list is at most 50 cards; one `WHERE oracle_id IN (...)` read maps them to counts (0 when absent). This leaves `CardHit`, the KNN SQL row shape and `search_advanced`'s return type alone; `owned_only` is the only query change.

**Messages.** `owned_note` appends one sentence when the collection was read: "Owned counts are from the collection imported at <iso>." or, with `owned_only`, "The owned-only filter was on: only cards in the collection imported at <iso> were searched." It goes before the cap note, which stays word for word; the skills and the tool docstrings send a short owned-only semantic answer to `search_cards` with `owned_only`.

**Repetition.** The three tools already repeat their validation and projection; each adds the same three-line collection check. Kept repeated, matching the existing per-tool style, rather than a shared helper across the async and sync tools.

## Verification

**Commands:**
- `uv run pytest tests/integration/mcp_server/test_owned_searches.py tests/integration/mcp_server/test_import_collection_tool.py tests/integration/mcp_server/test_filtered_semantic_fill.py tests/integration/mcp_server/test_semantic_search_tool.py tests/integration/mcp_server/test_find_similar_tool.py tests/integration/mcp_server/test_card_search_tool.py tests/integration/test_mcp_tools.py tests/integration/test_build_plugin.py tests/unit/companion/test_import_boundary.py` -- expected: all pass
- `FASTEMBED_CACHE_DIR="$LOCALAPPDATA/artificial-planeswalker/fastembed_cache" uv run pytest -m integration tests/integration/search/ tests/integration/mcp_server/test_semantic_search_tool.py tests/unit/search/test_index_builder.py` -- expected: all pass, `TARGET_HIT_RATE` unchanged
- `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src/`, `uv run mypy src/ --platform win32`, `uv run pytest -m "not integration"` -- expected: clean
- `npm run gen:api` from `ui/` -- expected: `git diff --exit-code ui/src/api` clean
- `uv run python -m scripts.probe_harness --expect-red '<node id>'` per planted guard -- expected: red proof line; revert checked with `git diff --exit-code`

## Code Review

### 2026-12-21

**Code review complete.** 1 `decision-needed`, 6 `patch`, 2 `defer`, 13 rejected. Lenses: blind-hunter, edge-case-hunter, verification-gap, intent-alignment (all ran; the generated `plugin/` mirror was left out of the reviewed diff), plus the builder's two flagged items.

- [x] [Review][Decision] (Brad chose (a), 2026-12-21; applied) The `import_collection` tool description says only `lookup_card_by_name` reads counts back — the agent reads this text, and it now leaves out the three searches. Options: (a) one-sentence docstring edit naming the searches' `include_owned` / `owned_only`, no behaviour change; (b) leave it, per the story's "no change to `import_collection`" boundary. Recommended: (a) — the boundary is about behaviour, and stale tool text misleads the caller.
- [x] [Review][Patch] No test covers `find_similar_cards`' seed-found-but-not-indexed `not_found` with `include_owned` or `owned_only` (seed count, import time, plain counts sentence) [src/mcp_server/tools/find_similar.py:428]
- [x] [Review][Patch] Nothing pins that `find_similar_cards` checks the collection before resolving the seed (ambiguous and unknown names with nothing imported) [src/mcp_server/tools/find_similar.py:406]
- [x] [Review][Patch] The owned-only recall case can't fail on ranking: `DEFAULT_K` 5 returns all 4 owned cards in any order [tests/integration/search/test_rag_eval.py]
- [x] [Review][Patch] An empty owned-only answer never suggests dropping `owned_only` [src/mcp_server/tools/messages.py]
- [x] [Review][Patch] The skills' fallback to `search_cards` with `owned_only` doesn't say how to turn the description into filters, or that results come back unranked [.claude/skills/*/SKILL.md]
- [x] [Review][Patch] The recall eval's import time is hand-typed and only checked for not-None [tests/integration/search/test_rag_eval.py]
- [x] [Review][Defer] No guard enforces that the companion never reads the collection [tests/unit/companion/test_import_boundary.py] — deferred: pre-existing since story 14.2's reads; the rule holds in today's code.
- [x] [Review][Defer] The skills and the `search_cards` docstring say `page_size` is silently capped at 50, but the tool answers `invalid` above 50 [.claude/skills/*/SKILL.md] — deferred: pre-existing wording.

Rejected:
- The collection reads aren't one snapshot, so an import landing mid-search could mismatch counts (three lenses): low, rarely visible, complex fix; consistent with story 14.2's review.
- The semantic empty message overstates what was searched: false.
- An explicit `include_owned=False` with `owned_only` is untested: false; it runs the same path as omitting it.
- `include_owned` and `owned_only` together are untested: no defect.
- The semantic tool's `counts.get` against find-similar's `counts[...]`: false; the missing-key case can't happen.
- Result-model status `Literal` order: no defect; a list order isn't a check order.
- The 51-id `IN` read is unbounded: false; it's documented, and the SQLite limit is 32766.
- INV-3 pinned for `ok` answers only: a defensible reading, accepted in 14.2.
- Existing test files edited: additive, and the story requires it.
- Window and cap cases run on the sync helpers: matches the story's Verification table.
- Find-similar's `ambiguous` and unresolved `not_found` carry no import time: defensible, consistent with the lookup.
- The plain counts sentence on find-similar's not-indexed `not_found` under `owned_only`: intentional and documented.
- The `plugin/` mirror missing from the reviewed diff: left out by design.

Probe proofs (tree staged before each plant; every revert checked with `git diff --exit-code`):
- F1 (removed `collection_imported_at` from find-similar's not-indexed `not_found`): `full suite (-m 'not integration'): 4096 collected, 2 failed, 0 errored, exit 1`; RED `test_find_similar_with_an_unindexed_seed_counts_the_seed_and_dates_the_answer[include_owned]` and `[owned_only]`; harness exit 0.
- F2 (moved the collection check after seed resolution): `full suite (-m 'not integration'): 4096 collected, 4 failed, 0 errored, exit 1`; RED `test_nothing_imported_find_similar_answers_before_resolving_the_seed[ambiguous-name-include_owned]`, `[ambiguous-name-owned_only]`, `[unknown-name-include_owned]`, `[unknown-name-owned_only]`; harness exit 0.
- F5 (removed the "Drop `owned_only`" hint): `full suite (-m 'not integration'): 4096 collected, 3 failed, 0 errored, exit 1`; RED `test_owned_only_with_no_owned_match_is_empty_and_says_the_filter_was_on[search_cards]`, `[semantic_search_cards]`, `[find_similar_cards]`; harness exit 0.
- F3: the recall case is `@pytest.mark.integration`, outside the harness's `-m 'not integration'` suite, so it was planted and run directly with pytest (not a harness proof). With owned-only results reversed in `semantic_search_cards`, `test_owned_only_query_finds_the_owned_expected_card` failed: `AssertionError: 'Murder' not first among the owned results: ['Sol Ring', 'Divination', 'Shock', 'Murder']`; the old membership assertion would have passed.
