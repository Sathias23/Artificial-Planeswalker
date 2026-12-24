# Deferred Work

Real findings that were not worth doing when they were raised. `bmad-build` and `bmad-code-review` append entries here (`{initiative_folder}/deferred-work.md`). The v6 ledger, `implementation-artifacts/deferred-work.md`, stays on the orphan `process` branch.

## Deferred from: codebase review consolidation of review-codebase-2026-11 (2026-11-09)

Ids are those stamped in `review-codebase-2026-11/review-codebase-2026-11.md` (step 4, `## Summary` → Deferred).

- source_plan: `_bmad-output/initiative-artificial-planeswalker/review-codebase-2026-11/review-codebase-2026-11.md`
  summary: "`M15` (`B2-D3`, `R-F10`): `search_advanced` re-evaluates its filter set in the unique-oracle CTE, the outer query and the count, over unindexable `%…%` LIKEs and an unindexed `GROUP BY oracle_id`, and no `deck_cards` index starts with the foreign-key child column `card_id`. Any rewrite or index waits for a measured case."
  evidence: 'B2 code review and research F10, 2026-11-07/08, `src/data/repositories/card.py:115-124`, `:577`; `src/data/models/card.py`, `src/data/models/deck_card.py`. Settled by `EXPLAIN QUERY PLAN` plus timings on the real `cards.db` for `search_advanced(unique_oracle=True)`, `find_by_name_partial` and a `deck_cards` delete by `card_id` (research §Open questions).'

- source_plan: `_bmad-output/initiative-artificial-planeswalker/review-codebase-2026-11/review-codebase-2026-11.md`
  summary: "`T1-2-D1`: the assessment client tests in `tests/integration/test_mcp_tools.py:984-2016` repeat checks the helper suites already pin (shape parity, byte determinism, sorted lists, delta-equals-subtraction, the four degradation paths). Kept for now: once the data-dir isolation fix (`M47`) lands each costs about 0.2 s, and the wire-text and edit-driven checks have no helper twin. Revisit option (b), moving the structured `confidence` assertions into the helper twins, when the assessment contract next changes."
  evidence: 'T1-2 code review, 2026-11-09; T1-0 durations (the top 30 Python tests, about 146 s, are almost all in this file).'

- source_plan: `_bmad-output/initiative-artificial-planeswalker/review-codebase-2026-11/review-codebase-2026-11.md`
  summary: "`B4-D3` option (b): let Kindred non-creature spells count as tribe members in synergy detection. It changes what \"tribal density\" means, so it is Brad's call the next time synergy detection is extended. The narrow parsing fixes, option (a), are in the fix list (Q15)."
  evidence: 'B4 code review, 2026-11-08, `src/logic/synergy.py:135`, `:150-154`, `:569-573`.'

- source_plan: `_bmad-output/initiative-artificial-planeswalker/review-codebase-2026-11/review-codebase-2026-11.md`
  summary: "`B5-D5` option (b): replace the provisional Commander pip anchors (23/30/33, a linear scale of the 60-card values) with Karsten's published Commander tables. It waits for a benchmark case, since `mana_efficiency` weighs 0.05 in Commander. The comment fix and fetchland source counting, option (a), are in the fix list (Q17)."
  evidence: 'B5 code review, 2026-11-08, `src/logic/assessment/mana_base.py:266`, `:330-338`; `src/logic/assessment/profiles.py:143-144`.'

- source_plan: `_bmad-output/initiative-artificial-planeswalker/review-codebase-2026-11/review-codebase-2026-11.md`
  summary: "`B5-D3` option (b): also drop Spellbook superset variants from the `combos` list that `assess_deck_power` returns. That is a tool-output change and a separate call. Skipping them in scoring, option (a), is in the fix list (Q17)."
  evidence: 'B5 code review, 2026-11-08, `src/logic/assessment/combos.py:181-198`; `src/logic/assessment/dimensions.py:594-621` (205 two-card pairs have supersets, up to 237 for one pair).'

