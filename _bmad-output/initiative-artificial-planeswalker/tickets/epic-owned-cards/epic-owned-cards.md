---
type: epic
title: "Deck advice knows the cards the operator owns"
parent: initiative-artificial-planeswalker
covers: []
okrs: []
invariants: []
sources:
  - _bmad-output/initiative-artificial-planeswalker/technical-mtga-collection-ingestion-research-2026-06-28/technical-mtga-collection-ingestion-research-2026-06-28.md
  - _bmad-output/initiative-artificial-planeswalker/research-mtga-collection-export-options/research-mtga-collection-export-options.md
companions: []
after: []
refined: true
risk: medium
---

# Deck advice knows the cards the operator owns

## Description

The deckbuilding tools know every card and nothing about which ones the operator owns, so advice names cards the operator does not have. This epic lets the operator import a plain list of the cards they own, with a count for each, from any source; stores it in the project database; and lets deck advice use the owned counts. The project reads no game client and says nothing about how to get such a list out of one: how the operator makes the list is their own business.

## Outcome

An operator who has imported a list of the cards they own gets deck advice that takes those cards into account.

## Invariants

- **INV-1 — Operator-supplied only:** The server shall read owned counts only from a collection the operator has imported.
- **INV-2 — No real collection in the repository:** The repository shall hold no real collection list.
- **INV-3 — Not asked, nothing changed:** A tool call that does not ask for owned counts shall answer as it did before this epic.
- **INV-4 — Snapshot dated:** Every tool answer that uses owned counts shall say when the collection it used was imported.
- **INV-5 — No extraction guidance:** The README, the shipped skills and the tool descriptions shall give no guidance on getting a card list out of a game client.

## Requirements

- **E14-REQ-01 — Import a list:** WHEN the operator imports a collection file, the collection import shall store one owned count for each card the file names.
- **E14-REQ-02 — Accepted layout:** The collection import shall accept a CSV file whose header row holds a `Count` column and a `Name` column, in any order.
- **E14-REQ-03 — Name and count only:** The collection import shall read each row's `Name` and `Count` and ignore every other column.
- **E14-REQ-04 — Read from a path:** The collection import shall read the list from a file path the caller gives.
- **E14-REQ-05 — Rows summed:** WHEN several rows resolve to the same card, the collection import shall store the sum of their counts.
- **E14-REQ-06 — Replace:** WHEN the collection import stores a file, it shall replace the whole stored collection with that file's cards.
- **E14-REQ-07 — Unresolved names:** IF a row's name resolves to no card or to several, THEN the collection import shall skip that row and store the others.
- **E14-REQ-08 — Bad counts:** IF a row's count is not a whole number of 1 or more, THEN the collection import shall skip that row and store the others.
- **E14-REQ-09 — Totals:** WHEN an import finishes, the collection import shall report the rows read, the cards stored, the copies stored and the rows skipped.
- **E14-REQ-10 — Skipped rows named:** WHEN an import skips rows, the import shall list them with their reasons, up to a limit its answer states, and count the rest.
- **E14-REQ-11 — Rejected file:** IF a file is missing, unreadable, oversized or lacks the accepted header, THEN the collection import shall store nothing and echo none of it.
- **E14-REQ-12 — Old collection kept on failure:** IF storing a new collection fails, THEN the collection import shall leave the stored collection as it was.
- **E14-REQ-13 — Refresh keeps counts:** WHEN a card database refresh replaces a card's row, the refresh shall keep that card's owned count.
- **E14-REQ-14 — Counts on searches:** WHEN a `search_cards`, `semantic_search_cards` or `find_similar_cards` call asks for owned counts, each returned card shall carry its owned count, zero if unowned.
- **E14-REQ-15 — Count on lookup:** WHEN a `lookup_card_by_name` call asks for owned counts, the found card shall carry its owned count, zero if unowned.
- **E14-REQ-16 — Owned cards only:** WHEN a call to one of the three search tools asks for owned cards only, that tool shall return only owned cards with their counts.
- **E14-REQ-17 — Nothing imported:** IF no collection is imported, THEN a tool asked for owned counts or owned cards only shall answer with a status naming the import.
- **E14-REQ-18 — Skills:** The shipped skills that name the search tools shall name the owned-count option, the owned-only filter and the collection import.

## Story Coverage Matrix

| Story | Chunky Vertical Slice | Requirements Covered | Binding Invariants | OKRs Moved |
| --- | --- | --- | --- | --- |
| **2** | Import a CSV of owned cards, keep the counts across a card refresh, and look one card's count up | E14-REQ-01 to E14-REQ-13, E14-REQ-15, E14-REQ-17, E14-REQ-18 | INV-1, INV-2, INV-3, INV-4, INV-5 | |
| **3** | Owned counts and the owned-only filter on the three searches | E14-REQ-14, E14-REQ-16, E14-REQ-17, E14-REQ-18 | INV-1, INV-2, INV-3, INV-4, INV-5 | |

