---
id: 13
type: bug
title: "validate_deck fails a deck that uses a copy exception"
parent: none
covers: []
after: []
assignee: ""
refined: true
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
   **Given** a deck holding any number of copies of a card whose oracle text says "A deck can have any number of cards named <its own name>."
   **When** `validate_deck` checks it, in a singleton format or not
   **Then** that card raises no `copy_limit` or `singleton` violation
2. **"Up to N" cards use their own limit**
   **Given** a deck holding N copies of a card whose oracle text says "A deck can have up to <N as a word> cards named <its own name>." (Nazgûl nine, Seven Dwarves seven)
   **When** `validate_deck` checks it, in a singleton format or not
   **Then** that card raises no violation
   **And** with N + 1 copies it raises one `copy_limit` violation, in every format, whose detail names the card's own limit
3. **Everything else is unchanged**
   **Given** a deck with no copy-exception cards
   **When** `validate_deck` checks it
   **Then** its violations are exactly what they are today, and a banned or restricted card is still reported whatever its rules text (a restricted card stays at one copy)
   **And** a card whose text only resembles an exception (another card's name, "only one card named", "your deck may have", an unrecognised number word) keeps the format's limit
4. **The report and the contract say so**
   **Given** the report's `unchecked` list (`validate_deck`'s and the companion's format check, which share the vocabulary), the tool descriptions, and the format-legality and magic-deckbuilding skills
   **When** an agent or the companion reads them
   **Then** `copy_exceptions` is no longer listed as unchecked for any format, the skills no longer tell agents to suppress the false positive, and `plugin/` and the companion's API types are regenerated to match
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
- Decision: 2026-12-18, build, settling the earlier assumption per Brad's brief: the card's own text overrides both copy-limit rules, the 4-copy `copy_limit` and the singleton limit, as the comprehensive rules let a card's text override a construction rule and Commander and Brawl allow these cards. A restricted card stays at one copy and a banned card stays banned whatever its text. Going over a card's own limit is a `copy_limit` violation in every format, singleton included, because the card's limit is what broke, not the singleton rule.
- Decision: 2026-12-18, Brad: picked from the tool-issues review after 0.9.2, to be built next in its own thread.
- Finding: 2026-12-18, build, on the local Scryfall database (`cards` table, every row whose oracle text holds "deck can have"): 16 cards. Thirteen are copy exceptions, in exactly the two wordings, each on its own line and naming the card itself: "A deck can have any number of cards named …" (Cid, Timeless Artificer; Dragon's Approach; Hare Apparent; Persistent Petitioners; Rat Colony; Relentless Rats; Shadowborn Apostle; Slime Against Humanity; Sphinx's Approach; Tempest Hawk; Templar Knight) and "A deck can have up to <word> cards named …" (Nazgûl nine, Seven Dwarves seven). Three look alike and are not: Once More with Feeling ("DCI ruling — A deck can have only one card named …"), Vazal, the Compleat ("Megalegendary (Your deck can have only one copy of this card.)") and Tolabow, Loch Rascal ("your deck can have any basic land cards"). The Wonderous Architect ("your deck may have any number of cards named Urza's Mine, …", a commander-conditional exception for other cards) and Arena's "conjure … cards named" are outside both wordings too. None of the thirteen is banned or restricted in any format, and none is multi-faced, so the exception is read from `oracle_text` alone.
- Decision: 2026-12-18, build: acceptance criteria tightened before building, `refined` left for Brad. AC 1 and 2 now quote the two oracle wordings and require the line to name the card itself, because those are the only wordings in the database and a line naming another card (The Wonderous Architect) is not this card's exception. AC 2 names the rule for N + 1 copies, `copy_limit` in every format, which the draft left open. AC 3 adds the restricted case and the lookalike texts, because a misread must fall back to today's limit, never pass an illegal deck. AC 4 widens to the companion's format check, whose `unchecked` list and API types carry the same vocabulary, and to the magic-deckbuilding skill, which also lists `copy_exceptions`. AC 6 does not apply: the reproduction fails on the current code.
- Decision: 2026-12-18, Brad, code review: approved the tightened acceptance criteria and the companion panel change; refined.
