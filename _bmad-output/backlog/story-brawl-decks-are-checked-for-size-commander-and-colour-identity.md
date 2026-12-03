---
id: 3
type: story
title: "Brawl decks are checked for size, commander and colour identity"
parent: none
covers: []
sources: []
companions: []
after: []
assignee: ""
refined: false
hitl: false
risk: medium
---

# Brawl decks are checked for size, commander and colour identity

## Description

`validate_deck` lists `deck_size`, `commander_eligibility` and `color_identity` as unchecked for every Brawl format, so it applies only the 60-card minimum and the singleton rule. A 61-card Brawl deck passes, a 99-card one is told the minimum is 60, and the operator checks colour identity with a separate script on every deck. This story checks the three rules for `brawl`, `standardbrawl` and `competitivebrawl`.

## Requirements

1. **Deck size follows the format** (tool-issues #6)
   **Given** a Brawl deck one card over or under its format's size (Brawl 100 exactly, Standard Brawl 60, per the format-legality skill)
   **When** `validate_deck` runs with that format
   **Then** the deck fails with a size violation naming the required count, and a deck of exactly that size passes the check
2. **The commander must be eligible**
   **Given** a deck whose commander is not a legendary creature or legendary planeswalker, or is a card the format bans as a commander
   **When** `validate_deck` runs
   **Then** it fails with a commander-eligibility violation naming the card
3. **"Restricted" in a Brawl format means banned as commander** (tool-issues #15)
   **Given** a `competitivebrawl` deck holding Oko, Thief of Crowns (`restricted` there)
   **When** it is in the 99, and again when it is the commander
   **Then** the 99 passes and the commander fails; `restricted` never means a one-copy cap in a Brawl format
4. **Every card fits the commander's colour identity**
   **Given** a deck with a card outside its commander's colour identity
   **When** `validate_deck` runs
   **Then** it fails with a colour-identity violation naming each such card
5. **The report stops calling them unchecked**
   **Given** any Brawl format
   **When** `validate_deck` reports
   **Then** `deck_size`, `commander_eligibility` and `color_identity` are no longer listed as unchecked for it, the companion's legality panel says the same, and the format-legality skill and `plugin/` match

Verify: a fixture deck per criterion runs through `validate_deck` for each Brawl format with the verdicts above.

## Boundaries

- Must not change: the verdicts for non-Brawl formats, including `commander`, which keeps its unchecked rules.
- Must not change: `restricted` keeps its one-copy meaning outside Brawl formats.

## References

- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), issues 6 and 15
- skill — `.claude/skills/format-legality/SKILL.md`, the Brawl deck sizes
- rules — https://magic.wizards.com/en/news/announcements/banned-and-restricted-october-12-2026, Oko banned as commander only in Competitive Brawl

## Notes

- Open question: Competitive Brawl's deck size, and whether partner or background commanders are legal in any Brawl format; settle from Wizards' current format pages at refinement.
- Risk medium: it changes legality verdicts the agent and the companion both show; the check beyond the criteria is a real Brawl deck the operator has played validating clean.
- Decision: 2026-12-03, Brad (party review): written now because criterion 3 turns into a wrong verdict the moment commander eligibility is checked without it.