## Constraints

- A collection list is untrusted input: the import bounds its size and checks every value before it reaches the database (2026-06-28 research, G. Security / trust boundary).
- Every accepted file shape is turned into one internal entry at the edge, so a new shape is one adapter (2026-06-28 research, B. The canonical internal data contract).
- The collection tables come with a hand-written `scripts/migrate_*.py` (`AGENTS.md`, Where things are), and nothing under `src/companion/` writes them (AD-2).
- A database made before this epic has no collection table, and the server creates no tables at startup. A missing table reads as nothing imported, and the import creates the table itself or answers a status, as `src/data/import_state.py` does for its own table.
- A card database refresh keeps every owned count. The refresh moves a card's row when a reprint becomes the printing that stands for the card, and moves only `deck_cards` with it; with foreign keys on, a table naming the card row that is not moved makes the refresh's clean-up fail at every run (`src/data/importers/scryfall.py`, `reconcile_oracle_identities`).

## Done when

- A made-up file in the accepted layout goes in through the import tool, and a lookup that asks for owned counts returns a named card's count with the date the collection was imported (INV-4).
- Rows that name the same card are summed into one owned count.
- A file holding a card name the card database does not know, or one that matches several cards, imports its other rows and reports that row.
- A card database refresh that moves a card's row leaves that card's owned count as it was.
- With Brad's real collection imported, the database holds the file's counts and a search that asks for owned cards only returns only cards he owns, each with its count; Brad records the check as a dated line in Notes. A call that does not ask answers as before: the existing tools' tests pass, changed only where they count or list the tools (INV-3).
- The README says what a collection file looks like and how to import one, and nothing about getting one out of a game client (INV-5). It names Moxfield, and no other site, once a file with the header of Moxfield's own export imports in the test suite. A person checks this at review; `AGENTS.md` bars tests that scan documentation.
- CI on `master` is green, `plugin/` and the skills are in step, and the epic ships in a tagged release.

## Boundaries

- Non-goal: anything that reads a game client, starts a collector, or tells a user how to get a card list out of one (Brad, 2026-12-19). It widens the 2026-06-28 rule against memory-reading code and reverses that research's documented collector.
- Non-goal: Arena card ids in the import, and any table that turns one into a card.
- Non-goal: advice on what the operator could craft or buy.
- Non-goal: owned counts in the companion; it needs a UX pass first.
- Non-goal: an MCP resource for the collection; tools only.
- Non-goal: more than one collection in a database.
- Non-goal: owned counts on the tools that read a saved deck (`load_deck`, `validate_deck`, the analysis tools); the three search tools and the name lookup only (Brad, 2026-12-19).
- Non-goal: a report of what changed against the previous collection; the import answers totals (Brad, 2026-12-19).
- Non-goal: pasted text, and any layout but the accepted one.
- Touch point: card-name resolution — card names resolve through the one resolver from story 5.6 (done), as it is; owner: epic-reliable-deck-workflows.
- Touch point: the import pipeline, data model and tool modules — backlog stories of epic-quality-data-and-search and epic-quality-mcp-tools edit the same files; the re-scope of 2026-11-09 pulls such a story in, and Brad ruled on 2026-12-19 that this epic pulls none in; owners: those two epics.

## References

- parent — `_bmad-output/initiative-artificial-planeswalker/initiative-artificial-planeswalker.md`, Constraints
- research — `_bmad-output/initiative-artificial-planeswalker/technical-mtga-collection-ingestion-research-2026-06-28/technical-mtga-collection-ingestion-research-2026-06-28.md`, Integration Patterns Analysis (B. The canonical internal data contract, D. Persistence target, E. The MCP surface, G. Security / trust boundary), Architectural Patterns and Design, Success Metrics & KPIs
- research — `_bmad-output/initiative-artificial-planeswalker/research-mtga-collection-export-options/research-mtga-collection-export-options.md`, D. Terms posture and breakage history (the reason the Arena part was cut)

## Notes