- source_plan: `_bmad-output/initiative-artificial-planeswalker/review-codebase-2026-11/review-codebase-2026-11.md`
  summary: "A colour-identity search filter (follows decision D2, 2026-11-09): `search_cards`' `at_most` and the semantic tools filter card colours, so a Commander search returns off-identity cards (Golgari Signet under mono-white) unless the agent checks identity itself. D2 kept the colour semantics and corrects the docstrings and skills. An identity filter is a new tool parameter, and on the semantic path it also needs new vec0 metadata columns and a `--rebuild`."
  evidence: 'B2 code review (`B2-D1`), 2026-11-08, `src/data/repositories/card.py:435`, `:463`, `:517-524`; `src/search/index_builder.py:372-375` stores `cards.colors`, deliberately not `color_identity`.'

## Deferred from: board review of epic-codebase-quality-pass (2026-11-09)

Fix findings Brad dropped at the board review; ids are those stamped in `review-codebase-2026-11/review-codebase-2026-11.md`. The ruling and its reason are in the epic's Notes (`tickets/epic-codebase-quality-pass/epic-codebase-quality-pass.md`).

- source_plan: `_bmad-output/initiative-artificial-planeswalker/review-codebase-2026-11/review-codebase-2026-11.md`
  summary: "Story 33 (`B4-P10`, `B4-P13`, `B4-P16`, `B4-P18`), mana-curve polish: assert the land recommendations as exact strings rather than substrings; name the repeated curve thresholds (35/45/40/3.5/0.25 and the early-play count) once; stop a deck under three cards being told \"Add ~0 lands (target: 0 lands)\"; split lands from spells in one pass instead of a pairwise Pydantic comparison, dropping the dead `cmc is None` arms. Dropped because the only visible effect is the tiny-deck message and story 36 rewrites land detection in the same file; revisit if `mana_curve.py` is touched for its own sake."
  evidence: 'B4 code review, 2026-11-08, `src/logic/mana_curve.py:74-88`, `:146-234`, `:203-206`; `tests/unit/logic/test_mana_curve.py:125`, `:136`.'

- source_plan: `_bmad-output/initiative-artificial-planeswalker/review-codebase-2026-11/review-codebase-2026-11.md`
  summary: "`B6-D3` option (a): fold `MODEL_NAME` and `EMBEDDING_DIM` into the index's content hash, so a model swap that keeps 384 dimensions re-embeds every card instead of ranking new query vectors against old card vectors. Deferred because it forces one full re-embed on every user's machine to guard a swap nobody has planned; add it in the PR that changes the embedding model."
  evidence: 'B6 code review, 2026-11-08, `src/search/index_builder.py:225-244`, `src/search/embedder.py:39-40`.'

## Deferred from: story 4.2 (Python tests are hermetic), 2026-11-10

- source_plan: `_bmad-output/initiative-artificial-planeswalker/tickets/epic-codebase-quality-pass/tickets/story-python-tests-are-hermetic-and-share-one-fixture-set-plan.md`
  summary: "With the per-test data dir removed (every test sharing one data dir, so one `image_cache`), the suite spins at 100% CPU after `tests/unit/companion/test_routes_card_image.py::TestARepeatRequestMakesNoCdnRequest::test_the_second_request_is_served_from_a_file_that_actually_exists` and never finishes, instead of failing. The root `isolated_data_dir` fixture prevents the state today, but an isolation regression would hang CI rather than go red (no pytest-timeout, no job timeout until story 4.4)."
  evidence: "Observed during story 4.2's isolation probe (literal fixture deletion, `PLANESWALKER_DATA_DIR` pointed at one scratch dir): 30+ min at 100% CPU, killed. Pre-existing code; medium, the spinning loop not yet located. Settle by running that class with a pre-populated shared `image_cache` and finding the loop."

