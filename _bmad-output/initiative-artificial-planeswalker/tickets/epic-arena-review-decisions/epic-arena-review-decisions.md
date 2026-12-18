---
type: epic
title: "Arena game reviews show the decisions"
parent: initiative-artificial-planeswalker
covers: []
okrs: []
invariants: []
sources:
  - C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md
companions: []
after: []
refined: true
risk: medium
---

# Arena game reviews show the decisions

## Description

`read_game_state` now reports what happened in a game (epic-arena-review-accuracy), but not the decisions a review judges. The operator's reviews of 2026-12-05 to 12-16 (plugin 0.9.1) had to recover them with four read-only scripts that parse `Player.log`: who attacked what and who stayed home, which blocks were offered, what each spell and ability targeted, each mulligan and opening hand, and the step a spell was cast in. The best findings of those reviews came from the scripts, not the tool: a missed lethal turn, a planeswalker attack choice and a declined block. This epic moves each into the review, using the log shapes the scripts proved.

## Outcome

An agent reviewing a finished Arena game reads every attack, block, target, mulligan and step from `read_game_state` alone; the signal is a game reviewed end to end with none of the four scripts run.

## Invariants

- **INV-1 — Hidden stays hidden:** `read_game_state` shall never name a card the player could not see in Arena: the opponent's hand, library and face-down cards.
- **INV-2 — One unknown shape costs one line:** IF a log message has a shape the reader does not know, THEN `read_game_state` shall drop that event or field and keep the rest of the read.

## Requirements

- **E13-REQ-01 — Attacks:** WHEN a player declares attackers, `read_game_state` shall record each attacker and what it attacked: the player, or the planeswalker or battle by name.
- **E13-REQ-02 — Stayed home:** WHEN the operator declares attackers, `read_game_state` shall name the operator's creatures that could have attacked and did not.
- **E13-REQ-03 — All Attack:** IF the operator declares attackers with Arena's All Attack button, THEN `read_game_state` shall still name each attacker.
- **E13-REQ-04 — Blocks:** WHEN a player declares blockers, `read_game_state` shall record each blocker with the attacker it blocks, and for the operator's blocks the creatures that could have blocked.
- **E13-REQ-05 — Targets:** WHEN a spell or ability with targets goes on the stack, its event line shall name each target, a player as "you" or "opponent".
- **E13-REQ-06 — Fizzles:** IF a spell or ability leaves the stack without resolving because its targets are gone, THEN `read_game_state` shall record it as fizzled.
- **E13-REQ-07 — Colour choices:** WHEN a player chooses a colour for an effect, `read_game_state` shall record the colour chosen.
- **E13-REQ-08 — Mulligans:** WHEN either player mulligans, `read_game_state` shall record the mulligan and the hand size kept, and the operator's keep of seven.
- **E13-REQ-09 — Opening hands:** WHEN the operator is dealt an opening hand, `read_game_state` shall list its cards, each hand before a mulligan included.
- **E13-REQ-10 — Owner on every move:** WHEN a card moves between zones, its event line shall name whose card it is, including a hidden card.
- **E13-REQ-11 — Phase and step:** `read_game_state` shall tag every event with the phase and step it happened in, beside its turn.
- **E13-REQ-12 — Modes:** WHEN a player chooses modes for a modal spell or ability, its event line shall name each mode chosen.

## Story Coverage Matrix

| Story | Chunky Vertical Slice | Requirements Covered | Binding Invariants | OKRs Moved |
| --- | --- | --- | --- | --- |
| **3** | Combat: attacks, attack recipients, creatures that stayed home, blocks offered and made | E13-REQ-01, E13-REQ-02, E13-REQ-03, E13-REQ-04 | INV-1, INV-2 | |
| **5** | The mode chosen on a modal spell or ability | E13-REQ-12 | INV-1, INV-2 | |
| **1** | Targets, fizzles and colour choices on event lines | E13-REQ-05, E13-REQ-06, E13-REQ-07 | INV-1, INV-2 | |
| **2** | Mulligans, opening hands and an owner on every zone move | E13-REQ-08, E13-REQ-09, E13-REQ-10 | INV-1, INV-2 | |
| **4** | Phase and step on every event | E13-REQ-11 | INV-2 | |

