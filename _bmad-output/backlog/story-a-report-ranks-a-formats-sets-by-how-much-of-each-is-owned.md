---
id: 16
type: story
title: "A report ranks a format's sets by how much of each is owned"
parent: none
covers: []
sources: []
companions: []
after: []
assignee: ""
refined: true
hitl: false
risk: medium
---

# A report ranks a format's sets by how much of each is owned

## Description

Brad, 2026-12-29: "As a MTG:A player, when I am buying packs I would like to know which ones I have bought the fewest of, in order to maximise my chance of getting new cards." The report runs against a format, reads the imported collection (epic-owned-cards), and shows which sets the operator has the most and the least of.

The card table keeps one printing per card, so it cannot say which sets hold a card. The import streams every printing already; this story keeps that part of it.

## Requirements

1. **The sets are ranked by the share owned**
   **Given** an imported collection and a format
   **When** `report_set_coverage` runs
   **Then** each released booster set in the format is listed with its cards, owned, missing, percentage and by-rarity counts, least-owned first, or most-owned first when asked
2. **A reprint counts in every set that holds it**
   **Given** an owned card printed in two sets of the format
   **When** the report runs
   **Then** it counts as owned in both, whichever printing the card table kept
3. **Only sets of the format and platform are listed**
   **Given** an old set with a few reprints legal in the format, and a paper set with one Arena printing
   **When** the report runs for the format on Arena
   **Then** neither is listed
4. **Sets Scryfall has not flagged are still listed**
   **Given** a 2026 set, whose cards all carry `booster: false`
   **When** the card data is imported
   **Then** the set is stored with its main-set cards, without those sold only in bundles, starter products or promos
5. **Each not-ready case names its fix**
   **Given** no card data, no collection, or card data from before this story
   **When** the report runs
   **Then** the status and message name `initialize_database`, `import_collection`, or `initialize_database` with `update=true`

Verify: a made-up bulk file and collection run through the real import and tools with the answers above, and a refresh of a copy of the operator's database reports every current Standard set.

## Boundaries

- Must not change: `cards` stays one row per card; the other tools' answers are unchanged.
- The collection stays a count per card. The import still reads only `Count` and `Name`, so the report cannot count packs opened.
- No rotation dates, pack prices or odds of opening a card.

## Notes

- Decision: 2026-12-29, "fewest bought" is measured as cards not owned in any printing, not as printings held from the set: the goal is new cards, and a reprint of an owned card is not new.
- Measured 2026-12-29 on Scryfall's `default_cards`: no set released since March 2026 carries a `booster: true` card, which is why requirement 4 exists. On the Standard sets that are flagged, the fallback misses nothing and adds at most 15 cards, except Foundations (misses 91 of 271, adds 27).
- Decision: 2026-12-29, Alchemy sets stay in the ranking and carry their `set_type`: their uncommons and rares are new cards to the operator, but the packs' commons come from the set they follow.
- Risk medium: it adds two tables and a write to the card import.