- Decision: 2026-12-19, Brad: an epic. It serves no Requirements line of the initiative, so `covers` is empty, as epic-arena-review-accuracy's is.
- Decision: 2026-12-19, Brad: keep the feature, cut the Arena part. The epic began the same day as an Arena collection epic built on the 2026-12-19 research. After reading what Wizards' Terms say (that research, section D), Brad ruled that the project imports a plain list of owned cards from any source and says nothing about getting one out of a game client. This supersedes, from the same day: the import keyed on Arena card id, the ManaBox CSV ruling made for that import, and this epic deciding the Arena printing-data source. It also supersedes the 2026-06-28 research's choice of a documented collector.
- Decision: 2026-12-19, Brad: the hands-on check of an Arena collector (ticket 1) is removed from the project, not kept as a dropped ticket; it was never pushed. Id 1 is not reused.
- Decision: 2026-06-28, Brad (carried forward): no memory-reading code in this repository.
- Decision: 2026-12-19, Brad: personal stakes; no PRD, UX or architecture run is planned.
- Decision: 2026-12-19, Brad, on Sofia's cut: the companion, an MCP resource and more than one collection are out.
- Assumption: one operator and one collection per database, since the server is local.
- Decision: 2026-12-19, Brad, order: the epic keeps its place after epic-arena-review-decisions and waits on nothing in epic-reliable-deck-workflows; it takes the card-name resolver as it is.
- Decision: 2026-12-19, Brad, file shape: Brad makes a list with his own export and the import accepts that shape. On Sofia's recommendation the accepted layout is a CSV read by its `Count` and `Name` header columns, which reads two of the six layouts in that export; the other four (`Card,Set,Quantity`; `Quantity,Card Name,Set,Foil`; text lines; JSON) are out. In each layout a row is one card in one set. The export was read on 2026-12-19 and stays outside the repository.
- Decision: 2026-12-19, Brad: the import takes a file path and no pasted text, because the list is several thousand rows and pasted text passes through the model.
- Decision: 2026-12-19, Brad: the import reads the card name and the count and ignores every other column, because a card row stands for all its printings and the export's other columns hold one value throughout.
- Decision: 2026-12-19, Brad: a file that is missing, unreadable, oversized or without the accepted header is rejected whole and none of it is echoed back, because the import is the first tool to read a file the caller names.
- Decision: 2026-12-19, Brad: a new import replaces the stored collection; his export is the whole collection in one file.
- Decision: 2026-12-19, Brad: a file with bad rows imports its good ones. Rows that matched on a partial name are stored and not listed; the answer lists only skipped rows. Read off Brad's export with the resolver as it is: about 96% of its names match a card name exactly, about 3.5% match as the front-face name of a two-name card, and under 0.5% do not resolve. A Moxfield export of the same collection, read the same day, resolved every name exactly.
- Decision: 2026-12-19, Brad: the import answers totals only, with no report of what changed against the previous collection.
- Decision: 2026-12-19, Brad, what advice does: `search_cards`, `semantic_search_cards`, `find_similar_cards` and `lookup_card_by_name` show owned counts only when the call asks, and the three searches gain an optional filter that keeps results to owned cards. A tool asked either way when no collection is imported answers with a status that says so and how to import one, as the semantic tools answer `index_unavailable`.
- Decision: 2026-12-19, Brad, what proves it worked: after an import the database holds the counts from the list, and searches can search on that data. He named no other measure, so the 2026-06-28 research's resolution rate and its rule that no unowned card is recommended without a flag are not written in.
- Decision: 2026-12-19, Brad: the README names Moxfield, and no other site, once a file with Moxfield's own header has imported, and describes the columns until then. Brad first named Deckbox with it and dropped Deckbox the same day. Nothing in the repository names the tool that made Brad's own list (INV-5). Moxfield's own header, read off a real export Brad made on 2026-12-19, is `"Count","Tradelist Count","Name","Edition","Condition","Language","Foil","Tags","Last Modified","Collector Number","Alter","Proxy","Purchase Price"`, with every field quoted; a fixture with this header and made-up rows earns the README's Moxfield line.
- Decision: 2026-12-19, Brad, split: two stories in one lane, story 3 after story 2. Story 2 holds the import, the refresh rule and the count on `lookup_card_by_name`, so a person who did not build it can see a stored count; story 3 holds the three searches. E14-REQ-17 and E14-REQ-18 are covered by both.
- Decision: 2026-12-20, Brad: an exception to E14-REQ-06's replace: a file whose every row is skipped, or which holds no rows, stores nothing, and the import keeps the stored collection and says why, so a bad export cannot wipe a good collection.
- Decision: 2026-12-20, Brad: the import tool is `import_collection`, the option that asks for owned counts is `include_owned`, and the status when nothing is imported is `collection_not_imported`; story 2 fixes them and story 3 reuses them.
- Decision: 2026-12-19, Brad: no backlog quality story is pulled in. Story 3 shares files with epic-quality-mcp-tools entries 4 and 11, and story 2 with epic-quality-data-and-search entries 1, 6 and 8; the set check of 2026-12-19 found no ordering dependency either way for entries 4 and 11, and entry 11 would bring seven backlog stories with it.
