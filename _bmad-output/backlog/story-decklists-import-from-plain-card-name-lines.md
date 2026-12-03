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

`import_decklist` rejects every `1 Card Name` line as invalid and imports nothing, though its own description says set codes do not pick a printing and Arena and most deck sites export plain lines. On 2026-11-29 a 91-line list failed whole and imported only after the operator added `(SET) number` to each line from the card database. This story makes the set code and collector number optional; the name already decides the card.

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

Verify: a list of plain lines, a mixed list and a list with one unknown name each import through `import_decklist` with the counts and diagnostics above.

## Boundaries

- Must not change: set codes and collector numbers still do not pick a printing (the 5.9 mixed-printing behaviour).
- Not here: lines before any section header, partial-result reporting and retry semantics; epic-reliable-deck-workflows entry 4 keeps those.

## References

- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), issue 12
- related — `_bmad-output/initiative-artificial-planeswalker/tickets/epic-reliable-deck-workflows/tickets/tickets.toml`, entry 4 ("Import common Arena deck lists with clear partial results")

## Notes

- Risk low: a parse widening on one tool; qualified lines keep their path.
- Decision: 2026-12-03, Brad: a narrow standalone slice of epic-reliable-deck-workflows entry 4, which stays parked with the rest of its scope.
