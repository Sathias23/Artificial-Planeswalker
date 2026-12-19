---
title: 'technical research: MTGA collection export options'
type: 'technical'
shape: 'select'
topic: 'MTGA collection export options'
decision: 'Which source should supply owned-card counts to the MCP server: keep the patched NthPhantom10 exporter as a file drop, or switch to or add another source'
source: 'native run'
status: complete
preset: 'standard'
validation: 'normal'
created: '2026-12-19'
updated: '2026-12-19'
claims_verified: 26
claims_unverified: 9
claims_disputed: 1
claims_overturned: 1
---

# technical research: MTGA collection export options

**Decision this research serves:** Which source should supply owned-card counts to the MCP server: keep the patched NthPhantom10 exporter as a file drop, or switch to or add another source.

## Executive summary

**Keep the plan, change three details.** Keep consuming an export the user produces, and keep NthPhantom10's exporter as the documented Windows source. The changes:

1. Run it from source on `main`. The released `mtg.exe` predates a fix for a defect that wrote the wrong block of memory as a successful export [15].
2. Key the import on Arena card id, the most widely carried key [5][8][14][19]. No Windows collector was found that emits the ManaBox CSV, which the June 2026 research named as the contract; the one collector that writes it is macOS-only [22].
3. Re-run the exporter on the current client before building on it, and compare its output with a second collector's on the same day. The client took a major engine update on 2026-08-24, after the July 2026 spike [42][1].

The findings behind that answer:

- **Process memory is still the only place the counts live.** The project maintainer's own log of 2026-12-18, with detailed logs on, carries no owned counts [1]. Parser maintainers and collector authors say the same [2][3][5]. No official export or API was found (section A).
- **The field of free collectors is crowded and thinly maintained.** A GitHub search returned 17 collection repositories pushed in 2026, most of them single-author projects (digests/B-r1-1.md). The two with real users each carry a live defect: NthPhantom10's released binary has the wrong-block export above, and the frcaton daemon runs on fallback engine offsets while Windows Defender quarantines its release [9][10] (section B).
- **One supplier is commercially maintained.** Untapped.gg released a build of its Companion app on 2026-12-18 and sells a CSV export for US$7.99 a month. It uploads the collection to its servers, and its CSV columns could not be found [28][29] (section C).
- **On paper the Terms forbid tools of this kind, and no enforcement was found.** Wizards' Terms forbid unauthorised software that reads game information [37]. Five searches found no account sanctioned for a tracker or memory reader, with Reddit unsearched (section D).
- **NthPhantom10's weak point is output correctness, which the agreed requirements do not weight.** Its method guesses which block of memory is the collection, and it has shipped silent wrong answers [15]. Recommendations 3 and 5 answer this with a same-day comparison against a second collector and checks at import.

**Biggest caveat:** nothing was run against the live client in this research. Every statement that a tool works is a third party's report, and NthPhantom10's exporter is untested on the current engine version on Windows.

## Requirements

Agreed at the plan gate, before any candidate research. Full text in [brief.md](brief.md).

| Hard gate | A candidate must |
|---|---|
| G1 | Give per-card owned quantities for the whole collection |
| G2 | Work on the current Windows client |
| G3 | End in a file or local endpoint, with no memory-reading code in this repository |
| G4 | Leave the server holding no credentials |

| Preference | A candidate scores higher when | Weight |
|---|---|---|
| P1 | Someone else keeps it working across client updates | 3 |
| P2 | Account risk under Wizards' terms is low | 3 |
| P3 | It identifies the printing | 2 |
| P4 | Each refresh takes little effort | 2 |
| P5 | The collection stays on the machine | 2 |
| P6 | It is open source and patchable | 2 |
| P7 | It works on macOS | 1 |

## A. Where the owned counts live now

Process memory is the only place owned counts were found. The log, local files and official channels do not carry them.

### The log, checked first-hand

The project maintainer's `Player.log` (2026-12-18) and `Player-prev.log` (2026-12-17) were scanned for structure only: key names, occurrence counts and value types [1]. The client was build 2026.66.20.15161, matching the newest patch notes [43], on Unity 6000.3.14f1 with the Mono backend and detailed logs enabled.

| Looked for | Found |
|---|---|
| `GetPlayerCards`, `PlayerInventory`, `Collection`, `GetAllCards` | Zero occurrences in either log |
| Any map of card id to small integer with 50 or more entries | None |
| `StartHook.InventoryInfo` | Present: `Gems`, `Gold`, `TotalVaultProgress`, `WildCardCommons`, `WildCardUnCommons`, `Boosters`, `Cosmetics`, `VouchersV2`, `Changes` |
| `WildCardRares`, `WildCardMythics` | Absent from both logs. A log fixture in a third-party repository carries both [7], so the client probably leaves out a key whose value is zero; unconfirmed |
| `InventoryInfo.Changes[].GrantedCards` | Present once, as an empty list |
| `DeckSummaries[].UnownedCards` (a 2021 parser type) | Absent |
| Deck contents (`cardId`, `quantity`) | Present for every saved deck. Decks are not ownership |

