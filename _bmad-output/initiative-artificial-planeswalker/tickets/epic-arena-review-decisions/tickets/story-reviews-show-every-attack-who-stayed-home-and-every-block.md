---
id: 3
type: story
title: "Reviews show every attack, who stayed home and every block"
parent: epic-arena-review-decisions
covers: [E13-REQ-01, E13-REQ-02, E13-REQ-03, E13-REQ-04]
invariants: [INV-1, INV-2]
context: []
after: []
refined: true
hitl: false
risk: low
---

# Reviews show every attack, who stayed home and every block

## Description

Today `read_game_state` shows combat only as damage lines. A creature that stayed home, an attack on a planeswalker and a block that was declined do not show at all. The operator's best review findings came from a script that reads these from `Player.log`: a missed lethal turn (Smaug vs Chulane, T10), a planeswalker attack choice (Atraxa vs Ajani Resolute) and a declined block (Atraxa vs Sauron, T12). This story adds them to the game's events, so a review judges combat from `read_game_state` alone.

## Requirements

- **E13-REQ-01 — Attacker named:** WHEN a player declares attackers, `read_game_state` shall record an event naming each attacking creature and its controller.
- **E13-REQ-01 — Recipient named:** WHEN a creature attacks, `read_game_state` shall name what it attacked: "you", "opponent", or the planeswalker or battle by name.
- **E13-REQ-01 — Opponent's attacks:** WHEN the opponent declares attackers, `read_game_state` shall record each attacker and its recipient, as it does for the operator.
- **E13-REQ-02 — Stayed home:** WHEN the operator declares attackers, `read_game_state` shall name each creature Arena offered as an attacker that did not attack.
- **E13-REQ-02 — No attack:** IF Arena offered the operator attackers and the operator declared none, THEN `read_game_state` shall record that no creature attacked.
- **E13-REQ-03 — All Attack:** IF the operator declares attackers with Arena's All Attack button, THEN `read_game_state` shall name each attacker and its recipient.
- **E13-REQ-04 — Block named:** WHEN a player declares blockers, `read_game_state` shall name each blocker and the attacker it blocks.
- **E13-REQ-04 — Could block:** WHEN Arena asks the operator to declare blockers, `read_game_state` shall name each creature Arena offered as a blocker.
- **E13-REQ-04 — No block:** IF Arena offered the operator blockers and the operator declared none, THEN `read_game_state` shall record that no creature blocked.
- **E13-REQ-04 — Once per combat:** WHEN Arena re-sends a declare-attackers or declare-blockers request in one combat, `read_game_state` shall record each attack and block once.
- **INV-1 — Face-down attacker:** IF the opponent's face-down creature attacks or blocks, THEN `read_game_state` shall describe it as face-down without naming the card.
- **INV-2 — Unknown combat shape:** IF a combat message has an unknown shape, THEN `read_game_state` shall drop that combat line and keep the rest of the read.

## Invariants & Boundaries

- Binding invariants: `INV-1` (hidden stays hidden), `INV-2` (one unknown shape costs one line)
- Must not change: the combat damage lines, which stay as they are.
- Must not change: the `attacking`, `blocking`, `blocked` and `unblocked` flags on the battlefield, and `pending_decision` for a declare-attackers or declare-blockers decision.
- Must not change: `recent_events` and `earlier_events` keep their meaning; the new lines count toward the event cap like any other event.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E13-REQ-01 | The operator attacks the opponent with one creature and a planeswalker with another | One line per attacker, naming the attacker and "opponent" or the planeswalker | Automated test through `read_game_state` |
| E13-REQ-01 | The opponent attacks the operator and the operator's planeswalker | Each attacker named with "you" or the planeswalker | Automated test |
| E13-REQ-02 | Arena offers three attackers; the operator attacks with one | The two others named as staying home | Automated test |
| E13-REQ-02 | Arena offers attackers; the operator declares none | A line saying no creature attacked | Automated test |
| E13-REQ-03 | The operator uses All Attack (no attacker ids in the answer) | Each attacker and its recipient named | Automated test |
| E13-REQ-04 | The operator blocks one attacker with one of two creatures offered | The block named, and both offered creatures named | Automated test |
| E13-REQ-04 | Arena offers blockers; the operator declares none | A line saying no creature blocked | Automated test |
| E13-REQ-04 | Arena re-sends the declare-blockers request after each assignment | Each block recorded once | Automated test |
| INV-1 | The opponent's face-down creature attacks | The attacker read as face-down, with no card name | Automated test |
| INV-2 | A combat message with a field the reader does not know | That combat line dropped; the rest of the read unchanged | Automated test |

Verify: run `read_game_state` on a synthetic log of one game with each case above. Then read one real game that had a declined attack or block, and check that the review sees it with none of the operator's scripts run.

## References

- parent — `_bmad-output/initiative-artificial-planeswalker/tickets/epic-arena-review-decisions/epic-arena-review-decisions.md`, Requirements, Invariants and Boundaries
- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), issue 24 and the Chulane, Ajani Resolute, Hei Bai, Sauron and Dr. Beverly Crusher games
- evidence — `C:/Users/Sathias/Ideas/magic-the-gathering/tools/arena_attacks.py` (outside the repo): `GREMessageType_DeclareAttackersReq` (`attackers`, `legalDamageRecipients`), answered by `ClientMessageType_DeclareAttackersResp` (`selectedAttackers`, `selectedDamageRecipient`, or `autoDeclare: true` with no ids) and closed by `SubmitAttackersReq`; a turn with no attack has no answer. Blocks: `GREMessageType_DeclareBlockersReq` (`blockers`), answered by `ClientMessageType_SubmitBlockersReq`, and re-sent after each block assignment.

## Notes

- Finding: 2026-12-18, Sofia, from the operator's `Player.log` and `Player-prev.log` (message shapes only). Every attacker of either player carries `attackState` (`AttackState_Declared`, then `AttackState_Attacking`) and `attackInfo.targetId`. The target id is a seat number for a player, else an object id. Every blocker carries `blockInfo.attackerIds`. So the game state already holds both players' attacks and blocks, and an All Attack's attackers. Only the creatures offered (stayed home, could block) need the two declare requests, and the reader already parses those for `pending_decision`. The client's own answers may not be needed at all. This answers the epic's open question on the opponent's attack recipients.
- Decision: 2026-12-18, Brad: the attack, stay-home and block lines go into `recent_events`, the list a review already reads, not a new result field.
- Decision: 2026-12-18, Brad: risk lowered from medium (set 2026-12-16, when combat was expected to read the client's own messages) to low, after the finding above: the story reads shapes the reader already handles.
- Decision: 2026-12-18, Brad: requirements and verification approved.
- Decision: 2026-12-19, Brad: combat lists separate creatures with `; `, since card names hold commas.
