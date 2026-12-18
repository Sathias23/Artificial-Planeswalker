---
title: 'Card summaries show every face''s cost and rules text'
type: bugfix
ticket: '1'
created: '2026-12-18'
status: in-review
baseline_revision: '5d93409feab815c568766b973cd0c2ea762f514d'
route: full
route_source: auto
risk: low
review: ''
review_source: ''
lenses_ran: []
review_loop_iteration: 0
context:
  - .claude/skills/magic-deckbuilding/SKILL.md
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** `CardSummary`, the card shape `load_deck`, `search_cards`, `find_similar_cards`, `semantic_search_cards` and the deck-management and import `matches` return, copies the stored top-level `mana_cost` and `oracle_text`. The import keeps both empty on transform and modal double-faced cards (and `oracle_text` empty on adventure and split cards) so consumers join `card_faces`, and `CardSummary` omits `card_faces`, so those cards read as costless and textless. Reproduced 2026-12-18 on the local database and through `load_deck` (Anim Pakal v1): Legion's Landing `mana_cost: ""`, `oracle_text: ""`; Bonecrusher Giant `mana_cost: "{2}{R} // {1}{R}"`, `oracle_text: ""`.

**Approach:** When `CardSummary` is built from a card with faces, an empty top-level `mana_cost` or `oracle_text` is filled with the faces' values joined with ` // ` in face order (Brad's 2026-12-03 decision: the existing fields, no new faces field). A non-empty top-level value is kept as it is, so an adventure's or split card's joined cost is never doubled.

## Boundaries & Constraints

