---
title: 'Meaning-based searches rank close matches first and leave out non-game cards'
type: bugfix
ticket: '15'
created: '2026-12-23'
status: draft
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

**Approach:** Leave non-game cards out of the index, embed face rules text, embed queries with the model's search instruction, and apply the recipe and model chosen in Open Questions; add the rank cases to the hermetic recall eval.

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
| BUG-04 | Rules wording | step 3 query, limit 25 | Midnight Reaper in the 25 | — |
| BUG-05/06 | Non-game | any query / seed | no Card, Token, Vanguard … result | — |
| BUG-06 | Non-game seed | `find_similar_cards("Zombie Knight")` token-only name | `not_found` (seed echoed, not indexed) | — |
| BUG-08 | Face text | back-face-only query | that card in eval top 5 | — |
| BUG-14 | Model swap | index built by the old model, plain build | every card re-embedded | — |

</frozen-after-approval>

## Open Questions

1. **No measured option meets every bar and leaves every eval case unregressed** (pool ranks, Midnight Reaper steps 1/2/3; bars 25/10/25):
   - **A — text and index fixes only (bge-small):** 74/8/27. Meets BUG-02 only. Existing queries on the real database mostly fall (Counterspell 3→47, Bolt 32→81). Hermetic eval 11/12, at its pre-fix rate.
   - **B — bge-base-en-v1.5, 768 dims (recommended):** 24/5/27. Meets BUG-02 and BUG-03; BUG-04 misses by 2. 7 of 10 real-database eval queries improve (Bolt 32→3, Llanowar Elves 1,328→58, Giant Growth 41→8); 3 fall (Wrath 31→36, Divination 20→128, Serra Angel 26→37). Hermetic 12/12, new cases 5/3/5. Costs: ~210 MB model instead of ~80 MB, a vec0 dimension change (the build drops and recreates `card_vec`), about 30 minutes for the one re-embed, plus `B6-D3`.
   - **C — snowflake-arctic-embed-s, 384 dims:** 27/3/9. Meets BUG-02 and BUG-04; BUG-03 misses by 2. Large real-database losses (Bolt 32→343, Giant Growth 41→301). No schema change.
   - **D — B with BUG-04's bar moved to 30**, or another bar you name.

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

## Tasks & Acceptance

Written after Open Question 1 is answered.

## Implementation Notes

## Plan Change Log

## Review Triage Log