Three independent publishers agree with the scan. A maintained log parser deleted its collection path in April 2026 because the field no longer appears [3], and its maintainers date the field's removal from the log to 2021 [4]. A 2021 issue on an old log-based exporter records the inventory section vanishing [2]. A November 2026 collector says the client writes the collection "not to `Player.log` (where older trackers used to find it), not to a cache file, not to the registry" [5]. The month usually quoted, August 2021, rests on the date of the 2021 issue and on a forum thread now behind a sign-in gate (medium confidence).

### What the log still offers

Grant records in the log are a freshness signal, not a collection source: they can show that a snapshot is stale. Logs observed in April 2026 carry grant records: `InventoryInfo.Changes[]` entries whose `GrantedCards` rows have `GrpId`, `SetCode`, `CardAdded` and `VaultProgress` [7]. They cover event rewards, draft pools and voucher redemptions. Opening a booster has not been observed producing one, and the tool that documents the record still takes its collection from memory [7].

### Official routes

No in-client export, account page or API was found. Wizards' privacy policy grants rights of access and portability but never mentions Arena or collections [6]. Four searches found no published account of what a data-access request returns (open question 4).

### Other technical routes

| Route | State | Evidence |
|---|---|---|
| Process memory, structured walk | In real use. Walks `WrapperController` to `InventoryManager` to `InventoryServiceWrapper` to `Cards._entries`, a map of Arena id to count | [8][17] |
| Process memory, pattern scan | In real use. Searches raw memory for id and quantity pairs, with or without user-supplied anchor cards | [14][5] |
| Network | One small repository logs in to Arena's servers with a captured refresh token. Its own README says this violates the terms and could get the account banned | [21] |
| Overlay platform | Overwolf documents an `inventory_cards` field, card id plus quantity, for MTG Arena. No Overwolf app with a file export was found | [36] |
| Local files | The client's SQLite card database defines cards only. No on-disk ownership found | [14][5] |
| Screen capture, mod injection | A macOS-only project and one dead repository. Not in use | digests/A-r1-1.md |

> **Security note.** A memory reader sees more than the collection. One reader library documents an account call that returns the player's email and session access token [17].

### Client changes

The engine has moved at least three times in under three years: Unity 2021.3.14 in March 2024 [46], a security-driven Unity update on 2025-10-06 [44], and "a major update for Unity" on 2026-08-24 [42]. The client now runs Unity 6000.3.14f1 [1]; Unity numbers its Unity 6 releases 6000.x. No source says which update moved it to Unity 6; the earliest sighting of a 6000.x client is a user's log of 2026-11-11 [13]. Windows is still on the Mono backend [1]; macOS is on IL2CPP, which needs a separate reader [17][22]. No anti-cheat or anti-tamper was found.

## B. Open-source collectors

Four open-source collectors pass the hard gates on paper. None is both exact and well maintained.

### Collectors that pass the hard gates on paper

