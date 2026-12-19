# Citation check

Checked 2026-12-19. Every sentence and table cell in the report that carries an `[n]` marker was compared with the evidence quoted in the ten digests. Sentences that cite only [1] (the local probe) were skipped. Twelve source re-reads were used, which is the whole budget: the Wizards Terms, the Wizards privacy policy, the Draftsim logging page, the HearthSim safety article, and eight GitHub API reads (the daemon's pull requests; the Deck Advisor repository record, commit count and export writer; one scry-2 log fixture; the bynov README; the MTGA Tool README and file tree).

Severity labels: `wrong` (the source says something different), `overstated` (the source says less than the sentence), `unsupported` (no evidence found in the digests or on re-read).

## Mismatches

### Worth fixing before anyone acts on the report

**1. Executive summary, item 2. Markers [8][14][19][22].**

> "Key the import on Arena card id plus quantity. Every collector found emits that pair, and no Windows collector emits the ManaBox CSV that June named as the contract"

- [8] (daemon, `grpId` and `owned`) and [19] (CowOnClorox, `arena_id` and `quantity`) back the first half.
- [14] does not. NthPhantom10 keys rows on (name, set), sums `count` across the listed `arena_ids`, and "per-id quantities are not written anywhere" (B-r2 finding 16; verify-r2 claim 6).
- [22] carries the Arena id only in its `raw` format, and it is macOS-only.
- Other collectors in the digests do not emit the pair either: MTGA Tool's CSV has no Arena id (B-r1 finding 22), MartoEporedia omits it (B-r2 finding 13), RutexOrg writes one arbitrary id per merged row (B-r2 finding 6), and Deck Advisor sums by card name with an id list (re-read of `CollectionExportWriter.cs`: "One entry per card name, owned copies summed across printings").
- What the evidence supports: the daemon and both of its wrappers emit the pair, and the Arena id is the most widely carried key.
- The second half holds. The bynov README (re-read) lists `--format raw|moxfield|manabox` and is macOS-only; no Windows collector in the digests writes a ManaBox CSV.
- Severity: `overstated` for "every collector"; `wrong` as to [14].

**2. Candidate screen, hard gates table, column G2. Markers [5] and [18].**

> "Pass by construction: Windows-only and built after the Unity 6 update [5]"
> "Release 2026-09-16 postdates the Unity 6 update [18]"

- No source dates the move to Unity 6. [42] says only "a major update for Unity" and names no version (A-r2 finding 16; verify-r2 note on claim 7). Digest A-r2 calls the belief that it was the move to Unity 6 "unverified".
- The earliest evidence of a Unity 6000.x client is the 2026-11-11 log in [13]. The local probe [1] is later still.
- If the 2026-08-24 update was not the Unity 6 move, MTGA Tool's 2026-09-16 release does not postdate it, and Deck Advisor's v0.11.0 (2026-11-10) precedes the first Unity 6 observation by one day.
- Neither [5] nor [18] reports a run on the current client. Both "Pass" entries are date arithmetic.
- The same label ("the Unity 6 update", "Unity 6 Windows client") is used in open questions 1 and 2. Sections A and D word it correctly ("a major update for Unity", "Major Unity update").
- Severity: `overstated`.

**3. Section B table, NthPhantom10 row, and weighted matrix, row P1. Markers [14][16].**

> "Most active: last commit 2026-12-18, 47 stars, 1,605 downloads of the binary."
> "2: most active, slow merges [14][16]"

- The dates, stars and downloads hold.
- "Most active" holds only for the date of the last commit. By volume the digests show the opposite order: NthPhantom10 has 21 commits since 2026-03-16 (B-r1 finding 15), MTGA Tool has 157 in the past 12 months (B-r1 finding 21), and Deck Advisor has 145 in three months (re-read; the digest's "100 or more" was a capped query).
- Its 2026 commits fall on six dates, most of them outside pull requests merged seven to nine weeks after they were opened, and the owner did not comment on issue #5 in eight weeks (B-r1 findings 15 and 17).
- Cross-dimension insight 1 ("The best-maintained free tool") rests on the same reading.
- Severity: `overstated`. "Most recently updated" is what the evidence supports.

**4. Cross-dimension insights, item 2. Markers [1][7].**

> "It still carries grant records and some wildcard counts"

- The [7] repository's own 2026 log fixture (`test/fixtures/mtga_logs/event_join_pick_two_draft_response.log`, re-read) carries all four keys: `WildCardCommons` 1, `WildCardUnCommons` 1, `WildCardRares` 2, `WildCardMythics` 10. Digest A-r2 (Contradictions) had already noted that the fixture shows `WildCardMythics`.
- "Some" reflects only the maintainer's two logs [1]. Source [7] shows all four keys when the values are non-zero, which fits the report's own guess that zero-valued fields are omitted.
- This bears on three [1]-only statements that were otherwise skipped: the last row of "What changed since June" ("Partly"), recommendation 6, and the first half of open question 6. The report's own evidence base already answers that half.
- Severity: `wrong` as to [7] (it shows more than the sentence says).

**5. Section D, "What the terms say", second bullet. Marker [37].**

> "'third-party programs or tools not expressly authorized by Wizards in any way, for any purpose';"

- The words are verbatim. The context is missing. On re-read the phrase is item (d) of a list under "(iii) Unauthorized Connections: Facilitate, create or maintain any unauthorized connection to the Websites, Games, or Services including without limitation: (a) server(s) that emulate the Games; ... (d) using third-party programs or tools not expressly authorized by Wizards in any way, for any purpose, including without limitation unauthorized online or network play or as part of content aggregation networks".
- The report lists it as a freestanding prohibition and later calls it "the third-party-tools wording". Digests D-r1 (finding 2) and verify-r2 (note on claim 13) both flagged that its reach beyond network connections is a matter of interpretation.
- The executive summary's claim ("Wizards' Terms forbid unauthorised software that reads game information") does not depend on this bullet. It rests on 2.2(i), which holds: "Use any unauthorized means, process, or software that accesses, collects, reads, intercepts, monitors, data scrapes ...; or mines information", under "with respect to our Websites, Games, or Services". "Game information" is the report's paraphrase of that scope, and it is a fair one.
- Severity: `overstated`.

**6. Section D, "How each route has broken", closing paragraph. Marker [45].**

> "Another publisher has shut the route altogether: Riot has blocked game-memory access by default for unknown third-party apps since 2026-10-06"

- The source is a notice published 2026-09-29: "Starting October 6, 2026, Riot will begin proactively preventing game memory access by default for all unknown third-party applications". It states an intention; no evidence in the digests shows the block in effect.
- "Altogether" goes past the source. "Known and currently approved tools" keep access through "an extended grace period until April 2027" (A-r2 finding 24; verify-r2 note on claim 8).
- Severity: `overstated`.

### Minor

**7. Section B, "Does the daemon work on Unity 6?", and hard gates table, daemon row. Marker [11].**

> "A contributor reports daily use since mid-November (unverified, one statement)"
> "Pass on third-party reports [11][13]"

- The quote and date hold. Pull request #23 (re-read, opened 2026-11-20) ends "In daily use against MTG Arena since mid-November."
- The pull request adds number fields to `/inventory`. It does not mention `/cards` or the collection, and it describes the contributor's own patched build (it depends on the float-size fix in pull request #22, which says "Tested on Windows with MTG Arena").
- It is evidence that the daemon's memory walk works on the current Windows client. It is not a report that release 1.0.12.0 reads the collection.
- Severity: `overstated` (scope).

**8. Section A, "What the log still offers". Marker [7].**

> "the one tool that records grants still takes its collection from memory"

- The digests hold two more tools that record grants from the log: mtga-sleuth applies log deltas to a running collection total (A-r2 finding 12), and fkadriver/mtga-mcp's log import "only recovers wildcards plus new card grants" (B-r2 finding 14).
- Digest A-r2 finding 11 says "the one tool found that records these grants", meaning the 2026 record shape.
- Severity: `overstated`.

**9. Section A, "The log, checked first-hand". Marker [5].**

> "not to `Player.log`, not to a cache file, not to the registry"

- The source reads: "not to `Player.log` (where older trackers used to find it), not to a cache file, not to the registry." The parenthesis was dropped from a direct quote without an ellipsis. The meaning is unchanged.
- Severity: `wrong` (quote not verbatim).

**10. Section C table, Untapped row, and appendix row [29]. Marker [29].**

> "Companion 3.14.2 released 2026-12-18, Windows and macOS"

- [29] is the Windows update feed (`untapped-companion-3.14.2-latest-x64.nsis.7z`); digest C-r2 finding 11 says "the current Windows build".
- That a macOS build exists comes from `https://mtga.untapped.gg/companion` (C-r2 finding 10), which is not in the appendix. The macOS build's version and date were not retrieved.
- Severity: `overstated`.

**11. Recommendation 5. Markers [15][25].**

> "Medium confidence: the failure modes are verified [15][25]"

- [15] was verified (verify-r1 claim 5).
- [25] is one unanswered user report about a different tool, which was cut at the screen. Neither verification round covered it.
- The NthPhantom10 failure it stands in for (unknown ids dropped silently) is evidenced by code under [14] (B-r2, Part 2(a)).
- Severity: `overstated`.

**12. Section A, "Client changes". Markers [46][44][42].**

> "The engine has moved three times in under three years"

- The three cited moves hold.
- The digests show a likely fourth: the daemon added Unity 2022.3.42 on 2024-09-28 (D-r1 finding 16, medium confidence; A-r2 finding 19 rates the client update itself "not evidenced").
- Three is the evidenced minimum, not a count. The same figure is repeated in insight 3.
- Severity: `overstated` (precision).

**13. Executive summary, second finding. Citation: digests/B-r1-1.md.**

> "A GitHub search returned 17 collection repositories pushed in 2026, most by one author"

- The digest says "most of them small single-author memory scanners" and lists ten different owners. As worded, the report can be read as one person having written most of them.
- Severity: `wrong` as worded.

**14. Source appendix, row [7].** The publication date is given as 2026-04. Digest A-r2 dates the file 2026-09 (repository pushed 2026-09-25); April 2026 is when the file says the logs were observed. Severity: `wrong` (date field only).

### Outside the `[n]` scope, noted in passing

**15. Section B table, MTGA Tool row, and matrix row P5 (no marker).**

> "Needs an account sign-in" and "1: account and cloud sync"

- The only basis in the digests is one unquoted line in B-r1's setup-effort list. Digest C-r1's table says of MTGA Tool: "Uploads to vendor: Not evidenced this run".
- Re-read: the README says nothing about accounts or sync. The source tree has `Auth.tsx`, `LoginPrompt.tsx`, `cloudAuth.ts` and `cloudSync.ts`, and also `localLogin.ts`. Sign-in and cloud sync exist; that sign-in is required, or that the collection is uploaded, was not established.
- The score matters: at 2 or 3 on P5, MTGA Tool would total 28 or 30, and 30 ties the runner-up.
- Severity: `unsupported` as stated.

**16. Section C table, MTGA Assistant row (no marker on the cell).** "Yes, uploaded to AetherHub" rests on a search snippet of a page that was not opened (C-r2 finding 16, low confidence). The cell states it without a hedge. Severity: `overstated`.

## Internal inconsistencies

1. **"Every collector found emits that pair" against the rest of the report.** The executive summary says every collector emits Arena id plus quantity. Section B says MTGA Tool's CSV has "No Arena id". "What changed since June" says NthPhantom10 "still writes no row per Arena id". Recommendation 4 accepts "name, set and collector-number rows (MTGA Tool, site CSVs)".

2. **Recommendation 4 against itself.** It says "Key the import on Arena id plus quantity" and then accepts two shapes that carry no per-id quantity (NthPhantom10's JSON rows) or no Arena id at all (MTGA Tool and the site CSVs).

3. **Staleness map narrative.** "Seven claims are already past their bar" matches the table. The split does not. The report says four are dated documents ("the patch note, the two release records and the Terms revision") and three matter ("the daemon's maintenance state and the two reports of how tools behave on the current client"). The seven past rows hold three release records (daemon 1.0.12.0, MTGA Tool v7.2.4, Deck Advisor v0.11.0) and one behaviour report ([13]). The other behaviour report ([11]) is due 2026-12-20 and is not past. The correct split is five dated documents and two that matter ([12] and [13]).

4. **Runner-up against the report's own reweighting.** The verdict names MTGA Deck Advisor runner-up, which follows the agreed matrix (35, 30, 29). The paragraph above it says "the evidence says they should" weight output correctness, and gives 41, 38 for the daemon and 36 for Deck Advisor. On the weighting the report prefers, the daemon is second.

5. **Deck Advisor platforms.** The hard gates table calls it "Windows-only". Matrix row P7 scores it "1: merged, unsigned" for macOS. Both come from evidence (the README says "Windows only"; B-r1's table says "macOS support merged, unsigned"), but the report states both without reconciling them.

6. **"Any of the five can feed" against the Untapped rows.** The cheapest hedge is "an import contract that any of the five can feed". Untapped's G1 entry is "Unverified: columns unknown", and recommendation 7 withholds it "until its CSV columns are known".

7. **MTGA Tool and G1.** G1 is "per-card owned quantities for the whole collection" and the entry is "Pass with 'export digital' on". Section B says the CSV "leaves out basic lands", and digest C-r1 finding 4 adds tokens and the "WC" set. Those stay out whatever the option.

8. **Claim counts in the front matter.** `claims_verified: 26` cannot be reconciled with the verification digests, which record 14 + 14 = 28 verified verdicts and no other verdict. One disputed ([48]) and one overturned (the MCP-server row) each appear once in the body and match. I count seven explicit "unverified" or "unconfirmed" tags in the body, two of them for the same fact (Untapped's columns), against `claims_unverified: 8`. The report has no tally to check either number against.

Numbers that do agree:

- All five weighted totals (35, 30, 29, 26, 24) equal their rows times the weights. The maximum of 45 is right. The reweighted totals (41, 38, 36) are right.
- All 17 dated re-check rows in the staleness map are the publication date plus the stated bar.
- 248 days (2025-10-19 to 2026-06-24) and 650 days (2024-10-05 to 2026-07-17) are right.
- "Five searches" for enforcement (one in D-r1, four in D-r2) and "four searches" for data-access requests (one in A-r1, three in A-r2) match the digests.
- Every repeated date, version and price agrees wherever it appears: 2026-08-24, 2026-12-18, 1.0.12.0 on 2026-09-09, v0.11.0 on 2026-11-10, 2026-09-16, US$7.99, 5,071.

## Checked and sound

126 cited sentences and table cells checked (those citing only [1] skipped): 111 held and 15 carry a problem listed above (8 under items 1 to 6, 7 under items 7 to 12). Items 13 to 16 are outside that count. All 49 appendix rows [2] to [50] agree with the digests on URL and publication date except row [7].

Held on re-read, where the digests were thin or relayed through a summariser:

- [6]: the privacy policy text never mentions Arena, collections or inventory, and it grants access and portability. "Last Updated: January 9, 2025".
- [30]: "The chance of being banned for using a tracker in our supported games is extremely unlikely"; the article does not mention Wizards.
- [50]: the footer reads "Not approved/endorsed by Wizards."; the 2019-09-04 log change is as described; published 2026-05-27.
- [5]: the repository was created 2026-09-20, has 6 stars and an MIT licence; "counts merged by name" is confirmed in code.
- [22]: writes a ManaBox CSV; macOS only.
- [37]: the full Terms page contains no "tracker", "overlay", "plugin" or "memory", and "logs" only in "chat logs". That closes the digest's caveat that the last sixth of the page was unread.
