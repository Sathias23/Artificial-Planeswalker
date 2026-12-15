---
type: epic
title: "Arena game reviews report what happened"
parent: initiative-artificial-planeswalker
covers: []
sources: []
companions:
  - _bmad-output/initiative-artificial-planeswalker/tickets/epic-arena-review-accuracy/arena-review-evidence.md
after: []
refined: true
risk: medium
---

# Arena game reviews report what happened

## Description

`read_game_state` is used mostly to review finished Arena games, and the operator's tool-issues log (plugin 0.8.0, games of 2026-11-27 to 2026-12-03) shows reviews that misreport what was played: spells resolve with no cast, a cancelled cast reads as cast, a player at 0 life has no life total, sacrificed tokens have no name and some events sit in the wrong turn. The 2026-12-03 verification reproduced most of them and traced each to the tracker or snapshot (companion `arena-review-evidence.md`). This epic fixes those, then re-checks the issues it could not reproduce against fresh games.

## Outcome

An agent reviewing a finished Arena game reads every cast, resolution and ability under the right card and turn, with no phantom casts; the signal is a review of a fresh game that shows none of issues 2, 11, 14 and 16.

## Requirements

1. R1 (tool-issues #11): Every cast, resolution and ability the log reports appears in the review, including those Arena sends as queued game-state messages; a spell that resolved has its cast event.
2. R2 (tool-issues #2): A player whose life total is 0 reads as 0, never missing.
3. R3 (tool-issues #14): A cast the player backs out of (an Arena undo) leaves no event behind.
4. R4 (tool-issues #11 turn labels, #16): Every event carries the turn it happened in and sits in order; a cleanup-step discard sits in the turn that ended, before the next turn begins.
5. R5 (tool-issues #16, #11): A public card or token that moves where its new object is not visible (a sacrificed token, a graveyard card returned to hand) keeps the name it had before the move.
6. R6 (tool-issues, Note): Every `read_game_state` result names the server version that produced it.
7. R7 (tool-issues #3, #9, #10, #13, #19): Each of issues 3, 9, 10, 13 and 19 is settled against games played after R1-R5 ship: fixed, or a ticket carrying its evidence.
8. R8 (tool-issues #10): An adventure spell's resolution is named as the half that was cast, as its cast already is.
9. R9 (tool-issues #20): A finished game reads as finished, with its result, even when Arena summarized the final game state instead of logging it; the result warns that the events of that stretch are missing.

## Constraints

- `src/arena/` stays framework-free and never touches the project database (`AGENTS.md`, Where things are).
- Fixtures are synthetic (`tests/fixtures/arena.py`); a real `Player.log` names players and account ids and is never committed (`AGENTS.md`).
- Behaviour is tested through `read_game_state`, the real entry point (`AGENTS.md`, Policy).
- A result-model or docstring change updates the magic-deckbuilding skill where it describes `read_game_state` and rebuilds `plugin/`; each story is one PR off `master` that runs the full Python gate (`AGENTS.md`).

## Done when

- A synthetic log holding a queued cast, an undone cast, a player at 0 life, a sacrificed token and a same-message cleanup discard reads through `read_game_state` with each event present once, named and in its turn (R1-R5).
- Every result carries the server version (R6).
- A synthetic log with an adventure cast and resolved, and one ending in a summarized game state followed by the match-completed message, reads with the cast half named on both lines and the game finished with its result and a warning (R8, R9).
- Issues 3, 9, 10, 13 and 19 each have a recorded verdict from games played on the fixed build (R7).
- CI on `master` is green, `plugin/` and the skill are in step, and the epic ships in a tagged release.

## Boundaries

- Not here: the minor review gaps found after the first spike game (#9 declined-trigger outcome, #17, #18, #22 trigger targets, the opening hand and mulligan, the first "turn begins" line with no turn); standalone tickets in `_bmad-output/backlog/`.
- Not here: the deck-tool issues from the same log (double-faced card text, name-only import, short deck ids; standalone tickets in `_bmad-output/backlog/`), Brawl construction rules (#6), Arena rarity (#7, near epic-reliable-deck-workflows 2.5), semantic search (#8), Oko's legality (#15, not a bug).
- Must not change: `read_game_state` stays read-only and stateless; a log shape the reader does not know costs one event or field, never the whole read; `recent_events` and `earlier_events` keep their meaning.

## References

- companion — `_bmad-output/initiative-artificial-planeswalker/tickets/epic-arena-review-accuracy/arena-review-evidence.md`, the verification per issue
- source — `C:/Users/Sathias/Ideas/magic-the-gathering/tool-issues.md` (the operator's tool-issues log, outside the repo), issues 2, 3, 9, 10, 11, 13, 14, 16, 19, 20 and the closing Note
- parent — `_bmad-output/initiative-artificial-planeswalker/initiative-artificial-planeswalker.md`, Constraints
- process — `AGENTS.md` and `CONTRIBUTING.md`, the gate and the generated-artifact table

## Notes

- Decision: 2026-12-03, Brad: tickets written from the tool-issues review; the epic covers no initiative Requirements id (the Arena server postdates them), so its lines cite the tool-issues numbers.
- Decision: 2026-12-03, tracer bullet: entry 1 (the tracker keeps every state Arena sends). It carries the confirmed, widest-impact cause (dropped queued messages) and the cheapest fixes beside it.
- Decision: 2026-12-03: no Refactor sweep; the epic has three entries. Revisit if the spike adds tickets.
- Decision: 2026-12-03, risk: entry 1 medium (it changes which messages the tracker applies, so every review's event list shifts); entry 2 and the spike low (labels and names only; no code).
- Decision: 2026-12-03, Brad: entry 1 rolls back the events recorded at states after an undo message's `prevGameStateId` (the 2026-12-02 shape: undo state 354, prev 352, the cast at 353), from that one sample and with no deliberate capture first. Logged for later: if a review shows a lost or surviving event around an undo, capture an undo log then and revisit the rule.
- Verdict: 2026-12-04, spike entry 3, first game (Data vs Dathon, His Heart Open, re-read on 0.9.0; operator's tool-issues #21 re-read): #11 fixed (every opponent cast present, Utopia Sprawl included, and Dathon's `{2}` activation); #16 fixed for sacrificed tokens, a token dying in combat not yet seen; #21 (bounced permanents named "a card", logged after this epic was written) fixed by R5; #13 sacrificed lands fixed (Flooded Strand and Fabled Passage reach the graveyard), Sylvan Library not yet seen; #10 still open: the cast names the adventure half (Capsizing Wave) but the next line reads "Sword Coast Serpent resolved"; #9 still open: a declined Rydia landfall trigger has no outcome (the doubling not re-seen); #3 not yet seen. Spike stays open for #3, Sylvan Library and #9.
- Decision: 2026-12-04, Brad: after the first spike game, R8 (#10's resolve name) and R9 (#20's lost game end) join this epic as entries 4 and 5, and #19 joins the spike's re-check list; #9 is settled for R7 by backlog bug 4 rather than a ticket in this epic (minor), and #17, #18, #22, the opening hand and mulligan, and the untagged first turn go to `_bmad-output/backlog/` as tickets 5-9.
- Decision: 2026-12-04, risk: entry 4 low (one event line renamed); entry 5 medium (it changes whether a game reads as finished and who won, which every review of that game leans on).
- Verdict: 2026-12-16, spike entry 3, games of 2026-12-05 to 12-16 on 0.9.1 (operator's tool-issues "Seen on 0.9.1" lines): #2 fixed (an opponent at −1 reads −1, Queen Kayla); #20 fixed (every game with summarized batches recorded its ending, with the warning); #9 still open and widened: repeated events (Fencing Ace resolved twice, Ajani Steadfast's resolve and loyalty twice, a Marwyn counter twice) in backlog bug 4, raised to P2; #10 not re-seen since 0.9.0; #3, Sylvan Library, a token dying in combat and #19 not seen. Possible #14 regression: "T20 you cast Secret Rendezvous" never resolved (Kotis vs Ajani Resolute, 2026-12-08), an undone cast Arena may log in a shape other than GameStateUpdate_Undo; needs that game's log shape before a ticket. Spike stays open.
- Decision: 2026-12-16, Brad: the decision gaps the 0.9.1 reviews filled with scripts (attacks and blocks, targets, mulligans, phase) go to epic-arena-review-decisions, not here.