## Constraints

- `src/arena/` stays framework-free and never touches the project database (`AGENTS.md`, Where things are).
- Fixtures are synthetic (`tests/fixtures/arena.py`); a real `Player.log` names players and account ids and is never committed, and only message shapes are quoted from it (`AGENTS.md`).
- Behaviour is tested through `read_game_state`, the real entry point (`AGENTS.md`, Policy).
- A result-model or docstring change updates the magic-deckbuilding skill where it describes `read_game_state` and rebuilds `plugin/`; each story is one PR off `master` that runs the full Python gate (`AGENTS.md`).

## Done when

- A synthetic log with an attack on a planeswalker, a creature that stayed home, an All Attack and a block reads through `read_game_state` with each attacker, recipient, stay-home and block named (E13-REQ-01 to 04).
- A synthetic log with a targeted spell, a targeted ability, a fizzle and a colour choice reads with each target, the fizzle and the colour named (E13-REQ-05 to 07).
- A synthetic log with a mulligan by each player reads with both mulligans, the operator's hands and an owner on every zone move, and the opponent's hand hidden (E13-REQ-08 to 10, INV-1).
- A synthetic log with a modal spell and a modal trigger reads with each chosen mode named (E13-REQ-12).
- Every event carries its phase and step (E13-REQ-11).
- A real game is reviewed end to end without the four scripts in the operator's `tools/` folder; CI on `master` is green, `plugin/` and the skill are in step, and the epic ships in a tagged release.

## Boundaries

- Non-goal: die rolls, gift promises and "may pay" answers; a follow-up once targets ship.
- Non-goal: events Arena never wrote to the log (summarized batches), which epic-arena-review-accuracy already warns about.
- Non-goal: the companion's review screen (epic-companion-game-review), which reads what this epic adds.
- Must not change: `read_game_state` stays read-only and stateless, and `recent_events` and `earlier_events` keep their meaning.

## References

- parent — `_bmad-output/initiative-artificial-planeswalker/initiative-artificial-planeswalker.md`, Constraints
- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), issues 22, 23 and 24 and the "Seen on 0.9.1" lines
- evidence — `C:/Users/Sathias/Ideas/magic-the-gathering/tools/` (the operator's scripts, outside the repo): `arena_attacks.py`, `arena_targets.py` (which also prints modes since 2026-12-17), `arena_opening_hands.py`, `arena_cast_phases.py`; the log shapes in issue 24's table
- related — `_bmad-output/initiative-artificial-planeswalker/tickets/epic-arena-review-accuracy/epic-arena-review-accuracy.md`

## Notes

- Decision: 2026-12-16, Brad: written from the review of tool-issues.md on 0.9.1; four stories in the order combat, targets, mulligans, phase. Backlog stories 8 (trigger targets) and 9 (opening hand and mulligans) fold into it as stories 1 and 2.
- Decision: 2026-12-16: no epic PRD, UX or architecture run; personal stakes, and the scripts settle each log shape. The epic sits before epic-companion-game-review, whose review reads these decisions.
- Decision: 2026-12-16, risk: combat medium (it reads client-side messages, such as the attack and block answers, that the reader has never parsed); the other three low (lines added to events the reader already records).
- Open question: whether the opponent's attack recipients (player or planeswalker) are in the game state; the scripts read only the operator's own answers. Settled in story 3's work.
- Finding: 2026-12-18, Sofia, answering the line above from the operator's two logs (message shapes only): every attacker of either player carries `attackInfo.targetId` (a seat number for a player, else an object id), and every blocker `blockInfo.attackerIds`. The opponent's attack recipients are in the game state; detail in story 3's Notes.
- Decision: 2026-12-18, Brad: chosen modes move in from the non-goals as story 5 (E13-REQ-12), built right after combat, since both read the client's own answers. They decided two 0.9.1 reviews: Sheoldred's Edict "resolved" with no visible effect (token mode), and Ferocification's mode had to be inferred from damage. Bug 10's whole ability text shows the modes offered, not the one picked.
- Open question: whether spree costs and "choose one or more" modes come through the same client answer (`chooseModalResp`); settled in story 5's work.
