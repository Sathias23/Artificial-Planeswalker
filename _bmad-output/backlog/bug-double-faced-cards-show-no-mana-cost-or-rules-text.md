---
id: 1
type: bug
title: "Double-faced cards show no mana cost or rules text in deck and search results"
parent: none
covers: []
after: []
assignee: ""
refined: true
hitl: false
risk: low
severity: P2
---

# Double-faced cards show no mana cost or rules text in deck and search results

## Description

`load_deck` and `search_cards` return transform and modal double-faced cards with an empty `mana_cost` and an empty `oracle_text`, and adventure and split cards with an empty `oracle_text`. A reader of the deck cannot see what those cards do, and curve or role review has to look each one up separately. Each card should show the cost and rules text of every face.

## Reproduction

1. Build the card database (`python setup.py`).
2. Call `search_cards` for "Legion's Landing" and for "Bonecrusher Giant", or `load_deck` on a deck holding either.
3. Actual: Legion's Landing // Adanto, the First Fort returns `mana_cost: ""` and `oracle_text: ""`; Bonecrusher Giant // Stomp returns `mana_cost: "{2}{R} // {1}{R}"` and `oracle_text: ""`. The stored rows hold the same values, and both cards carry their per-face cost and text in `card_faces`.
4. Expected: each card's entry shows both faces' cost and rules text.

Seen in use on 2026-11-28 (the Anim Pakal deck): Legion's Landing, Fable of the Mirror-Breaker, Kabira Takedown, Sejiri Shelter, Shatterskull Smashing, Needleverge Pathway, Bonecrusher Giant // Stomp and Ojer Taq, Deepest Foundation.

## Cause Hypothesis

The import keeps a multi-face card's top-level `oracle_text` empty on purpose, and its `mana_cost` empty when Scryfall gives none at the top level, so that consumers join `card_faces`. `CardSummary`, the card shape `load_deck` and `search_cards` return, leaves `card_faces` out to stay small, so nothing downstream ever performs that join.

## Acceptance Criteria

1. **Every face's cost and text is shown**
   **Given** a deck holding a transform card, a modal double-faced card, an adventure card and a split card
   **When** `load_deck` returns it, or any tool that returns card summaries (`search_cards`, `find_similar`, the semantic search tools, the deck-management and import results) returns any of those cards
   **Then** each card's `mana_cost` and `oracle_text` hold every face's value, in face order, joined with ` // `
   **And** a single-faced card's entry is unchanged
2. **Tests cover the condition found and fixed**
   **Given** the test suite
   **When** it runs
   **Then** a test that fails on the defect and passes on the fix covers each of the four layouts through the tool entry points, and one covers a single-faced card staying unchanged
3. **Or: no change is needed, with proof**
   **Given** the reproduction
   **When** it is run on the current code
   **Then** the expected behavior already holds, or the report was mistaken, with the evidence recorded in Notes — this supersedes 1 and 2

## Boundaries

- Must not change: a card's `cmc`, colours and type line, so curve, legality and assessment results stay as they are.
- Must not change: the companion's deck view, which renders faces from its own card detail.
- Must not change: the stored card rows and the semantic index; a change to either needs the recall sanity eval (`AGENTS.md`, Known pitfalls).
- The tool descriptions and the five skills say how faces read, and `plugin/` is rebuilt to match.

## References

- parent — none
- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), issue 5
- evidence — the 2026-12-03 database check recorded in Reproduction step 3

## Notes

- Decision: 2026-12-03, Brad (party review): faces read joined with ` // ` in the existing `mana_cost` and `oracle_text` fields, as `name` and an adventure's `mana_cost` already are; no new faces field. Declined: a newline-separated seam for rules text.
- Related, out of scope: the semantic index embeds the stored `oracle_text`, which is empty for these cards, a likely contributor to tool-issues issue 8.
- Risk low: a payload addition on cards that today show nothing; no stored data or verdict changes.
