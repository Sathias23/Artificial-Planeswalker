---
type: epic
title: "Game reviews point at the mistake in the companion"
parent: initiative-artificial-planeswalker
covers: []
sources: []
companions: []
after: [epic-arena-review-accuracy]
refined: false
risk: medium
---

# Game reviews point at the mistake in the companion

## Description

After an Arena match, the operator opens a review in the companion app instead of reading a text review: a list of the moments the agent judged mistakes, each showing the board at that moment beside the agent's note (what was done, the better line, why). The goal is getting better at Arena, so the review is post-game only and its centre is the agent's judgement, not a replay.

## Outcome

After a loss, the operator opens one companion page and sees each mistake on its board with the better line; the signal is a real match reviewed this way end to end.

## Done when

- One post-match command produces the review, and the companion shows it as a list of mistakes, each with its board and note.
- An in-progress game is refused with "finish the game first".
- The skill teaches the agent the note shape (what happened, better line, why), and `plugin/` matches.
- The epic ships in a tagged release.

## Boundaries

- Not here: live or in-match views of any kind; a full turn-by-turn replay; patterns across games (needs stored reviews and a data decision; the likely next epic).
- Waits on epic-arena-review-accuracy: a board drawn from a tracker that drops events shows the wrong game.

## References

- parent — `_bmad-output/initiative-artificial-planeswalker/initiative-artificial-planeswalker.md`, Constraints
- related — `_bmad-output/initiative-artificial-planeswalker/tickets/epic-arena-review-accuracy/epic-arena-review-accuracy.md`
- positioning — commit `e00221c`, read_game_state as post-game review, not live coaching

## Notes

- Decision: 2026-12-03, Brad (party review): the job is finding the mistake, post-game only ("I am using this project to get better at Arena, not to take short-cuts").
- Decision: 2026-12-03, Brad: keep it lean; assume the review's data comes from one post-match command. Expand scope later only if needed.
- Open question: how the arena server reaches the companion (it does not today); settle when the epic is refined.
