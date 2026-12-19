---
id: 2
type: story
title: "The operator imports a file of owned cards and looks a count up"
parent: epic-owned-cards
covers: [E14-REQ-01, E14-REQ-02, E14-REQ-03, E14-REQ-04, E14-REQ-05, E14-REQ-06, E14-REQ-07, E14-REQ-08, E14-REQ-09, E14-REQ-10, E14-REQ-11, E14-REQ-12, E14-REQ-13, E14-REQ-15, E14-REQ-17, E14-REQ-18]
invariants: [INV-1, INV-2, INV-3, INV-4, INV-5]
context: [src/data/importers/scryfall.py, src/data/database.py, src/data/import_state.py, src/data/models/deck_card.py, src/data/repositories/card.py, src/data/schemas/card.py, src/mcp_server/server.py, src/mcp_server/tools/deck_import.py, src/mcp_server/tools/card_lookup.py, scripts/migrate_add_card_vec.py, tests/unit/companion/test_import_boundary.py, tests/integration/mcp_server/test_infrastructure_failures.py, README.md, .claude/skills/magic-deckbuilding/SKILL.md, .claude/skills/synergy-discovery/SKILL.md, .claude/skills/format-legality/SKILL.md, .claude/skills/mana-curve-analysis/SKILL.md]
after: []
refined: true
hitl: false
risk: medium
---

# The operator imports a file of owned cards and looks a count up

## Description

The operator names a CSV file of owned cards to a new `import_collection` tool, and the database then holds one owned count per card with the time of the import. The counts survive a card database refresh, and `lookup_card_by_name` shows a card's count when asked. Story 3's searches read the same store and reuse this story's tool, option and status names.

## Requirements

