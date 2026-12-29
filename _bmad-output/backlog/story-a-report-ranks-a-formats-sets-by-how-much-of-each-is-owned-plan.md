---
title: "A report ranks a format's sets by how much of each is owned"
type: feature
ticket: '16'
created: '2026-12-29'
status: review
baseline_revision: '9ef9a44'
route: oneshot
route_source: auto
risk: medium
review: ''
review_source: ''
lenses_ran: []
review_loop_iteration: 0
context: []
---

## Intent

**Problem:** the operator wants to know which booster sets they own least of, so the packs they buy
hold more new cards. `cards` keeps one printing per card, so it cannot say which sets hold a card.

**Approach:** the card import already streams every printing; keep which cards each pack set holds
in two new tables (`card_sets`, `set_cards`). A read-only tool, `report_set_coverage`, joins them to
the imported collection and the format's legalities and ranks the sets by the share owned.

## Implementation Notes

- `SetPoolCollector` (`src/data/importers/set_pools.py`) gathers the sets in the import's first pass;
  `store_set_pools` writes them after the reconcile. A failed write is reported, never fatal, and
  keeps the old set data. Only `default_cards` carries every printing, so other bulk types leave the
  stored sets alone.
- Scryfall flags no card `booster: true` in the sets released since March 2026, so an unflagged set
  counts every printing except those sold only another way.
- `src/logic/set_coverage.py` decides which sets belong: nine tenths of the lowest-rarity cards in
  the format, half the cards on the asked platform.
- Checked on a copy of the operator's database: the report answered `set_data_missing`, a refresh
  took 34 s and kept the whole collection, and the report then listed all 20 Standard sets on Arena
  in about 0.4 s.

Proof (planted together: meld results kept, the three thresholds moved, the empty-file guard
removed, the legality order reversed):

    full suite (-m 'not integration'): 4221 collected, 16 failed, 0 errored, exit 1
      RED    tests/integration/mcp_server/test_set_coverage_tool.py::test_a_restricted_card_counts_and_a_banned_common_does_not
      RED    tests/integration/mcp_server/test_set_coverage_tool.py::test_a_file_that_names_no_booster_set_leaves_the_stored_sets_alone
      RED    tests/unit/data/importers/test_set_pools.py::test_a_meld_result_is_not_a_card_in_the_packs[True]
      RED    tests/unit/data/importers/test_set_pools.py::test_a_meld_result_is_not_a_card_in_the_packs[False]
      RED    tests/unit/logic/test_set_coverage.py::test_a_set_qualifies_at_nine_tenths_in_the_format_and_half_on_the_platform[tally1-False]
      RED    tests/unit/logic/test_set_coverage.py::test_a_set_qualifies_at_nine_tenths_in_the_format_and_half_on_the_platform[tally3-False]
      RED    tests/unit/logic/test_set_coverage.py::test_a_rarity_decides_the_format_from_a_tenth_of_the_set[9-True]

(The other nine reds are tool tests the reversed legality order also breaks.)

Proof (planted together: the fallback for unflagged sets removed, the laxer of a card's two rows
taken):

    full suite (-m 'not integration'): 4221 collected, 18 failed, 0 errored, exit 1
      RED    tests/integration/mcp_server/test_set_coverage_tool.py::test_the_report_ranks_the_formats_sets_least_owned_first
      RED    tests/integration/mcp_server/test_set_coverage_tool.py::test_a_stale_rows_ban_is_not_hidden_by_the_other_row
      RED    tests/unit/data/importers/test_set_pools.py::test_a_set_with_no_booster_flag_counts_all_but_the_cards_sold_another_way[bundle]

(The other fifteen reds are further tests over a set with no booster flag.)

## Code Review

### 2026-12-29

**Code review complete.** Two independent reviewers; no crash, data-loss or transaction bug. 18 `patch`, all applied (the five test gaps and related wording are grouped below).

- [x] [Review][Patch] The joined back of a meld pair counted as a card in the packs (BRO, EMN, INR, SIR, FIN) [src/data/importers/set_pools.py]
- [x] [Review][Patch] The message said to raise `limit` when it was already at its maximum [src/mcp_server/tools/set_coverage.py]
- [x] [Review][Patch] With two rows for one card, the text `max()` let `legal` hide `banned` [src/data/repositories/card_set.py]
- [x] [Review][Patch] `setup.py` did not report a failed set write [setup.py]
- [x] [Review][Patch] Building the sets held the event loop for about half a second [src/data/importers/scryfall.py; src/data/repositories/card_set.py]
- [x] [Review][Patch] Alchemy sets topped the Historic ranking with nothing to mark them; each set now carries `set_type`, and the tool description and skill say its packs' commons come from the set it follows
- [x] [Review][Patch] "Likeliest to hold a new card" claimed more than a share of distinct cards shows; reworded everywhere
- [x] [Review][Patch] The fallback was not "within 27 cards for every Standard set": Foundations misses 91 of 271 and adds 27 [src/data/importers/set_pools.py; ticket Notes]
- [x] [Review][Patch] "Arena-only sets" without the flag are only some of them [src/data/importers/set_pools.py]
- [x] [Review][Patch] Bonus-sheet cards are not counted, and nothing said so [README.md; src/mcp_server/server.py]
- [x] [Review][Patch] README did not say the report has no rotation dates
- [x] [Review][Patch] The skill did not pass `games: ["paper"]` for a paper player
- [x] [Review][Patch] Stale tool counts [README.md; docs/plugin-structure.md]
- [x] [Review][Patch] Tests: all five pack set types; both sides of each threshold; a set larger than one insert; restricted and banned cards through the real query; a file naming no booster set
