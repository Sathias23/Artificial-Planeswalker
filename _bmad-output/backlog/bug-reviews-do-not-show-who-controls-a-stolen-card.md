---
id: 14
type: bug
title: "Game reviews do not show who controls a stolen card"
parent: none
covers: []
after: []
assignee: ""
refined: true
hitl: false
risk: low
severity: P2
---

# Game reviews do not show who controls a stolen card

## Description

`read_game_state` shows a stolen permanent on its controller's battlefield with the flag `controlled_by_other_player`. The flag means "controlled by a player other than its owner", but on the operator's side it reads as if the opponent controls the card. A steal by an ability (Piper of the Swarm taking Atraxa) records no event, and a card put onto the battlefield under the other player's control (Tasha's −6, The Borg Queen's assimilate) is logged without saying whose side it went to. A review should see who owns a stolen card, who controls it, and when control changed.

## Reproduction

Seen in the operator's game reviews on plugin 0.9.1. The logs are the operator's and are not in the repo.

1. Kotis vs Ajani Resolute, 2026-12-08. Cards the operator stole (Valkyrie's Call, Sheltered by Ghosts, Joined Researchers) appear on the operator's battlefield with `controlled_by_other_player`. Actual: the flag reads as "the opponent controls this". Expected: the entry says the opponent owns it and the operator controls it.
2. Atraxa vs Rat King, Verminister, 2026-12-16. Piper of the Swarm gains control of Atraxa at the opponent's end step. Actual: the only line is "Atraxa ability (opponent)"; no event says control changed. Expected: an event names Atraxa and its new controller.
3. Sauron vs Esika, 2026-12-17: Tasha's −6 puts the operator's library cards onto the battlefield as "moved library -> battlefield (Put)". Sauron vs The Borg Queen, 2026-12-18: assimilated creatures read "moved exile -> battlefield (Put)". Actual: neither line says the cards went to the opponent's side. Expected: each line names the player who controls the card.

## Cause Hypothesis

The flag compares a permanent's controller with its owner and is named for that comparison, not for the reader of the board. The reader records zone moves and annotations, and has no event for a permanent whose controller changes while it stays on the battlefield. A zone-move line names the card and the two zones, but not the controller on arrival.

## Acceptance Criteria

- **BUG-01 — Owner on a stolen permanent:** WHEN a permanent's controller differs from its owner, `read_game_state` shall show the permanent's owner, as "you" or "opponent", on its battlefield entry.
- **BUG-02 — Control change recorded:** WHEN a permanent on the battlefield changes controller, `read_game_state` shall record an event naming the permanent and its new controller.
- **BUG-03 — Side on arrival:** WHEN a card enters the battlefield under the control of a player other than its owner, its event line shall name the controlling player.
- **BUG-04 — Control returns:** WHEN a stolen permanent returns to its owner's control, `read_game_state` shall record an event naming the permanent and its owner.
- **BUG-05 — Regression tests:** WHEN the test suite runs, new regression tests shall fail without the fix and pass for each case above.
- **BUG-06 — No-change proof:** IF the reproduction passes on current code, THEN the implementer shall record proof in `Notes`, superseding `BUG-01` to `BUG-05`.

## Boundaries

- Must not change: a permanent stays listed on its controller's battlefield.
- Must not change: a card the player could not see stays unnamed (epic-arena-review-decisions INV-1).
- A change to the battlefield flags is a result-contract change. The `read_game_state` docstring and the magic-deckbuilding skill say what each flag means, and `plugin/` is rebuilt to match.

## References

- parent — none
- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), the "Seen on 0.9.1" lines for Kotis vs Ajani Resolute, Atraxa vs Rat King, Sauron vs Esika and Sauron vs The Borg Queen
- related — `_bmad-output/initiative-artificial-planeswalker/tickets/epic-arena-review-decisions/epic-arena-review-decisions.md`, Invariants

## Notes

- Decision: 2026-12-18, Brad: ticketed from the tool-issues review after 0.9.3, chosen over the cosmetic items (station markup, 0-damage lines, the double-strike label). Criteria approved the same day.
- Open question (settled 2026-12-19, see the next note): which log message marks a control change: an annotation, or only `controllerSeatId` changing on the object. Neither of the operator's current logs holds a steal (checked 2026-12-18 for any `AnnotationType_*Control*`). Settle it from a log with a steal, reduced to message shapes, or from a synthetic fixture that changes `controllerSeatId`. If Arena sends an annotation, record its shape here.
- Settled 2026-12-19 (build): the operator's `Player.log` (no annotations yet) and `Player-prev.log` (1,607 game states, 1,366 objects) were re-checked. Neither holds an `AnnotationType_*Control*` annotation or an object whose `controllerSeatId` differs from its `ownerSeatId`. The fix detects `controllerSeatId` changing on an object that stays on the battlefield under the same `instanceId`, with synthetic fixtures. If a real steal turns up with a control annotation or a new `instanceId`, record its shape here.
- Risk low: wording on board entries and new event lines; no game result or verdict changes.