**Always:**
- Only the summary projection changes: stored rows, `Card` (and so `lookup_card_by_name`, the companion's card detail and every analysis tool), `cmc`, `colors`, `type_line` and the semantic index stay as they are.
- A card without faces, or with a non-empty top-level value, keeps that value byte for byte.
- Empty face values are skipped and identical values collapse, as the importer's `_face_join` does, so no dangling ` // ` appears and a card whose faces all lack a value keeps `""`.
- Tests go through the tool helpers; the four layouts use the real `card_faces` shapes read from the database.

**Never:**
- Add a faces field to `CardSummary`, or change `Card`, `CardFace`, the importer or the index builder.
- Edit `src/mcp_server/tools/deck_import.py` or name resolution (backlog story 2 is building there); its `matches` are covered through `CardSummary` itself.
- Touch the companion app, `src/viewer/` or the UI (`CardSummary` is not in the companion's OpenAPI document; checked).

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| AC1 | Transform | Legion's Landing: top `""`/`""`; faces `{W}` + text, `""` + text | `mana_cost "{W}"`, `oracle_text "<front> // <back>"` | — |
| AC1 | Modal DFC | Shatterskull Smashing: top `""`/`""`; faces `{X}{R}{R}` + text, `""` + text | `"{X}{R}{R}"`, `"<front> // <back>"` | — |
| AC1 | Adventure | Bonecrusher Giant: top `"{2}{R} // {1}{R}"`/`""` | cost unchanged, `oracle_text "<giant> // <stomp>"` | — |
| AC1 | Split | Fire // Ice: top `"{1}{R} // {1}{U}"`/`""` | cost unchanged, `oracle_text "<fire> // <ice>"` | — |
| AC1 | Single-faced | Lightning Bolt, no faces | identical to today | — |
| AC1 | All faces empty | reversible `Card // Card` row, every face `""` | `""` / `""` as today | — |
| AC1 | Each surface | the cards above through `load_deck`, `search_cards`, `find_similar_cards` (seed and hits), `semantic_search_cards`, an ambiguous `add_card_to_deck` | every surface shows the joined values | — |

</frozen-after-approval>

## Code Map

- `src/data/schemas/card.py:219-252` -- `CardSummary`; add a `model_validator(mode="before")` reading `card_faces` from the source (a `Card` attribute or a dict key, faces as `CardFace` or dict) and a module helper joining one key across faces; update the class docstring's first paragraph (it is the LLM-facing output description).
- `src/data/schemas/deck.py:308`, `src/mcp_server/tools/card_search.py:234`, `src/mcp_server/tools/deck_management.py:649,784,909`, `src/mcp_server/tools/deck_import.py:580` -- `CardSummary.model_validate(card)` from a full `Card`; covered by the validator, no edit.
- `src/mcp_server/tools/find_similar.py:63-76,144-160,416-425` -- raw-SQL seed (`_SEED_COLUMNS`, `_summary_from_row`) and hit projection; add `CardModel.card_faces` as the last seed column, decode its JSON text, pass faces into the summary.
- `src/mcp_server/tools/semantic_search.py:268-279` -- hit projection; pass `hit.card_faces`.
- `src/search/query.py:66-106,396,440-466` -- `CardHit` gains `card_faces: list[dict[str, Any]]` (default empty, keeps existing constructors valid); the hybrid SELECT appends `c.card_faces` after `orphan` so indices 0-12 do not move; `_dedup_hits` decodes it.
- `tests/integration/mcp_server/test_find_similar_tool.py:33`, `tests/integration/mcp_server/test_semantic_search_tool.py:34`, `tests/integration/search/test_rag_eval.py:301`, `tests/unit/search/test_query.py:51` -- hand-built `cards` tables; add a nullable `card_faces TEXT` column.
- `src/mcp_server/server.py:283,408,1244,1318` -- the four tool descriptions that promise "lightweight summaries"; one clause each on how faces read.
- `.claude/skills/{magic-deckbuilding,mana-curve-analysis,format-legality,synergy-discovery}/SKILL.md` -- none says how faces read today (grepped); add one line where each reads a summary's `oracle_text` / `load_deck` cards. `companion` skill has no card text; leave it.
- `CHANGELOG.md` -- `### Fixed` under `[Unreleased]`.

## Tasks & Acceptance

**Execution:**
- [x] `src/data/schemas/card.py` -- helper + before-validator + docstring -- the fix.
- [x] `src/search/query.py`, `src/mcp_server/tools/find_similar.py`, `src/mcp_server/tools/semantic_search.py` -- carry `card_faces` to the two row-built summaries -- the semantic surfaces build `CardSummary` from raw rows, not `Card`.
- [x] `tests/integration/mcp_server/test_card_summary_faces.py` (new, tmp DB, unmarked like its directory so CI and the probe harness run it) -- seed the four real-shaped cards, Lightning Bolt and an all-empty reversible card on a file DB; build the vec index with `FakeEmbedder`; assert the matrix through `load_deck`, `search_cards`, `find_similar_cards` (seed + hits), `semantic_search_cards` and an ambiguous `add_card_to_deck` (name `//`) -- AC1/AC2.
- [x] `tests/integration/mcp_server/test_card_summary_faces_real_data.py` (new, `pytestmark = pytest.mark.integration`, skips without the real DB) -- copy the real `cards.db` into `tmp_path` via the sqlite backup API from `read_only_url`, then `load_deck` a deck of Legion's Landing, Shatterskull Smashing, Bonecrusher Giant, Fire // Ice and Lightning Bolt; assert each summary equals the join of that card's real faces and Bolt is unchanged -- the reproduction on real rows.
- [x] The four hand-built test tables -- add `card_faces TEXT`.
- [x] `src/mcp_server/server.py`, the four skills -- one clause each.
- [x] `CHANGELOG.md`; `uv run python -m scripts.build_plugin` -- release note and plugin drift.

**Acceptance Criteria:**
- WHEN the new tmp-DB tests run on the baseline code, they shall fail (probe harness proof in Implementation Notes).
- WHEN the full Python gate runs, it shall pass with `plugin/` regenerated and no drift.

## Implementation Notes

- `CardSummary._fill_from_faces` (before-validator) plus the module helper `joined_face_values` in `src/data/schemas/card.py`, as in Design Notes. The full-`Card` builders (`deck.py`, `card_search.py`, `deck_management.py`, `deck_import.py`) needed no edit.
- `CardHit` gained `card_faces` (default `[]` via `field(default_factory=list)`, the dataclass is frozen); the hybrid SELECT appends `c.card_faces` at index 13, decoded by a new public `decode_card_faces` in `src/search/query.py`, which `find_similar.py` also uses for the seed row (`CardModel.card_faces` is the last `_SEED_COLUMNS` entry, index 10). Single-faced rows store the JSON text `null`, not SQL `NULL`; both decode to `[]`.
- The two row-built sites now call `CardSummary.model_validate({..., "card_faces": ...})` rather than keyword construction, so the extra key reaches the before-validator without a typed keyword argument.
- Real-data test: the backup source URI is `read_only_url(...)` with the SQLAlchemy prefix and `&uri=true` stripped, i.e. `file:<path>?mode=ro&immutable=1`; the deck is written only to the `tmp_path` copy. Passes on the local DB (1 passed, 1.5 s). With the validator planted to `return data` it fails on Legion's Landing.
- Probe proof (validator planted to `return data`, tree staged first, reverted with `git checkout` and confirmed by `git diff --exit-code src/data/schemas/card.py`), 28 `--expect-red` node ids (seven surface tests x landing/smashing/giant/fire-ice), harness exit 0:

  ```
  full suite (-m 'not integration'): 3929 collected, 28 failed, 0 errored, exit 1
  ```

  Every RED line is a `test_card_summary_faces.py` test for one of the four multi-faced cards; the `bolt` and `gearhulk` params and `test_summaries_still_omit_faces` stayed green.
- Gate: `ruff check`, `ruff format --check`, `mypy src/`, `mypy src/ --platform win32` clean; `uv run pytest` 3969 passed, 2 skipped. `scripts.build_plugin` rebuilt `plugin/` (server sources and the four skills); a rebuild after the probe revert left no drift.
- Orchestrator check after the hand-back (2026-12-18): diff read in full; every matrix row has a covering test (the six cards are parametrized over seven surfaces) that ran and passed. Re-ran the probe with `return data  # PROBE PLANT` as the first statement of `_fill_from_faces` (tree staged first; reverted with `git checkout`, `git diff --exit-code src/data/schemas/card.py` clean, no plant left):
  `uv run python -m scripts.probe_harness --expect-red 'test_card_summary_faces.py::test_load_deck_summary_shows_every_face[landing]' --expect-red '…[smashing]' --expect-red '…[giant]' --expect-red '…[fire-ice]'`

  ```
  full suite (-m 'not integration'): 3929 collected, 28 failed, 0 errored, exit 1
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_load_deck_summary_shows_every_face[landing]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_load_deck_summary_shows_every_face[smashing]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_load_deck_summary_shows_every_face[giant]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_load_deck_summary_shows_every_face[fire-ice]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_search_cards_summary_shows_every_face[landing]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_search_cards_summary_shows_every_face[smashing]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_search_cards_summary_shows_every_face[giant]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_search_cards_summary_shows_every_face[fire-ice]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_find_similar_seed_shows_every_face[landing]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_find_similar_seed_shows_every_face[smashing]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_find_similar_seed_shows_every_face[giant]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_find_similar_seed_shows_every_face[fire-ice]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_find_similar_seed_resolved_by_name_shows_every_face[landing]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_find_similar_seed_resolved_by_name_shows_every_face[smashing]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_find_similar_seed_resolved_by_name_shows_every_face[giant]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_find_similar_seed_resolved_by_name_shows_every_face[fire-ice]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_find_similar_hits_show_every_face[landing]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_find_similar_hits_show_every_face[smashing]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_find_similar_hits_show_every_face[giant]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_find_similar_hits_show_every_face[fire-ice]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_semantic_search_hits_show_every_face[landing]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_semantic_search_hits_show_every_face[smashing]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_semantic_search_hits_show_every_face[giant]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_semantic_search_hits_show_every_face[fire-ice]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_ambiguous_add_card_matches_show_every_face[landing]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_ambiguous_add_card_matches_show_every_face[smashing]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_ambiguous_add_card_matches_show_every_face[giant]
    RED    tests/integration/mcp_server/test_card_summary_faces.py::test_ambiguous_add_card_matches_show_every_face[fire-ice]
  ```

  Then re-ran the gate on the reverted tree: ruff check, ruff format --check, mypy (native and win32) clean; `uv run pytest` 3969 passed, 2 skipped; `uv run pytest -m integration tests/integration/mcp_server/test_card_summary_faces_real_data.py` 1 passed; `scripts.build_plugin` with no drift. The build's own review step was not run (Brad's brief); status `in-review` hands it to Brad's code review.
- Tests here are tmp-DB tests left unmarked, like the rest of `tests/integration/mcp_server/`: the `integration` marker in this repo means "needs the real database, network or model", and the probe harness and CI's `quality` job both run `-m "not integration"`, so marking them would mean nothing ever ran them. The real-database reproduction is the one test marked `integration`.

## Plan Change Log

- 2026-12-18 (implementation): the Code Map listed four hand-built `cards` tables; a fifth, `tests/unit/search/test_index_builder.py:53`, also runs `hybrid_search` (two metadata-refresh tests) and failed with `no such column: c.card_faces`. Added `card_faces TEXT` there too. Found by the first probe run (30 red: the 28 planned plus those two); the second run, after the fix, is the proof above.
- 2026-12-18 (implementation): added `test_find_similar_seed_resolved_by_name_shows_every_face` (the name path reads the seed through the shared resolver's compiled statements, a different read from the id path) and `test_summaries_still_omit_faces` (no `card_faces` key in a dumped summary).

## Review Triage Log

## Design Notes

```python
def joined_face_values(faces: Sequence[CardFace | Mapping[str, Any]], key: str) -> str:
    """Join one key across faces with " // ": empty values skipped, repeats collapsed."""

@model_validator(mode="before")
@classmethod
def _fill_from_faces(cls, data: Any) -> Any:
    faces = data.get("card_faces") if isinstance(data, Mapping) else getattr(data, "card_faces", None)
    if not faces: return data
    values = dict(data) if isinstance(data, Mapping) else {f: getattr(data, f, None) for f in cls.model_fields}
    for key in ("mana_cost", "oracle_text"):
        if not values.get(key): values[key] = joined_face_values(faces, key)
    return values
```

One validator rather than a helper at each of eight call sites: it reaches every current builder and any future one, which is what AC1's "any tool that returns card summaries" asks. The row-built sites call `CardSummary.model_validate({..., "card_faces": faces})`; the extra key is ignored by the model (default `extra="ignore"`). Skipping empty face values follows the importer's `_face_join` and the reversible-row precedent: a costless back face gives `"{W}"`, not `"{W} // "`, and Needleverge Pathway's two empty costs stay `""` rather than `" // "`. Keep the importer's dict-only `_face_join` separate: `src/data/schemas` must not import the importer, and the importer runs before any schema exists.

## Verification

**Commands:**
- `uv run python -m scripts.probe_harness --expect-red '<node id>'` with the validator planted to `return data` (stage the tree first; revert and check with `git diff --exit-code src/data/schemas/card.py`) -- RED on every new tmp-DB test except the single-faced and all-empty ones; paste the proof lines below.
- `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src/`, `uv run mypy src/ --platform win32`, `uv run pytest` -- clean.
- `uv run pytest -m integration tests/integration/mcp_server/test_card_summary_faces_real_data.py` -- passes on the local DB.
- `uv run python -m scripts.build_plugin` -- `plugin/` regenerated and committed.

## Code Review

### 2026-12-19

**Code review complete.** 0 `decision-needed`, 8 `patch`, 4 `defer`, 9 rejected. Lenses: blind-hunter, edge-case-hunter, verification-gap, intent-alignment (none failed).

- [x] [Review][Patch] Ambiguous matches from `import_decklist`, `remove_card_from_deck` and `set_card_quantity` are untested: add `_SLASHED` cases (a qualified `1 // (TST) 1` import line, and name `//` for remove and set-quantity) asserting `_EXPECTED` [src/mcp_server/tools/deck_import.py:580]
- [x] [Review][Patch] The repeats-collapse branch of `joined_face_values` is untested: seed a reversible row with two identical non-empty faces (Reckoner Bankbuster shape) and expect each value once [src/data/schemas/card.py:220]
- [x] [Review][Patch] The gearhulk fixture is an art-series `Card // Card` row, so its ambiguous-add case raises `KeyError` once backlog story 2's partial-step art-card filter lands: drop it from that parametrization and describe it as an art-series row [tests/integration/mcp_server/test_card_summary_faces.py:352]
- [x] [Review][Patch] Repeated face values are shown once and nothing says so: add it to the `CardSummary` docstring and the skill lines [src/data/schemas/card.py:246]
- [x] [Review][Patch] Descriptions of tools returning `matches` (add/remove/set-quantity/import) don't say how faces read: add the faces clause [src/mcp_server/server.py:254]
- [x] [Review][Patch] The real-data test's oracle repeats the production join: also assert known literals (Legion's Landing `{W}`, Stomp's text) and that Bolt has no faces [tests/integration/mcp_server/test_card_summary_faces_real_data.py:51]
- [x] [Review][Patch] The real-data test builds its sqlite URI by stripping `read_only_url`'s output: build it directly from `REAL_DATABASE_FILE` [tests/integration/mcp_server/test_card_summary_faces_real_data.py:39]
- [x] [Review][Patch] CHANGELOG headline says "Double-faced cards" though adventure and split cards are fixed too: name multi-faced cards [CHANGELOG.md:12]
- [x] [Review][Defer] Transform and MDFC summaries still show `colors: []` (importer derives colours from faces only for reversible cards) [src/data/importers/transformers.py:324] — deferred: pre-existing; the ticket's Boundaries forbid changing colours
- [x] [Review][Defer] `search_cards` keyword/oracle-text filters and the semantic index read only the empty top-level `oracle_text` [src/data/repositories/card.py:611] — deferred: pre-existing; the index is out of scope (tool-issues 8)
- [x] [Review][Defer] `detect_synergies` skips every multi-faced card's text (each rule checks top-level `oracle_text`) [src/logic/synergy.py:144] — deferred: pre-existing
- [x] [Review][Defer] `card.py`'s header says `CardSummary` reaches the companion OpenAPI via `DeckCardSummary`; `openapi.json` holds neither [src/data/schemas/card.py:5] — deferred: pre-existing stale comment

**Patches applied (2026-12-19)**

- Tests: a reversible Reckoner Bankbuster row (both faces `{2}` and one text, top-level text empty, as on the real row) joins the seven-surface parametrization; the art-series `Card // Card` gearhulk row is relabelled and left out of the partial-name `//` cases (`_AMBIGUOUS`), which now also cover `remove_card_from_deck`, `set_card_quantity` and an `import_decklist` line `1 // (TST) 1`. With backlog story 2's partial-step art-card filter applied on top, the file still passes (57 passed).
- Real-data test: the source URI is built from `REAL_DATABASE_FILE` directly; Legion's Landing (`{W}`, front and back fragments) and Bonecrusher Giant (`{2}{R} // {1}{R}`, front and Stomp fragments) are pinned as literals, and Lightning Bolt is asserted to have no faces.
- Docs: the `CardSummary` docstring and the four skill lines say a repeated face value is shown once; the `add_card_to_deck`, `set_card_quantity`, `import_decklist` and `remove_card_from_deck` descriptions say how a multi-faced match reads; the CHANGELOG headline names multi-faced cards.
- Probe (repeats collapse; `if text not in distinct:` planted to `if True:`; tree staged, reverted with `git checkout`, `git diff --exit-code src/data/schemas/card.py` clean):
  `full suite (-m 'not integration'): 3945 collected, 5 failed, 0 errored, exit 1`, RED exactly the five `[bankbuster]` surface cases (load_deck, search_cards, find_similar seed, find_similar hits, semantic search).
- Probe (the import, remove and set-quantity `matches` built from `c.model_dump(exclude={"card_faces"})`, add-card left intact; tree staged, reverted, `git diff --exit-code src/mcp_server/tools/` clean):
  `full suite (-m 'not integration'): 3945 collected, 12 failed, 0 errored, exit 1`, RED exactly `test_ambiguous_{import_line,remove_card,set_quantity}_matches_show_every_face[landing|smashing|giant|fire-ice]`.
- Real-data literals (integration-marked, so outside the harness): with the face order reversed in both `joined_face_values` and the test's own `_face_join`, `pytest tests/integration/mcp_server/test_card_summary_faces_real_data.py -m integration` failed (`AssertionError: Bonecrusher Giant // Stomp`); reverted, `git diff --exit-code` clean.
- Gate: `ruff check`, `ruff format --check`, `mypy src/`, `mypy src/ --platform win32` clean; `pytest -m "not integration"` 3943 passed, 2 skipped; the integration files touched (`test_card_summary_faces_real_data.py`, `test_find_similar_tool.py`, `test_semantic_search_tool.py`, `test_rag_eval.py`) 4 passed on the local `cards.db`. `scripts.build_plugin` rebuilt `plugin/`.

**Rejected**

- Face readers in `classifiers.py` / `mana_base.py` / `card_statistics.py` disagree with the new join — low: they serve different purposes (role text, cast-face pips); reconciling is a refactor.
- Skipping empty face values loses face alignment — false: the frozen matrix sets Legion's Landing to `{W}`, and the docstring and skills state the rule.
- `decode_card_faces` raises on malformed JSON (two lenses) — false: a JSON column written by the importer; 0 invalid or non-array rows in the real DB; same contract as the colours decoder.
- Plan AC IDs don't line up — low: the matrix sits in the frozen intent block.
- Validator's `getattr(..., None)` path can drift — false: every non-Mapping source is a `Card` with every field.
- Real-data copy misses un-checkpointed WAL commits — low: the same documented caveat as the other real-data tests; a checkpoint would write beside the real DB.
- Tests call tool helpers, not `server.py` wrappers — false: the wrappers pass the helper result through unchanged.
- Only four of five skills edited — false: the companion skill never mentions card text.
