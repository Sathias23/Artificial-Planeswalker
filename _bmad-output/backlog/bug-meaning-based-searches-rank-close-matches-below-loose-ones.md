---
id: 15
type: bug
title: "Meaning-based card searches rank close matches below loose ones"
parent: none
covers: []
invariants: []
context:
  - AGENTS.md
  - _bmad-output/initiative-artificial-planeswalker/deferred-work.md
after: []
assignee: ""
refined: true
hitl: false
risk: medium
severity: P2
---

# Meaning-based card searches rank close matches below loose ones

## Description

`semantic_search_cards` and `find_similar_cards` read one semantic index. For a clear request, both tools rank cards that match it closely below cards that match it loosely, and they return cards nobody puts in a deck (Vanguard, memorabilia, tokens). Midnight Reaper, which does exactly what "draws cards when creatures die" asks, is not on the first page of either search. The tools must rank a close match on the first page, return no non-game card, and keep the recall they have today on other queries. Investigate the cause first, then fix.

## Reproduction

Environment: master at `0cb03fa`, master's card database and semantic index (39,563 cards), first seen 2026-12-22 and re-run 2026-12-23.

1. `semantic_search_cards(query="draws cards when creatures die", limit=25)`.
   - Actual: Rofellos (type line "Vanguard") ranks 1st and "Card Draw" (type line "Card", oracle text "(Theme color: {U})") 2nd. Above Midnight Reaper rank plain draw spells and cards that draw when they themselves die (Feral Prowler, Kingfisher, Runed Servitor). Midnight Reaper is not in the 25.
   - Expected: Midnight Reaper in the 25, and no Vanguard or "Card" result.
2. `semantic_search_cards(query="draws cards when creatures die", colors=["B"], mana_value_min=3, mana_value_max=3, limit=50)`.
   - Actual: Body Count 1st, Funeral Rites 2nd, Risky Shortcut 3rd (plain "draw two, lose 2 life"), Dark Prophecy 4th, Morbid Opportunist 27th. Midnight Reaper is not in the 50.
   - Expected: Midnight Reaper in the top 10.
3. `semantic_search_cards(query="Whenever a creature you control dies, draw a card", limit=25)`.
   - Actual: Rofellos 1st, Dark Prophecy 11th; Midnight Reaper is not in the 25.
   - Expected: Midnight Reaper in the 25.
4. `find_similar_cards(card_name="Midnight Reaper", limit=10)`.
   - Actual: Corpse Knight, Spark Reaper, Cemetery Reaper, Cryptbreaker, Headless Rider, Glowing One, a Zombie Knight token, Undead Alchemist, The Fallen, Death Baron. Each shares the seed's creature types (Zombie, Knight) or the word "Reaper"; none draws a card when a creature dies.
   - Expected: cards that draw when creatures die (Dark Prophecy, Morbid Opportunist) among the alternatives, and no token.

`owned_only` is not involved: Brad first saw the ranking while testing story 14.3 on his real collection, and steps 1 to 4 show it with no collection filter.

## Cause Hypothesis

Untested; the build measures each one before it changes anything.

- **Name and type line outweigh rules text.** The index embeds name, type line, mana cost, rules text without reminder text, and keywords, in that order. Step 4 suggests the name ("Reaper") and creature types ("Zombie Knight") dominate the card's vector. Creatures with a dies-and-draw trigger rank below enchantments and instants with the same trigger (step 3: Dark Prophecy and Moldervine Reclamation, both enchantments, rank 11th and 9th). Midnight Reaper's stored rules text now reads "this creature deals 1 damage", so its own name in its rules text is not the cause for this card; other cards still name themselves in their rules text.
- **Non-game cards are in the index.** On master's database: 2,845 cards with type line "Card" (memorabilia), 837 tokens, 185 planes, 107 Vanguard, 90 emblems, 81 schemes, 29 conspiracies, 21 Hero, 21 phenomena, 5 dungeons. Short texts that restate a query (Rofellos's whole text is the query in step 3) rank first.
- **Multi-faced cards are embedded without their rules text.** 3,433 cards hold no top-level rules text; their faces' text is stored separately, and the index embeds only the top-level text.
- **The model.** fastembed ships a quantized bge-small-en-v1.5. The index embeds a query as is, with no query instruction.

## Acceptance Criteria

