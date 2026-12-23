---
title: 'Meaning-based searches rank close matches first and leave out non-game cards'
type: bugfix
ticket: '15'
created: '2026-12-23'
status: in-progress
baseline_revision: '9ff3718287774df53eabc31f5ce76d87f9479e16'
route: full
route_source: auto
risk: medium
review: ''
review_source: ''
lenses_ran: []
review_loop_iteration: 0
context:
  - AGENTS.md
  - _bmad-output/initiative-artificial-planeswalker/deferred-work.md
  - _bmad-output/backlog/bug-meaning-based-searches-rank-close-matches-below-loose-ones.md
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** BUG-01 … BUG-17 (ticket 15; no REQ/INV/OKR ids)

**Problem:** `semantic_search_cards` and `find_similar_cards` rank a card's name and type line above its rules text, index 4,245 non-game cards, and embed multi-faced cards without their face text, so Midnight Reaper misses the first page of every reproduction step (measured causes in the ticket's Notes, 2026-12-23).

**Approach:** Switch the embedding model to bge-base-en-v1.5 (768 dims), embed a multi-faced card's face rules text when its top-level text is empty, embed queries with the model's search instruction, and leave non-game cards out of the index; keep today's field order. A plain `build_search_index` recreates a wrong-dimension index and re-embeds every card (`B6-D3` option a); add the rank cases to the hermetic recall eval.

**Decision (Brad, 2026-12-23):** option B of the build's measurements, with BUG-04's bar moved from the 25 results to the first 30.

## Boundaries & Constraints

**Always:**
- A card is non-game iff a type word before the em dash on any face is one of Card, Token, Vanguard, Hero, Emblem, Scheme, Plane, Phenomenon, Conspiracy, Dungeon **and** it is legal or restricted in no format (BUG-07 holds by construction; measured: none of the 4,245 is legal anywhere).
- Non-game cards are never embedded; a build removes any vector of one already in the index (BUG-13 on a plain `build_search_index`). A non-game seed answers the existing seed-echoing `not_found`.
- Every KNN keeps its `k` bound; no LLM call, no hosted service at serve time.
- `search_cards` and `lookup_card_by_name` still find non-game cards.

**Never:**
- A parameter to ask for non-game cards; a new `find_similar_cards` status.
- A reranker (measured: it costs existing eval cases).
- Commit the card database, the index, or a model.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| BUG-02 | Filtered close match | step 2 query, B, MV 3 | Midnight Reaper in top 10 | — |
| BUG-03 | Unfiltered close match | step 1 query, limit 25 | Midnight Reaper in the 25 | — |
| BUG-04 | Rules wording | step 3 query, limit 30 | Midnight Reaper in the 30 | — |
| BUG-05/06 | Non-game | any query / seed | no Card, Token, Vanguard … result | — |
| BUG-06 | Non-game seed | `find_similar_cards("Zombie Knight")` token-only name | `not_found` (seed echoed, not indexed) | — |
| BUG-08 | Face text | back-face-only query | that card in eval top 5 | — |
| BUG-14 | Model swap | index built by the old model, plain build | `card_vec` recreated at 768 dims, every card re-embedded | — |
| BUG-13 | Upgraded, not rebuilt | 384-dim index, new code | both tools answer `index_unavailable` naming `build_search_index` | no raw sqlite-vec error |

</frozen-after-approval>

## Code Map

- `src/search/index_builder.py` -- `_READ_CARDS_SQL` (add `card_faces`, `legalities`), `compose_card_text` (face text when top-level is empty; field order per the decision), new `is_non_game_card`, `_process_chunk` (skip non-game, delete an existing vector + hash), `content_hash` (B: fold `MODEL_NAME`/`EMBEDDING_DIM`, `B6-D3` option a), `BuildStatistics.excluded`.
- `src/search/embedder.py` -- `MODEL_NAME`/`EMBEDDING_DIM` (B), new `encode_query` adding the model's search instruction; `encode`/`encode_batch` stay document-side.
- `src/search/schema.py` -- B: a stored `card_vec` whose DDL dimension differs is dropped and recreated before a build.
- `src/mcp_server/tools/semantic_search.py:285` -- `encode` → `encode_query`; `find_similar.py` needs no query change.
- `src/mcp_server/tools/build_search_index.py` -- `cards_excluded` on the result.
- `src/mcp_server/server.py:1330,1418,1537` -- descriptions say non-game cards are left out (BUG-15); model size wording.
- `.claude/skills/{magic-deckbuilding,mana-curve-analysis,format-legality,synergy-discovery}/SKILL.md` -- one line each where the semantic tools are listed; `companion` has no search.
- `tests/integration/search/test_rag_eval.py` -- corpus + distractors (Rofellos, Card Draw, Zombie Knight token, Feral Prowler, Kingfisher, Runed Servitor, Funeral Rites, Risky Shortcut, Body Count, Dark Prophecy, Morbid Opportunist, Midnight Reaper, Corpse Knight, Cemetery Reaper, Search for Azcanta with real faces); rank cases with bars calibrated on the chosen option; no non-game result for any query.
- `tests/unit/search/test_index_builder.py` -- non-game rule, face text, removal of an existing non-game vector, (B) model-hash re-embed.
- Docs naming the model (B): `README.md:362`, `NOTICE:43`, `docs/architecture.md:74,128`, the "~80 MB" mentions in `src/` and `tests/`, `.github/workflows/recall-eval.yml`.
- `CHANGELOG.md` `[Unreleased]` -- run `build_search_index` after upgrading, with the measured re-embed time.