## Deferred from: story 4.4 (CI runs the recall eval, the Windows halves and bounded jobs), 2026-11-10

- source_plan: `_bmad-output/initiative-artificial-planeswalker/tickets/epic-codebase-quality-pass/tickets/story-ci-runs-the-recall-eval-the-windows-halves-and-bounded-jobs-plan.md`
  summary: "The pre-commit `mypy` hook (`files: ^src/`, filenames passed) skips a commit that only deletes a `src/` module, the same `--diff-filter=ACMRTUXB` gap T2-P8 fixed for `build-plugin-sync`, so a deletion that breaks an import elsewhere passes locally and fails CI's mypy step. For story 4.65, whose D10 rewrite makes it a `pass_filenames: false` `uv run mypy src/` hook: give it `always_run: true` too."
  evidence: "Found grepping the T2-P8 pattern across `.pre-commit-config.yaml` in story 4.4. Costs a CI round, not a bad merge (CI runs mypy on both platforms). Left to 4.65 because that story replaces the hook; ruff, ruff-format, no-local-machine-paths and ui-prettier-check cannot fail on a deletion."

## Deferred from: story 7.6 (Assessment dimensions are pinned before they change), 2026-11-12

- source_plan: `_bmad-output/initiative-artificial-planeswalker/tickets/epic-quality-analysis/tickets/story-assessment-dimensions-are-pinned-before-they-change-plan.md`
  summary: "`dimension_vector`'s docstring (`src/logic/assessment/dimensions.py`) still says the curves' tests \"verify shape, clamps, and the monotone directions only\"; since 7.6 the suite pins exact `mana_efficiency`, `resilience`, `card_advantage` and `combo_potential` values. Fix the sentence with the next story that edits `dimensions.py` (7.5 or 7.8), rebuilding `plugin/` in that PR."
  evidence: "Found by 7.6's quick review lens; verified against the docstring at baseline `fb82633`. 7.6 is tests-only by intent (no `src/` or docstring change), so the stale sentence could not be corrected there. Low: it misleads a contributor about which pins exist, it does not change behaviour."

## Deferred from: story 7.5 (the agent and the companion report the same card statistics), 2026-11-12

- source_plan: `_bmad-output/initiative-artificial-planeswalker/tickets/epic-quality-analysis/tickets/story-the-agent-and-the-companion-report-the-same-card-statistics-plan.md`
  summary: "`src/logic/mana_curve.py::generate_contextual_feedback` and its helpers keep their own `int(cmc)` buckets (a sparse distribution with a 0 bucket and no 7+ cap), the last bucketing rule outside `card_statistics.py`; delete the function (it has no caller in `src/`) or route it through `mana_value_bucket`."
  evidence: '7.5 quick review, 2026-11-12: `mana_curve.py` `generate_contextual_feedback` and `_is_good_addition` / `_generate_*` read `int(added_card.cmc)`; `grep -rn generate_contextual_feedback src/` finds only its definition. Its land rule already moved to `is_land` in 7.5; its numbers reach no tool output, so nothing a user sees disagrees today.'

## Deferred from: story 9.7 (deck and connection recovery never leave silent stale state), 2026-11-13

- source_plan: `_bmad-output/initiative-artificial-planeswalker/tickets/epic-quality-ui-state-and-tests/tickets/story-deck-and-connection-recovery-never-leave-silent-stale-state-plan.md`
  summary: "F2-D1 option (a), second half: re-arm the CAP-3 probe on every re-drive, under a hard cap. 9.7 routes a refetch's transient refusal through the existing probe, but keeps one probe per healthy episode. So a deck route that keeps refusing while the poll answers healthy gets one extra read, after which the deck stays stale with no marker. Build the capped re-arm in `useDeckState` (`ui/src/state/deck.ts`), with a vitest proof that a repeat refusal re-probes up to the cap and then stops."
  evidence: "9.7 report, 2026-11-13; the bound is stated in the `useDeckState` docstring (`ui/src/state/deck.ts` around 613-626). Brad ruled 2026-11-13 that F2-D1 counts as resolved for the core pass and this half goes to backlog. Low: it needs the deck route to fail repeatedly while `/health` succeeds, a backend bug that would show elsewhere."

