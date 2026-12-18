---
id: 13
type: bug
title: "validate_deck fails a deck that uses a copy exception"
parent: none
covers: []
after: []
assignee: ""
refined: false
hitl: false
risk: medium
severity: P2
---

# validate_deck fails a deck that uses a copy exception

## Description

Some cards set their own copy limit in their rules text: "A deck can have any number of cards named Relentless Rats", "A deck can have up to nine cards named Nazgûl". `validate_deck` ignores that text, so a legal deck comes back with a `singleton` or `copy_limit` violation and `is_legal: false`. The tool admits the gap by listing `copy_exceptions` under `unchecked` for every format, and the format-legality skill tells agents to suppress the false positive by hand. The verdict should be right without that step.

## Reproduction

1. Save a Brawl deck holding nine Nazgûl (2026-12-17, the operator's Sauron deck), then call `validate_deck` with `format="brawl"`.
2. Actual (0.9.1): a `singleton` violation for Nazgûl, and `is_legal` false.
3. Expected: no violation for up to nine Nazgûl, and `is_legal` true when nothing else is wrong.

## Cause Hypothesis

The copy limit counts every non-basic card against 4 (or 1 in a singleton format) and exempts only basic lands. A card's own exception in its rules text is never read; the validator's docstring says so ("any number of copies" exemption cards are out of scope).

## Acceptance Criteria

1. **"Any number" cards are never over the limit**
   **Given** a deck holding any number of copies of a card whose rules text says a deck can have any number of cards with its name
   **When** `validate_deck` checks it, in a singleton format or not
   **Then** that card raises no `copy_limit` or `singleton` violation
2. **"Up to N" cards use their own limit**
   **Given** a deck holding N copies of a card whose rules text says a deck can have up to N cards with its name (Nazgûl nine, Seven Dwarves seven)
   **When** `validate_deck` checks it
   **Then** that card raises no violation
   **And** with N + 1 copies it raises one violation whose detail names the card's own limit
3. **Everything else is unchanged**
   **Given** a deck with no copy-exception cards
   **When** `validate_deck` checks it
   **Then** its violations are exactly what they are today, and a banned or restricted card is still reported whatever its rules text
4. **The report and the contract say so**
   **Given** the report's `unchecked` list, the tool description and the format-legality skill
   **When** an agent reads them
   **Then** `copy_exceptions` is no longer listed as unchecked for any format, the skill no longer tells agents to suppress the false positive, and `plugin/` is rebuilt to match
5. **Tests cover the condition found and fixed**
   **Given** the test suite
   **When** it runs
   **Then** a test that fails on the defect and passes on the fix covers the reproduction, and one covers each related case the fix touched
6. **Or: no change is needed, with proof**
   **Given** the reproduction
   **When** it is run on the current code
   **Then** the expected behavior already holds, or the report was mistaken, with the evidence recorded in Notes — this supersedes 1 to 5

## References

- parent — none
- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), section 6, "Copy exceptions, seen on 0.9.1, 2026-12-17"
- source — `C:/Users/Sathias/Ideas/magic-the-gathering/usage-recommendations.md` (outside the repo), item 6
- related — `.claude/skills/format-legality/SKILL.md`, the `unchecked` table and the false-positive advice
- related — `_bmad-output/backlog/story-brawl-decks-are-checked-for-size-commander-and-colour-identity.md` (backlog story 3, the rest of Brawl's unchecked rules)

## Notes

- Risk medium: it changes an `is_legal` verdict, the result agents act on; a wrong parse would pass an illegal deck.
- The card database is Scryfall's, so the exception is read from the oracle text. Arena's own card database also holds it (`Cards.AlternateDeckLimit`: Nazgûl 9, Rat Colony 250), but `validate_deck` does not read Arena's database.
- Assumption: both copy-limit rules (`copy_limit` and `singleton`) honour the exception; the card's own text overrides the format's limit, as Brawl and Commander rules allow.
- Decision: 2026-12-18, Brad: picked from the tool-issues review after 0.9.2, to be built next in its own thread.