## Design Notes

- **Non-game rule** (`index_builder.is_non_game_card(type_line, legalities_json)`): split `type_line` on ` // `, take each face's words before ` — `; non-game iff any word is in the ten-type set **and** no `legalities` value is `legal` or `restricted`. "Planeswalker" never matches "Plane" (whole words). Lives in `src/search/` (framework-free).
- **Rules text:** `card_rules_text(oracle_text, card_faces_json)` returns `oracle_text` when non-empty, else the faces' non-empty `oracle_text` joined with `\n`; `compose_card_text` keeps its signature and field order and still strips reminder text.
- **Removal:** in `_process_chunk` a non-game card is counted `excluded`, never embedded; if it has a stored hash, its `card_vec` row and hash are deleted in the chunk's transaction (works while an import is in progress, unlike the prune). `processed` = new + changed + skipped + excluded.
- **Hash (`B6-D3` a):** `content_hash(text)` = sha256 of `f"{MODEL_NAME}\n{EMBEDDING_DIM}\n{text}"`; signature unchanged.
- **Dimension:** `schema.stored_embedding_dim(conn)` parses `float[N]` from `card_vec`'s `sqlite_master.sql` (None when absent). `build_card_embeddings` drops `card_vec` and clears the hashes when it differs from `EMBEDDING_DIM`, before creating. Both search tools, after their populated-index guard, answer `index_unavailable` with a new `INDEX_STALE_MESSAGE` ("built by an older embedding model — run `build_search_index`") on a mismatch, before loading the model.
- **Query:** `Embedder.encode_query(text)` = `encode("Represent this sentence for searching relevant passages: " + text)`; `semantic_search_cards` uses it; the fakes' `encode_query` is `encode` (no instruction, so tests keyed on a query text still match).
- **Hermetic eval** (prototype `C:/Users/Sathias/AppData/Local/Temp/claude/165a45d273f6e322/57efd7f0-b2b6-4c1c-9d85-6832b8dd99e8/scratchpad/hermetic_proto.py` holds the real rows): add the 15 cards from the Code Map with their real oracle text and type lines (Search for Azcanta: empty top-level text, the two real faces in `card_faces`, layout as on master). Measured in that corpus — fix (bge-base, faces, instruction): Midnight Reaper 5 / 3 / 5, Azcanta 1, existing 12/12; baseline (bge-small, no faces, no instruction, non-game excluded): 11 / 6 / 10, Azcanta 15, existing 11/12. Bars: step 1 ≤ 7, step 2 (B, MV 3) ≤ 4, step 3 ≤ 7, face query ≤ 5 (BUG-08). Each case asserts its bar and names the observed rank. A sweep asserts no Rofellos, Card Draw or Zombie Knight in any query's results nor in `find_similar_cards("Midnight Reaper")`, and `find_similar_cards(card_name="Zombie Knight")` answers `not_found`. Keep `TARGET_HIT_RATE`.
- **Real-database before/after (BUG-12/13):** `C:/Users/Sathias/AppData/Local/Temp/claude/165a45d273f6e322/57efd7f0-b2b6-4c1c-9d85-6832b8dd99e8/scratchpad/base.db` is a backup-API copy of master's database with today's 384-dim index. Copy it to `after.db`, run `build_search_index` (plain, no `rebuild`) on it with the new code and time it, then run `C:/Users/Sathias/AppData/Local/Temp/claude/165a45d273f6e322/57efd7f0-b2b6-4c1c-9d85-6832b8dd99e8/scratchpad/measure.py after.db` (the tools, as a user would; extend it with the eval-12 queries and the face query, which `explore.py` beside it already lists) and fill the table. If the model download answers 401, this machine has a stale Hugging Face token: set `HF_HUB_DISABLE_IMPLICIT_TOKEN=1` for the run; change no code for it. Never touch the live `cards.db`.