- **BUG-01 — Cause first:** Before it changes the ranking, the implementer shall record in Notes each hypothesis's measured effect on the eval cases.
- **BUG-02 — Filtered close match:** WHEN `semantic_search_cards` runs reproduction step 2, the tool shall rank Midnight Reaper in the top 10.
- **BUG-03 — Unfiltered close match:** WHEN `semantic_search_cards` runs reproduction step 1, the tool shall return Midnight Reaper in the 25 results.
- **BUG-04 — Rules-wording match:** WHEN `semantic_search_cards` runs reproduction step 3 with `limit=30`, the tool shall return Midnight Reaper in the 30 results.
- **BUG-05 — No non-game results:** `semantic_search_cards` shall return no non-game card, for any query or filter.
- **BUG-06 — No non-game alternatives:** `find_similar_cards` shall return no non-game card as an alternative, for any seed or filter.
- **BUG-07 — No deck card lost:** IF a card is legal in any format, THEN neither tool shall leave it out as a non-game card.
- **BUG-08 — Face text counts:** WHEN a query describes only a multi-faced card's second-face rules text, `semantic_search_cards` shall rank that card in the eval's top 5.
- **BUG-09 — Rank bars guard the fix:** WHEN the recall eval runs, each new rank case shall fail if its expected card ranks below its bar.
- **BUG-10 — No recall traded:** WHEN the recall eval runs after the fix, the existing query set shall score at least its pre-fix hit rate.
- **BUG-11 — Eval runs in CI:** The recall eval workflow shall run every new case without the real card database.
- **BUG-12 — Before and after:** The implementer shall record in the PR every eval case's rank before and after the fix, measured on master's real card database.
- **BUG-13 — Existing installs:** WHEN an existing install upgrades and runs `build_search_index` as the changelog says, both tools shall meet BUG-02 to BUG-08.
- **BUG-14 — Model change re-embeds:** IF the fix changes the embedding model, THEN `build_search_index` without `rebuild` shall re-embed every card built with the old model.
- **BUG-15 — Contract says so:** WHEN an agent reads either tool's description or the shipped skills, the text shall say that non-game cards are left out.
- **BUG-16 — Regression tests:** WHEN the test suite runs, each new regression test shall fail without the fix and pass with it.
- **BUG-17 — No-change proof:** IF the reproduction passes on current code, THEN the implementer shall record proof in Notes, superseding BUG-01 to BUG-16.

## References

