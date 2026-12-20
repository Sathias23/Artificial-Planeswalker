---
id: 3
type: story
title: "Searches show and filter on owned counts"
parent: epic-owned-cards
covers: [E14-REQ-14, E14-REQ-16, E14-REQ-17, E14-REQ-18]
invariants: [INV-1, INV-2, INV-3, INV-4, INV-5]
context: [src/mcp_server/tools/card_search.py, src/mcp_server/tools/semantic_search.py, src/mcp_server/tools/find_similar.py, src/mcp_server/tools/card_lookup.py, src/mcp_server/tools/messages.py, src/mcp_server/server.py, src/data/repositories/card.py, src/data/repositories/collection.py, src/data/schemas/card.py, src/search/query.py, tests/integration/search/test_rag_eval.py, tests/integration/mcp_server/test_filtered_semantic_fill.py, .github/workflows/recall-eval.yml, ui/src/api/openapi.json, README.md, .claude/skills/magic-deckbuilding/SKILL.md, .claude/skills/synergy-discovery/SKILL.md, .claude/skills/format-legality/SKILL.md, .claude/skills/mana-curve-analysis/SKILL.md]
after: [2]
refined: true
hitl: true
risk: medium
---

# Searches show and filter on owned counts

## Description

An agent asks `search_cards`, `semantic_search_cards` or `find_similar_cards` for owned counts and gets each card's count and the import time from the collection story 2 stores, and can keep any of the three searches to owned cards only. The story reuses story 2's `include_owned` option, `collection_not_imported` status and answer shape. Brad then checks it against his real collection on the story branch (Notes).

## Requirements

- **E14-REQ-14 — Count option:** Each of the three search tools shall take an `include_owned` option that is off by default.
- **E14-REQ-14 — Counts on results:** WHEN a search call sets `include_owned` true, the search shall give each entry in its `cards` an `owned_count`.
- **E14-REQ-14 — Unowned is zero:** WHEN an `include_owned` search returns a card the collection does not hold, the search shall give that entry an owned count of zero.
- **E14-REQ-14 — Seed counted:** WHEN an `include_owned` `find_similar_cards` call resolves its seed, the tool shall give the seed its owned count.
- **E14-REQ-14 — Candidates uncounted:** WHEN an `include_owned` `find_similar_cards` seed matches several cards, the tool shall give the candidates no owned count.
- **INV-4 — Search dated:** WHEN a search reads the collection, the search shall answer with the time the collection was imported, once, beside `cards`.
- **E14-REQ-16 — Owned-only option:** Each of the three search tools shall take an `owned_only` option that is off by default.
- **E14-REQ-16 — Owned cards only:** WHEN a search call sets `owned_only` true, the search shall return only cards the collection holds.
- **E14-REQ-16 — Counts with the filter:** WHEN a search call sets `owned_only` true, the search shall give each returned entry its owned count, whatever `include_owned` says.
- **E14-REQ-16 — Owned totals:** WHEN a `search_cards` call sets `owned_only` true, the tool shall count only owned cards in its total and page counts.
- **E14-REQ-16 — Seed need not be owned:** WHEN an `owned_only` `find_similar_cards` call names a seed the collection lacks, the tool shall still return owned alternatives.
- **E14-REQ-16 — Owned past the first window:** WHEN an owned-only semantic search's owned matches lie past the nearest 200 cards, the search shall still return them.
- **E14-REQ-16 — Short at the cap said:** IF an owned-only semantic search finds fewer than `limit` owned cards among the nearest 4,096, THEN its message shall say it stopped at its cap.
- **E14-REQ-16 — Empty owned search said:** WHEN an owned-only search finds no cards, the search's message shall say the owned-only filter was on.
- **E14-REQ-17 — Nothing imported:** IF no collection is imported, THEN a search that sets `include_owned` or `owned_only` shall answer `collection_not_imported` with no cards.
- **E14-REQ-17 — Import named:** WHEN a search answers `collection_not_imported`, the search's message shall name the `import_collection` tool.
- **E14-REQ-17 — No seed:** WHEN `find_similar_cards` answers `collection_not_imported`, the tool shall answer with no seed.
- **E14-REQ-17 — Status order:** IF a search call fails several checks, THEN the search shall answer the first of `invalid`, `database_not_initialized`, `index_unavailable`, `collection_not_imported`.
- **E14-REQ-18 — Skills name the options:** The four shipped skills' rows for the three searches shall name `include_owned`, `owned_only` and `collection_not_imported`.
- **E14-REQ-18 — Coaching:** The `magic-deckbuilding` skill shall tell the coach to set `owned_only` when the user wants cards from their own collection.
- **E14-REQ-18 — Cap fallback:** The four shipped skills shall tell the coach to retry a short owned-only semantic search through `search_cards` with `owned_only`.
- **Skills — Database status:** The four skills' rows for the three searches and `lookup_card_by_name` shall name `database_not_initialized`.
- **README — Search options:** The README's collection section shall name the searches' `include_owned` and `owned_only` options.
- **Recall — Eval unchanged:** The recall sanity eval shall pass on this story's pull request with its target hit rate unchanged.
- **Recall — Owned case:** WHEN an owned-only query runs against a made-up collection holding its expected card, the recall eval shall find that card.