- **E14-REQ-04 — Read from a path:** The `import_collection` tool shall read the collection from the file path the caller passes.
- **E14-REQ-02 — Accepted header:** The import shall accept a CSV file whose header row holds a `Count` column and a `Name` column, in any order.
- **E14-REQ-02 — Header match:** The import shall match the `Count` and `Name` headers whole, ignoring letter case and surrounding spaces.
- **E14-REQ-02 — Encoding:** The import shall read the file as UTF-8, with or without a byte-order mark.
- **E14-REQ-03 — Name and count only:** The import shall read each row's `Name` and `Count` and ignore every other column.
- **E14-REQ-07 — No filter:** The import shall resolve each row's name through the card-name resolver with no format or games filter.
- **E14-REQ-01 — Import a list:** WHEN the operator imports a collection file, the import shall store one owned count for each card the file names.
- **E14-REQ-05 — Rows summed:** WHEN several rows resolve to the same card, the import shall store the sum of their counts.
- **E14-REQ-06 — Replace:** WHEN the import stores a file, the import shall replace the whole stored collection with that file's cards.
- **E14-REQ-06 — Nothing to store kept:** IF every row of a file is skipped, or the file holds no rows, THEN the import shall leave the stored collection unchanged.
- **E14-REQ-06 — Nothing to store said:** IF every row of a file is skipped, or the file holds no rows, THEN the import shall answer that it stored nothing and why.
- **E14-REQ-07 — Blank name:** IF a row's name is blank, THEN the import shall skip that row and store the others.
- **E14-REQ-07 — Unknown name:** IF a row's name resolves to no card, THEN the import shall skip that row and store the others.
- **E14-REQ-07 — Several cards:** IF a row's name resolves to several cards, THEN the import shall skip that row and store the others.
- **E14-REQ-08 — Bad counts:** IF a row's count is not a whole number of 1 or more, THEN the import shall skip that row and store the others.
- **E14-REQ-09 — Totals:** WHEN an import finishes, the import shall report the rows read, the cards stored, the copies stored and the rows skipped.
- **INV-4 — Import dated:** WHEN an import stores a collection, the import shall answer with the time of that import in UTC.
- **E14-REQ-10 — Skipped rows listed:** WHEN an import skips rows, the import shall list at most 50 of them and state that limit.
- **E14-REQ-10 — Skipped row detail:** The import shall give each listed skipped row its row number, its name cut to 100 characters, and its reason.
- **E14-REQ-10 — Skip reasons:** The import shall give each skipped row one of four reasons: blank name, unknown card, several cards, bad count.
- **E14-REQ-10 — Rest counted:** IF an import skips more than 50 rows, THEN the import shall report how many skipped rows it left unlisted.
- **E14-REQ-11 — Rejected file:** The import shall reject a file that is missing, unreadable, not UTF-8 or larger than 10 MB.
- **E14-REQ-11 — Rejected header:** The import shall reject a file whose header lacks a `Count` or a `Name` column, or names either twice.
- **E14-REQ-11 — Rejection stores nothing:** IF the import rejects a file, THEN the import shall leave the stored collection unchanged.
- **E14-REQ-11 — Rejection echoes nothing:** IF the import rejects a file, THEN the import shall answer with none of the file's content.
- **E14-REQ-11 — Rejection named:** IF the import rejects a file, THEN the import shall answer which of the rejection checks the file failed.
- **E14-REQ-12 — Old collection kept on failure:** IF storing a new collection fails, THEN the import shall leave the stored collection as it was.
- **Card database first:** IF the card database is not initialized, THEN `import_collection` shall answer `database_not_initialized` and store nothing.
- **Older database:** WHEN a database made before this epic receives its first import, the import shall store the collection with no other setup step.
- **Migration:** The project shall ship a hand-written `scripts/migrate_*.py` that adds the collection storage to an existing database.
- **E14-REQ-13 — Refresh keeps counts:** WHEN a card database refresh moves a card's row, the refresh shall keep that card's owned count.
- **E14-REQ-13 — Refresh still cleans up:** WHEN a refresh moves the row of an owned card, the refresh's clean-up shall still succeed.
- **E14-REQ-15 — Count on lookup:** WHEN a `lookup_card_by_name` call with `include_owned` true finds one card, that card shall carry its owned count.
- **E14-REQ-15 — Unowned is zero:** WHEN an `include_owned` lookup finds one card the collection does not hold, that card shall carry an owned count of zero.
- **INV-4 — Lookup dated:** WHEN an `include_owned` lookup finds one card, the lookup shall answer with the time the collection was imported.
- **E14-REQ-15 — Candidates uncounted:** WHEN an `include_owned` lookup matches several cards, the lookup shall give the candidates no owned count.
- **E14-REQ-17 — Nothing imported:** IF no collection is imported, THEN an `include_owned` lookup shall answer status `collection_not_imported` with no card.
- **E14-REQ-17 — Import named:** WHEN a lookup answers `collection_not_imported`, its message shall name the `import_collection` tool.
- **E14-REQ-17 — Card database first:** IF the card database is not initialized, THEN an `include_owned` lookup shall answer `database_not_initialized`.
- **E14-REQ-18 — Skills:** The four shipped skills that name `lookup_card_by_name` shall name `import_collection` and the lookup's `include_owned` option.
- **README — How to import:** The README shall say which columns a collection file needs and how to import one with `import_collection`.
- **README — Moxfield:** WHEN a fixture with Moxfield's own export header imports in the test suite, the README shall name Moxfield and no other site.

## Invariants & Boundaries

- Binding invariants: `INV-1` (Operator-supplied only), `INV-2` (No real collection in the repository), `INV-3` (Not asked, nothing changed), `INV-4` (Snapshot dated), `INV-5` (No extraction guidance).
- Must not change: a `lookup_card_by_name` call that omits `include_owned`, or sets it false, answers as it did before this story (INV-3).
- Must not change: every existing tool's tests pass, changed only where they count or list the tools.
- Must not change: nothing under `src/companion/` writes the collection storage (AD-2).
- Out of scope: owned counts and the owned-only filter on `search_cards`, `semantic_search_cards` and `find_similar_cards` (story 3).

## Verification

