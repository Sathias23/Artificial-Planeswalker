---
title: 'Reviews show every attack, who stayed home and every block'
type: feature
ticket: '3'
created: '2026-12-18'
status: review
baseline_revision: 'b620282b4e0f2d4a20acfe02720e7713da439141'
route: full
route_source: auto
risk: low
review: none
review_source: pinned
lenses_ran: []
review_loop_iteration: 0
context: []
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** E13-REQ-01, E13-REQ-02, E13-REQ-03, E13-REQ-04, INV-1, INV-2

**Problem:** `read_game_state` shows combat only as damage lines, so a creature that stayed home, an attack on a planeswalker and a declined block never reach a review; the operator recovered them with a script over `Player.log`.

**Approach:** The tracker records combat events from the game state it already accumulates: an attack when an object reaches `AttackState_Attacking` (recipient from `attackInfo.targetId`), a block when one reaches `BlockState_Blocking` (from `blockInfo.attackerIds`), and, from the operator's declare-attackers and declare-blockers requests, who stayed home, who could block, or that nothing attacked or blocked. The snapshot words them as `recent_events` lines.

## Boundaries & Constraints

**Always:** INV-1 (hidden stays hidden): an opponent's face-down creature is "a face-down creature", never named. INV-2 (one unknown shape costs one line): a combat field of an unknown shape drops that line only. New lines go into `recent_events` and count toward the event cap like any other event (Brad, 2026-12-18). Tests run through `read_game_state`; fixtures are synthetic.

**Never:** No new result field. No change to the combat damage lines, the `attacking`/`blocking`/`blocked`/`unblocked` flags or `pending_decision`. No parsing of the client's own messages (`DeclareAttackersResp`, `SubmitBlockersReq`): the game state is enough (see Design Notes). Nothing in `src/data/`, `src/logic/`, `src/mcp_server/`. Targets (13.1), modes (13.5), mulligans and owners (13.2) and phase tags (13.4) belong to later stories.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E13-REQ-01 | Operator attacks opponent and a planeswalker | Two of your creatures reach Attacking, `targetId` 1 and a planeswalker's id | `Grizzly Bears (you) attacked opponent`, `Serra Angel (you) attacked Sorin Markov` | No error expected |
| E13-REQ-01 | Opponent attacks you and your planeswalker | Opponent's creatures reach Attacking, `targetId` your seat and your planeswalker | `... (opponent) attacked you`, `... (opponent) attacked Sorin Markov` | No error expected |
| E13-REQ-02 | Three offered, one attacks | DeclareAttackersReq offers three; one reaches Attacking | Attack line, then `stayed home (you): A, B` | No error expected |
| E13-REQ-02 | Offered, none attack | Request offers attackers; step moves on with none attacking | `no creature attacked (you); could attack: A, B` | No error expected |
| E13-REQ-03 | All Attack | Every offered creature reaches Attacking in one state (no client ids read) | Each attacker and recipient named; no stayed-home line | No error expected |
| E13-REQ-04 | Operator blocks with one of two offered | DeclareBlockersReq offers two; one reaches Blocking on an attacker | `X (you) blocked Y` and `could block (you): X, Z` | No error expected |
| E13-REQ-04 | Offered, none block | Request offers blockers; step moves on with none blocking | `no creature blocked (you); could block: X, Z` | No error expected |
| E13-REQ-04 | Re-sent block request | Request re-sent after each assignment; Blocking repeated in later diffs | Each block line once | No error expected |
| INV-1 | Opponent's face-down creature attacks | Face-down object (no card number) reaches Attacking | `a face-down creature (opponent) attacked you`; no card name | No error expected |
| INV-2 | Unknown combat shape | One attacker's `attackInfo.targetId` is not an int | That attack line dropped; other lines, board and status unchanged | Line skipped silently |

</frozen-after-approval>

## Code Map