- parent — none
- repo rule — `AGENTS.md`, Known pitfalls ("fastembed ships a quantized model; a semantic-search change needs a small query-to-expected-card sanity eval") and Conventions (sqlite-vec work, `k` / `LIMIT` bound, `_MAX_LIMIT`)
- deferred — `_bmad-output/initiative-artificial-planeswalker/deferred-work.md`, `B6-D3` (fold the model name and dimension into the index's content hash, deferred to "the PR that changes the embedding model")
- related — `_bmad-output/initiative-artificial-planeswalker/tickets/epic-quality-data-and-search/epic-quality-data-and-search.md`, Constraints ("Every semantic-search change carries its recall sanity eval") and story 6.10, which also points `B6-D3` at the model-changing PR
- related — `_bmad-output/backlog/bug-double-faced-cards-show-no-mana-cost-or-rules-text.md` (backlog 1, done: fixed how multi-faced cards display, not how they are embedded)

## Notes

- Decision: 2026-12-23, Brad: neither tool ever returns a non-game card, with no parameter to ask for them. `search_cards` and `lookup_card_by_name` still find them. Non-game means the type lines found on master's database: Card, Token (any token type line), Vanguard, Hero, Emblem, Scheme, Plane, Phenomenon, Conspiracy, Dungeon; BUG-07 is the safety check on that list.
- Decision: 2026-12-23, Brad: the rank bar for Midnight Reaper is top 10 in the filtered query (step 2) and the 25 results of each unfiltered query (steps 1 and 3).
- Decision: 2026-12-23, Brad: a model change is allowed only if the before/after numbers show the text and index fixes are not enough, and no eval case regresses. A model-changing PR also lands `B6-D3` option (a), which BUG-14 checks.
- Decision: 2026-12-23, Brad: multi-faced cards' face text is in this ticket (same embedded-text recipe, one re-embed for both changes).
- Decision: 2026-12-23, Brad, approval: placed in `backlog/` as a standalone bug, not in epic-quality-data-and-search. That epic's requirements and closure check are tied to the November review's finding stamps, and the re-scope parked most of it as backlog; this is a user-found defect outside those findings.
- Decision: 2026-12-23, Brad, approval: Dark Prophecy and Morbid Opportunist (steps 2 and 4) and the `find_similar_cards` case (step 4) are measured in BUG-12's table with no rank bar.
- Decision: 2026-12-23, Brad, approval: a non-game card given as the `find_similar_cards` seed may answer with an existing status (`not_found` or `empty`); no new status is added.
- Fact: how an install gets the new index. The index re-embeds a card whenever its embedded text changes (a content hash per card), so a change to the embedded text re-embeds the affected cards on the next plain `build_search_index` (or `scripts/build_card_embeddings.py`), with no `rebuild`. A model change needs `rebuild` until `B6-D3` lands. Non-game cards already in an index must leave results on that same build, or at query time. The changelog entry tells the operator to run `build_search_index` after upgrading, and the PR records how long the re-embed takes on the real database.
- Fact: paths Brad named. The embedded text is composed in `src/search/index_builder.py` (`compose_card_text`; it reads `cards.oracle_text`, never `cards.card_faces`). The recall eval is `tests/integration/search/test_rag_eval.py` (12 queries over a 20-card corpus, top-5 membership, `TARGET_HIT_RATE` 0.9) and runs in `.github/workflows/recall-eval.yml`. Its corpus holds none of the distractors seen here, so the new cases need them in the corpus (Rofellos, "Card Draw", Feral Prowler, Funeral Rites, Risky Shortcut, Dark Prophecy, Morbid Opportunist, Midnight Reaper).
- Constraint: the server makes no LLM call and uses no hosted service; the fix stays local. The card database and the index are never committed. Every KNN query keeps its `k` / `LIMIT` bound.
- Constraint: a tool description change edits the five shipped skills and rebuilds `plugin/` in the same PR (`AGENTS.md`, Where things are).
- Risk medium: a ranking change alters every semantic answer an agent acts on, and a wrong non-game rule would hide real cards. Severity P2: `search_cards` with an oracle-text filter finds Midnight Reaper today.
- Decision: 2026-12-23, Brad: approved the criteria, risk medium and severity P2; refined.
- Measured: 2026-12-23, build, BUG-01. Setup: a backup-API copy of master's `cards.db` (39,563 cards, one per Oracle id) at `9ff3718`, every card re-embedded per variant and ranked by cosine (equal to the index's L2 order on normalised vectors), filters applied as the tools apply them. On today's recipe this reproduces the tools exactly (step 2: Dark Prophecy 4th, Morbid Opportunist 27th). Ranks are of the expected card among all cards. Midnight Reaper today: step 1 1,832nd, step 2 173rd, step 3 418th; step 4 has Dark Prophecy 261st and Morbid Opportunist outside the nearest 500. The reproduction holds, so BUG-17 does not apply.
- Measured: 2026-12-23, build, non-game hypothesis. The ten types (a whole word before the em dash on any face) cover 4,245 cards: Card 2,848, Token 838, Plane 184, Vanguard 107, Scheme 102, Emblem 90, Conspiracy 29, Hero 21, Phenomenon 21, Dungeon 5. None is legal or restricted in any of the 23 formats, so BUG-07 holds for the list. Leaving them out takes Rofellos, Card Draw, The Harvester and the Zombie Knight token off every page but barely moves Midnight Reaper (step 1 1,639th, step 2 173rd, step 3 405th): needed for BUG-05 and BUG-06, not the cause of the rank. 1,708 other cards are legal nowhere (Event, Boss, Contraption, Attraction, Un-set cards) and stay in, as they are not on the list.
- Measured: 2026-12-23, build, name and type line hypothesis. Confirmed as the largest text cause. With only Midnight Reaper's own text changed, dropping its name moves step 1 from 1,832nd to 95th and its rules text alone ranks 3rd. Across the whole index, rules text first with type line, mana cost and keywords after and the name last gives step 1 219th, step 2 30th, step 3 33rd; dropping the name outright gives 403/45/115. Replacing a card's own name in its rules text changes nothing (1,710/181/423). Moving the name costs the existing queries on the real database (Counterspell's "counter target spell" 3rd → 15th; dropping the mana cost too sends Lightning Bolt's "for one red mana" 32nd → 191st).
- Measured: 2026-12-23, build, multi-faced hypothesis. 3,433 cards hold no top-level rules text; 1,011 of them have face rules text to add (the rest are art-series and other faces with no text). Adding it lifts a back-face-only query (Azcanta, the Sunken Ruin's "look at the top four cards…") from 16,781st to 1,457th and leaves the Midnight Reaper ranks unchanged. In a 35-card eval corpus that card ranks 15th without face text and 3rd with it (bge-small with the query instruction below), 1st on bge-base, so BUG-08 is reachable.
- Measured: 2026-12-23, build, model hypothesis. bge's search instruction on the query alone (no re-embed) is the strongest single lever on today's model: 1,639/173/405 → 554/77/185 with non-game cards out. Text first plus the instruction: 74/8/27. Other local models, on a 9,022-card pool of likely matches (rank within the pool is a lower bound; for bge-small it equalled the full-index rank): bge-base-en-v1.5 (768 dims) 24/5/27 with today's field order, face text and the instruction; snowflake-arctic-embed-s (384 dims) 27/3/9 text first; arctic-embed-m 85/16/28; nomic-embed-text-v1.5-Q 296/57/123. Local cross-encoder rerankers over the nearest 200 (ms-marco MiniLM-L6 and L12, jina-reranker-v1-turbo) leave step 1 short and drop Murder from 1st to 46th on its own query, so reranking is out.
- Measured: 2026-12-23, build, why step 1 stays hard. On every model the cards above Midnight Reaper for "draws cards when creatures die" are dozens of "When this creature dies, draw a card" creatures (Exultant Cultist, Youthful Scholar, Feral Prowler, Kingfisher…): the query's words fit them as well as they fit Midnight Reaper.
- Measured: 2026-12-23, build, re-embed time on this machine: a full bge-small build of 39,563 cards took 616 s idle (64 cards/s) and 880–950 s under load; bge-base embeds about 3× slower per card (about 30 minutes for a full build).
- Decision: 2026-12-23, Brad: option B from the build's measurements. The embedding model changes to bge-base-en-v1.5 (768 dims), with face text, the model's query instruction and non-game cards left out; the field order stays as today. This lands `B6-D3` option (a) (BUG-14). Step 3's bar (BUG-04) moves from the 25 results to the first 30.
