---
id: 2
type: story
title: "Decklists import from plain card-name lines"
parent: none
covers: []
sources: []
companions: []
after: []
assignee: ""
refined: true
hitl: false
risk: low
---

# Decklists import from plain card-name lines

## Description

`import_decklist` rejects every `1 Card Name` line as invalid and imports nothing, though its own description says set codes do not pick a printing and Arena and most deck sites export plain lines. On 2026-11-29 a 91-line list failed whole and imported only after the operator added `(SET) number` to each line from the card database; the same happened to a 70-line list on 2026-12-03 and an 89-line list on 2026-12-17. This story makes the set code and collector number optional; the name already decides the card.

## Requirements

1. **A plain line imports** (tool-issues #12)
   **Given** a list whose card lines read `QUANTITY Card Name` under a Commander, Deck, Companion or Sideboard section
   **When** `import_decklist` runs on it
   **Then** each line whose name resolves is imported with its quantity and section, exactly as the same line with `(SET) number` would be
2. **Qualified and mixed lists behave as today**
   **Given** a list mixing qualified lines and plain lines
   **When** it is imported
   **Then** qualified lines import as they do today, and the result counts both kinds the same way
3. **An unknown plain name is reported, not guessed**
   **Given** a plain line whose name matches no card
   **When** it is imported
   **Then** that line carries the same per-line diagnostic an unresolved qualified line carries today, and the other lines still import
4. **The contract says so**
   **Given** the tool description and the magic-deckbuilding skill
   **When** an agent reads them
   **Then** both say plain lines are accepted, and `plugin/` is rebuilt to match
5. **A half-qualified line stays invalid**
   **Given** a line with a set code and no collector number, such as `1 Card Name (SET)`
   **When** it is imported
   **Then** it is rejected as invalid with the expected-format diagnostic, as today, and is never read as a card named `Card Name (SET)`
6. **An art card never makes a name ambiguous** (tool-issues #12, 2026-12-17)
   **Given** a line naming a card that also has an art-series card of the same name (type `Card // Card`, such as Clearwater Pathway's in set `aznr`)
   **When** it is imported, plain or qualified
   **Then** it resolves to the playable card instead of coming back `ambiguous`

Verify: a list of plain lines, a mixed list, a list with one unknown name and a line naming Clearwater Pathway each import through `import_decklist` with the counts and diagnostics above.

## Boundaries

- Must not change: set codes and collector numbers still do not pick a printing (the 5.9 mixed-printing behaviour).
- Not here: lines before any section header, partial-result reporting and retry semantics; epic-reliable-deck-workflows entry 4 keeps those.

## References

- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), issue 12
- related — `_bmad-output/initiative-artificial-planeswalker/tickets/epic-reliable-deck-workflows/tickets/tickets.toml`, entry 4 ("Import common Arena deck lists with clear partial results")

## Notes

- Risk low: a parse widening on one tool; qualified lines keep their path.
- Decision: 2026-12-03, Brad: a narrow standalone slice of epic-reliable-deck-workflows entry 4, which stays parked with the rest of its scope.
- Decision: 2026-12-18, Brad: requirement 6 added from the 2026-12-17 Sauron build, where `Clearwater Pathway (ZNR) 260` came back `ambiguous` against its art card; the workaround was adding the land by `card_id`.
- Finding: 2026-12-18, build, on the local Scryfall database (`cards.db`, 39,563 rows, one per Oracle identity): 2,442 rows have `type_line = 'Card // Card'`: art-series cards in 60 sets (`a*` codes, set names "… Art Series", `games=["paper"]`), plus minigame inserts (`m*`), OTJ bounty cards (`totc`), `Day // Night` (`tvow`) and `Punchcard // Punchcard` (`tsos`). None is legal in any format. `Clearwater Pathway // Clearwater Pathway` is `aznr` 25, `Card // Card`, its own `oracle_id`; the playable card is `Clearwater Pathway // Murkwater Pathway` (`Land // Land`, stored as `plst` `ZNR-260`). Neither name equals `Clearwater Pathway`, so the resolver's exact step missed and its partial step returned both. The 402 single-face `Card` rows (Jumpstart front cards, World Championship bios) never share a name with a playable card and stay matchable.
- Decision: 2026-12-18, build: the art-card exclusion filters on `type_line = 'Card // Card'`, not set name or legality: it is this ticket's definition, a plain column compare, and every row it drops is non-playable, where a legality filter would also hide real Un-cards. It sits in the shared resolver's partial step, not in the import, because post-filtering the import cannot see past the 11-row candidate window; so all six name-taking tools gain it (`lookup_card_by_name("Clearwater Pathway")` now finds the playable card), and the exact step still reaches an art card by its full name.
- Decision: 2026-12-18, build: a plain line whose name holds a set-code-shaped `(TOKEN)` (no whitespace inside the parentheses) is half-qualified and `invalid`; this covers `(SET)` alone and trailing extras such as `*F*`. Cost: an Un-card named with a one-word parenthetical (`Hazmat Suit (Used)`) needs the qualified form (`1 Hazmat Suit (Used) (UST) 12`), which already parses; spaced parentheticals (`Need for Speed (Not the Odyssey One)`) still import plain.