- `src/arena/tracker.py` -- `GameTracker.apply` (requests: sets `pending` for any `...Req` addressed to this seat), `_apply_game_state` (replaces objects wholesale per diff; full state resets the board; annotations become events via `_record_events`), `GameEvent` (frozen dataclass of ids; `target_seat`/`target_grp_id` already used by damage), `_grp_id`, `_ints`, `_dicts`. Add the combat recording here.
- `src/arena/snapshot.py` -- `_describe` words each `GameEvent`; `_grp_name` names a grp id; `_seat` gives "you"/"opponent". Add the six new kinds. `_decision_options` reads `qualifiedAttackers or attackers` / `blockers` for `pending_decision`: leave it alone.
- `src/arena_server/server.py` -- `read_game_state` docstring (LLM-facing): mention combat lines in `recent_events`.
- `.claude/skills/magic-deckbuilding/SKILL.md:360` -- the `read_game_state` row.
- `tests/fixtures/arena.py` -- builders (`card`, `game_state`, `request`, `turn`, `player`); fixture DB has Grizzly Bears, Serra Angel, Sorin Markov (planeswalker 107), Invasion of Testing (battle 108).
- `tests/unit/arena/test_game_state.py`, `tests/unit/arena/conftest.py` -- `read` fixture and `opening_state` (seat 2 = you: Bear 213; seat 1 = opponent: Angel 310). Combat tests at :99 and :1952 must keep passing.
- `CHANGELOG.md` -- `## [Unreleased]` is empty.

## Tasks & Acceptance

**Execution:**
- [x] `src/arena/tracker.py` -- add `GameEvent.grp_ids` (tuple); record `attack` and `block` events on the transition into `AttackState_Attacking` / `BlockState_Blocking` (comparing each incoming object with the one it replaces, the pre-reset board on a full state); keep the operator's open attack and block offers from the two requests (union across re-sends, with the ids chosen since); close an offer when one of its creatures commits or the step leaves its declare step, recording `stayed_home` / `no_attack` / `could_block` / `no_block` -- the tracker is the only place that sees each transition once
- [x] `src/arena/snapshot.py` -- word the six kinds in `_describe` -- presentation stays in the snapshot
- [x] `tests/unit/arena/test_game_state.py` -- one test per Verification row (ten), through `read` -- story Verification table
- [x] `src/arena_server/server.py`, `.claude/skills/magic-deckbuilding/SKILL.md` -- name the combat lines -- caller contract
- [x] `CHANGELOG.md` -- Unreleased `### Added` entry -- release notes
- [x] `plugin/` -- `uv run python -m scripts.build_plugin`, commit output -- CI drift check

**Acceptance Criteria:**
- E13-REQ-01: WHEN a combat state is read twice in later diffs (`AttackState_Attacking` repeats at declare-blockers), the system shall list each attack once.
- INV-2: IF a `DeclareAttackersReq` body is not an object or its `attackers` not a list, THEN the system shall record no stayed-home line and keep the rest of the read.
- WHEN a real game with a declined attack or block is read, the review shall see it with none of the operator's scripts run.

## Implementation Notes

- Tracker: `_apply_game_state` keeps the objects a state replaces (the pre-reset board on a full state) and lists the creatures that turn `AttackState_Attacking` / `BlockState_Blocking`; `_record_combat` records them before the state's annotations, then settles offers. Offers (`_Offer`) come from the two declare requests addressed to this seat (`declareAttackersReq.attackers`, `declareBlockersReq.blockers`), union across re-sends; a settled offer stays until its step ends so a request re-sent after the commit is absorbed. An undo drops offers opened after the state it restores and reopens one settled after it.
- `qualifiedAttackers` is not read: both real logs send it identical to `attackers`, and the AC names `attackers`.
- Probe (baseline `b620282` src, new tests): `full suite (-m 'not integration'): 3903 collected, 15 failed, 0 errored, exit 1`, the 15 red being exactly the new `TestCombatEvents` node ids (11 tests: 9 plain, and 2 parametrized with 2 and 4 cases); harness exit 0 with every `--expect-red` met.
- Real-log check (`Player.log` games_back=1, the game the plan calls game 1): T9 shows an attack and a stayed-home line, T10 shows the opponent's attack and `no creature blocked (you); could block: ...`, T11 an attack, two stayed home and the opponent's block. `Player-prev.log` shows the opponent's blocks and a declined block (T20).
- Flags for review: (1) a card name containing a comma makes a comma-joined list (stayed home, could block) ambiguous to read; the Design Notes' format was kept. (2) The board still names an opponent's `isFacedown` object that carries a card number (`_object_name`), as the plan left it; the event line hides it. (3) The operator's own block commit is assumed to be `BlockState_Blocking` (no log holds one).