## Invariants & Boundaries

- Binding invariants: `INV-1` (Operator-supplied only), `INV-2` (No real collection in the repository), `INV-3` (Not asked, nothing changed), `INV-4` (Snapshot dated), `INV-5` (No extraction guidance).
- Must not change: a search call that omits `include_owned` and `owned_only`, or sets both false, answers as before this story, with or without a collection imported (INV-3).
- Must not change: every existing tool's tests pass unchanged.
- Must not change: the companion's generated API description regenerates with no diff; the card schemas the companion serves gain no field.
- Must not change: nothing under `src/companion/` reads or writes the collection storage (AD-2; companion is an epic non-goal).
- Out of scope: owned counts on the tools that read a saved deck, and any change to `import_collection` (epic Boundaries).

## Verification

Every fixture holds made-up rows only (INV-2).

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E14-REQ-14, INV-4 | Made-up collection; each of the three searches with `include_owned`, results mixing owned and unowned cards | Every `cards` entry has `owned_count` (unowned 0); `collection_imported_at` once on the answer | Integration test per tool through the MCP client |
| E14-REQ-14 | `find_similar_cards` with `include_owned`, owned seed; then an ambiguous seed name | Seed carries its count; `ambiguous` candidates carry none | Integration test |
| E14-REQ-16 | Each search with `owned_only`, `include_owned` omitted | Only owned cards, each with its count; import time on the answer | Integration test per tool |
| E14-REQ-16 | `search_cards` with `owned_only` and a small `page_size` | Total and page counts count owned cards only | Integration test |
| E14-REQ-16 | `find_similar_cards` with `owned_only` and an unowned seed | Owned alternatives returned | Integration test |
| E14-REQ-16 | Owned-only semantic search; the owned matches lie past the nearest 200 cards | They are returned | Integration test (window fixture as `test_filtered_semantic_fill.py`) |
| E14-REQ-16 | Owned-only semantic search with fewer owned matches than `limit` in the nearest 4,096 | Short answer; message says the search stopped at its cap | Integration test |
| E14-REQ-16, INV-4 | Owned-only search whose filters leave no owned card | `empty`; message says owned-only was on; import time on the answer | Negative test |
| E14-REQ-17 | Each search with `include_owned`, then with `owned_only`, nothing imported | `collection_not_imported`, no cards, no seed, message names `import_collection` | Negative test per tool |
| E14-REQ-17 | Nothing imported plus an invalid filter; empty card database; unbuilt index | `invalid`; `database_not_initialized`; `index_unavailable` | Negative test |
| INV-3 | Each search without the options, with and without a collection imported | Answers carry exactly the keys they carried before this story | Integration test pinning the keys, plus existing tests pass |
| Companion | Regenerate the companion's API description | No diff | `npm run gen:api` from `ui/` |
| Recall | Recall-eval job on the pull request, with the new owned-only case | Passes at the unchanged target | `recall-eval.yml` |
| E14-REQ-18, README, INV-5 | The four skills, the README and the three tools' descriptions | Name the options and the status; skills name `database_not_initialized`; nothing on getting a list out of a game client | Review by a person (`AGENTS.md` bars tests that scan documentation) |
| Brad's check | Brad's real collection, on the story branch | See Notes | Manual, outside the test suite |

