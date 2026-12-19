# Verification round 1: MTGA collection export claims

Checked 2026-12-19. Every verdict rests on a retrieval made today through `gh api`, `curl` or web search. Tool calls used: 22 of 22, including writing this file.

"Primary-only" in the basis column means the fact is one only the primary source can hold (a repository's own licence, dates, code or text) and the re-read confirmed it. "Primary + independent" means a separately authored source also agrees.

## Verdicts

| # | verdict | basis | evidence (quoted) | independent source | correction |
|---|---------|-------|-------------------|--------------------|------------|
| 1 | verified | primary + independent | Issue created 2021-08-28, state open, 9 comments. Comment 2021-08-29: "Seems like whole PlayerInventory section is gone from the log." Next comment: "the collection call is gone for now". | https://github.com/bynov/mtga-collection-export ("the game stopped exposing the collection in its logs back in 2021"); https://github.com/Dasayeve/MtgaCollectionAdvisor ("not to `Player.log` (where older trackers used to find it)"); https://github.com/Alex-Van-Buren/mtga_collection_managerv2 ("If/when WotC adds collection data back into Arena's log files") | The PlayerInventory statement is in the first comment, not the issue body (the body is a parse traceback). The independent sources I could read say "2021", not "August". |
| 2 | verified | primary-only | Licence "GPL-3.0". Release tag "1.0.12.0", published "2026-09-09T02:17:02Z". README: "### GET /cards ... cards: [ { grpId: Number, owned: Number } ], elapsedTime: Number". Code: "if(request.IsLocal) { await HandleRequest(request, ctx.Response); }" | none needed | The local-only rule is in `src/mtga-tracker-daemon/HttpServer.cs` (line 72), not in the README. The README never mentions it. |
| 3 | verified | primary-only, plus an independent observation of the fallback | "UnityVersions = new List<UnityVersion>() { UnityVersion.Version2021_3_14, UnityVersion.Version2022_3_42 }". Last commit on the file: 2024-09-28T21:17:14Z, "Updated UnitySpy". "Console.WriteLine(unsupportedMsg); Console.WriteLine($"Offsets of {bestCandidateUnityVersion} selected instead."); return bestCandidate;" | https://github.com/zetsumei8/mtga-collection-reader/issues/4 (log: "is not supported. Offsets of 2020.3.13 selected instead.") | The fallback runs only while `force` is true (the default). With `force` false, or with no table for the same bitness and binary format, the code throws `NotSupportedException`. |
| 4 | verified | primary + independent | #21 created 2026-10-26T00:00:33Z, open, 0 comments: "Microsoft Defender repeatedly detects it as: Trojan:Win32/Suschil!rfn ... Release: 1.0.12.0 ... Affected file: mtga-tracker-daemon-Windows.zip ... deletes or quarantines the downloaded archive". | https://github.com/zetsumei8/mtga-collection-reader/issues/3 (2026-10-23, a different account: "Microsoft Defender identifies the downloaded helper as Trojan/Suschil!rfn (Severity: Severe) and quarantines the file.") | Issue #21's title is "Import collection fail". The wrapper issue writes the name as "Trojan/Suschil!rfn", without "Win32". |
| 5 | verified | primary-only | Licence "MIT". PR #11 "merged": true, "merged_at": "2026-12-18T20:36:03Z": "when it reports `✓ Export complete` it can write out an unrelated block of memory as your collection". Latest release "V3.4.1", published "2026-08-15T08:09:14Z"; asset `mtg.exe` created 2026-08-15T08:08:39Z. | none needed | none |
| 6 | verified, with correction | primary-only | Row writer in `mtg.py`, identical at tag V3.4.1 and on main: "count", "name", "set", "collector_number", "rarity", "mana_cost", "type_line", "oracle_text", "arena_ids". No Scryfall id key. | none needed | The rows carry four more fields than the claim lists: `rarity`, `mana_cost`, `type_line`, `oracle_text`. The absence of a Scryfall id holds. |
| 7 | verified | primary-only | Release "v7.2.4", published "2026-09-16T13:32:45Z". "let csv = `Count;Name;Edition;Collector Number;Rarity\n`;" Row: "${c.owned};${cardObj.Name};${set};${c.cid};${cardObj.Rarity}". "useState<boolean>(false)" for `exportDigital`. | none needed | "No paywall" was checked at the component only: `ViewCollection.tsx` imports no supporter or entitlement code. I did not trace the route above it. |
| 8 | verified | primary-only (the document's own text) | "Last Updated: December 10, 2025". 2.2(i): "Use any unauthorized means, process, or software that accesses, collects, reads, intercepts, monitors, data scrapes". 2.2(iii)(d) and 2.2(v) match the claim word for word. | none possible | none |
| 9 | verified | primary-only (the document's own text) | "title": "Creating Log Files on PC/Mac/Steam"; "updated_at": "2026-07-09T21:21:29Z". Body: "You will also likely need to enable Detailed Logs if you use any community-built tools that look at log file data." | none possible | none |
| 10 | verified | primary + independent | `docs/MACOS_IL2CPP.md`: "**Windows / Linux (Wine) → Mono** (`mono-2.0-bdwgc.dll`)" and "**macOS → IL2CPP** (`GameAssembly.dylib`)". | https://github.com/bynov/mtga-collection-export ("macOS Arena is an IL2CPP build, so the Windows/Linux collection trackers (which read Mono internals) do not work here") | none |
| 11 | verified | primary-only (the document's own text) | README: "It works by authenticating to Arena's live servers with a third-party client, which **violates the MTG Arena Terms of Service / EULA** and **could get your account suspended or banned**." | none possible | none |
| 12 | verified | primary-only | Licence "MIT". Tag "v0.11.0", published "2026-11-10T00:44:08Z". README: "Windows only"; "Administrator rights are not needed." Code: "Scans with no input from the player at all." JSON keys: "exported_at", "wildcards", "cards"; card keys "count", "name", "arena_ids". | none needed | The release and its files are named "MTGA Deck Advisor" / `MtgaDeckAdvisor`, not the repository name. The JSON also has a top-level `exported_at`. |
| 13 | verified, with correction | primary-only | README: "It uses the unmodified upstream `frcaton/mtga-tracker-daemon` helper". Issue #4 created 2026-11-11T13:56:14Z, open, 0 comments: "falls back to older Unity memory offsets"; "5,071 unique card names"; "9,604 total card copies"; "Four owned card names remain absent". | none needed | All 7 commits on `main` are dated 2026-08-02, but the repository's second branch, `codex/pin-helper-1.0.11` (open PR #2), has 9 commits dated 2026-10-11 and 2026-10-18. The 5,071 figure is unique card names, not cards. |
| 14 | verified | primary-only | `docs/MACOS_IL2CPP.md`: "`readAccount` ... displayName, accountId, personaId, gameId, email, externalId, countryCode, accessToken". README: "**Note**: Reading game memory requires administrator/root privileges." | none needed | The email and access-token listing is in `docs/MACOS_IL2CPP.md`, not the README. |

## Things that contradict or sharpen a claim

**Claim 1**
- Two web sources that would pin the month could not be re-read. The Wizards feedback thread "Broken Logs in 2021.8.0.3855" now answers "This is a private forum. Sign in with an approved profile to access." A dev.to article on the 2026 log file returned HTTP 404 on both the page and the API. Both appeared only in search summaries, so neither counts toward the verdict.
- The month rests on the issue's own date (2021-08-28) and on that forum thread's title. The collection-manager README that agrees had README commits on 2021-08-31 and 2021-10-28; I did not check which one added the line.
- The last comment on the issue (2023-02-11) still says "I cannot find any evidence of collection cards in that log." The repository's last push was 2021-03-01.

**Claims 2 and 3 (the daemon)**
- A non-local request is ignored, not refused: there is no `else` branch, so no response is written.
- `GET /inventory` in the README returns only `gems` and `gold`. Open issue #23 (2026-11-20) asks for wildcards and vault progress.
- "Nearest" means the smallest distance by year, then minor version, then patch, among tables for the same bitness and binary format.
- The warning line can name the wrong table. `bestCandidateUnityVersion` is set from the first matching table and never reassigned inside the loop that picks `bestCandidate`. For 64-bit Windows the first table is 2019.4/2020.3, so the line always says 2020.3.13. For a 6000.x version the year distance to 2022 (3978) is smaller than to 2020 (3980), so the table actually returned should be the 2021.3/2022.3 one. This is a reading of the source, not a run.
- The MTGA client reported Unity "6000.3.14" in the 2026-11-11 wrapper issue. The daemon's newest listed version is 2022.3.42.
- PR #19, "Add support for Unity 2022.3.62 and bump version to 1.0.8.2", was closed without merging on 2026-06-24.

**Claim 4**
- Three GitHub accounts report Defender trouble with the 1.0.12.0 helper: the daemon issue, wrapper issue #3, and wrapper issue #4 ("Microsoft Defender also interrupted the memory-helper sync").
- All three reached the daemon through the wrapper app, which downloads the release ZIP. They are separate reporters on one download route.
- A web search for the detection name with the daemon's name found no report outside GitHub.
- The daemon issue's timestamp is 00:00:33 UTC on 2026-10-26, which is 2026-10-25 in any timezone west of UTC.

**Claim 5**
- The PR describes the wrong-block export as seen on macOS ("On macOS the tool currently cannot find a collection at all; worse, ...").
- The fix it calls "the dangerous one" is in shared code: "`_validate` never looked at the anchors. A block matching **0 of 6** passed validation and was exported as a success." The PR says "Linux and Windows are unaffected" only about the partial-read fix.
- The V3.4.1 binary also predates the PR's creation (2026-10-17), not only its merge. The release is named "Beta".

**Claim 7**
- The export also drops tokens, cards in set "WC", and unowned cards unless "Include unowned cards" is on.
- The basic-land filter matches type "basic land" plus one of the five basic names, so Wastes would still be exported.
- The repository does hold Patreon and supporter entitlement code (`src/hooks/useSupporter.ts`, `src/data/entitlement.ts`, `supabase/functions/patreon-sync/`). The export component does not import any of it.
- The file at tag v7.2.4 has the same header and row line as the default branch.

**Claim 12**
- The anchor-based scan is still in the code (`Scan(anchors, ...)`, "Provide at least one anchor card."). Code search found no caller of `BuildAnchorsAsync` outside its own file.
- `wildcards` is written as null when the totals are unknown.
- The README says wildcard totals and saved decks come from `Player.log` and need Detailed Logs; only the collection comes from memory.
- The README credits the memory-scanning approach to the exporter in claim 5 ("a C# port of that idea"), so the two tools are one method, not two independent ones.

**Claim 13**
- The four missing names are Bartolomé del Presidio (2 copies), Dúnedain Rangers, Rasaad, Monk of Selûne and Tura Kennerüd, Skyknight: five copies in all, and every name has a non-ASCII letter. The issue does not draw that connection; it is my observation from the table.
- The reporter confirmed ownership against a separate tracker.

**Claim 14**
- `index.d.ts` describes `readAccount` as returning "(displayName, accountId, personaId, ...)" and does not spell out email or token.
- The README adds that macOS "needs root or the `com.apple.security.cs.debugger` entitlement".
