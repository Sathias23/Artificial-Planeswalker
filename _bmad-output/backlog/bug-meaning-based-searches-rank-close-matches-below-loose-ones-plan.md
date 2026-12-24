---
title: 'Meaning-based searches rank close matches first and leave out non-game cards'
type: bugfix
ticket: '15'
created: '2026-12-23'
status: review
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
| S1 Midnight Reaper / Dark Prophecy / Morbid Opportunist | 1,832 / 27 / 204 | 24 / 18 / 5 |
| S2 (B, MV 3) MR / DP / MO | 173 / 4 / 27 | 5 / 3 / 1 |
| S3 (limit 30) MR / DP | 418 / 11 | 27 / 3 |
| S4 find_similar(MR): DP / MO / non-game in top 10 | 261 / >500 / Zombie Knight | 60 / 496 / none |
| Eval 12 (Bolt, Counterspell, Llanowar, Wrath, Skyfire*, Murder, Divination, Birds, Giant Growth, Sol Ring, Serra, Muster*) | 32, 3, 1,328, 31, –, 1, 20, 264, 41, 3,907, 26, – | 3, 2, 61, 36, –, 1, 140, 52, 8, 6,332, 37, – |
| Face query (Azcanta) | 16,781 | 566 |

\* not a real card name; absent from the database.

## Verification

**Commands:**
- `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src/`, `uv run mypy src/ --platform win32`, `uv run pytest` -- all green.
- `uv run pytest -m integration tests/integration/search/ tests/integration/mcp_server/test_semantic_search_tool.py tests/unit/search/test_index_builder.py` -- the recall-eval selection, green with the real model.
- `uv run python -m scripts.build_plugin` then `git status --short plugin/` -- regenerated and committed.
- Guards: stage the tree, plant a revert of each fix in `src/`, `uv run python -m scripts.probe_harness --expect-red '<node id>'` for the new unit tests, restore and `git diff --exit-code`. The harness runs `-m "not integration"`, so the rank cases are shown red by running the eval selection with `src/` at `baseline_revision` (a `git worktree` with the new test file copied in); record that output and say the harness cannot cover it.

## Tasks & Acceptance

**Execution:**
- [x] `src/search/embedder.py` -- bge-base, 768, `QUERY_INSTRUCTION`, `encode_query` -- the model decision.
- [x] `src/search/index_builder.py` -- `is_non_game_card`, `card_rules_text`, read `card_faces`/`legalities`, skip + remove non-game, `BuildStatistics.excluded`, model and dimension in `content_hash`; recreate a wrong-dimension `card_vec` -- BUG-05..08, 13, 14.
- [x] `src/search/schema.py`, `src/search/query.py` -- `stored_embedding_dim`; `index_is_populated` false on a dimension mismatch -- an upgraded, unrebuilt install degrades gracefully.
- [x] `src/mcp_server/tools/semantic_search.py`, `find_similar.py`, `messages.py` -- `encode_query`; a stale-index message.
- [x] `src/mcp_server/tools/build_search_index.py`, `scripts/build_card_embeddings.py` -- `cards_excluded`, message, model size.
- [x] `tests/fixtures/embedder.py` -- `encode_query` on both fakes (no instruction, so query/card identities hold).
- [x] `tests/unit/search/` -- rule, faces, removal, hash, dimension recreate, stale-index guard; existing table gains `legalities`.
- [x] `tests/integration/search/test_rag_eval.py` -- distractor corpus, rank bars, no-non-game sweep over every query and the `find_similar` seed, face case top 5.
- [x] `src/mcp_server/server.py`, four skills, `README.md`, `NOTICE`, `docs/architecture.md`, `.github/workflows/recall-eval.yml`, "~80 MB" mentions -- contract and model wording (BUG-15).
- [x] `CHANGELOG.md`; `uv run python -m scripts.build_plugin` -- release note with measured re-embed time; plugin drift.
- [x] Real-database before/after on the scratch copy via `build_search_index` and the tools -- BUG-12 table below, BUG-13 time.