- Orchestrator re-check (2026-12-18), after the diff was read whole: the full gate is clean again (ruff check, ruff format --check, mypy src/ on both platforms, pytest 3942 passed, 2 skipped). The harness was re-run with baseline `b620282` `src/arena*` planted over the new tests and all 15 node ids passed as `--expect-red`, harness exit 0: `full suite (-m 'not integration'): 3903 collected, 15 failed, 0 errored, exit 1`. The tree was restored and checked with `git diff --exit-code`. A masked real-log read agrees with the implementer's: Player.log games_back=1 T9 stayed home, T10 no block; Player-prev.log T15 attack names the planeswalker, T20 no block.
- The comma problem (flag 1) is real for legendary names ("Name, Title"). It was not fixed because the frozen matrix spells the lists `A, B` and `; could attack:`. A separator change, such as `; ` between creatures and `, could attack:` before the list, needs Brad's sign-off on the frozen wording. Resolved in code review (2026-12-19, Brad): creatures are separated with `; `; see the Plan Change Log.
- Status stays `review`, not the workflow's `built`, per Brad's stop-at-review rule; review was `none` because Brad runs it.

## Plan Change Log

- 2026-12-19, code review, Brad: combat lists separate creatures with `; `, since card names hold commas (flag 1). The frozen matrix's `A, B` / `X, Z` lists now read `A; B` / `X; Z`; the `; could attack:` and `; could block:` headers are unchanged. Snapshot wording, the `read_game_state` docstring, the skill, the CHANGELOG and the tests follow.

## Review Triage Log

## Design Notes

**Why no client answers.** Both real logs (shapes only) show the engine's own state settles it: picks show as `AttackState_Declared` (tentative, can be undone) and turn to `AttackState_Attacking` on submit, the same diff for every attacker, All Attack included; `attackInfo.targetId` is the seat or the planeswalker's instance id. The opponent's blocks go `BlockState_Declared` then `BlockState_Blocking` with `blockInfo.attackerIds`. A turn where the operator declares no attack goes from the request straight to a later step with nothing Attacking. Neither log holds a block by the operator (only declines), so the operator's commit is assumed to be `BlockState_Blocking` like the opponent's; noted for the real-log check.

**Transition, not per-turn set.** An attack is recorded when the incoming object is Attacking and the object it replaces was not. That lists each attack once however often a diff repeats it, survives re-sent requests, and still lists a second combat in the same turn. A full state compares against the board it replaces, so a reconnect or undo does not re-list.

**Chosen ≠ line.** A creature counts as having attacked (not stayed home) on the transition even when its line is dropped for an unknown shape, so INV-2 never invents a stay-home.

**Lines** (turn prefix as today; `None` card → "a face-down creature"; creatures in a list separated with `; `, Brad 2026-12-19):
```
T9 Grizzly Bears (you) attacked opponent
T9 stayed home (you): Serra Angel
T10 Serra Angel (opponent) attacked Sorin Markov
T10 Grizzly Bears (you) blocked Serra Angel
T10 could block (you): Grizzly Bears; Grizzly Bears
T11 no creature attacked (you); could attack: Grizzly Bears
T12 no creature blocked (you); could block: Grizzly Bears
```

**Face-down.** An opponent-controlled object with `isFacedown` or no card number is recorded with no grp id. The board itself names an `isFacedown` object that carries a card number (`_object_name`); no log holds one, so it is left as is and flagged in the build report.

## Verification

**Commands:**
- `uv run pytest tests/unit/arena -q` -- expected: all pass
- `uv run python -m scripts.probe_harness --expect-red '<node id>'` per new test, against the baseline -- expected: red proof line
- `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src/`, `uv run mypy src/ --platform win32`, `uv run pytest` -- expected: clean
- `uv run python -m scripts.build_plugin` -- expected: `plugin/` in step