| Case (real DB) | Before | After |
|---|---|---|
| S1 Midnight Reaper / Dark Prophecy / Morbid Opportunist | 1,832 / 27 / 204 | |
| S2 (B, MV 3) MR / DP / MO | 173 / 4 / 27 | |
| S3 (limit 30) MR / DP | 418 / 11 | |
| S4 find_similar(MR): DP / MO / non-game in top 10 | 261 / >500 / Zombie Knight | |
| Eval 12 (Bolt, Counterspell, Llanowar, Wrath, Skyfire*, Murder, Divination, Birds, Giant Growth, Sol Ring, Serra, Muster*) | 32, 3, 1,328, 31, –, 1, 20, 264, 41, 3,907, 26, – | |
| Face query (Azcanta) | 16,781 | |

\* not a real card name; absent from the database.

## Verification

**Commands:**
- `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src/`, `uv run mypy src/ --platform win32`, `uv run pytest` -- all green.
- `uv run pytest -m integration tests/integration/search/ tests/integration/mcp_server/test_semantic_search_tool.py tests/unit/search/test_index_builder.py` -- the recall-eval selection, green with the real model.
- `uv run python -m scripts.build_plugin` then `git status --short plugin/` -- regenerated and committed.
- Guards: stage the tree, plant a revert of each fix in `src/`, `uv run python -m scripts.probe_harness --expect-red '<node id>'` for the new unit tests, restore and `git diff --exit-code`. The harness runs `-m "not integration"`, so the rank cases are shown red by running the eval selection with `src/` at `baseline_revision` (a `git worktree` with the new test file copied in); record that output and say the harness cannot cover it.

## Tasks & Acceptance

**Execution:**
- [ ] `src/search/embedder.py` -- bge-base, 768, `QUERY_INSTRUCTION`, `encode_query` -- the model decision.
- [ ] `src/search/index_builder.py` -- `is_non_game_card`, `card_rules_text`, read `card_faces`/`legalities`, skip + remove non-game, `BuildStatistics.excluded`, model and dimension in `content_hash`; recreate a wrong-dimension `card_vec` -- BUG-05..08, 13, 14.
- [ ] `src/search/schema.py`, `src/search/query.py` -- `stored_embedding_dim`; `index_is_populated` false on a dimension mismatch -- an upgraded, unrebuilt install degrades gracefully.
- [ ] `src/mcp_server/tools/semantic_search.py`, `find_similar.py`, `messages.py` -- `encode_query`; a stale-index message.
- [ ] `src/mcp_server/tools/build_search_index.py`, `scripts/build_card_embeddings.py` -- `cards_excluded`, message, model size.
- [ ] `tests/fixtures/embedder.py` -- `encode_query` on both fakes (no instruction, so query/card identities hold).
- [ ] `tests/unit/search/` -- rule, faces, removal, hash, dimension recreate, stale-index guard; existing table gains `legalities`.
- [ ] `tests/integration/search/test_rag_eval.py` -- distractor corpus, rank bars, no-non-game sweep over every query and the `find_similar` seed, face case top 5.
- [ ] `src/mcp_server/server.py`, four skills, `README.md`, `NOTICE`, `docs/architecture.md`, `.github/workflows/recall-eval.yml`, "~80 MB" mentions -- contract and model wording (BUG-15).
- [ ] `CHANGELOG.md`; `uv run python -m scripts.build_plugin` -- release note with measured re-embed time; plugin drift.
- [ ] Real-database before/after on the scratch copy via `build_search_index` and the tools -- BUG-12 table below, BUG-13 time.

**Acceptance Criteria:**
- BUG-09/16: WHEN the new rank and non-game cases run on the baseline code, they shall fail (probe harness proof in Implementation Notes).
- BUG-10: WHEN the recall eval runs, the existing 12 queries shall score at least their pre-fix rate on the same corpus.
- WHEN the full Python gate runs (both mypy platforms), it shall pass with `plugin/` regenerated and no drift.

## Implementation Notes

## Plan Change Log

## Review Triage Log