**Acceptance Criteria:**
- BUG-09/16: WHEN the new rank and non-game cases run on the baseline code, they shall fail (probe harness proof in Implementation Notes).
- BUG-10: WHEN the recall eval runs, the existing 12 queries shall score at least their pre-fix rate on the same corpus.
- WHEN the full Python gate runs (both mypy platforms), it shall pass with `plugin/` regenerated and no drift.

## Implementation Notes

- **2026-12-23, implementation.** All eleven execution tasks done; status `review`. Deviations
  from the plan's letter, each with its reason:
  - `index_is_populated` is unchanged; the dimension check is a new `query.index_is_stale(conn)`
    (from `schema.stored_embedding_dim`). Making `index_is_populated` false on a mismatch (Tasks)
    would have answered `INDEX_NOT_BUILT_MESSAGE`; the Design Notes ask for `INDEX_STALE_MESSAGE`
    after the populated guard, so both tools check `index_is_stale` second and answer
    `index_unavailable` with it, before the model loads.
  - `find_similar_cards`' seed-echoing `not_found` message no longer says "yet": it says non-game
    cards are never indexed and any other card is indexed by the next `build_search_index`.
    Status and fields unchanged.
  - The time wording moved with the model: `INDEX_NOT_BUILT_MESSAGE` and the `build_search_index`
    description said ~5 minutes, now ~30 (measured below).
  - Counts on master's database: the rule excludes **4,241 distinct cards** (the Notes' 4,245 sums
    the per-type counts, so a card with two of the type words counted twice); 1,012 cards gain face
    rules text (Notes: 1,011).
  - The build's dimension recreate also runs under `limit`; a partial dev build after an upgrade
    leaves only the first `limit` cards indexed, as any first build does.
- **Hermetic eval (35 cards), observed with the fix:** Midnight Reaper 5 / 3 / 5 (bars 7 / 4 / 7),
  Azcanta's back-face query 1 (bar 5), existing 12 queries 12/12 (ranks 1, 1, 2, 1, 1, 1, 1, 1, 1,
  4, 1, 1); `find_similar_cards("Midnight Reaper")` top 10 has Dark Prophecy 3rd and Morbid
  Opportunist 5th and no non-game card; the Zombie Knight seed answers `not_found`. **Baseline
  code (`9ff3718`) on the same corpus**, non-game cards in as master has them: Midnight Reaper
  13 / 6 / 12, Azcanta 17, existing 12 at 11/12 (Sol Ring 7th), Rofellos, Card Draw and Zombie
  Knight in every query's results and Zombie Knight 3rd among Midnight Reaper's alternatives.
  BUG-10 holds: 12/12 against 11/12.
- **BUG-09/16 proof, rank and non-game cases (the harness runs `-m "not integration"`, so it cannot
  cover them):** a `git worktree` at `baseline_revision` with the new `test_rag_eval.py` copied in,
  `uv run pytest -m integration tests/integration/search/test_rag_eval.py -rA`:
  `FAILED ...::test_close_match_ranks_at_or_above_its_bar[step-1]`, `[step-2-black-3-drops]`,
  `[step-3]`, `[back-face-only]`, `FAILED ...::test_no_query_and_no_seed_returns_a_non_game_card`;
  `PASSED` the three existing cases; `5 failed, 3 passed, 1 deselected in 3.79s`.
