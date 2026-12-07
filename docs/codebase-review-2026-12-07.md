# Codebase Review Findings

- **Date:** 2026-12-07
- **Reviewed commit:** `fbe16cf` (`master`, v0.9.1)
- **Scope:** Full repository audit covering code quality, architecture, performance, security, unneeded/dead code, low-return tests & testing gaps, CI/CD, pre-commit, packaging, shipped skills, and repository hygiene.

---

## Executive Summary

The repository has strong architectural foundations: strict layering (`data -> logic -> mcp_server`), a framework-free domain core, AST-enforced AD-2 (read-only companion) and AD-3 (leaf/app split) boundaries, clean `src/arena/` isolation, strict `mypy`, SHA-pinned GitHub Actions with `contents: read`, and zero required secrets or external LLM keys.

Four systemic issues account for most of the current engineering drag and user-facing risk:

1. **Live correctness and packaging landmines** — including bugs in the post-November Arena integration (`format_mana_cost` mangling ordinary English prompt words), semantic indexing silently omitting `card_faces` on ~6,455 multi-face cards, `pyproject.toml` missing a `<2` cap on `mcp`, a Scryfall live-contract canary that passes green on HTTP 404/410, and 21 local `except DatabaseError:` handlers swallowing `ProgrammingError`.
2. **Prose, mirror, and process-artifact bloat** — `src/companion/` is **69.2% non-code** (2,357 code lines / 7,659 total), `src/mcp_server/server.py` is **62% docstrings**, `ui/src/` is **63.8% comments** (10,758 comment lines vs. 5,133 code lines, including 308 stale citations to 9 deleted test files), `plugin/` accounts for **31.5 MB of git blob history** (30.2% of commits), and `_bmad-output/` accounts for **234 tracked files on `master` / 112.7 MB (52% of repo blob volume)** despite the `process`-branch policy.
3. **High test volume with inverted ROI** — **66,141 LOC** of Python tests + **34,279 LOC** of UI tests/fixtures (**~100k lines of test code for ~37k lines of production code**), heavy duplication (5,522 LOC on card images alone; 7,931 LOC in `App.test.tsx`; 1,870 LOC testing private helpers of dev scripts; 966 LOC guarding a 483-line frozen viewer), alongside major blind spots (**zero** real stdio MCP subprocess tests, **zero** CI runs of the assessment benchmark, **zero** browser E2E tests).
4. **Shipped skills and contributor docs have drifted from runtime behavior** — all 4 deckbuilding skills state false `search_cards.page_size` and `index_unavailable` behavior and omit `assess_deck_power`/`compare_deck_power`, while `CONTRIBUTING.md` contradicts the code on sync vs. async MCP tools.

### Baseline Metrics

| Area | Tracked Files | Lines (excl. locks/images/JSON) | Notable Signal |
| --- | ---: | ---: | --- |
| `src/` | 116 | 31,658 | `companion/` is 69% prose; `server.py` is 62% docstrings |
| `ui/` (source + tests) | 224 | 61,816 | 5,133 LOC prod TS/TSX vs. 10,758 comment lines + 34,279 LOC tests/fixtures (~6.7:1 test ratio) |
| `tests/` (Python) | 165 | 66,715 | 3,855 collected tests (3,828 unmarked, 27 `integration`); 2.11x `src/` |
| `scripts/` | 18 | 4,985 | `cdp_harness.py` alone is 2,190L; zero mypy coverage in CI |
| `plugin/` | 130 | 34,041 | Full mirror of `src/`, `uv.lock`, SPA bundle; 31.5 MB git history (30.2% of commits) |
| `_bmad-output/` | 234 | 32,563 | 25% of tracked files; 112.7 MB git history (52% of repo blob volume) |

---

## P0 — Fix Immediately (Active Bugs, Broken Gates, Packaging Landmines)

### P0.1 Arena `format_mana_cost` mangles ordinary English prompt parameters
- **Location:** [src/arena/snapshot.py](../src/arena/snapshot.py) (lines 567–569), [src/arena/card_database.py](../src/arena/card_database.py) (lines 21, 44–57)
- **Evidence:** `_prompt()` applies `format_mana_cost(value) or value` to every `stringValue` parameter. Because `_MANA_SYMBOL.findall(r"o(\([^)]*\)|[^o(]+)")` searches substrings rather than full-matching a mana-cost grammar, any word containing lowercase `o` followed by another character is rewritten as mana symbols:
  - `format_mana_cost("Goblin") -> "{blin}"`
  - `format_mana_cost("Opponent") -> "{nent}"`
  - `format_mana_cost("Mountain") -> "{untain}"`
  - `format_mana_cost("Sorcery") -> "{rcery}"`
- **Impact:** Decision prompts substituting non-cost string parameters silently corrupt prompt text returned to the LLM.
- **Fix:** Guard `format_mana_cost` with a full-string match (e.g., `re.fullmatch(r"(?:o(?:\([^)]*\)|[A-Z0-9/]+))+", old_school)`), or only invoke it when the entire string matches Arena's `o...` mana-cost grammar.

### P0.2 Multi-face cards are embedded with empty `oracle_text` in semantic search
- **Location:** [src/search/index_builder.py](../src/search/index_builder.py) (lines 55–57, 183–224)
- **Evidence:** [src/data/importers/transformers.py](../src/data/importers/transformers.py) (lines 292–294) intentionally stores `oracle_text = ""` on multi-face cards and stores rules text in `card_faces`. `_READ_CARDS_SQL` reads `SELECT id, name, type_line, mana_cost, oracle_text, keywords, colors, cmc FROM cards` without selecting `card_faces`.
- **Impact:** Every transform, MDFC, split, adventure, and reversible card (~6,455 faces in the corpus) is embedded without its rules text, silently degrading semantic recall.
- **Fix:** Select `card_faces` in `_READ_CARDS_SQL`, join face `oracle_text` when top-level `oracle_text` is empty (mirroring [src/logic/assessment/classifiers.py](../src/logic/assessment/classifiers.py) lines 112–118), and validate with `recall-eval`.