## Deferred from: code review of bug-reviews-repeat-some-events-plan (2026-12-16)

- A new game with no logged `GREMessageType_ConnectResp` would keep the tracker's recorded annotation ids (`_recorded`, cleared only in `_reset` at `src/arena/tracker.py` about line 161), so a game whose annotation ids restart would lose those events as repeats. Unverified, high if true: all 7 games in the operator's `Player.log` and `Player-prev.log` (2026-12-16) open with a ConnectResp, and neither log has a summarized batch. Before this change such a game would already have kept the previous game's events. Settle with a log where a new matchID or gameNumber appears with no ConnectResp before it.

## Deferred from: code review of story-reviews-can-read-an-earlier-game-in-the-log-plan (2026-12-18)

- `SnapshotBuilder._room_game_result` (`src/arena/snapshot.py`) now takes an earlier best-of-three game's result from a completed match room at `resultList[gameNumber - 1]`, assuming the room lists one game-scope result per game in game order. Unverified, medium if wrong: only a game whose own final state was summarized uses this path, and it would read the wrong win or loss. Both real logs of 2026-12-18 are best-of-one. Settle with a real best-of-three `MatchCompleted` room reduced to message shapes.
- Extends the 2026-12-16 entry above: with `GameHistory` (backlog 12), a connect lost inside a summarized batch would also merge two games into one tracker, so `games_in_log` undercounts and every `games_back` index before that point shifts by one. Unverified: 10 of 10 real games log their connect. Settle with a log whose connect batch was summarized; a guard would start a new game when a state's `matchID` or `gameNumber` changes.

## Deferred from: code review of story-decklists-import-from-plain-card-name-lines-plan (2026-12-19)

- `4x Card Name` and `SB: 2 Card Name` lines still fail as `invalid` (`src/mcp_server/tools/deck_import.py:58`). Pre-existing: those forms never parsed; the wider deck-site formats belong to epic-reliable-deck-workflows entry 4.
- Story 2's "Risk low: a parse widening on one tool" note and its plan's `review: none` pin predate requirement 6, which changes the shared name resolver behind every name-taking tool. A ticket edit for Brad when marking it done.

## Deferred from: code review of bug-double-faced-cards-show-no-mana-cost-or-rules-text-plan (2026-12-19)

- Transform and modal double-faced card summaries show `colors: []`: the importer derives colours from faces only for reversible cards (`src/data/importers/transformers.py:324`). Pre-existing; bug 1's Boundaries forbid changing colours.
- `search_cards` keyword and oracle-text filters (`src/data/repositories/card.py:430,599,611`) and the semantic index read only the top-level `oracle_text`, which is empty on multi-faced cards, so face text shown in a summary is never matched. Pre-existing; the index is out of scope (tool-issues 8).
- `detect_synergies` skips multi-faced cards: every rule checks the top-level `oracle_text` (`src/logic/synergy.py:144,231,346,409,474`). Pre-existing.
- The `src/data/schemas/card.py:5-7` header says `CardSummary` reaches the companion OpenAPI via `DeckCardSummary`, but `ui/src/api/openapi.json` holds neither. Pre-existing stale comment.

## Deferred from: code review of story-reviews-show-every-attack-who-stayed-home-and-every-block-plan (2026-12-19)