- **BUG-16 proof, unit and helper tests:** tree staged, fixes planted out in two runs, restored with
  `git checkout --` and checked with `git diff --exit-code` (clean both times). Green control first:
  `full suite (-m 'not integration'): 4132 collected, 0 failed, exit 0`.
  - Run 1 (non-game skip in `_process_chunk` off; `is_non_game_card` ignoring legalities;
    `card_rules_text` returning only the top-level text; `encode_query` without the instruction):
    `full suite (-m 'not integration'): 4132 collected, 11 failed, 0 errored, exit 1`, the 11 being
    exactly the expected: `test_build_leaves_non_game_cards_out`,
    `test_plain_build_removes_a_non_game_card_the_index_already_holds`,
    `test_is_non_game_card[Conspiracy-legalities14-False]`,
    `test_is_non_game_card[Token Creature \u2014 Construct-legalities15-False]`,
    `test_card_rules_text_prefers_the_card_text_then_joins_the_faces`,
    `test_multi_faced_card_embeds_its_face_text` (`test_index_builder.py`);
    `test_encode_query_sends_the_search_instruction_and_documents_go_without_it`
    (`test_embedder.py`); `test_never_returns_a_non_game_card`,
    `test_build_search_index_reports_the_non_game_cards_it_left_out`
    (`test_semantic_search_tool.py`); `test_a_non_game_card_is_never_an_alternative`,
    `test_a_non_game_seed_answers_not_found_with_the_seed_echoed` (`test_find_similar_tool.py`).
  - Run 2 (`content_hash` of the text alone; the dimension recreate off; `index_is_stale` always
    false): `full suite (-m 'not integration'): 4132 collected, 6 failed, 0 errored, exit 1`, harness
    exit 0: `test_content_hash_names_the_model_and_dimension`,
    `test_plain_build_reembeds_every_card_after_a_model_change`,
    `test_plain_build_recreates_an_index_of_another_dimension` (`test_index_builder.py`),
    `test_index_is_stale_only_for_another_dimension` (`test_query.py`), and both tools'
    `test_index_unavailable_when_the_index_holds_an_older_models_vectors`.
- **Real database (BUG-12/13), on the scratch copy `after.db` of `base.db` (384-dim index), never
  the live `cards.db`:** before the build, both tools answered `index_unavailable` with the
  older-model message and loaded no model. A plain `build_search_index` (no `rebuild`) logged
  "Recreating card_vec: it holds 384-dim vectors ...", embedded 35,322 cards, excluded 4,241, in
  **1,587 s (26.5 min, 24.9 cards/s)**; the machine also ran this plan's unit tests and the
  baseline eval for part of it, so an idle build is a little faster. A second plain build: 0
  embedded, 35,322 skipped, 4,241 excluded, 1.5 s. The table above is the tools' answers (ranks up
  to 50) completed past 50 by a brute-force L2 rank over every stored vector with the tools'
  filters and oracle de-dup (`full_ranks.py`; it agrees with the tools inside 50). No non-game card
  in S1-S3, S4's top 10, or any eval-12 or face-query result.
- **Risk to read before merging (real database, eval 12):** four of the existing queries rank
  their card *lower* than before on the real database: Divination 20th → 140th for "draw cards",
  Wrath of God 31st → 36th, Serra Angel 26th → 37th, Sol Ring 3,907th → 6,332nd. Bolt, Counterspell,
  Llanowar Elves, Birds of Paradise and Giant Growth rank higher; Murder stays 1st. The hermetic
  eval (BUG-10) does not regress, and the bars of BUG-02..04 are met, but the decision note "no
  eval case regresses" was measured on the pool, not on these real-database ranks; Brad's call.

## Plan Change Log

## Review Triage Log

## Code Review

### 2026-12-23

**Code review complete.** 2 `decision-needed` (both resolved by Brad 2026-12-23, now patches), 11 `patch`, 1 `defer`, 16 rejected (Blind Hunter, Edge Case Hunter, Verification Gap, Intent Alignment; no lens failed).