Verify: With a made-up collection imported, call `semantic_search_cards` with `owned_only` true for a description of a card the collection holds; the answer lists that card among owned cards only, each with its `owned_count`, and gives `collection_imported_at`.

## References

- parent — _bmad-output/initiative-artificial-planeswalker/tickets/epic-owned-cards/epic-owned-cards.md, Requirements, Boundaries, Done when, Notes
- sibling — _bmad-output/initiative-artificial-planeswalker/tickets/epic-owned-cards/tickets/story-the-operator-imports-a-file-of-owned-cards-and-looks-a-count.md, Requirements, Notes
- research — _bmad-output/initiative-artificial-planeswalker/technical-mtga-collection-ingestion-research-2026-06-28/technical-mtga-collection-ingestion-research-2026-06-28.md, Integration Patterns Analysis (E. The MCP surface), Architectural Patterns and Design (Resilience pattern)
- deferred — _bmad-output/initiative-artificial-planeswalker/deferred-work.md, Deferred from: code review of story-the-operator-imports-a-file-of-owned-cards-and-looks-a-count-plan (2026-12-20)

## Notes

- Decision: 2026-12-20, Brad: an owned-only semantic search reuses the search's existing widening and its stopped-at-cap message; when it comes back short the skills send the coach to `search_cards` with `owned_only`, which is exact and paged. Basis, read off the local card database: one vector per card (39,563); the widest window is the nearest 4,096; Standard is about 14% of cards. Rejected: ranking only owned cards, a second query path.
- Decision: 2026-12-20, Brad: with `include_owned`, `find_similar_cards`' seed carries its owned count; `owned_only` filters the alternatives, not the seed; candidates of an ambiguous seed carry none, as on the lookup.
- Decision: 2026-12-20, Brad: the filter is `owned_only`; set alone it shows counts, as E14-REQ-16 says.
- Decision: 2026-12-20, Brad, on Sofia's mechanics: `collection_imported_at` once on the answer and `owned_count` on each `cards` entry (beside `distance` on the two semantic tools, on each card for `search_cards`), keeping the companion's card schemas unchanged as story 2 did; status order `invalid`, `database_not_initialized`, `index_unavailable`, `collection_not_imported`, the collection check before seed resolution; the import time also on an `empty` answer that read the collection; owned-only totals on `search_cards`; an empty owned-only message that names the filter; the recall-eval job plus one owned-only case; skills, README, CHANGELOG and `plugin/` updated; risk medium, because a wrong count or a filter that drops owned cards misleads advice but changes no deck.
- Decision: 2026-12-20, Brad: the deferred gap that the skills' lookup row omits `database_not_initialized` is taken into this story, with the same gap on the three search rows.
- Decision: 2026-12-20, Brad: the deferred import timing is settled by Brad's real import only, recorded in his check. His Moxfield export resolves every name exactly, so it does not time the slow path for unresolved names; the made-up 5,000-name timing stays in `deferred-work.md`.
- Person step (hitl), Brad, on the story branch before merge, so a finding lands in the same pull request: import his real export from outside the repository through `import_collection` and note how long it took; run each of the three searches with `owned_only`; compare a few counts against his file. He records pass or fail and the import time as a dated line in the epic's Notes, with no card names or counts from the collection (INV-2).
- Person step, Brad, after merge: the tagged release, the epic's last Done-when line. Brad picks the version at the cut (`pyproject.toml` reads 0.9.5 on 2026-12-20), and the exact version is stated before tagging.