Every fixture holds made-up rows only (INV-2).

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E14-REQ-01, 03, 05, 09, INV-4 | Made-up CSV with extra columns; two rows name the same card | Answer gives rows read, cards stored, copies stored, rows skipped and the import time; the card's count is the sum | Integration test through `import_collection` |
| E14-REQ-02 | Headers `name`, ` COUNT ` in reverse order | File imports | Integration test |
| E14-REQ-02 | Header holds `Tradelist Count` and `Name` but no `Count` | Rejected, header check named | Negative test |
| E14-REQ-02 | UTF-8 file with a byte-order mark | File imports | Integration test |
| README — Moxfield | Fixture with Moxfield's 13-column quoted header (epic Notes) and made-up rows | File imports | Integration test |
| E14-REQ-07, 08, 10 | Rows with a blank name, an unknown name, a name matching several cards, counts `0`, `-1`, `2.5`, `x` | Good rows stored; each bad row listed with row number and its reason | Integration test |
| E14-REQ-10 | 60 bad rows; one name of 300 characters | 50 listed, limit stated, 10 counted unlisted; long name cut to 100 characters | Integration test |
| E14-REQ-06 | Second import of a different file | Only the second file's cards are stored | Integration test |
| E14-REQ-06 | Import over a stored collection of a file whose rows are all bad, then of a header-only file | Stored collection unchanged; answer says nothing stored and why | Negative test |
| E14-REQ-11 | Missing path; non-UTF-8 file; file over 10 MB; file with `Name` twice | Rejected with the failed check named; stored collection unchanged; no file content in the answer | Negative test |
| E14-REQ-12 | Storing fails partway | Stored collection as it was | Negative test with a failing write |
| Card database first | Empty card database | `database_not_initialized`, nothing stored | Integration test |
| Older database | Database with no collection storage | First import stores the collection | Integration test |
| Migration | Run the migration script on a pre-epic database, twice | Collection storage added; second run changes nothing | Integration test or script run |
| E14-REQ-13 | Collection imported, then a card database refresh that moves an owned card's row to a new printing | Count unchanged; refresh reports the stale row deleted and deck references repointed | Integration test |
| E14-REQ-15, INV-4 | `include_owned` lookup of an owned card and of an unowned card | `found` with the summed count and the import time; unowned shows zero | Integration test |
| E14-REQ-15 | `include_owned` lookup of a partial name matching several cards | `ambiguous`; candidates carry no count | Integration test |
| E14-REQ-17 | `include_owned` lookup with nothing imported | `collection_not_imported`, no card, message names `import_collection` | Negative test |
| INV-3 | Lookups without `include_owned`, with and without a collection imported | Answers identical to before this story | Existing tests pass |
| E14-REQ-18, README, INV-5 | The four skills, the README and the new tool's description | Name `import_collection` and `include_owned`; README names Moxfield only; nothing on getting a list out of a game client | Review by a person (`AGENTS.md` bars tests that scan documentation) |

Verify: Import a made-up Moxfield-shaped CSV through `import_collection`, then call `lookup_card_by_name` with `include_owned` true on a card it names twice; the answer shows the summed count and the import time.

## References

- parent — _bmad-output/initiative-artificial-planeswalker/tickets/epic-owned-cards/epic-owned-cards.md, Requirements, Constraints, Done when, Notes
- research — _bmad-output/initiative-artificial-planeswalker/technical-mtga-collection-ingestion-research-2026-06-28/technical-mtga-collection-ingestion-research-2026-06-28.md, Integration Patterns Analysis (D. Persistence target, G. Security / trust boundary)

## Notes

- Decision: 2026-12-20, Brad: a file whose every row is skipped, or which holds no rows, stores nothing and keeps the old collection; recorded in the epic as an exception to E14-REQ-06.
- Decision: 2026-12-20, Brad: only a lookup that finds one card carries its owned count; the candidates of a lookup that matches several carry none.
- Decision: 2026-12-20, Brad: the tool is `import_collection`, the lookup option is `include_owned` and the nothing-imported status is `collection_not_imported`; story 3 reuses all three (epic Notes).
- Decision: 2026-12-20, Brad: no top count; any whole number of 1 or more is valid and E14-REQ-08 stays as written.
- Decision: 2026-12-20, Brad, on Sofia's defaults: a 10 MB file cap; at most 50 skipped rows listed, each name cut to 100 characters; headers matched whole, ignoring case and surrounding spaces; UTF-8 with or without a byte-order mark; names resolved with no format or games filter; `database_not_initialized` before `collection_not_imported`; the import answer carries the import time; risk medium, because a wrong count misleads advice but changes no deck.
- Decision: 2026-12-20, Brad: the story states what a refresh must keep, and the build plan chooses how: counts keyed on the card's Oracle id, which a refresh does not change, or repointed and summed inside the refresh's clean-up with the deck cards. The epic's Constraints say why a stored card row id alone fails.