- [x] [Review][Patch] (Decision resolved: Brad chose (a), 2026-12-23) A partly built index answers `ok` — the upgrade build drops the 384-dim `card_vec`, recreates it at 768 and commits per chunk, so from the first chunk on both tools answer `ok` over a subset: for the ~26 minutes of the build, and for good if it is cut off (a client timeout, a crash). The CHANGELOG says they answer `index_unavailable` until the build has run. Options: (a) a build-in-progress marker in `card_embedding_meta`, set before the recreate or a `rebuild`, cleared after the last chunk; while set, both tools answer `index_unavailable` saying a build is running or was interrupted and to re-run `build_search_index`; (b) build into a second table and swap it in at the end (no partial window; double the vector disk during the build; needs vec0 rename support checked); (c) leave the behaviour, correct the CHANGELOG and messages to say results are partial until the build finishes. Recommended: (a) — closes the silent-partial window, including after an interruption, with one meta row and no new status.
- [x] [Review][Patch] (Decision resolved: Brad chose (a), 2026-12-23) Four existing queries rank lower on the real database — Divination 20th→140th, Serra Angel 26th→37th, Wrath of God 31st→36th, Sol Ring 3,907th→6,332nd; the CHANGELOG lists only the gains, and the ticket's model precondition ("no eval case regresses") was checked on the 9,022-card pool. Options: (a) accept them and add one CHANGELOG sentence naming the trade; (b) accept them silently; (c) don't accept, and reopen the model choice. Recommended: (a) — the gains are the ticket's goal, and a release note that names the trade is honest.
- [x] [Review][Patch] `find_similar_cards` by name resolves 36 names shared by a game card and a non-game card to the non-game one (first row by id) and answers `not_found` ("Non-game cards ... are never indexed") for a playable, indexed card, e.g. Darkstar Augur (Standard-legal), Inferno, Proven Combatant, Bounty Hunter; prefer a game card among exact-name matches for the seed [src/mcp_server/tools/find_similar.py:_resolve_seed; src/data/repositories/card.py:788]
- [x] [Review][Patch] CHANGELOG: an older server (e.g. an installed plugin) on the same `cards.db` errors on semantic search and its build fails once the new build recreates `card_vec` at 768 dims; say to upgrade every install on that data directory together [CHANGELOG.md]
- [x] [Review][Patch] Model-free test that `semantic_search_cards` embeds the query with `encode_query`, not `encode` (an embedder whose two methods return different stored vectors; assert the top hit) [tests/integration/mcp_server/test_semantic_search_tool.py]
- [x] [Review][Patch] Not-indexed seed test: remove the stale `# "isn't in the semantic index yet"` comment and assert the message names `build_search_index` [tests/integration/mcp_server/test_find_similar_tool.py:301]
- [x] [Review][Patch] Skills' "Seed exists but isn't indexed" bullet tells the agent to give a build hint; for a non-game seed it should point to `search_cards` / `lookup_card_by_name` instead [.claude/skills/magic-deckbuilding/SKILL.md:298; .claude/skills/synergy-discovery/SKILL.md]
- [x] [Review][Patch] "small embedding model (~210 MB)" in LLM-facing text: drop "small" [src/mcp_server/server.py:1549; src/mcp_server/tools/messages.py:30; src/mcp_server/tools/build_search_index.py]
- [x] [Review][Patch] `build_search_index` description: say a cut-off build picks up where it stopped when re-run [src/mcp_server/server.py:1545]
- [x] [Review][Patch] `_RANK_CASES` comment's baseline ranks (11/6/10/15) don't say which baseline they are (the Implementation Notes' 13/6/12/17 keep non-game cards in) [tests/integration/search/test_rag_eval.py:404]
- [x] [Review][Patch] Stale "(model/dim swap)" in the docstring of `test_rebuild_clears_hashes_and_full_reembeds` [tests/unit/search/test_index_builder.py:497]
- [x] [Review][Defer] Rank bars have one or two places of slack and were measured on Windows; `recall-eval.yml` runs on `ubuntu-latest` [tests/integration/search/test_rag_eval.py:404; .github/workflows/recall-eval.yml:71] — deferred: maybe-false, medium if true (unverified); settled by the first recall-eval run on the pushed branch.

**Patches applied (2026-12-25):**
- The build-incomplete flag is a `card_index_state` table (one key, `build_incomplete`), not a
  `card_embedding_meta` row, so the hash map, the orphan prune and the counts never see it. A
  build sets it when it starts from an empty index (no stored hash: a first build, a `rebuild`, or
  the recreate of an older model's index) and clears it whenever it returns; both tools check it
  first among the index guards and answer `index_unavailable` with `INDEX_BUILD_INCOMPLETE_MESSAGE`.
- The seed fix lives in `find_similar_cards` only: when the exact match is not indexed, another
  exact match the index holds wins. `lookup_card_by_name` still resolves the first by id.
- `synergy-discovery` already told the agent not to give the build hint for an unindexed seed; only
  `magic-deckbuilding` changed.
- Harness proof, tree staged first. Green control:
  `full suite (-m 'not integration'): 4139 collected, 0 failed, exit 0`. Planted (flag check off in
  both tools, flag set off in the builder, the seed preference off, the tool back on `encode`, the
  not-indexed message without `build_search_index`):
  `full suite (-m 'not integration'): 4139 collected, 7 failed, 0 errored, exit 1`, the 7 being
  exactly the expected new or tightened tests. Restored with `git checkout --`;
  `git diff --exit-code` clean.
- Gates: ruff, ruff format, `mypy src/` on both platforms pass; real-model selection
  (`-m integration` over `tests/integration/search/`, the semantic tool and the builder):
  11 passed. `plugin/` regenerated.

**Greptile on PR #155 (2026-12-25), 1 finding, P1, fixed:**
- [x] [Review][Patch] Overlapping builds clear the build-incomplete flag early. A plain build that
  loaded the hashes before a `rebuild` dropped the index skips cards the new index lacks, then
  clears the flag while the rebuild is still filling it, so both tools search part of the cards
  (and stay that way if the rebuild is cut off). Two MCP sessions, or the CLI beside one, can run
  builds on one `cards.db` [src/search/index_builder.py:478]. Fix: `src/search/build_lock.py`
  holds an OS file lock beside the database (`cards.db.index-build.lock`; `flock` / `LK_NBLCK`, as
  the companion's instance lock) for the whole of `build_card_embeddings`, which now takes
  `rebuild` and does the drop itself, after setting the flag and under the lock (the tool and the
  CLI no longer drop the table first). A build that finds the lock taken raises
  `IndexBuildInProgressError` before reading or writing; the tool answers the new
  `build_in_progress` status and the CLI exits 1. The CLI now also resolves the embedder before a
  `--rebuild` drops anything, as the tool already did.
- Harness proof, tree staged first. Green control:
  `full suite (-m 'not integration'): 4147 collected, 0 failed, exit 0`. Planted (the lock a
  no-op, and `rebuild` no longer setting the flag):
  `full suite (-m 'not integration'): 4147 collected, 5 failed, 0 errored, exit 1`, the 5 being
  exactly the new lock tests (plain build, rebuild, another process, the tool's
  `build_in_progress`) and the cut-off-rebuild flag test. Restored with `git checkout --`;
  `git diff --exit-code` clean.
- Gates: ruff, ruff format, `mypy src/` on win32 and linux pass; `pytest` 4195 passed, 2 skipped;
  real-model selection 11 passed. `plugin/` regenerated.

**Rejected:**
- Same-dimension model swap not detected at query time (R2, R13) — low: unreachable with one model; a model-name meta row belongs with the next model change.
- No rank case for `find_similar_cards` (R9) — false: the ticket sets no find_similar bar, by Brad's approval.
- Index size, RAM and query latency undocumented (R7) — low: rarely read; a real fix means measuring.
- Non-game paragraph in format-legality and mana-curve-analysis names a tool they don't list (R10) — low: harmless mention.
- Malformed `legalities` / `card_faces` JSON aborts the build (R14) — false: the importer always writes a dict / list of dicts or NULL.
- Real-database bars guarded only once, not in CI (R23) — low: BUG-11 asks for CI without the real database.
- Integration proof run by hand, not through the probe harness (R24) — low: the harness runs only `-m "not integration"`.
- "any face" read from the top-level type line (R25) — false: a multi-faced card's top-level type line joins its faces' with " // ".
- No test that `search_cards` / `lookup_card_by_name` still find non-game cards (R26) — low: neither is touched.
- Four skills edited, not five (R27) — false: the companion skill lists no search tools.
- BUG-12 table in the plan, not the PR (R28) — low: the PR isn't written yet; it goes in the PR body.