- Stayed-home assumes every offered attacker commits in the same game state. Unverified, medium if real. Settle with a real log where attackers commit across more than one state; none of the 17 captured combats did.
- An undo that crosses a declare or combat step may lose a declined-attack or declined-block line, list an attack again, or keep an offer the undo rolled back (`_roll_back_offers` and the full-state compare). Unverified, medium if real. Settle with a real log holding an undo after a declare step; both captured undos were in Main1.
- A declare-attackers request carrying only `qualifiedAttackers` opens no offer. Unverified, medium if real. Settle with a real request whose `attackers` is missing or differs; all 25 captured requests match.
- The operator's own block is assumed to show as `BlockState_Blocking` (plan flag 3). Unverified, medium if real. Settle with a real log in which the operator blocks; the opponent's two captured blocks use it.
- The board still names an opponent's face-down creature when the object carries a card number (INV-1, plan flag 2). Pre-existing: `_object_name` is unchanged and the story's Never list keeps the board as is.
- The board's `attacking` flag counts tentative `AttackState_Declared` picks, which the events do not list. Pre-existing: the flag logic is unchanged and the Never list forbids changing it here.
- A creature put onto the battlefield attacking (a token from a trigger, ninjutsu, myriad) reads the same as a declared attack (`X (you) attacked opponent`). Deferred: Brad, 2026-12-19, ticket for later; no captured log holds one, so its shape is unverified, and the story does not ask for it.

## Deferred from: code review of bug-reviews-do-not-show-who-controls-a-stolen-card-plan (2026-12-19)

- Detecting a steal assumes `controllerSeatId` changes on the same instance while it stays on the battlefield (`src/arena/tracker.py:578`). No real log holds a steal; if Arena marks one with an annotation or a new instance id, the gained and regained lines never appear. Unverified, medium if real. Settle with a real log holding a steal and record its shape in bug 14's ticket.
- An undo full state without an int `prevGameStateId` keeps a rolled-back steal line (`src/arena/tracker.py:331`). Pre-existing for every event kind: rollback has always needed an int `prevGameStateId`. Unverified; settle with a real undo state's shape, as neither current log holds one.

## Deferred from: code review of story-the-operator-imports-a-file-of-owned-cards-and-looks-a-count-plan (2026-12-20)

- **Import speed at a realistic collection size is unmeasured.** `import_collection` resolves each distinct name with a separate `resolve_name` call, and every miss runs a substring scan. Nobody has timed an import of a collection-sized file, so a client timeout on a large collection is unverified. If it happens it would be medium. Settle it by timing a made-up import of about 5,000 distinct names, and batch the exact-name resolve if it is slow. Partly taken by story 14.3 (2026-12-20): Brad's real import is timed in its manual check; his file resolves every name exactly, so the made-up timing of unresolved names stays here.
- **The skills' `lookup_card_by_name` row omits `database_not_initialized`.** This predates story 14.2: the four skills list the lookup's statuses without it, though the tool can answer it. Taken into story 14.3 (2026-12-20), with the same gap on the three search rows.

## Deferred from: code review of story-searches-show-and-filter-on-owned-counts-plan (2026-12-21)

- **No guard enforces that the companion never reads the collection.** The AST guard in `tests/unit/companion/test_import_boundary.py` bans only listed write methods. `get_owned_counts` sits in the allowed read set, and the module-level `collection_state_on_connection` and `owned_counts_on_connection` aren't in the pinned repository surface at all, so the epic's "nothing under `src/companion/` reads the collection storage" holds in today's code but nothing enforces it. The gap dates from story 14.2's reads.
- **The `search_cards` `page_size` wording is wrong.** The skills' `search_cards` row and the tool docstring say `page_size` is "silently capped at 50", but the tool answers `invalid` above 50. The wording predates story 14.3.

## Deferred from: code review of bug-meaning-based-searches-rank-close-matches-below-loose-ones-plan (2026-12-23)

- **The recall eval's rank bars may not hold on Linux.** `_RANK_CASES` in `tests/integration/search/test_rag_eval.py` leaves one or two places of slack (bars 7 / 4 / 7 / 5 against observed 5 / 3 / 5 / 1), all measured on Windows; `recall-eval.yml` runs on `ubuntu-latest` and weekly. Unverified (medium if true): the first recall-eval run on the pushed branch settles it.