### P0.3 `pyproject.toml` is missing `<2` upper bound on `mcp`
- **Location:** [pyproject.toml](../pyproject.toml) (lines 28, 31) vs. [.pre-commit-config.yaml](../.pre-commit-config.yaml) (lines 18, 21)
- **Evidence:** `.pre-commit-config.yaml` explicitly caps `mcp>=1.27.0,<2` because `mcp` 2.x moved `FastMCP` and renamed `ToolAnnotations` fields, yet `pyproject.toml` declares `"mcp>=1.27.0"` with no upper cap (and `"pydantic>=2.0.0"` vs. pre-commit's `>=2.12.0`).
- **Impact:** Any unlocked install (`pip install .` or fresh resolution) pulls `mcp>=2` and breaks immediately.
- **Fix:** Change `pyproject.toml` to `"mcp>=1.27.0,<2"` and align the `pydantic` floor (`>=2.12.0`).

### P0.4 Scryfall live-contract canary passes GREEN when the API breaks
- **Location:** [tests/integration/data/test_scryfall_live_contract.py](../tests/integration/data/test_scryfall_live_contract.py) (lines 47–50)
- **Evidence:** `live_entries` wraps `await fetch_bulk_data_list()` in `except Exception as exc: pytest.skip(...)`. `ScryfallAPIError` (HTTP 404/410) and JSON parse/shape errors are caught and converted into 9 skipped tests, exiting 0 (green) in [live-contract.yml](../.github/workflows/live-contract.yml).
- **Fix:** Skip only on transient transport/timeout errors (`httpx.TransportError`); allow HTTP 4xx/5xx and malformed JSON/schema responses to fail the workflow.

### P0.5 `no-local-machine-paths` hook only matches an old username and missed 15 path leaks
- **Location:** [.pre-commit-config.yaml](../.pre-commit-config.yaml) (line 39)
- **Evidence:** The `pygrep` entry hardcodes a single legacy Windows username. Fifteen currently tracked files under `_bmad-output/` leak the current maintainer's absolute home-directory path straight past this hook, and there is no CI counterpart.
- **Fix:** Replace the hardcoded username regex with a generic pattern matching any `C:\Users\<name>`, `/Users/<name>`, `/home/<name>`, or `c--Users-<name>` (excluding intentional synthetic test/doc fixtures), mirror the check in CI, and scrub the 15 tracked files.

### P0.6 Unvalidated `format` causes SQLite `bad JSON path` crashes; `games` and color filter bugs
- **Location:** [src/data/repositories/card.py](../src/data/repositories/card.py) (lines 113, 544–647), [src/search/query.py](../src/search/query.py) (lines 163, 367–383), [src/mcp_server/tools/card_lookup.py](../src/mcp_server/tools/card_lookup.py) (lines 39, 70–84), [src/mcp_server/tools/deck_analysis.py](../src/mcp_server/tools/deck_analysis.py) (lines 346–353, 379)
- **Evidence:**
  - `f"$.{format_filter}"` is interpolated unquoted and unvalidated. `lookup_card_by_name(format="")` executes `json_extract(legalities, '$.')`, raising SQLite `OperationalError: bad JSON path` (reported as a potentially corrupt database); spaces/punctuation crash the same way; `"Standard"` silently returns 0 rows.
  - `lookup_card_by_name` accepts `games` without validating it (unlike every sibling tool).
  - `validate_deck` validates `game.strip()` then passes unstripped `games` to `_logic_validate_deck`, flagging every card unavailable on `games=[" arena "]`.
  - `search_advanced` lacks `page >= 1` / `page_size >= 1` bounds (`ZeroDivisionError` on `0`), miscounts duplicate colors in `exact` mode (`["R", "R"]` matches 2-color red cards), and does not escape `%`/`_` in `colors`/`rarity` LIKE patterns.
  - `hybrid_search` skips `if colors:` when `colors=[]`, treating `colors=[], color_mode="exact"` as "no filter" instead of "colorless", and leaves `games` LIKE unescaped.
- **Fix:** Validate and normalize `format`/`games`/`colors` consistently in one shared validator, quote/validate JSON paths, enforce `page >= 1`/`page_size >= 1`, deduplicate `colors`, and align `colors=[]` across relational and semantic search.

### P0.7 21 local `except DatabaseError:` handlers swallow `ProgrammingError` and strip lock diagnostics
- **Location:** [src/mcp_server/tools/failures.py](../src/mcp_server/tools/failures.py) (lines 16–20, 47–50, 120–124); violating catches across [deck_management.py](../src/mcp_server/tools/deck_management.py), [deck_analysis.py](../src/mcp_server/tools/deck_analysis.py), [deck_import.py](../src/mcp_server/tools/deck_import.py), [assess_deck_power.py](../src/mcp_server/tools/assess_deck_power.py), [companion.py](../src/mcp_server/tools/companion.py), [view_deck.py](../src/mcp_server/tools/view_deck.py), and bare `except Exception` in [build_search_index.py](../src/mcp_server/tools/build_search_index.py) (line 98).
- **Evidence:** SQLAlchemy's `ProgrammingError` subclasses `DatabaseError`. Local `except DatabaseError:` handlers catch programming bugs before `failures.py` can re-raise them and replace lock/busy retry hints with generic messages. In `deck_import.py` (lines 558–567), catching `DatabaseError` mid-loop without rolling back can trigger `PendingRollbackError` on the next line or falsely report `status="partial"` when 0 cards imported.
- **Fix:** Remove redundant local `except DatabaseError:` arms in helpers already wrapped by `_in_session` / `_in_thread`; retain only domain-specific `IntegrityError` handling (with explicit `except PROGRAMMING_ERRORS: raise` where partial recovery is required).

### P0.8 `plugin/server/README.md` ships with 17 broken relative links
- **Location:** [scripts/build_plugin.py](../scripts/build_plugin.py) (line 58), [README.md](../README.md) (lines 6, 62–378)
- **Evidence:** `build_plugin.py` copies root `README.md` verbatim into `plugin/server/README.md` without `docs/` or `CONTRIBUTING.md`, breaking 14 links to `docs/companion.md`, `docs/hero-image.jpg`, and `CONTRIBUTING.md#generated-artifacts`.
- **Fix:** Rewrite relative links to repository URLs in `build_plugin.py` (or absolutize them in `README.md`) and assert zero dead relative links in [tests/integration/test_build_plugin.py](../tests/integration/test_build_plugin.py).

---

## P1 — High Priority (Correctness, Concurrency, Security, CI & Skill Drift)

### Backend & Domain Correctness

#### P1.1 Five live algorithmic defects in `src/logic/synergy.py`
- **Location:** [src/logic/synergy.py](../src/logic/synergy.py) (lines 130–169, 231–241, 339–528, 569, 616–630)
- **Evidence:**
  1. Tribal payoff detection checks against `creature_types_map` while still populating it in UUID order, missing payoffs that appear before the first creature of that tribe; tribal lords are double-counted as creature and payoff.
  2. Sacrifice/graveyard/card-draw detectors check `len(side_a) + len(side_b) >= 4` without requiring both halves `>= 1` (producing `"0 sacrifice outlets enable 4 cards"`), and double-count cards matching both sides.
  3. `_calculate_deck_cohesion` drops from `"moderate"` to `"low"` when 1 synergy covers `>40%` of the deck.
  4. Multi-face cards are invisible (`card.oracle_text == ""`), keyword detection omits `re.MULTILINE` (missing line 2+ keywords) and ignores `card.keywords`, `"Kindred"` is missing from `_extract_creature_types`, and `list(set(...))` makes output order nondeterministic across processes.
  5. The `"weak"` tier is effectively unreachable (only exact `percentage == 0.1` hits it).
- **Fix:** Use a two-pass tribal scan, require both halves `>= 1` with deduplicated IDs in mechanic combos, remove the upper cap on the moderate cohesion band, read multi-face text + `card.keywords` with `re.MULTILINE`, and sort `affected_cards`.

#### P1.2 Validator, importer, search-builder, and Arena edge-case bugs
- **Deck copy limits by printing ID** ([src/logic/deck_validator.py](../src/logic/deck_validator.py) lines 567–582): `combined_counts` keys on printing `card_id` instead of `oracle_id`/name; two printings of the same card can bypass 4-copy, singleton, and restricted limits.
- **`import_decklist` metadata line cap bug** ([src/mcp_server/tools/deck_import.py](../src/mcp_server/tools/deck_import.py) lines 488–495): Counts lines inside the `About` metadata block against `_MAX_RESULT_LINES = 250`, rejecting valid 250-card exports with an `About`/`Name` header.
- **Scryfall transformer null-field leak** ([src/data/importers/transformers.py](../src/data/importers/transformers.py) lines 223–243): Checks `field not in card_json` rather than truthy non-empty strings for `"id"`, `"name"`, and `"type_line"`, allowing explicit JSON `null` to fail later at SQLite flush and abort the whole 1,000-card batch.
- **`ComboSnapshotRepository` masks DB locks** ([src/data/repositories/combo_snapshot.py](../src/data/repositories/combo_snapshot.py) lines 59, 88, 101, 153): Catches all `OperationalError` as "snapshot absent" instead of checking `sqlite_master` / `"no such table"`, downgrading lock/I/O failures silently.
- **`index_builder.py` crash and desync hazards** ([src/search/index_builder.py](../src/search/index_builder.py) lines 361–376, 427–453): `_coerce_json_list` crashes on JSON `"null"`; raw DB `oracle_text`/`cmc` lack `None` guards; cards whose hash matches `card_embedding_meta` while missing from `card_vec` are skipped forever; stats increment before `commit()`.
- **Assessment DFC gaps** ([src/logic/assessment/classifiers.py](../src/logic/assessment/classifiers.py) line 228, [src/logic/assessment/mana_base.py](../src/logic/assessment/mana_base.py) line 334): `_is_finisher` ignores face `power` on DFC creatures; `_land_source_colors` scans non-land faces in `type_line`.
- **Arena defensive gaps:**
  - [src/arena/snapshot.py](../src/arena/snapshot.py) lines 625–627: formats `"T3 None lost 2 life"` when `event.seat` is `None`.
  - [src/arena/snapshot.py](../src/arena/snapshot.py) lines 336–337, 504, 507, 708: `(obj.get(...) or {}).get(...)` raises `AttributeError` on non-dict truthy values, aborting the entire snapshot.
  - [src/arena/snapshot.py](../src/arena/snapshot.py) line 775: `.startswith("Basic Land")` misses Snow basic lands (`"Basic Snow Land — Forest"`).
  - [src/arena/card_database.py](../src/arena/card_database.py) lines 114, 120: unquoted `{table}` interpolated into SQL.
  - [src/arena/locate.py](../src/arena/locate.py) lines 57–76 & [src/arena/reader.py](../src/arena/reader.py) line 46: Linux Steam Proton card DB lookup has no install-dir candidate; `path.is_file()` runs outside `try/except OSError`.

### Companion Backend Concurrency, Leaks & Security

#### P1.3 Startup discovery race and unclosed `httpx.AsyncClient` leak
- **Location:** [src/companion/app/server.py](../src/companion/app/server.py) (lines 261–263, 299–309)
- **Evidence:**
  1. `run()` prints `[planeswalker] companion running at http://127.0.0.1:{actual}` and calls `_open_browser()` *before* `_serve()` runs `uvicorn`'s `lifespan` and writes `companion.json` — racing agents that follow `companion_status`'s own instruction ("wait for its URL line").
  2. `asyncio.run(client.live_instance())` + `client.reset_shared_client()` closes the event loop and drops the pooled `httpx.AsyncClient` without awaiting `aclose_shared_client()`.
- **Fix:** Print the URL and open the browser only after `_publish_discovery(app)` succeeds inside `lifespan`; wrap the startup probe in an async helper that awaits `client.aclose_shared_client()` in `finally:`.

#### P1.4 WebSocket `broadcast()` concurrent-send race and missing send timeout
- **Location:** [src/companion/app/ws.py](../src/companion/app/ws.py) (lines 366–407)
- **Evidence:** Documented as an accepted residual, but overlapping broadcasts from parallel MCP tool calls (e.g., `add_card_to_deck` + `companion_show_suggestions`) execute concurrent `send_text` calls on the same Starlette `WebSocket`, killing healthy browser tabs with `1011`. A single stalled/suspended tab also hangs `broadcast()` and blocks the HTTP caller indefinitely.
- **Fix:** Guard per-connection sends with an `asyncio.Lock` and wrap `send_text` in `asyncio.timeout(1.0)` (or `2.0`).

#### P1.5 Image proxy security, coalescing, cache-race, and OpenAPI contract defects
- **Location:** [src/companion/app/images.py](../src/companion/app/images.py) (lines 175–198, 481–496, 598–649), [src/companion/app/routes/cards.py](../src/companion/app/routes/cards.py) (lines 231–235, 337–509), [src/companion/app/deps.py](../src/companion/app/deps.py) (lines 149–195), [src/companion/app/main.py](../src/companion/app/main.py) (lines 320–322)
- **Evidence:**
  1. `is_fetchable()` accepts userinfo URLs (`https://user:pass@cards.scryfall.io/...`, causing `httpx` to emit `Authorization: Basic`) and `\r\n` control characters. Parse with `httpx.URL` and reject non-empty username/password/port.
  2. Concurrent cache misses for the same `(card_id, size, face)` trigger duplicate Scryfall fetches and amplify `NegativeCache` backoff (30 s -> 60 s -> 120 s -> 240 s in one burst). Coalesce in-flight misses by key.
  3. On Windows, `os.replace` `PermissionError` over a corrupt/oversized file checks only `existing.read(1) != b""` instead of `0 < st_size <= _MAX_IMAGE_BYTES`; concurrent `_note_write_failure()` calls log the disable warning multiple times.
  4. `Database.session_factory()` only checks `path.exists()` on first creation — deleting `cards.db` while running causes SQLite to create a 0-byte `cards.db` (violating read-only behavior).
  5. `GET /health` still declares `503 database_unavailable` in `main.py:322` (and committed `openapi.json`) even though its own comment on line 320 states it cannot return 503.
  6. Reject cross-site requests to `/api/card-image/...` at the request boundary (e.g., `Sec-Fetch-Site: cross-site`) before invoking `fetch_image` / `cache.write` so unrelated browser tabs cannot trigger outbound Scryfall fetches or cache fills via `<img>`; pair with `Cross-Origin-Resource-Policy: same-origin` to block cross-origin rendering of the response.

### Frontend Runtime & Accessibility Bugs

#### P1.6 UI prototype-lookup, focus-trap, ErrorBoundary, and push-edge bugs
- **Prototype lookup on untrusted `card_id`** ([ui/src/state/cards.ts](../ui/src/state/cards.ts) lines 251, 316, 325; [ui/src/state/faces.ts](../ui/src/state/faces.ts) lines 132, 151): Plain `{}` lookups treat `"toString"`/`"constructor"` as present entries (`useFaceIndex('toString')` returns a `Function`, `flipCard` produces `NaN`). Guard with `Object.hasOwn` or use `Map`.
- **Modal focus trap escapes forward** ([ui/src/containers/AgentView/AgentView.tsx](../ui/src/containers/AgentView/AgentView.tsx) lines 448–456): Clicking non-focusable body text blurs focus to `document.body`; forward `Tab` then escapes behind the scrim because `!inTrap` is only handled for `Shift+Tab` and the shell is not `inert`.
- **No React `ErrorBoundary`** ([ui/src/App.tsx](../ui/src/App.tsx), [ui/src/main.tsx](../ui/src/main.tsx)): Lightly-checked JSON casts in [ui/src/api/client.ts](../ui/src/api/client.ts) (lines 276–374) can unmount the entire app on a malformed payload. Add a root/overlay `ErrorBoundary` rendering `StatePanel state="internal-error"`.
- **Whitespace `card_id` & evicted-push history bug:** [SuggestionsView.tsx](../ui/src/containers/SuggestionsView/SuggestionsView.tsx) (lines 153–154) fails to `.trim()` `card_id`, firing wasted `/api/cards/%20%20%20` requests; [agentView.ts](../ui/src/state/agentView.ts) (lines 197–207) promotes an evicted push with unparseable `ts` to index `0` on reopen.

### Shipped Skills & Documentation Drift

#### P1.7 Reconcile the 5 shipped skills (`.claude/skills/`), `CONTRIBUTING.md`, `SECURITY.md`, and `README.md`
- **Shipped skills drift (rebuild `plugin/` after fixing):**
  - All 4 deckbuilding skills (`magic-deckbuilding`, `format-legality`, `mana-curve-analysis`, `synergy-discovery`) falsely state `search_cards.page_size` is "silently clamped at 50" (actually rejected with `invalid` at [card_search.py:128-129](../src/mcp_server/tools/card_search.py)) and claim `index_unavailable` names `scripts/build_card_embeddings.py` (actually names the `build_search_index` tool at [messages.py:26-30](../src/mcp_server/tools/messages.py)).
  - `assess_deck_power`, `compare_deck_power`, `initialize_database`, `build_search_index`, and `import_decklist` are absent from the tool tables; `add_card_to_deck` omits `commander=False`; `magic-deckbuilding` lists nonexistent `invalid` status on `load_deck`; `synergy-discovery` warns about already-fixed DFC `//` tribes; `format-legality` contradicts itself on `restricted` and `unknown_format`.
- **Docs & transport contradictions:**
  - [CONTRIBUTING.md](../CONTRIBUTING.md) (lines 74–76) falsely states semantic search tools are sync `def` threadpooled by FastMCP — directly contradicting [src/mcp_server/server.py](../src/mcp_server/server.py) (lines 10–14) and `AGENTS.md`.
  - [src/mcp_server/__main__.py](../src/mcp_server/__main__.py) (lines 43, 125) still accepts `MCP_TRANSPORT=sse|streamable-http` (unauthenticated network listener) despite `AGENTS.md` and `.env.example` declaring stdio the only supported transport. Hard-code `transport="stdio"` (matching [src/arena_server/__main__.py](../src/arena_server/__main__.py)).
  - [SECURITY.md](../SECURITY.md) (lines 10–11) lists supported versions as `0.5.x` (4 minor releases stale).
  - Tool counts conflict across 5 places: `README.md` (`19`/`27`/`28`) and `docs/plugin-structure.md` (`28` vs. `21`) vs. actual `28` + `1` (`read_game_state`).
  - `CONTRIBUTING.md` and `.github/PULL_REQUEST_TEMPLATE.md` omit `mypy --platform win32` and the entire `ui/` gate suite enforced by CI; `README.md` omits `src/arena/` and `src/arena_server/` from the layout tree.

### CI/CD, Pre-commit & Critical Testing Gaps

#### P1.8 Unify pre-commit with `uv.lock`, add `mypy scripts/`, and fix/rename `setup.py`
- **Pre-commit drift** ([.pre-commit-config.yaml](../.pre-commit-config.yaml) lines 1–28): `mirrors-mypy` installs unpinned latest PyPI packages, omits 5 runtime deps (`aiosqlite`, `fastembed`, `ijson`, `sqlite-vec`, `logfire` — silently degrading them to `Any`), duplicates ruff/mypy versions outside `uv.lock`, and skips the opposite-platform pass. Switch `ruff` and `mypy` to local `uv run` hooks.
- **Unchecked scripts** ([.github/workflows/ci.yml](../.github/workflows/ci.yml) lines 76, 88): `scripts/` (18 files, 228 KB) is never type-checked by mypy in CI or pre-commit. Add `uv run mypy scripts/`.
- **Root `setup.py` hazards** ([setup.py](../setup.py) lines 39–49, 82):
  1. Named `setup.py` at repo root alongside Hatchling (`pyproject.toml`), breaking standard packaging expectations.
  2. `install_uv()` pipes `curl ... | sh`, which fails on native Windows.
  3. `env_path.write_text(env_example.read_text())` omits `encoding="utf-8"` on a UTF-8 file containing 15 non-ASCII bytes (em-dashes), garbling or crashing under Windows cp1252.
  - **Fix:** Fix Windows uv install + explicit UTF-8 copy, and rename to `scripts/bootstrap.py`.

#### P1.9 Close the 3 highest-risk testing blind spots
1. **Zero real stdio MCP subprocess tests:** Neither `python -m src.mcp_server` nor `python -m src.arena_server` is ever spawned over stdio in tests; [src/arena_server/__main__.py](../src/arena_server/__main__.py) is never imported or executed by any test. Add a lightweight stdio JSON-RPC `initialize` + `list_tools` subprocess test for both servers.
2. **Assessment benchmark never runs in CI:** [tests/integration/logic/test_assessment_benchmark.py](../tests/integration/logic/test_assessment_benchmark.py) depends on an operator's local 325 MB `cards.db` and runs in zero workflows (even its 2 pure unit tests in `TestComboFixtureIntegrity` are trapped behind module-level `pytestmark = pytest.mark.integration`). Commit a compact fixture of the ~700 benchmark cards so calibration regressions are caught on every PR.
3. **CI OS coverage gaps:** Run `tests/integration/companion/` on `ubuntu-latest` too (~4 s, exercises POSIX `fcntl` and shutdown), and run `tests/unit/arena/`, `tests/unit/test_paths.py`, and a `plugin/` CRLF parity check on `windows-latest`.

---

## P2 — Medium Priority (Performance, Architecture, Dead Code, Low-Return Tests)

### Performance & Resource Hygiene

1. **MCP `list_decks` hydrates every card of every deck** ([src/mcp_server/tools/deck_management.py](../src/mcp_server/tools/deck_management.py) line 282): Switch from `repo.list_decks()` to the existing `repo.list_deck_summaries()` (~30x faster).
2. **`CardRepository.search_advanced` runs 4 full table scans per query** ([src/data/repositories/card.py](../src/data/repositories/card.py) lines 164–173, 640–655): Unindexed `GROUP BY oracle_id` re-executes all predicates in CTE, outer query, and count query. Index `cards.oracle_id` and collapse to one `ROW_NUMBER() OVER (PARTITION BY oracle_id ORDER BY id)` + `COUNT(*) OVER()` query.
3. **`ConnectionFactory` leaks worker-thread SQLite connections** ([src/search/connection.py](../src/search/connection.py) lines 104–193): `close()` only closes the calling thread's connection, leaving `asyncio.to_thread` worker connections open (holding Windows WAL/SHM locks). Track created connections for `close_all()`.
4. **MCP server lifespan never disposes its default `AsyncEngine`** ([src/mcp_server/server.py](../src/mcp_server/server.py) lines 196–208): Retain and `await engine.dispose()` on shutdown when `build_server()` created the engine.
5. **`import_spellbook_snapshot` blocks the event loop & triples peak memory** ([src/data/importers/spellbook.py](../src/data/importers/spellbook.py) lines 308–353): Offload streaming ~579 MB JSON parsing to `asyncio.to_thread`, drop `VariantSkip` list accumulation when only counts are needed, and avoid holding `records` + `variant_rows` + `piece_rows` simultaneously. Switch [src/data/importers/scryfall_api.py](../src/data/importers/scryfall_api.py) (line 124) from `aiter_bytes()` to `aiter_raw()` with `User-Agent`/`Accept` headers and safe `content-length` parsing.
6. **6 redundant full-deck classification passes per `score()` call** ([src/logic/assessment/scorer.py](../src/logic/assessment/scorer.py) lines 136–167): Precompute classifications, curve, and `_cmc_by_name` once per `score()` instead of re-running across 6 helpers and ~150 combo loops.
7. **Double `GET /health` in `companion_status()`** ([src/mcp_server/tools/companion.py](../src/mcp_server/tools/companion.py) lines 816–820): Return `(record, health)` from `live_instance()` instead of discarding `HealthResponse` and immediately re-probing.
8. **Connect-hook overhead in `database.py`** ([src/data/database.py](../src/data/database.py) lines 166–237): Gate one-time NOCASE index and orphan-sweep repairs per engine so every new pooled connection only runs `PRAGMA foreign_keys = ON`.
9. **UI cold-open & re-render waste:**
   - Avoid unconditional `reconcileDeckBoot()` double-fetching the deck + format-check on initial WS open (~9 HTTP requests per cold open; [ui/src/state/connection.ts](../ui/src/state/connection.ts) lines 124–133).
   - Unify `readDecks` + `readDeckSummaries` ([ui/src/api/client.ts](../ui/src/api/client.ts) lines 225–235, 471–496) into one `GET /api/decks` store/fetch to stop firing duplicate parallel requests on every `deck_changed` and reconnect.
   - Replace selector-less `useSystemStore()` in [ui/src/App.tsx](../ui/src/App.tsx) (line 58) with narrow selectors so `/health` and deck-list refreshes don't re-render 99 card tiles.

### Architecture & Code Quality Cleanup

10. **Decompose god files and duplicated seams:**
    - Split [src/mcp_server/server.py](../src/mcp_server/server.py) (1,435L; single 1,265L `build_server()`) into per-domain `register()` modules so tool signatures and LLM docstrings live once; add `ToolAnnotations` (`destructiveHint=True` on `delete_deck`, `readOnlyHint=True` on read tools).
    - Consolidate copy-pasted search validation (`_VALID_COLORS`, `_VALID_GAMES`, `_MAX_LIMIT`, mana bounds) across `card_search.py`, `semantic_search.py`, `find_similar.py`, `deck_analysis.py`; extract `_resolve_deck_and_card` in [deck_management.py](../src/mcp_server/tools/deck_management.py) and apply `deck_id.strip()` uniformly across all 14 deck tools.
    - Replace the 10 scattered `getattr(app.state, ...)` helpers, 4 shims, and 3 circular-import dodges in `src/companion/app/` with a single typed `CompanionState` dataclass on `app.state`.
    - Deduplicate `_attempt`/`_outcome_for` clones in [src/companion/client.py](../src/companion/client.py) (lines 296–343, 469–512) and unify `_IncludedRouter` walking between [errors.py](../src/companion/app/errors.py) (lines 305–332, currently broken on `include_router(..., prefix=...)`) and [spa.py](../src/companion/app/spa.py) (lines 108–146).
    - Deduplicate UI helpers (`given` 3x, `instantOf` 2x, `isUnknownCard` 5x, `renderableOf`/`itemOf` 4x, `CONFIDENCE_TOKENS` 2x, and the 4 identical `*ViewOf` builders in [ui/src/state/agentView.ts](../ui/src/state/agentView.ts) lines 299–374); inline the 1-line `copy.ts` files.
    - Clean up half-wired `logfire` (`except Exception: pass`, never configured; [src/data/database.py](../src/data/database.py) lines 278–289), fix 29 f-string logger calls in `src/data/`, and enable Ruff `G` rules to prevent regressions.
    - Simplify [ui/.stylelintrc.json](../ui/.stylelintrc.json) (rule table copy-pasted 3x solely to allow one `44px` tier letter — introduce a `--type-tier-letter` token instead).

### Unneeded / Dead Code (Safe Immediate Removals)

11. **Delete verified dead/obsolete code (~3,500+ lines):**
    - **Obsolete scripts:** [scripts/validate_data_layer.py](../scripts/validate_data_layer.py) (462L, broken on Windows via hardcoded `/tmp`), [scripts/verify_image_data.py](../scripts/verify_image_data.py) (77L, zero refs, divides by zero on empty DB), [scripts/migrate_add_card_vec.py](../scripts/migrate_add_card_vec.py) (42L, explicitly marked for deletion in `test_migrations.py:10`).
    - **Dead/hazardous backend APIs (0 production callers):**
      - `health_check()` ([src/data/database.py](../src/data/database.py) lines 399–458 — **inserts and commits a fake `"__HEALTH_CHECK__"` card into the live `cards` table**!) and `get_session()` (lines 313–328).
      - `generate_contextual_feedback` + 9 helpers (~370L / 62% of [src/logic/mana_curve.py](../src/logic/mana_curve.py) lines 247–599, with live bugs).
      - `validate_card_addition`, `get_current_card_count`, `ValidationResult` ([src/logic/deck_validator.py](../src/logic/deck_validator.py) lines 32–180; disagrees with `validate_deck`).
      - `DeckRepository.merge_decks` + `MergeStrategy` (180L, non-atomic O(N^2) commits at [src/data/repositories/deck.py](../src/data/repositories/deck.py) lines 1007–1187), `find_deck_by_name` (raises `MultipleResultsFound`), `update_deck_color_identity`.
      - `CardRepository.find_by_colors`, `find_by_type`, `find_by_name_partial`, `search_by_keywords`, deprecated `limit` param; `ComboSnapshotRepository.snapshot_is_available`, `get_metadata`.
      - `DEFAULT_TITLE_BY_KIND` + import-time `assert` ([src/companion/contracts.py](../src/companion/contracts.py) lines 1291–1329 — already drifted from UI `'Card groups'`), `PUSH_OUTCOMES` ([src/companion/client.py](../src/companion/client.py) line 105), `CardTransformError`, `PROJECT_NAME`/`DESCRIPTION` ([src/__init__.py](../src/__init__.py)), unimplemented `driver="apsw"` ([src/search/connection.py](../src/search/connection.py) lines 92–101), unused params `build_search_index(limit=...)` & `initialize_database(bulk_type=...)`, unreachable `dc.card is None` branches, and test-only accessors (`available_permits`, `path_for`, `entry_count`, `resident_count`) on companion classes.
    - **Dead UI files, exports & deps:** 7 orphaned fixture files under `ui/tests/fixtures/` (538L), [ui/src/styles/surfaces.ts](../ui/src/styles/surfaces.ts) + test (155L), unused `StatChip` `delta` prop/CSS, unused `--ease-snap`/`--motion-aurora` tokens, and unused `@testing-library/dom` (plus `yaml` once `tokens.test.ts` is removed).

### Low-Return Tests & Test-Suite Consolidation

12. **Prune bloated, duplicated, and policy-violating tests (~12,000+ LOC removable without losing behavioral coverage):**
    - **Policy-breaching doc/planning-artifact scans:** Remove [test_images.py](../tests/unit/companion/test_images.py) (lines 1092–1108) & [test_server.py](../tests/unit/companion/test_server.py) (lines 100–126) (scan `docs/companion.md` prose), [ui/tests/tokens.test.ts](../ui/tests/tokens.test.ts) (693L asserting prose in `_bmad-output/.../DESIGN.md`), [ui/tests/package-contract.test.ts](../ui/tests/package-contract.test.ts) (159L), and the dead-guard silence test at [ui/tests/lint-gates.test.ts](../ui/tests/lint-gates.test.ts) (lines 539–563). (Keep [ui/tests/buildOutput.test.ts](../ui/tests/buildOutput.test.ts) — it pins `emptyOutDir: true`, which a clean CI build alone does not catch.)
    - **Split & trim [ui/src/App.test.tsx](../ui/src/App.test.tsx) (7,931L -> ~1,500L):** Move store resets, `bootedDeck` (duplicated 14x), and `escape` (duplicated 6x) into shared test helpers; delete the jsdom `phantom-banner` pin (lines 2424–2441) and hardcoded focusable-count corridor tests (lines 2275–2422); remove ~1,740L duplicating component suites. Delete [formatCheck.fixtures.test.ts](../ui/src/state/formatCheck.fixtures.test.ts) (194L) and runtime-empty [schema.test.ts](../ui/src/api/schema.test.ts).
    - **Consolidate Python test duplication:**
      - Deduplicate [test_images.py](../tests/unit/companion/test_images.py) (2,552L) and [test_routes_card_image.py](../tests/unit/companion/test_routes_card_image.py) (2,970L) — 5,522 LOC testing the same 4 shapes, allow-list, pacer, disk cache, and negative cache twice, plus meta-tests asserting `Path.is_relative_to` and `inspect.signature`.
      - Trim [tests/integration/test_mcp_tools.py](../tests/integration/test_mcp_tools.py) (2,230L) back to a thin MCP wire-smoke suite (`ROUND_TRIPPED`), leaving detailed behavior in `tests/integration/mcp_server/test_*_tool.py`.
      - Collapse 9 scattered OpenAPI/committed-schema test classes (~1,100L) into [test_openapi_contract.py](../tests/unit/companion/test_openapi_contract.py) (exact snapshot already locks the schema).
      - Shrink [test_viewer_freeze.py](../tests/unit/viewer/test_viewer_freeze.py) (966L for 5 tests guarding a 483L frozen module).
      - Replace 25 copy-pasted `_card`/`make_card` factory helpers with one parameterized builder in `tests/fixtures/`.
      - Delete tautological files ([tests/test_setup.py](../tests/test_setup.py), [tests/unit/data/test_repositories.py](../tests/unit/data/test_repositories.py)), and align `tests/integration/` vs. `@pytest.mark.integration` documentation with actual marker usage (34/35 files in `tests/integration/` run in CI `quality`; only 27 tests total are marked).

### CI/CD Efficiency & Hardening

13. **Trim redundant CI work and add dependency hygiene:**
    - Run version-independent checks (`ruff`, `mypy`, `build_plugin` sync) on only one Python matrix leg in [ci.yml](../.github/workflows/ci.yml); avoid compiling TypeScript twice back-to-back in `frontend` (`typecheck` + `build`).
    - Add `persist-credentials: false` to all `actions/checkout` steps, add `.github/dependabot.yml` (`github-actions`, `uv`, `npm`), and add a scheduled `pip-audit` / `npm audit` workflow.
    - Guard `build-plugin-sync` in [.pre-commit-config.yaml](../.pre-commit-config.yaml) with `git diff --cached --name-only` (which includes deletions) so doc/test commits don't recopy 130 files / 2.5 MB on every commit.

---

## P3 — Strategic / Longer-Term Improvements

1. **Rethink the committed `plugin/` mirror (130 files, 2.5 MB, 31.5 MB git history, 30.2% of commits):**
   - Point the marketplace manifest at the repo root (`.`) with `uv run --no-dev` against root `pyproject.toml`, or publish the assembled `plugin/` tree via GitHub Actions to a dedicated `plugin-dist` branch/tag. Eliminates doubled PR diffs, `.gitattributes` workarounds, the `always_run` pre-commit hook, and two CI drift checks.
2. **Move operational `_bmad-output/` artifacts off `master`:**
   - 234 tracked files (112.7 MB / 52% of repo git blob volume) sit on `master` despite the `process`-branch convention. Keep concise ADRs/architecture docs in `docs/` and move tickets, backlogs, reviews, and memlogs off `master`. Clean up untracked local root clutter (`.v6-v7-migration-backup-20261107-1800/`, `.tmp/`) and legacy `.gitignore` entries (`.chainlit/`, duplicate `temp/`).
3. **Replace the 5 ad-hoc `scripts/migrate_*.py` scripts with an in-package `PRAGMA user_version` migrator:**
   - `scripts/` is not shipped in `plugin/`, leaving plugin users with no automated migration path across schema updates.
4. **Reduce inline prose tax & remove 308 stale deleted-test citations:**
   - Move historical rationale/measurements out of `src/companion/` (69% prose) and `ui/src/` (64% prose) into `docs/companion.md`. Cuts module sizes by 50–65%, shrinks `openapi.json` by ~39%, and lets you retire the 117-line OpenAPI docstring-stripping walker in [src/companion/app/main.py](../src/companion/app/main.py) (lines 188–304).
5. **Sunset frozen `src/viewer/` & `view_deck` (AD-15) and rename the `src` wheel package:**
   - `src/viewer/` is cleanly isolated (483L + `template.html` + `scripts/view_deck.py` + `view_deck.py` tool + 966L freeze guard) and straightforward to delete when ready.
   - Rename top-level wheel package `src` -> `artificial_planeswalker` ([pyproject.toml](../pyproject.toml) lines 109–110) before any PyPI or shared-environment wheel distribution.
6. **Re-evaluate dev-only harnesses (`cdp_harness.py` + `vitest_probe_harness.py`):**
   - ~4,600 lines of dev-only harness code + tests never run in CI (`cdp_harness.py` also forces `websockets` into dev deps, while `probe_harness.py` has 0 tests). Once companion perf budgets stabilize, consider replacing ad-hoc CDP harnesses with a compact Playwright E2E smoke suite covering real-browser focus trap, warm image cache, and WS reconnects.

---

## Recommended Execution Order

1. **Batch 1 — Critical Bug & Packaging PR (P0):** Fix `format_mana_cost`, `index_builder` `card_faces`, `pyproject.toml` `mcp<2`, `test_scryfall_live_contract.py` skip bug, `format`/`games`/color filter bugs, `except DatabaseError:` cleanup, `plugin/server/README.md` links, and `no-local-machine-paths` hook + leak scrub.
2. **Batch 2 — Correctness, Concurrency & Skill Parity (P1):** Fix `synergy.py`, companion startup/WS/image proxy/security bugs, UI prototype/focus-trap/ErrorBoundary bugs, reconcile the 5 shipped skills + `CONTRIBUTING.md`/`SECURITY.md`, unify pre-commit with `uv run`, rename/fix `setup.py`, and add stdio MCP + benchmark CI tests.
3. **Batch 3 — Dead Code & Low-Return Test Cleanup (P2):** Delete dead backend/script/UI code (~3,500L), consolidate duplicated tests & `App.test.tsx` (~12,000L trim), and streamline `ci.yml`.
4. **Batch 4 — Performance & Architecture Refactor (P2/P3):** `list_decks` summary switch, `search_advanced` `oracle_id` index/window rewrite, `ConnectionFactory`/lifespan engine cleanup, `scorer.py` single-pass signals, UI cold-open & `GET /api/decks` unification, `server.py` decomposition, and `plugin/` / `_bmad-output/` / migration modernization.