**Manual checks:**
- Read the real `Player.log` / `Player-prev.log` games through `read_game_state` (`games_back`) and confirm the declined attack (Player.log game 1, T9) and declined block (T10) show; quote no names.

## Code Review

### 2026-12-19

**Code review complete.** 2 `decision-needed`, 10 `patch`, 6 `defer`, 19 rejected. Decisions resolved by Brad (2026-12-19): one became a patch, one a defer; every patch applied.

- [x] [Review][Patch] A card name with a comma makes the stayed-home and could-block lists ambiguous [src/arena/snapshot.py:_describe_combat] — resolved: Brad, 2026-12-19, option (b): creatures are separated with `; `; the `; could attack:` / `; could block:` headers stay
- [x] [Review][Defer] Creatures put onto the battlefield attacking read as declared attacks [src/arena/tracker.py:_record_combat] — deferred: Brad, 2026-12-19, ticket for later; no captured log holds one
- [x] [Review][Patch] No test re-sends a full board mid-combat (reconnect `SendAndRecord` or undo); add one asserting each attack and block line once [src/arena/tracker.py:324]
- [x] [Review][Patch] No test has the same creature attack in a later combat; add a T9 and T11 attack by 213 asserting both lines [src/arena/tracker.py:378]
- [x] [Review][Patch] The opponent's blocks are never read; add a test parametrized over a face-up and a face-down opponent blocker [src/arena/tracker.py:619]
- [x] [Review][Patch] A block of the opponent's face-down attacker is not checked to stay unnamed (INV-1); block the "card number sent" face-down attacker with 213 and assert no card name [src/arena/tracker.py:623]
- [x] [Review][Patch] A block of an unknown shape is not checked to still count as a block (INV-2); `attackerIds: "310"` should give the attack line and `could block`, never `no creature blocked` [src/arena/tracker.py:632]
- [x] [Review][Patch] The unknown-shape declare-request test cannot detect the lost stay-home line; offer a second creature that stays home, add a well-formed control, assert the line is absent for each malformed body [tests/unit/arena/test_game_state.py:891]
- [x] [Review][Patch] An attack on a battle and one blocker on several attackers are untested; add both [tests/unit/arena/test_game_state.py:607]
- [x] [Review][Patch] The skill and CHANGELOG put `could block` under "went unused" though it lists the blocker; reword to "what Arena offered", rebuild `plugin/` [.claude/skills/magic-deckbuilding/SKILL.md:370]
- [x] [Review][Patch] The probe note says "12 tests, two of them parametrized"; it is 11 tests (9 plain, 2 parametrized with 2 and 4 cases), 15 node ids [this plan, Implementation Notes]
- [x] [Review][Patch] Rename `_turns` to `_becomes`; it reads as game turns beside `_starts_turn` [src/arena/tracker.py:179]
- [x] [Review][Defer] Stayed-home assumes every offered attacker commits in the same state [src/arena/tracker.py:_settle] — deferred: unverified medium; settle with a real log where attackers commit over more than one state (0 of 17 captured combats did)
- [x] [Review][Defer] An undo crossing a declare or combat step can lose a decline line, re-list an attack, or keep a rolled-back offer [src/arena/tracker.py:_roll_back_offers] — deferred: unverified medium; settle with a real log holding an undo after a declare step (both captured undos were in Main1)
- [x] [Review][Defer] A declare-attackers request carrying only `qualifiedAttackers` opens no offer [src/arena/tracker.py:_OFFERS] — deferred: unverified medium; settle with a real request whose `attackers` is absent or differs (all 25 captured are identical)
- [x] [Review][Defer] The user's own block commit is assumed to be `BlockState_Blocking` (flag 3) [src/arena/tracker.py:_BLOCKING] — deferred: unverified medium; settle with a real log in which the user blocks (the opponent's two captured blocks use it)
- [x] [Review][Defer] The board names an opponent's face-down creature that carries a card number (INV-1, flag 2) [src/arena/snapshot.py:_object_name] — deferred: pre-existing; `_object_name` is unchanged and the story's Never list keeps the board as is
- [x] [Review][Defer] The board's `attacking` flag counts tentative `AttackState_Declared` picks, which the events do not list [src/arena/snapshot.py flags] — deferred: pre-existing; the flag logic is unchanged and the Never list forbids changing it here