| Project | Method | Activity | Output | Live problems |
|---|---|---|---|---|
| NthPhantom10/MTGA-collection-exporter (Python, MIT) | Pattern scan; the user types anchor cards and quantities, saved for reuse | Most recently updated: last commit 2026-12-18, 21 commits since the repository began in March, 47 stars, 1,605 downloads of the binary. Outside pull requests are merged weeks later [14][16] | JSON rows of `count`, `name`, `set`, `collector_number`, `arena_ids`; text; four site CSVs. Rows are merged by name and set, with counts summed [14] | Released `mtg.exe` (2026-08-15) lacks the wrong-block fix merged 2026-12-18 [15]. Ids missing from its card lookup are dropped without an error [14] |
| frcaton/mtga-tracker-daemon (C#, GPL-3.0) | Structured walk; no anchors | Slow: 4 commits in 12 months, release 1.0.12.0 on 2026-09-09, one maintainer short of time [8][12] | Loopback HTTP `GET /cards` returning `grpId` and `owned` [8] | Offset table untouched since 2024-09; runs on a fallback for Unity 6 [9][13]. Defender quarantines the release ZIP; the report has gone unanswered since 2026-10-26 [10] |
| Dasayeve/MtgaCollectionAdvisor, released as "MTGA Deck Advisor" (C#, MIT) | Pattern scan with no anchors; re-reads at each Arena start | New: in development since 2026-09-20, 145 commits in three months, release v0.11.0 on 2026-11-10, 6 stars [5] | JSON rows of `count`, `name`, `arena_ids`, plus wildcards [5] | Its README warns an Arena update can break the read. No track record across an update [5] |
| mtgatool/mtgatool-desktop, "MTGA Tool" (Electron, GPL-3.0) | Structured walk through its own reader library | Dormant December 2024 to July 2026, 157 commits in ten weeks, silent since 2026-09-16 [18] | Manual semicolon CSV: `Count;Name;Edition;Collector Number;Rarity`. No Arena id. Leaves out basic lands, tokens and, by default, digital-only cards [18] | Sign-in and cloud-sync code sit beside a local login. Whether sign-in is required, or the collection uploaded, was not established |

Two graphical wrappers sit on the daemon and inherit its problems. zetsumei8/mtga-collection-reader (MIT, 1,106 downloads) has had no change on `main` since launch day and no reply on any of its four issues [13]. CowOnClorox/MTGA-Collection-Exporter (GPL-3.0, v1.1.0 on 2026-11-30) writes one CSV row per Arena id, with an optional Scryfall id, and has no visible users [19].

### Does the daemon work on Unity 6?

The evidence leans yes. The daemon's code falls back to the nearest offset table, which for 64-bit Windows is the 2021.3/2022.3 table [9]. An independent reader hard-codes the same offsets under the label "Unity 2021+ / Unity 6" [20]. A contributor reports a patched build in daily use since mid-November; the report concerns the `/inventory` endpoint and does not mention `/cards` (unverified, one statement) [11]. A user's log shows the fallback on Unity 6000.3.14 returning 5,071 card names with four missing; all four have non-ASCII letters, which points at name mapping in the wrapper and not at the read [13]. An older claim that a 2025 update broke the daemon is disputed by the same evidence [48].

### Cut at the screen

| Project | Reason |
|---|---|
| RutexOrg/mtg-collection-extractor | Its README admits a 1 to 5 percent error rate [24] |
| falcao00/mtganalizer | No export file and no licence [20] |
| Zeffie-Main/mtga-collection-exporter-rebuilt | One commit; an unanswered report that a new set's cards went unrecognised [25] |
| bynov/mtga-collection-export | macOS only. The one collector found that writes a ManaBox CSV [22] |
| fkadriver/mtga-mcp | macOS and Linux, no licence [23] |
| Ikreb1/mtg-arena-collection-export | Network route; self-declared terms violation [21] |
| kelesi/mtga-utils, Razviar/mtgap | Dead since 2021 and 2024 [2][26] |

## C. Commercial trackers and deck sites

Among the trackers, only Untapped.gg offers a whole-collection file, and only on its paid tier.

| Tracker | Collection with counts | File export | Notes |
|---|---|---|---|
| Untapped.gg Companion | Yes; synced to its servers when Arena starts | CSV from the website, Premium only, US$7.99 a month. Columns not found. A site string says counts run "up to 4" [28] | Companion 3.14.2 for Windows released 2026-12-18 [29]; a macOS build is also offered [51]. The vendor says it reads game memory read-only [30]; its Arena article describes only a log watcher [31] |
| MTGA Assistant (AetherHub) | Yes, uploaded to AetherHub (low confidence: a search excerpt, page not opened) | None found (unverified; logged-in pages not seen) [32] | Overwolf app, Windows only, free. No version or date published |
| Arena Tutor (Draftsim) | Shown set by set | A copied list per set (low confidence, search excerpt) [33] | |
| 17Lands client | No | None | It takes a collection only from the log message that no longer exists [27][1] |
| MTGA Pro Tracker | Dead | | Archived; last release 2024-10-28 [26] |
| Manasight | No collection feature | | Free log-parsing overlay, active [34] |

No deck site was found that imports an Arena collection directly. ManaBox imports a CSV that needs only a name and a set, with optional quantity, collector number and Scryfall id [35]. Moxfield, Archidekt, Deckstats, MTGAHelper and the 17Lands FAQ were covered thinly or not at all (open question 8).

## D. Terms posture and breakage history

On paper the Terms forbid tools of this kind; in practice no enforcement was found. The routes break when the client changes, and stay broken when a maintainer is absent.

### What the terms say

Wizards' Terms, last updated 2025-12-10, forbid in section 2.2 [37]:

- "any unauthorized means, process, or software that accesses, collects, reads, intercepts, monitors, data scrapes" game information.
- Under the heading "Unauthorized Connections", "using third-party programs or tools not expressly authorized by Wizards in any way, for any purpose". How far this reaches beyond network connections is a matter of interpretation.
- Reverse engineering of any part of the games.

The cheating clause is narrower: it covers software "that grants any user an advantage over other players" [37]. The third-party-tools wording is unchanged from the May 2022 revision [38]. The Code of Conduct lists "Intentional hacking/modding of the game" among the conduct players can report [39]. Neither document names trackers, logs or memory reading.

### What Wizards does

Wizards acknowledges log readers and is silent on memory readers. Its support article says players "will also likely need to enable Detailed Logs if you use any community-built tools that look at log file data" [40]. A 2021 announcement described a log fix that "should allow third-party trackers to restore their lost functionality" [41]. The support site has no article on tracker policy [49]. No statement by a named staff member was retrieved.

No enforcement was found: five searches turned up no account warned or banned for a tracker, overlay or memory reader (unverified; Reddit appeared in no result set). Vendors do not claim approval. The 17Lands client and Draftsim both state "Not approved/endorsed by Wizards" [27][50], and Untapped's vendor calls a ban "extremely unlikely" without mentioning Wizards [30].

Another game publisher has moved to close the route: Riot announced on 2026-09-29 that from 2026-10-06 it would block game-memory access by default for unknown third-party apps, with approved tools keeping access until April 2027 [45]. No comparable Wizards statement was found.

### Breakage history

Repairs take about a day when someone is maintaining. The long outages come from absent maintainers.

| When | What broke | Repair |
|---|---|---|
| 2019-09 | A client update hid log data [50] | Restored behind the Detailed Logs setting |
| 2021 | Collection data left the log [2] | Never. Tools moved to memory reading |
| 2024-03 | Unity 2021.3.14 and a renamed field broke the daemon [46] | One day from the fix being written to a release |
| 2025-10 | Unity update [44]; a fix for the daemon was proposed [48] | Sat unmerged for 248 days. Whether the daemon was broken is disputed |
| Before 2026-07 | The collection path drifted in MTGA Tool's reader [47] | Repaired 2026-07-02, after the app went 650 days without a release |
| 2026-08-24 | Major Unity update [42] | A log of 2026-11-11 shows the daemon still reading through its fallback [13] |

## Candidate screen and decision matrix

Five finalists: the four collectors that pass on paper in section B, and Untapped's CSV from section C. The two daemon wrappers are represented by the daemon they depend on, and the other trackers in section C offer no whole-collection file. The collectors cut are listed with reasons in section B.

### Hard gates

All five pass G3 (a file or a local endpoint) and G4 (no credentials held by the server). G1 and G2 separate them:

| Finalist | G1 Counts | G2 Current Windows client |
|---|---|---|
| NthPhantom10 from `main` | Pass, with the caveats in section B | Not evidenced on Unity 6 on Windows. Verified by a contributor on macOS against client 2026.64.0 [15] |
| MTGA Deck Advisor | Pass | Likely, not shown by a run: in development for Windows since 2026-09-20, after the 2026-08-24 engine update [5][42] |
| frcaton daemon | Pass | Pass on one user's log of 2026-11-11 [13]; a contributor's patched build is also in daily use [11] |
| MTGA Tool CSV | Pass with the gaps listed in section B [18] | Likely, not shown by a run: release 2026-09-16 postdates the 2026-08-24 engine update [18][42] |
| Untapped Premium CSV | Unverified: columns unknown | Pass on the vendor's release of 2026-12-18 [29] |

### Weighted matrix

Scores run from 0 (fails) to 3 (strong). The maximum total is 45.

| Preference (weight) | NthPhantom10 from `main` | MTGA Deck Advisor | frcaton daemon | MTGA Tool CSV | Untapped Premium CSV |
|---|---|---|---|---|---|
| P1 Maintained by someone else (3) | 2: most recently updated, slow merges [14][16] | 1: three months old, has not yet survived a client update [5] | 1: one maintainer, stale offsets [9][12] | 1: long dormancy [18] | 3: paid vendor, released 2026-12-18 [29] |
| P2 Account risk (3) | 2 | 2 | 2 | 2 | 2 |
| P3 Identifies the printing (2) | 3: set, collector number, ids [14] | 2: ids, counts merged by name [5] | 3: one row per id [8] | 2: set and collector number, no id [18] | 1: unknown [28] |
| P4 Effort per refresh (2) | 1: console, from source | 3: installer, no input [5] | 2: run it, call the endpoint | 2: app plus a manual click | 2: automatic sync, website click |
| P5 Stays on the machine (2) | 3 | 3: local store; code not audited | 3: loopback only [8] | 2: cloud-sync code present, upload not established | 0: uploaded [28] |
| P6 Open and patchable (2) | 3: one Python file, MIT | 2 | 2 | 2 | 0 |
| P7 macOS (1) | 3 [15] | 1: support merged but unsigned; the README still says Windows only [5] | 0 | 3 | 3 [51] |
| **Weighted total** | **35** | **30** | **29** | **28** | **24** |

Account risk scores the same for every finalist because all five read process memory. It mattered at the screen instead, where the network route was cut.

### Sensitivity

The least certain cell is MTGA Tool's P5: at 3, MTGA Tool would total 30 and tie MTGA Deck Advisor.

The agreed requirements do not weight output correctness, and the evidence says they should. Adding it at weight 3, with a score of 3 for a structured walk and 2 for a pattern scan, gives NthPhantom10 41, the daemon 38, MTGA Tool 37 and Deck Advisor 36; Untapped's method is not known well enough to score. The pick holds only when NthPhantom10 is run from source; its released binary would score 1 for correctness.

### Cost and lock-in

Every open-source option is free. Untapped Premium is US$7.99 a month, read from its pricing page on 2026-12-19 [28]; its pricing history was not researched. The cost of leaving any source is one import adapter, provided the import accepts more than one row shape (recommendation 4).

### Verdict

- **Pick:** NthPhantom10's exporter, run from source on `main`. Medium confidence: the repository facts are verified, but the tool is untested on the current Windows client.
- **Runner-up:** MTGA Deck Advisor on the agreed weights, by one point over the daemon. It becomes the pick when the user will not run Python or type anchor cards, which describes most users of a public repository. With output correctness weighted, the daemon moves ahead of it (38 to 36).
- **Second method:** the frcaton daemon. It reads the collection a different way, so a one-off comparison against it tests the pick's output. It becomes the pick if a one-step refresh from the MCP server is wanted and the Defender detection is resolved.
- **Strongest argument against the pick:** its method is a guess at which block of memory is the collection. It has shipped silent wrong answers [15], it drops unknown card ids without an error [14], and an import cannot tell a wrong export from a right one without a second source.
- **Cheapest hedge:** an import contract that all four free collectors can feed, plus one documented paid fallback (a month of Untapped Premium, once its CSV columns are known) for a week when every free collector is broken.

A selection report older than two quarters should be refreshed before anyone acts on it. The version claims here age faster: see the staleness map.

## Cross-dimension insights

1. **Recency and exactness pull apart.** The most recently updated free collector uses the least exact method, and the most exact method has the thinnest maintenance. Using each once, as a cross-check, costs an afternoon and covers both weaknesses.
2. **The log cannot supply a collection, but it can supervise one.** It still carries grant records and wildcard counts [1][7]. A snapshot older than the last logged grant is stale. This is an inference from the record shapes, not a tested design.
3. **Engine updates are the breakage clock.** At least three in under three years, each a chance for every memory reader to fail. The pattern scanners do not depend on engine offsets, and the daemon's fallback was still reading in November [13].
4. **The terms do not separate the finalists; security is what argues for the architecture.** Any memory reader can read the session token [17]. That supports keeping memory reading out of the repository on grounds that have nothing to do with Wizards' enforcement.

## What changed since June

Prior work: the [2026-06-28 research](../technical-mtga-collection-ingestion-research-2026-06-28/technical-mtga-collection-ingestion-research-2026-06-28.md) and the [2026-07-20 spike](../spike-mtga-collector-go-no-go-2026-07-20/spike-mtga-collector-go-no-go-2026-07-20.md). Their claims were treated as questions and re-checked against sources read in this run.

| Earlier claim | Status now |
|---|---|
| No MCP server reads an Arena collection | Overturned: one exists for macOS and Linux (unverified beyond its README) [23] |
| The spike's GO on the live client | Predates the 2026-08-24 engine update [42]. Not re-tested |
| ManaBox CSV is the import contract | Weakened: no Windows collector was found that writes it [22] |
| The exporter drops Arena ids | Changed: its JSON now carries `arena_ids`, set and collector number [14]. It still writes no row per Arena id |
| frcaton's last release was June 2024 | Changed: releases 1.0.9.0 to 1.0.12.0 came out between June and September 2026 [8]. Its engine offsets are still from 2024 [9] |
| mtgatool is the most actively maintained tracker | Changed: dormant for 19 months, revived for ten weeks, silent since September [18] |
| Untapped documents no export | Changed: a Premium CSV export exists [28] |
| NthPhantom10 is the v1 source | Still the pick, with a correctness fix that is not in the released binary [15] |
| Wildcard counts come from the log | Probably confirmed: a third-party log fixture carries all four keys [7]. The maintainer's two logs carry only the common and uncommon keys, which fits zero values being left out [1] |
| Owned counts left the log in 2021 and never returned | Confirmed, now first-hand [1][2][3] |
| Process memory is the only live source | Confirmed for local tools. Two additions: a network route that breaks the terms [21], and Overwolf's documented `inventory_cards` field [36] |
| Log reading is low risk; memory reading is nearer the line; no bans documented | Confirmed, with the terms text now quoted [37][40] |

The June report's Scryfall `arena_id` findings and its integration design were out of scope and not re-checked.

## Contrary evidence

The red-team pass did not run (off by default at normal validation). The strongest argument against the pick is stated in the verdict.

## Recommendations

Each feeds the collection-ingestion epic that the June research and July spike set up. Recommendation 3 comes first in time: it is the entry check for the rest.

1. **Keep the consume-an-export architecture and the rule against memory-reading code in the repository.** Feeds the architecture constraint. High confidence: verified terms text and verified evidence that memory readers reach the session token [37][17].
2. **Document NthPhantom10's exporter, run from source on `main`, as the Windows source, and say why the released binary is not used.** Feeds the user-facing setup documentation. Medium confidence: verified repository facts [14][15], untested on the current client.
3. **Before building, re-run NthPhantom10's exporter on the current client and compare its output with the daemon's `GET /cards` on the same day.** Feeds the epic's first story as an entry check. This is a test, not a finding: it settles open questions 1 and 2.
4. **Make Arena id the import's key, and accept three row shapes.**
   - Id and quantity pairs: the daemon and its wrappers [8][19]. This is the only shape that gives a quantity per printing.
   - A summed count with a list of ids: the JSON from NthPhantom10 and MTGA Deck Advisor [14][5].
   - Name, set and collector-number rows with no id: MTGA Tool and the site CSVs [18], resolved through the card database.

   Stop describing ManaBox CSV as the canonical contract. Feeds the import tool's requirements. High confidence: verified output formats.
5. **Validate at import, because a source can be silently wrong.** Report unmatched ids, compare against the previous snapshot, and treat a sharp drop in distinct cards as a failed export. Feeds the import tool's acceptance criteria. Medium confidence: the wrong-block export is verified [15], the silent drop of unknown ids is read from code [14], and one unanswered user report shows a new set going unrecognised in a different tool [25]. The checks are a design proposal.
6. **Read wildcard counts from the log, and treat a missing key as unconfirmed, not as zero.** Feeds the "craftable" stretch. Low confidence: one third-party fixture carries all four keys [7], the maintainer's two logs lack the rare and mythic keys [1], and omission at zero is an inference.
7. **Name Untapped Premium as the paid fallback only after its CSV columns are known.** Feeds the setup documentation. Low confidence: columns unverified [28].

## Open questions

| # | Question | What would answer it |
|---|---|---|
| 1 | Does NthPhantom10 from `main` read the current Unity 6 Windows client correctly? | One run with the July recipe |
| 2 | Is the daemon's fallback read complete on Unity 6? | The same-day comparison in recommendation 3 |
| 3 | What are Untapped's CSV columns, and are counts capped at four? | A month of Premium, or reading the site's script bundle |
| 4 | What does a Wizards data-access request return for an Arena account? | Filing one. No published result was found |
| 5 | Has anyone been sanctioned for a tracker or memory reader? | A Deepen run with a search surface that reaches Reddit |
| 6 | Are the rare and mythic wildcard keys left out of the log when zero, and do booster opens and crafts write grant records? | Checking a log after opening a pack and crafting a card |
| 7 | Does Overwolf's `inventory_cards` work on the current client, and did Wizards approve it? | Overwolf's game-events status page and compliance guides |
| 8 | What do 17Lands, MTGAHelper, Archidekt and Deckstats offer? | A Deepen run on section C |
| 9 | Is the Defender detection of the daemon a false positive? | A multi-engine scan of the release, or a build from source |

Research for sections C and D stopped at the two-round limit with questions 3, 5 and 8 open. For section A, the log question stopped when a second round turned up nothing new. Section B stopped when every candidate found had been examined.

## Source appendix

Every source was accessed on 2026-12-19. Digests with the full evidence are in [digests/](digests/).

| [n] | Finding it supports | Publisher | Pub date | Accessed | Confidence |
|---|---|---|---|---|---|
| [1] | Current log has no owned counts; build, engine and backend; inventory key names | Local probe of the project maintainer's own Player.log (not published; structure only) | 2026-12-18 | 2026-12-19 | high |
| [2] | Inventory section vanished from the log in 2021 | [kelesi/mtga-utils issue #33](https://github.com/kelesi/mtga-utils/issues/33) | 2021-08-29 | 2026-12-19 | high |
| [3] | Log parser removed its dead collection path | [manasight/manasight-parser changelog](https://github.com/manasight/manasight-parser/blob/main/CHANGELOG.md) | 2026-04-25 | 2026-12-19 | high |
| [4] | Parser maintainers date the removal to 2021 | [manasight/manasight-parser issue #147](https://github.com/manasight/manasight-parser/issues/147) | 2026-04-17 | 2026-12-19 | medium |
| [5] | MTGA Deck Advisor: method, output, release, warnings | [Dasayeve/MtgaCollectionAdvisor](https://github.com/Dasayeve/MtgaCollectionAdvisor) | 2026-11-12 | 2026-12-19 | high |
| [6] | Access and portability rights; no mention of Arena | [Wizards of the Coast privacy policy](https://company.wizards.com/en/legal/wizards-coasts-privacy-policy) | 2025-01-09 | 2026-12-19 | medium |
| [7] | Grant records in the log and their gaps (observed April 2026); a log fixture with all four wildcard keys | [ShawnMcCool/scry-2](https://github.com/ShawnMcCool/scry-2/blob/HEAD/lib/scry_2/economy/card_grant.ex) | 2026-09 | 2026-12-19 | medium |
| [8] | Daemon: licence, releases, `GET /cards`, loopback only | [frcaton/mtga-tracker-daemon](https://github.com/frcaton/mtga-tracker-daemon) | 2026-09-09 | 2026-12-19 | high |
| [9] | Daemon offset table and fallback | [frcaton MonoLibraryOffsets.cs](https://github.com/frcaton/mtga-tracker-daemon/blob/master/src/HackF5.UnitySpy/Offsets/MonoLibraryOffsets.cs) | 2024-09-28 | 2026-12-19 | high |
| [10] | Defender quarantines the daemon release | [frcaton issue #21](https://github.com/frcaton/mtga-tracker-daemon/issues/21) | 2026-10-26 | 2026-12-19 | medium |
| [11] | A contributor's patched daemon build in daily use since mid-November | [frcaton pull request #23](https://github.com/frcaton/mtga-tracker-daemon/pull/23) | 2026-11-20 | 2026-12-19 | medium |
| [12] | Single maintainer, little spare time | [frcaton issue #20](https://github.com/frcaton/mtga-tracker-daemon/issues/20) | 2026-05-29 | 2026-12-19 | high |
| [13] | Fallback on Unity 6000.3.14; four names missing; wrapper unmaintained | [zetsumei8/mtga-collection-reader issue #4](https://github.com/zetsumei8/mtga-collection-reader/issues/4) | 2026-11-11 | 2026-12-19 | medium |
| [14] | NthPhantom10: activity, outputs, row merging, card database | [NthPhantom10/MTGA-collection-exporter](https://github.com/NthPhantom10/MTGA-collection-exporter) | 2026-12-18 | 2026-12-19 | high |
| [15] | Wrong-block fix; released binary predates it; macOS verification | [NthPhantom10 pull request #11](https://github.com/NthPhantom10/MTGA-collection-exporter/pull/11) | 2026-12-18 | 2026-12-19 | high |
| [16] | Eight-week outage fixed by an outsider | [NthPhantom10 issue #5](https://github.com/NthPhantom10/MTGA-collection-exporter/issues/5) | 2026-08-09 | 2026-12-19 | high |
| [17] | Windows Mono, macOS IL2CPP; account reader returns the access token | [mtgatool/mtga-reader](https://github.com/mtgatool/mtga-reader/blob/HEAD/docs/MACOS_IL2CPP.md) | 2026-09-16 | 2026-12-19 | high |
| [18] | MTGA Tool: releases, dormancy, CSV format | [mtgatool/mtgatool-desktop](https://github.com/mtgatool/mtgatool-desktop/blob/dev/src/components/views/collection/ViewCollection.tsx) | 2026-09-16 | 2026-12-19 | high |
| [19] | Wrapper with one row per Arena id and optional Scryfall id | [CowOnClorox/MTGA-Collection-Exporter](https://github.com/CowOnClorox/MTGA-Collection-Exporter) | 2026-11-30 | 2026-12-19 | high |
| [20] | Independent reader with the same offsets for Unity 6; no export, no licence | [falcao00/mtganalizer](https://github.com/falcao00/mtganalizer/blob/main/mtgastats/collection.py) | 2026-12-18 | 2026-12-19 | medium |
| [21] | Network route; self-declared terms violation | [Ikreb1/mtg-arena-collection-export](https://github.com/Ikreb1/mtg-arena-collection-export) | 2026-06-28 | 2026-12-19 | high |
| [22] | macOS-only collector; writes ManaBox CSV; macOS is IL2CPP | [bynov/mtga-collection-export](https://github.com/bynov/mtga-collection-export) | 2026-11-13 | 2026-12-19 | high |
| [23] | An MCP server that queries an Arena collection | [fkadriver/mtga-mcp](https://github.com/fkadriver/mtga-mcp) | 2026-10-29 | 2026-12-19 | medium |
| [24] | Admitted 1 to 5 percent error rate | [RutexOrg/mtg-collection-extractor](https://github.com/RutexOrg/mtg-collection-extractor) | 2026-12-08 | 2026-12-19 | high |
| [25] | New set's cards unrecognised; unanswered | [Zeffie-Main issue #1](https://github.com/Zeffie-Main/mtga-collection-exporter-rebuilt/issues/1) | 2026-09-30 | 2026-12-19 | high |
| [26] | MTGA Pro Tracker archived | [Razviar/mtgap](https://github.com/Razviar/mtgap) | 2024-10-28 | 2026-12-19 | high |
| [27] | 17Lands client: collection only from the removed log message; disclaimer | [rconroy293/mtga-log-client](https://github.com/rconroy293/mtga-log-client) | 2025-10-30 | 2026-12-19 | high |
| [28] | Untapped CSV export is Premium-only; price; upload; "up to 4" | [Untapped.gg Premium page](https://mtga.untapped.gg/premium) | undated | 2026-12-19 | high |
| [29] | Untapped Companion 3.14.2 for Windows | [Untapped.gg update feed](https://companion.untapped.gg/releases/latest.yml) | 2026-12-18 | 2026-12-19 | high |
| [30] | Untapped reads memory read-only; ban "extremely unlikely" | [HearthSim help centre](https://help.hearthsim.net/en/articles/7121040-is-the-untapped-gg-companion-safe-to-use) | 2026-08-03 | 2026-12-19 | medium |
| [31] | Untapped's Arena article describes a log watcher | [HearthSim help centre](https://help.hearthsim.net/en/articles/5020719-how-does-the-untapped-gg-companion-work) | 2026-08-03 | 2026-12-19 | high |
| [32] | MTGA Assistant: Overwolf, Windows, no export found | [AetherHub](https://aetherhub.com/Apps/MTGAAssistant) | undated | 2026-12-19 | medium |
| [33] | Arena Tutor exports set by set | [Draftsim](https://draftsim.com/mtg-arena-export-deck/) | 2026-09-09 | 2026-12-19 | low |
| [34] | Manasight has no collection feature | [Manasight](https://manasight.gg) | undated | 2026-12-19 | medium |
| [35] | ManaBox CSV import columns | [ManaBox guide](https://manabox.app/guides/collection/import-export/) | undated | 2026-12-19 | high |
| [36] | `inventory_cards` documented for MTG Arena | [Overwolf developer documentation](https://dev.overwolf.com/ow-native/live-game-data-gep/supported-games/magic-the-gathering-arena) | undated | 2026-12-19 | high |
| [37] | Terms section 2.2 wording | [Wizards of the Coast Terms](https://company.wizards.com/en/legal/terms) | 2025-12-10 | 2026-12-19 | high |
| [38] | Wording unchanged since the May 2022 revision | [Internet Archive capture of the Terms](http://web.archive.org/web/20250803011537/https://company.wizards.com/en/legal/terms) | 2022-05-17 | 2026-12-19 | high |
| [39] | Code of Conduct on hacking and modding | [Wizards of the Coast Code of Conduct](https://company.wizards.com/en/legal/code-conduct) | 2022-06-01 | 2026-12-19 | high |
| [40] | Support article acknowledges community-built log tools | [MTG Arena support](https://mtgarena-support.wizards.com/hc/en-us/articles/360000726823-Creating-Log-Files-on-PC-Mac-Steam) | 2026-07-09 | 2026-12-19 | high |
| [41] | Log fix so trackers could restore functionality | [Wizards announcement](https://magic.wizards.com/en/news/mtg-arena/mtg-arena-announcements-july-21-2021) | 2021-07-21 | 2026-12-19 | high |
| [42] | Major Unity update | [Patch notes 2026.62.30](https://mtgarena-support.wizards.com/hc/en-us/articles/52859087044756-Patch-Notes-2026-62-30) | 2026-08-24 | 2026-12-19 | high |
| [43] | Newest patch notes | [Patch notes 2026.66.20](https://mtgarena-support.wizards.com/hc/en-us/articles/56757080257172-Patch-Notes-2026-66-20) | 2026-12-16 | 2026-12-19 | high |
| [44] | October 2025 Unity update | [Patch notes 2025.52.40](https://mtgarena-support.wizards.com/hc/en-us/articles/41906076890132-Patch-Notes-2025-52-40) | 2025-10-06 | 2026-12-19 | high |
| [45] | Riot blocks third-party memory access by default | [Riot Games support](https://support.riotgames.com/en-us/riot/performance/game-memory-access-removed-for-third-party-apps) | 2026-09-29 | 2026-12-19 | high |
| [46] | March 2024 breakage repaired in a day | [frcaton pull request #14](https://github.com/frcaton/mtga-tracker-daemon/pull/14) | 2024-03-22 | 2026-12-19 | high |
| [47] | Collection path drift repaired 2026-07-02 | [mtgatool/mtga-reader commits](https://github.com/mtgatool/mtga-reader/commits) | 2026-07-02 | 2026-12-19 | high |
| [48] | Claim that a 2025 update broke the daemon (disputed) | [frcaton pull request #19](https://github.com/frcaton/mtga-tracker-daemon/pull/19) | 2025-10-19 | 2026-12-19 | low |
| [49] | Support site has no tracker policy article | [MTG Arena support search](https://mtgarena-support.wizards.com/api/v2/help_center/articles/search.json?query=tracker%20overlay%20plugin&locale=en-us) | undated | 2026-12-19 | medium |
| [50] | 2019 log restriction; vendor disclaimer | [Draftsim](https://draftsim.com/enable-detailed-logging-in-mtg-arena/) | 2026-05-27 | 2026-12-19 | medium |
| [51] | Untapped Companion is offered for Windows and macOS | [Untapped.gg Companion page](https://mtga.untapped.gg/companion) | undated | 2026-12-19 | high |

## Staleness map

Computed from the claim classes and the research method's freshness bars: version 1 month, pricing 3, ecosystem 6, landscape and policy 12, pattern 24.

| Claim | Class | Re-check by |
|---|---|---|
| Patch 2026.62.30 shipped a major Unity update [42] | version | 2026-09-24 (past) |
| Daemon 1.0.12.0 and its `GET /cards` [8] | version | 2026-10-09 (past) |
| MTGA Tool v7.2.4 and its CSV [18] | version | 2026-10-16 (past) |
| Daemon is single-maintainer with little spare time [12] | ecosystem | 2026-11-29 (past) |
| Terms section 2.2 wording [37] | policy | 2026-12-10 (past) |
| MTGA Deck Advisor v0.11.0 [5] | version | 2026-12-10 (past) |
| Daemon on fallback offsets returned 5,071 names [13] | version | 2026-12-11 (past) |
| A patched daemon build in daily use against the live client [11] | version | 2026-12-20 |
| CowOnClorox v1.1.0 output [19] | version | 2026-12-30 |
| Newest patch notes are 2026.66.20 [43] | version | 2027-01-16 |
| Client build, engine and log contents [1] | version | 2027-01-18 |
| NthPhantom10 last commit and unreleased fix [14][15] | version | 2027-01-18 |
| Untapped Companion 3.14.2 [29] | version | 2027-01-18 |
| Untapped Premium price and tier [28] | pricing | 2027-03-19 |
| Defender quarantine of the daemon [10] | ecosystem | 2027-04-26 |
| Support article on community-built log tools [40] | policy | 2027-07-09 |
| An MCP server queries an Arena collection [23] | landscape | 2027-10-29 |
| No enforcement found | policy | 2027-12-19 |

Seven claims are already past their bar. Five of them rest on dated documents that were re-read on 2026-12-19 and cannot change (the patch note, three release records and the Terms revision); the bar flags them because of their publication date. The two that matter are the daemon's maintenance state [12] and the November report of its fallback read [13]. The earliest re-check still ahead is 2026-12-20, and every version claim is due by 2027-01-18. A Refresh run handles the stale set; a Deepen run handles open questions 3, 5 and 8.
