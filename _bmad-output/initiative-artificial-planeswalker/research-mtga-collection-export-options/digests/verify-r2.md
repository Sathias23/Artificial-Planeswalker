# Verification round 2: routes for exporting an MTGA collection

Retrieved 2026-12-19. Every verdict rests on a page, feed or API response fetched in this run (curl, `gh api`, web search); nothing is taken from memory. 18 of the 22 budgeted tool calls were used.

**Result: 14 verified, 0 disputed, 0 unverified, 0 overturned.** Claims 2 and 12 are verified with a correction of detail.

Basis labels:

- **primary-only**: the fact is one only the primary source can hold (a repository's own code or dates, a document's own text, a vendor's own price or feed), and the re-read confirms it.
- **primary + independent**: the re-read confirms it and a separate publisher agrees.

| # | verdict | basis | evidence (quoted from the source) | independent source URL | correction |
|---|---------|-------|-----------------------------------|------------------------|------------|
| 1 | verified | primary + independent | Table header "Free", "Premium". "Export Collection to CSV": Free cell empty, Premium cell ticked. "Collection Browsing", "Collection Syncing": both ticked. "$7.99/month plus applicable taxes and fees. Price in USD. Cancel anytime." | https://draftsim.com/mtg-collection-tracker/ ("export your collection as a CSV file, but this feature requires a premium subscription") | none |
| 2 | verified | primary-only (vendor's own feed) | `version: 3.14.2-latest` and `releaseDate: '2026-12-18T01:43:04.418Z'` | none possible | The version string is literally `3.14.2-latest` (package `untapped-companion-3.14.2-latest-x64.nsis.7z`), not bare `3.14.2`. |
| 3 | verified | primary-only (document's own text) | "The Companion does not inject or "hook" any code into the game's process"; "The Companion uses standard Windows and macOS APIs to access the game's memory in read-only mode" | none possible | none |
| 4 | verified | primary-only (vendor's own docs) | Row "inventory_cards / game_info / Card ID + Quantity. / See notes / 180.0"; data example `{"card_id":77460,"quantity":1}` | none possible | none |
| 5 | verified | primary-only (repository's own code and dates) | `"tag_name":"v1.1.0"`, `"published_at":"2026-11-30T11:47:05Z"`; `"license":"GPL-3.0"`; `header := []string{"arena_id", "quantity", "name", "set"}`; `s.BaseURL+"/cards"`, `s.BaseURL+"/allCards"` | none possible | none |
| 6 | verified | primary-only (repository's own code) | `entries = self._aggregate(collection)`; `key = (name, set_code)`; `raw[key].count += qty`; `raw[key].arena_ids.append(cid)`; JSON row `"count": e.count`, `"arena_ids": e.arena_ids` | none possible | none |
| 7 | verified | primary-only (Wizards' own text and timestamps); a search for third-party coverage found none | "Patch Notes - 2026.62.30", `created_at 2026-08-24T21:59:39Z`: "This update contains a major update for Unity, the underlying engine behind the MTG Arena client." Newest: "Patch Notes - 2026.66.20", `2026-12-16T19:06:39Z` | partial only: the log in claim 14 shows the client on Unity 6000.3.14 in November 2026 | none |
| 8 | verified | primary-only (Riot's own text); two secondary write-ups repeat the same dates but cite Riot's notice, so they are not independent data | "Starting October 6, 2026, Riot will begin proactively preventing game memory access by default for all unknown third-party applications, for all titles"; "grace period until April 2027"; "This change does not result in bans by itself" | secondary: https://shattered.io/riot-memory-access-block-valorant-rank-trackers-april-2027-privacy/ and https://senseos.gg/guides/league-of-legends/third-party-apps-after-memory-block/ | none |
| 9 | verified | primary-only (document's own text) | "Fixed: A bug that caused logs not to populate with certain messages. This should allow third-party trackers to restore their lost functionality." | none possible | none |
| 10 | verified | primary-only (repository's own changelog, issue and dates) | `## [0.2.0] - 2026-04-25`; "**Breaking:** Dead `StartHook` `PlayerCards` collection-event path"; issue #147: "its doc comment notes that the structured collection API was removed in 2021"; `pushed_at 2026-12-18T13:50:30Z` | none possible | none |
| 11 | verified | primary-only (repository's own code and dates) | "PAPA._instance → InventoryManager → InventoryServiceWrapper → Cards / m_inventory"; "estruturas do Mono (MonoBleedingEdge x64, Unity 2021+ / Unity 6)"; `v1.3.0`, `2026-12-18T04:52:36Z`; `"license":null` | none possible | none |
| 12 | verified | primary-only (repository's own module docs and code) | "every time MTGA's log carries a `Changes[*].GrantedCards` payload"; `row["GrpId"]`, `row["SetCode"]`, `row["CardAdded"]`, `row["VaultProgress"]`; "Pack-open events from inventory … have not yet been observed in the dataset" | none possible | "Current logs" overstates the source: it dates its observation "Sources observed in real logs (April 2026)", and the repository was last pushed 2026-09-25. |
| 13 | verified | primary-only (the capture's own text) | "Last Updated: May 17, 2022"; "(d) using third-party programs or tools not expressly authorized by Wizards in any way, for any purpose" | none possible | none |
| 14 | verified | primary-only (the issue's own text) | "The unity version the process is running (6000.3.14 in 64 bits mode) is not supported. Offsets of 2020.3.13 selected instead." | none possible | none |

## How each was read

- **1**: `https://mtga.untapped.gg/premium` fetched with curl; the comparison table's cell markup was read directly.
- **2**: `latest.yml` fetched with curl.
- **3**: help article fetched with curl; the title "Is the Untapped.gg Companion safe to use?" matches the page's `h1`.
- **4**: Overwolf page fetched with curl.
- **5**: `gh api` for the repository, releases, `core/export.go`, `core/daemon.go` and README. Release assets are `MTGA-Collection-Exporter-Offline-Setup-x64.exe`, `…-Online-Setup-x64.exe` and `…-Portable-x64.zip`. `daemon.go` restricts downloads to `/frcaton/mtga-tracker-daemon/releases/download/`.
- **6**: `mtg.py` on `main` (1,891 lines, self-labelled v3.4), `CollectionWriter` section read in full.
- **7**: the article JSON and the help-centre article list sorted by `created_at` descending.
- **8, 9**: pages fetched with curl.
- **10**: `CHANGELOG.md`, issue #147 and repository metadata through `gh api`.
- **11**: `mtgastats/collection.py`, the latest release, the root file listing and README through `gh api`.
- **12**: `lib/scry_2/economy/card_grant.ex`, `lib/scry_2/events/economy/cards_granted.ex` and `lib/scry_2/events/identify_domain_events.ex` through `gh api`.
- **13**: the capture's raw form (`…/web/20250803011537id_/…`), because the ordinary replay URL returned HTTP 429 on the first try. The Wayback availability API confirms a status-200 capture at timestamp `20250803011537`.
- **14**: issue #4 body through `gh api` (opened 2026-11-11, still open, no comments).

## Things that contradict or sharpen a claim

- **Claims 5, 7 and 14 together: the daemon route is running on fallback offsets.** The latest `frcaton/mtga-tracker-daemon` release is 1.0.12.0, published 2026-09-09, sixteen days after the Unity patch. It is the only commit since 2026-08-15, and its message is about Steam/Proton path resolution, not Unity offsets. The November log in claim 14 is from that same 1.0.12.0 build: it calls Unity 6000.3.14 "not supported" and selects 2020.3.13 offsets. The exporter in claim 5 carries a regex for exactly that message (`(?i)unity version.*not supported`, `core/daemon.go` line 652).
- **Claim 14: the read still worked.** The issue reports an export of 5,071 unique card names and 9,604 copies on the fallback offsets. The four missing cards all have accented characters in their names (for example "Dúnedain Rangers"). That pattern suggests a name-mapping fault more than an offset fault, but this is my inference; the reporter says the cause is unknown.
- **Claim 7: the patch note does not name the Unity version.** The 6000.3.14 figure comes only from the claim-14 log. The example search URL in the claim returns mostly 2024 and 2025 notes on its first page; the article URL and the sorted article list are what confirm the claim.
- **Claim 6: the per-printing data exists and is thrown away.** `write_all(self, collection: Dict[int, int])` receives Arena id to quantity, then `_aggregate` collapses it before any writer runs. The JSON output keeps an `arena_ids` list per row but only a summed `count`. Two further merges go beyond (name, set): blank-set rows fold into the single named-set row of the same name, and an "A-" name prefix is stripped by default. The v3.4 changelog says earlier versions produced "large broken quantities" by summing duplicate Arena ids. Licence is MIT; last push 2026-12-18.
- **Claim 5: more columns and one more profile than the claim lists.** The rich profile appends 18 columns (`set_name`, `collector_number`, `rarity`, `mana_cost`, `cmc`, `colors`, `color_identity`, `type_line`, `oracle_text`, six legality columns, `scryfall_id`, `metadata_match`). An aggregate profile uses a different header: `quantity, name, printings, sets`. The README states "GNU GPL v3.0 or later". v1.0.4, v1.0.5 and v1.1.0 were all published on 2026-11-30.
- **Claim 11: only the Mono layout offsets are hard-coded.** Classes and fields are found by name. The docstring itself warns that the offsets can change if Arena changes Unity version. There is a fallback root (`WrapperController.<Instance>k__BackingField`), the reader raises on any platform other than Windows, and neither the repository root nor the README carries a licence statement.
- **Claim 12: the documentation is module docs inside source files, not a standalone document.** The payload can also arrive as `DTO_InventoryInfo.Changes`. The repository tree contains `decisions/architecture/2026-04-22-034-memory-read-collection.md` and `.claude/skills/mono-memory-reader/SKILL.md` (file names only, not read), which suggests this project reads the full collection from memory and uses the log only for grants.
- **Claim 10: the "removed in 2021" statement has no Wizards citation.** Issue #147 attributes it to the parser module's own doc comment and to findings "confirmed in Discord". The changelog entry adds "inventory is the only supported `StartHook` snapshot". The latest changelog version is 0.8.3 (2026-11-27), so the 2026-12-18 push is not a changelog release and may be on a non-default branch.
- **Claim 13: the phrase is a sub-item, not a standalone clause.** It is item (d) in a list under the clause on unauthorized connections to the Websites, Games or Services, directly before "(iv)". Its scope is therefore open to a narrower reading than the quote alone suggests.
- **Claim 8: the wording is narrower than "approved tools".** Riot says "known and currently approved tools", and "all titles, including League, TFT, and VALORANT". The page concerns Riot only; it says nothing about Wizards or MTGA.
- **Claim 4: documentation only.** The `inventory_cards` row is listed against GEP version 180.0. I did not test whether the event still fires on the current Arena client.
- **Claim 3: the article covers the Companion across all supported games**, not MTGA specifically.
- **Claim 1: minor page details.** "Collection Syncing" appears twice in the comparison table, ticked for Free and Premium both times. The search listing for the page shows a "6 months for the price of 5" promotion alongside the $7.99 monthly price.
