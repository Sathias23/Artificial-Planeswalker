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
refined: false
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
- **INV-3 — Nothing imported, nothing changed:** IF no collection is imported, THEN a tool call that does not ask for owned counts shall answer as it did before this epic.
- **INV-4 — Snapshot dated:** Every tool answer that uses owned counts shall say when the collection it used was imported.
- **INV-5 — No extraction guidance:** The README, the shipped skills and the tool descriptions shall give no guidance on getting a card list out of a game client.

## Constraints

- A collection list is untrusted input: the import bounds its size and checks every value before it reaches the database (2026-06-28 research, G. Security / trust boundary).
- Every accepted file shape is turned into one internal entry at the edge, so a new shape is one adapter (2026-06-28 research, B. The canonical internal data contract).
- The collection tables come with a hand-written `scripts/migrate_*.py` (`AGENTS.md`, Where things are), and nothing under `src/companion/` writes them (AD-2).

## Done when

- A made-up list in each file shape the import accepts goes in through the import tool, and a lookup returns a named card's owned count with the date the collection was imported (INV-4). The shapes are set at refinement.
- Lines that name the same card are summed into one owned count.
- A list holding a card name the card database does not know, or one that matches several cards, reports that line.
- With the operator's real collection imported, deck advice uses the owned counts as the Requirements written at refinement say, and Brad records the check as a dated line in Notes; with none imported, the existing tools' tests pass unchanged (INV-3).
- The README says what a collection list looks like and how to import one, and nothing about getting one out of a game client (INV-5). A person checks this at review; `AGENTS.md` bars tests that scan documentation.
- CI on `master` is green, `plugin/` and the skills are in step, and the epic ships in a tagged release.

## Boundaries

- Non-goal: anything that reads a game client, starts a collector, or tells a user how to get a card list out of one (Brad, 2026-12-19). It widens the 2026-06-28 rule against memory-reading code and reverses that research's documented collector.
- Non-goal: Arena card ids in the import, and any table that turns one into a card.
- Non-goal: advice on what the operator could craft or buy.
- Non-goal: owned counts in the companion; it needs a UX pass first.
- Non-goal: an MCP resource for the collection; tools only.
- Non-goal: more than one collection in a database.
- Touch point: card-name resolution — card names resolve through the one resolver from story 5.6 (done), as it is; owner: epic-reliable-deck-workflows.
- Touch point: decklist line parsing — if the import reads `QUANTITY Card Name` lines it shares the parser in `import_decklist`. That parser needs a section header today, and lists without one are epic-reliable-deck-workflows entry 4's work; who builds it is settled when the file shapes are chosen; owner: epic-reliable-deck-workflows.
- Touch point: the import pipeline, data model and tool modules — backlog stories of epic-quality-data-and-search and epic-quality-mcp-tools edit the same files and are pulled in when a story here touches one (re-scope of 2026-11-09); owners: those two epics.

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
- Open question: which file shapes the import accepts: `QUANTITY Card Name` lines as the decklist import reads, a CSV with name and count columns, or a named collection app's CSV; whether set, collector number or Scryfall id columns in such a file are used or ignored (the decklist import ignores set and collector number today); and whether it takes a file path, pasted text or both (the decklist import takes text capped at 50,000 characters and 250 card lines, and a collection runs to thousands). Owner: Brad, at refinement.
- Open question: whether a new import replaces the stored collection or adds to it, whether it reports what changed against the stored one, and whether a list with bad lines still imports its good ones. Owner: Brad, at refinement.
- Open question: what "takes those cards into account" means in advice: show owned counts, keep to owned cards, or both; on which tools; and whether it is on by default. The 2026-06-28 design proposed an opt-in option, off by default, that prefers owned cards, and a `collection_unavailable` answer with a hint to import when a tool is asked for owned counts and nothing is imported. Owner: Brad, at refinement.
- Open question: what proves this worked, beyond INV-3 and INV-4. The 2026-06-28 research also proposed that no unowned card is recommended without a flag, and a resolution rate (it named 95% of Arena card ids; for a plain list, the share of lines that resolve). Owner: Brad.
- Unknown: what a card database refresh does to stored owned counts. The Scryfall importer merges duplicate card rows and deletes the stale ones, and repoints only `deck_cards` first; a table that names cards needs the same care. Settled at refinement.