**Patch proofs** (2026-12-19; tree staged, one violation planted per run, reverted with `git checkout`, `git diff --exit-code src/arena` clean after each; every run `harness exit 0` with each `--expect-red` met):

- Full board mid-combat (plant: a full state compares with an empty board): `full suite (-m 'not integration'): 3913 collected, 2 failed, 0 errored, exit 1` -- `[undo]` and `[reconnect]` red.
- Later combat (plant: list each creature's attack once per game): `full suite (-m 'not integration'): 3913 collected, 2 failed, 0 errored, exit 1` -- the later-combat test (and All Attack, whose two Grizzly Bears share a card) red.
- Opponent's block (plant: record only this seat's blocks): `full suite (-m 'not integration'): 3913 collected, 2 failed, 0 errored, exit 1` -- `[face up]` and `[face down with card number]` red.
- Block of a face-down attacker (plant: name the blocked attacker by `_grp_id`): `full suite (-m 'not integration'): 3913 collected, 1 failed, 0 errored, exit 1` -- `[card number sent]` red.
- Block of an unknown shape (plant: settle the block offer only with blockers whose line was recorded): `full suite (-m 'not integration'): 3913 collected, 1 failed, 0 errored, exit 1`.
- Declare request of an unknown shape (plant: no request opens an offer): `full suite (-m 'not integration'): 3913 collected, 15 failed, 0 errored, exit 1` -- all four body cases red on the well-formed control.
- Battle (plant: no recipient name for a permanent): `full suite (-m 'not integration'): 3913 collected, 3 failed, 0 errored, exit 1` -- the battle test and both planeswalker tests red.
- One blocker on several attackers (plant: keep only the first attacker blocked): `full suite (-m 'not integration'): 3913 collected, 1 failed, 0 errored, exit 1`.
- `; ` separator (plant: join with `, `): `full suite (-m 'not integration'): 3913 collected, 9 failed, 0 errored, exit 1` -- every list-bearing combat test red.
- Gate after the patches: ruff check and format clean, mypy `src/` clean on both platforms, `3911 passed, 2 skipped, 41 deselected`; `plugin/` rebuilt.

**Rejected**

- false: the plan's Code Map says Unreleased is empty — it describes the baseline, where it was.
- false: Tasks "(ten)" miscounts — it counts the ten Verification rows.
- false: the CHANGELOG headline overclaims — every attack and block of both players is listed; only the user's stay-home can be known, and the body says so.
- false: a queued state with an older step closes an offer early — queued states chain `prevGameStateId` in order and none of 16 moved the step back.
- false: a request logged before its step's state leaves a stale step — all 27 captured declare requests arrived at their declare step.
- false: the All Attack test feeds no client answer — the engine commits every attacker in one state, so no answer is read by design.
- false: stayed-home counts only offered creatures — the story narrows it to "Arena offered".
- false: a decline is detected only on a step change — descriptive; the intent does not say how.
- false: combat events precede the same state's annotations — intended order.
- false: the real-game check lives only in plan notes — real logs are never committed.
- low: an attack on a player reads "attacked a permanent" when `players` lacks the seat — reachable only before any state carries players; damage lines share the test; no direct fix.
- low: identical names in combat lines cannot be told apart — copies are interchangeable for a review; `Name #N` in events is new machinery.
- low: board `face-down card` vs events `a face-down creature` — cosmetic; the events wording is the frozen matrix's.
- low (maybe-false): the user's own grp-less creature reads as face-down — needs a log starting mid-combat.
- low (maybe-false): `_Offer.game_state_id` 0 survives undo — no captured request lacks an int `gameStateId`.
- low (maybe-false): creatures a re-sent request adds after the undo point are not rolled back — re-sends repeat the same creatures; needs an undo inside a declare step.
- low (maybe-false): a declare request without an int `gameStateId` (edge-case duplicate of the above).
- low (maybe-false): own creature with no grp id reads face-down (edge-case duplicate).
- low: an offer still open at game end gives no decline line — `pending_decision` shows it while open; flushing adds a path.
