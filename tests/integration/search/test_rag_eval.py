"""NFR9 RAG sanity eval: real quantized embedder + production hybrid path + top-K hit-rate guard.

The capstone quality guard for Epic 2 (Story 2.6). It builds a curated MTG card corpus with the
**real** quantized embedder (``bge-base-en-v1.5-onnx-q``) via the production
:func:`~src.search.index_builder.build_card_embeddings`, then runs a fixture of **natural-language**
queries (never a card's name or its ``compose_card_text`` output) through the production
:func:`~src.mcp_server.tools.semantic_search.semantic_search_cards` -> ``hybrid_search`` path, and
asserts the **aggregate top-K hit-rate** against a single tunable :data:`TARGET_HIT_RATE`, naming
every miss so a failure is actionable.

One more case runs a query with ``owned_only`` against a made-up collection (``_OWNED``) that holds
its expected card and asserts that card ranks first among the owned results: the collection is
smaller than ``DEFAULT_K``, so membership alone would pass with any ranking. It is not part of the
aggregate, so :data:`TARGET_HIT_RATE` is unchanged.

Backlog bug 15 added the rank cases (:data:`_RANK_CASES`): the cards that crowded Midnight Reaper
off the first page of "draws cards when creatures die" on the real database (:data:`_DISTRACTORS`,
with their real rules text), three non-game cards among them, and a multi-faced card whose rules
text lives only on its faces. Each case asserts its expected card ranks at or above a bar and names
the rank it reached; a sweep asserts no non-game card comes back from any query, nor as an
alternative from ``find_similar_cards``, and that a non-game seed is not in the index. None of them
is part of the aggregate either.

This generalizes the one-query precursor
``test_real_embedder_ranks_relevant_card_first`` into a multi-query, threshold-guarded recall eval.
It loads the ~210 MB model (cached in the central data dir, see ``src.paths``), so it is
``@pytest.mark.integration`` — **part of the active suite** under ``tests/`` (the ``-m "not
integration"`` filter merely scopes the fast offline subset, it does not exclude this from the
active suite). The pure hit-rate helpers are unit-tested offline below.
"""

import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy.dialects import sqlite
from sqlalchemy.schema import CreateTable

from src.data.models.collection import COLLECTION_TABLES
from src.mcp_server.tools.find_similar import find_similar_cards
from src.mcp_server.tools.semantic_search import semantic_search_cards
from src.search import ConnectionFactory, build_card_embeddings, get_embedder
from src.search.embedder import reset_embedder
from tests.fixtures.real_data import MODEL_CACHE_DIR

# --- The single tunable knob (AC3) ----------------------------------------------------------
# Calibrated in Task 0 against the real quantized model on this exact fixture: observed 12/12 = 1.0
# (10 of 12 expected cards rank #1; Sol Ring and Llanowar Elves rank #3 -- both comfortably inside
# top-5). The target sits a notch below the observed 1.0 so one quantization-borderline miss
# (11/12 = 0.917) stays green, while a genuine recall regression (>= 2 misses, <= 10/12 = 0.833)
# trips the assert. The lever for a real miss is the composite-text weighting -- tuned in a
# follow-up (spec section 6/169), not silently in this story.
# Bug 15 (bge-base-en-v1.5, face text, the query instruction) over the corpus with the distractors
# added: observed 12/12; the previous recipe (bge-small, no face text, no instruction, non-game
# cards left out) scored 11/12 on the same corpus.
TARGET_HIT_RATE = 0.9

#: Default top-K per case -- small, so "expected card appears in top-K" is a real signal over a
#: ~20-card corpus (with top-5 covering only a quarter of the pool).
DEFAULT_K = 5

# --- Task 1: curated corpus -----------------------------------------------------------------
# ~20 distinctive cards across clearly-separated archetypes, with real, well-known oracle text so
# the honest embedder ranks on genuine meaning. Deliberate near-duplicates (Shock vs Lightning
# Bolt, Negate vs Counterspell) and shared flyers (Air Elemental vs Serra Angel / Skyfire Dragon)
# force real discrimination rather than a trivially-separable pool.
# Each tuple: (card_id, name, type_line, mana_cost, oracle_text, colors, cmc, keywords).
_CORPUS: list[tuple[str, str, str, str, str, list[str], float, list[str]]] = [
    (
        "c01",
        "Lightning Bolt",
        "Instant",
        "{R}",
        "Lightning Bolt deals 3 damage to any target.",
        ["R"],
        1.0,
        [],
    ),
    ("c02", "Shock", "Instant", "{R}", "Shock deals 2 damage to any target.", ["R"], 1.0, []),
    ("c03", "Counterspell", "Instant", "{U}{U}", "Counter target spell.", ["U"], 2.0, []),
    ("c04", "Negate", "Instant", "{1}{U}", "Counter target noncreature spell.", ["U"], 2.0, []),
    ("c05", "Llanowar Elves", "Creature — Elf Druid", "{G}", "{T}: Add {G}.", ["G"], 1.0, []),
    (
        "c06",
        "Birds of Paradise",
        "Creature — Bird",
        "{G}",
        "Flying\n{T}: Add one mana of any color.",
        ["G"],
        1.0,
        ["Flying"],
    ),
    (
        "c07",
        "Wrath of God",
        "Sorcery",
        "{2}{W}{W}",
        "Destroy all creatures. They can't be regenerated.",
        ["W"],
        4.0,
        [],
    ),
    ("c08", "Murder", "Instant", "{1}{B}{B}", "Destroy target creature.", ["B"], 3.0, []),
    (
        "c09",
        "Serra Angel",
        "Creature — Angel",
        "{3}{W}{W}",
        "Flying, vigilance",
        ["W"],
        5.0,
        ["Flying", "Vigilance"],
    ),
    (
        "c10",
        "Skyfire Dragon",
        "Creature — Dragon",
        "{3}{R}{R}",
        "Flying\nWhenever Skyfire Dragon attacks, it deals 4 damage to any target.",
        ["R"],
        5.0,
        ["Flying"],
    ),
    (
        "c11",
        "Giant Growth",
        "Instant",
        "{G}",
        "Target creature gets +3/+3 until end of turn.",
        ["G"],
        1.0,
        [],
    ),
    ("c12", "Divination", "Sorcery", "{2}{U}", "Draw two cards.", ["U"], 3.0, []),
    ("c13", "Sol Ring", "Artifact", "{1}", "{T}: Add {C}{C}.", [], 1.0, []),
    ("c14", "Healing Salve", "Instant", "{W}", "You gain 3 life.", ["W"], 1.0, []),
    (
        "c15",
        "Mind Sculpt",
        "Sorcery",
        "{1}{U}",
        "Target player puts the top seven cards of their library into their graveyard.",
        ["U"],
        2.0,
        [],
    ),
    (
        "c16",
        "Muster the Troops",
        "Sorcery",
        "{1}{W}{W}",
        "Create three 1/1 white Soldier creature tokens.",
        ["W"],
        3.0,
        [],
    ),
    (
        "c17",
        "Raise Dead",
        "Sorcery",
        "{B}",
        "Return target creature card from your graveyard to your hand.",
        ["B"],
        1.0,
        [],
    ),
    (
        "c18",
        "Pacifism",
        "Enchantment — Aura",
        "{1}{W}",
        "Enchant creature\nEnchanted creature can't attack or block.",
        ["W"],
        2.0,
        [],
    ),
    (
        "c19",
        "Rampant Growth",
        "Sorcery",
        "{1}{G}",
        "Search your library for a basic land card and put it onto the battlefield tapped.",
        ["G"],
        2.0,
        [],
    ),
    ("c20", "Air Elemental", "Creature — Elemental", "{3}{U}{U}", "Flying", ["U"], 5.0, ["Flying"]),
]

#: Bug 15's distractors, with their real type lines and rules text from the card database
#: (2026-12-23): the cards that ranked above Midnight Reaper for "draws cards when creatures die",
#: the two that share its creature types or its name, three non-game cards (legal nowhere), and a
#: transforming card whose rules text lives only on its faces. Each tuple: (card_id, name,
#: type_line, mana_cost, oracle_text, colors, cmc, keywords, legal, card_faces).
_DISTRACTORS: list[
    tuple[str, str, str, str, str, list[str], float, list[str], bool, list[dict[str, str]] | None]
] = [
    (
        "d01",
        "Rofellos",
        "Vanguard",
        "",
        "Whenever a creature you control dies, draw a card.",
        [],
        0.0,
        [],
        False,
        None,
    ),
    ("d02", "Card Draw", "Card", "", "(Theme color: {U})", [], 0.0, [], False, None),
    (
        "d03",
        "Zombie Knight",
        "Token Creature — Zombie Knight",
        "",
        "Menace (This creature can't be blocked except by two or more creatures.)",
        ["B"],
        0.0,
        ["Menace"],
        False,
        None,
    ),
    (
        "d04",
        "Feral Prowler",
        "Creature — Cat",
        "{1}{G}",
        "When this creature dies, draw a card.",
        ["G"],
        2.0,
        [],
        True,
        None,
    ),
    (
        "d05",
        "Kingfisher",
        "Creature — Bird",
        "{3}{U}",
        "Flying\nWhen this creature dies, draw a card.",
        ["U"],
        4.0,
        ["Flying"],
        True,
        None,
    ),
    (
        "d06",
        "Runed Servitor",
        "Artifact Creature — Construct",
        "{2}",
        "When this creature dies, each player draws a card.",
        [],
        2.0,
        [],
        True,
        None,
    ),
    (
        "d07",
        "Funeral Rites",
        "Sorcery",
        "{2}{B}",
        "You draw two cards, lose 2 life, then mill two cards.",
        ["B"],
        3.0,
        ["Mill"],
        True,
        None,
    ),
    (
        "d08",
        "Risky Shortcut",
        "Sorcery",
        "{2}{B}",
        "Draw two cards. Each player loses 2 life.",
        ["B"],
        3.0,
        [],
        True,
        None,
    ),
    (
        "d09",
        "Body Count",
        "Instant",
        "{2}{B}",
        "Spectacle {B} (You may cast this spell for its spectacle cost rather than its mana cost "
        "if an opponent lost life this turn.)\nDraw a card for each creature that died under your "
        "control this turn.",
        ["B"],
        3.0,
        ["Spectacle"],
        True,
        None,
    ),
    (
        "d10",
        "Dark Prophecy",
        "Enchantment",
        "{B}{B}{B}",
        "Whenever a creature you control dies, you draw a card and you lose 1 life.",
        ["B"],
        3.0,
        [],
        True,
        None,
    ),
    (
        "d11",
        "Morbid Opportunist",
        "Creature — Human Rogue",
        "{2}{B}",
        "Whenever one or more other creatures die, draw a card. This ability triggers only once "
        "each turn.",
        ["B"],
        3.0,
        [],
        True,
        None,
    ),
    (
        "d12",
        "Midnight Reaper",
        "Creature — Zombie Knight",
        "{2}{B}",
        "Whenever a nontoken creature you control dies, this creature deals 1 damage to you and "
        "you draw a card.",
        ["B"],
        3.0,
        [],
        True,
        None,
    ),
    (
        "d13",
        "Corpse Knight",
        "Creature — Zombie Knight",
        "{W}{B}",
        "Whenever another creature you control enters, each opponent loses 1 life.",
        ["W", "B"],
        2.0,
        [],
        True,
        None,
    ),
    (
        "d14",
        "Cemetery Reaper",
        "Creature — Zombie",
        "{1}{B}{B}",
        "Other Zombie creatures you control get +1/+1.\n{2}{B}, {T}: Exile target creature card "
        "from a graveyard. Create a 2/2 black Zombie creature token.",
        ["B"],
        3.0,
        [],
        True,
        None,
    ),
    (
        "d15",
        "Search for Azcanta // Azcanta, the Sunken Ruin",
        "Legendary Enchantment // Legendary Land",
        "",
        "",
        [],
        2.0,
        ["Surveil", "Transform"],
        True,
        [
            {
                "name": "Search for Azcanta",
                "mana_cost": "{1}{U}",
                "type_line": "Legendary Enchantment",
                "oracle_text": "At the beginning of your upkeep, surveil 1. Then if you have seven "
                "or more cards in your graveyard, you may transform Search for Azcanta. (Look at "
                "the top card of your library. You may put that card into your graveyard.)",
            },
            {
                "name": "Azcanta, the Sunken Ruin",
                "mana_cost": "",
                "type_line": "Legendary Land",
                "oracle_text": "(Transforms from Search for Azcanta.)\n{T}: Add {U}.\n{2}{U}, {T}: "
                "Look at the top four cards of your library. You may reveal a noncreature, "
                "nonland card from among them and put it into your hand. Put the rest on the "
                "bottom of your library in any order.",
            },
        ],
    ),
]

#: The non-game cards among the distractors: no query and no seed may return them (BUG-05/06).
_NON_GAME = frozenset({"Rofellos", "Card Draw", "Zombie Knight"})

#: The largest ``limit`` the tools accept: more than the corpus holds, so a rank is read in full.
_WHOLE_CORPUS = 50

#: One rank case: ``(case_id, query, expected_card_name, filters, bar, observed)``. The case passes
#: while the expected card ranks at or above ``bar`` (1 = first); ``observed`` is the rank the fix
#: measured on 2026-12-23 (bge-base-en-v1.5, face text, the query instruction). The previous
#: recipe (bge-small-en-v1.5, no face text, no query instruction) ranked them 11 / 6 / 10 / 15 here
#: with non-game cards left out, and 13 / 6 / 12 / 17 with them in, as master indexed them. Steps
#: 1 to 3 are the bug's reproduction steps.
_RANK_CASES: list[tuple[str, str, str, dict[str, Any], int, int]] = [
    ("step-1", "draws cards when creatures die", "Midnight Reaper", {}, 7, 5),
    (
        "step-2-black-3-drops",
        "draws cards when creatures die",
        "Midnight Reaper",
        {"colors": ["B"], "mana_value_min": 3, "mana_value_max": 3},
        4,
        3,
    ),
    ("step-3", "Whenever a creature you control dies, draw a card", "Midnight Reaper", {}, 7, 5),
    (
        "back-face-only",
        "look at the top four cards of your library and take a noncreature, nonland card",
        "Search for Azcanta // Azcanta, the Sunken Ruin",
        {},
        5,
        1,
    ),
]

# --- Task 1: query fixture ------------------------------------------------------------------
# (natural_language_query, expected_card_name, k). Each query DESCRIBES an effect as a player would
# ask -- it never names the card and is never a card's compose_card_text output -- so the eval
# measures genuine meaning -> card retrieval. The expected card is the unambiguous best match within
# the corpus. Discriminating pairs: green-mana dork (Llanowar adds G) vs any-color dork (Birds);
# 3-damage burn (Bolt) amid 2-damage burn (Shock); "counter target spell" (Counterspell) vs Negate.
_QUERY_FIXTURE: list[tuple[str, str, int]] = [
    ("deal three damage to any target for one red mana", "Lightning Bolt", DEFAULT_K),
    ("counter target spell", "Counterspell", DEFAULT_K),
    ("a one-mana green creature that taps to add G", "Llanowar Elves", DEFAULT_K),
    ("destroy all creatures on the battlefield", "Wrath of God", DEFAULT_K),
    ("flying red dragon that deals damage when it attacks", "Skyfire Dragon", DEFAULT_K),
    ("destroy a single target creature", "Murder", DEFAULT_K),
    ("draw cards", "Divination", DEFAULT_K),
    ("tap a creature for mana of any color", "Birds of Paradise", DEFAULT_K),
    ("give a creature +3/+3 until end of turn", "Giant Growth", DEFAULT_K),
    ("cheap artifact that makes colorless mana", "Sol Ring", DEFAULT_K),
    ("a flying angel", "Serra Angel", DEFAULT_K),
    ("make a bunch of small creature tokens", "Muster the Troops", DEFAULT_K),
]

#: A made-up collection (INV-2): card name -> owned count. It holds the owned-only case's expected
#: card, Murder, and none of the cards that otherwise rank near it (Wrath of God, Pacifism).
_OWNED: dict[str, int] = {"Murder": 2, "Shock": 4, "Divination": 1, "Sol Ring": 1}

#: The owned-only case: a query whose expected card the collection holds.
_OWNED_QUERY = ("destroy a single target creature", "Murder")

#: The made-up collection's import time.
_IMPORTED_AT = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)

#: One evaluated case: ``(query, expected_card_name, ranked_top_k_names)``.
CaseResult = tuple[str, str, list[str]]


# --- Pure hit-rate logic (no model) -- shared by the eval and the offline unit guard (Task 3) -


def evaluate_hit_rate(case_results: list[CaseResult]) -> tuple[float, list[CaseResult]]:
    """Compute the aggregate top-K hit-rate and collect the misses.

    A pure function (no model, no DB) so the assert-and-name logic is unit-testable offline.

    Args:
        case_results: One ``(query, expected_card_name, ranked_top_k_names)`` per query.

    Returns:
        ``(hit_rate, misses)`` where ``hit_rate`` is hits / total (``0.0`` for an empty input) and
        ``misses`` is the subset whose expected card is absent from its top-K.
    """
    if not case_results:
        return 0.0, []
    misses = [case for case in case_results if case[1] not in case[2]]
    hit_rate = (len(case_results) - len(misses)) / len(case_results)
    return hit_rate, misses


def format_failure(hit_rate: float, misses: list[CaseResult]) -> str:
    """Build the actionable assertion message naming every miss and what ranked instead (AC3).

    Args:
        hit_rate: The observed aggregate hit-rate.
        misses: The cases whose expected card fell outside top-K.

    Returns:
        A multi-line message: the rate vs target, every missed query + its expected card + the
        names that ranked in its place, and the composite-text-weighting tuning lever.
    """
    lines = [
        f"RAG top-K hit-rate {hit_rate:.3f} < target {TARGET_HIT_RATE:.3f} "
        f"({len(misses)} miss(es)):"
    ]
    for query, expected, ranked in misses:
        ranked_str = ", ".join(ranked) if ranked else "(no hits)"
        lines.append(
            f"  - query={query!r}: expected {expected!r} NOT in top-K; ranked instead: {ranked_str}"
        )
    lines.append(
        "Lever (follow-up, not this story): tune the composite-text weighting "
        "(name + type_line + mana_cost + oracle_text + keywords)."
    )
    return "\n".join(lines)


def _seed_card(
    conn: sqlite3.Connection,
    card_id: str,
    *,
    name: str,
    type_line: str,
    mana_cost: str,
    oracle_text: str,
    colors: list[str],
    cmc: float,
    keywords: list[str],
    legal: bool = True,
    card_faces: list[dict[str, str]] | None = None,
) -> None:
    """Insert one corpus card into the raw-SQL ``cards`` table (the ``_make_factory`` shape).

    ``keywords``/``colors``/``legalities``/``games``/``card_faces`` are JSON-text columns; ``[]``
    (not ``None``) is used for "no keywords/colors" because the frozen builder's
    ``_coerce_json_list`` turns a JSON ``null`` into ``None`` -> ``TypeError`` (the Story 2.4
    fixture gotcha). Every game card is seeded standard-legal on paper+arena so a stray
    legality/games default never silently filters the corpus; a non-game card (``legal=False``)
    is legal nowhere, as on the real database.
    """
    conn.execute(
        "INSERT INTO cards (id, oracle_id, name, type_line, mana_cost, oracle_text, keywords, "
        "colors, cmc, rarity, set_code, legalities, games, card_faces) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            card_id,
            f"oracle-{card_id}",
            name,
            type_line,
            mana_cost,
            oracle_text,
            json.dumps(keywords),
            json.dumps(colors),
            cmc,
            "common",
            "TST",
            json.dumps({"standard": "legal" if legal else "not_legal"}),
            json.dumps(["paper", "arena"]),
            json.dumps(card_faces),
        ),
    )


@pytest.fixture(scope="module")
def rag_eval_index(tmp_path_factory):
    """Build the curated corpus once with the real quantized model (module scope -> one load).

    Uses ``tmp_path_factory`` (not the function-scoped ``tmp_path``) for module scope: ``reset`` the
    embedder singleton, open a hermetic ``tmp_path`` DB via the production ``ConnectionFactory``,
    create + seed the raw-SQL ``cards`` table, then populate ``card_vec`` with the production
    ``build_card_embeddings(conn, get_embedder())`` -- the exact build recipe production uses.
    Yields ``(connection_factory, embedder)``; teardown closes the connection and resets the
    singleton so no real model leaks into another test.
    """
    reset_embedder()
    db_path = tmp_path_factory.mktemp("rag_eval") / "rag.db"
    factory = ConnectionFactory(db_path=str(db_path))
    conn = factory.get_connection()
    conn.execute(
        "CREATE TABLE cards ("
        "id TEXT PRIMARY KEY, oracle_id TEXT NOT NULL, name TEXT NOT NULL, printed_name TEXT, "
        "type_line TEXT, "
        "mana_cost TEXT, oracle_text TEXT, keywords TEXT, colors TEXT, cmc REAL, "
        "rarity TEXT, set_code TEXT, legalities TEXT, games TEXT, card_faces TEXT)"
    )
    conn.commit()
    for card_id, name, type_line, mana_cost, oracle_text, colors, cmc, keywords in _CORPUS:
        _seed_card(
            conn,
            card_id,
            name=name,
            type_line=type_line,
            mana_cost=mana_cost,
            oracle_text=oracle_text,
            colors=colors,
            cmc=cmc,
            keywords=keywords,
        )
    for (
        card_id,
        name,
        type_line,
        mana_cost,
        oracle_text,
        colors,
        cmc,
        keywords,
        legal,
        faces,
    ) in _DISTRACTORS:
        _seed_card(
            conn,
            card_id,
            name=name,
            type_line=type_line,
            mana_cost=mana_cost,
            oracle_text=oracle_text,
            colors=colors,
            cmc=cmc,
            keywords=keywords,
            legal=legal,
            card_faces=faces,
        )
    conn.commit()

    # The collection tables as the production models declare them, holding the made-up collection.
    for table in COLLECTION_TABLES:
        conn.execute(str(CreateTable(table).compile(dialect=sqlite.dialect())))
    names_to_oracle = {name: f"oracle-{card_id}" for card_id, name, *_ in _CORPUS}
    conn.executemany(
        "INSERT INTO owned_cards (oracle_id, quantity) VALUES (?, ?)",
        [(names_to_oracle[name], count) for name, count in _OWNED.items()],
    )
    # Stored the way the async engine writes ``CollectionMetaModel.imported_at``: naive UTC text.
    to_db = sqlite.DATETIME().bind_processor(sqlite.dialect())
    assert to_db is not None
    stamp = to_db(_IMPORTED_AT.astimezone(UTC).replace(tzinfo=None))
    conn.execute(
        "INSERT INTO collection_meta (id, imported_at, cards, copies) VALUES (1, ?, ?, ?)",
        (stamp, len(_OWNED), sum(_OWNED.values())),
    )
    conn.commit()

    # Module scope sets up before the root ``isolated_data_dir`` fixture pins the model cache, so
    # pin it here too: the production singleton resolves its cache dir once, at construction.
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("FASTEMBED_CACHE_DIR", str(MODEL_CACHE_DIR))
        embedder = get_embedder()
    build_card_embeddings(conn, embedder)
    yield factory, embedder

    factory.close()
    reset_embedder()


@pytest.mark.integration
def test_rag_sanity_eval_top_k_hit_rate(rag_eval_index) -> None:
    """AC1-AC3: the real model's aggregate top-K hit-rate meets the calibrated target.

    Runs every fixture query through the production ``semantic_search_cards`` -> ``hybrid_search``
    path, checks whether each expected card appears among the top-K returned names, aggregates the
    hit-rate, and asserts it ``>= TARGET_HIT_RATE`` -- naming every miss (and what ranked instead)
    so a failure points straight at the composite-text-weighting lever.
    """
    factory, embedder = rag_eval_index
    conn = factory.get_connection()

    case_results: list[CaseResult] = []
    for query, expected, k in _QUERY_FIXTURE:
        result = semantic_search_cards(conn, embedder, query, limit=k)
        assert result.status == "ok", (
            f"query {query!r} returned status={result.status!r}: {result.message}"
        )
        ranked = [hit.card.name for hit in result.cards]
        case_results.append((query, expected, ranked))

    hit_rate, misses = evaluate_hit_rate(case_results)
    assert hit_rate >= TARGET_HIT_RATE, format_failure(hit_rate, misses)


@pytest.mark.integration
def test_known_query_ranks_expected_card_first(rag_eval_index) -> None:
    """Tripwire independent of the aggregate: 'counter target spell' ranks Counterspell first.

    The most unambiguous case in the corpus (exact oracle match, large margin over Negate), as a
    fast nearest-first regression signal that does not depend on the aggregate threshold.
    """
    factory, embedder = rag_eval_index
    conn = factory.get_connection()

    result = semantic_search_cards(conn, embedder, "counter target spell", limit=DEFAULT_K)
    assert result.status == "ok"
    assert result.cards, "Expected at least one result for 'counter target spell'"
    assert result.cards[0].card.name == "Counterspell"


@pytest.mark.integration
def test_owned_only_query_finds_the_owned_expected_card(rag_eval_index) -> None:
    """With a made-up collection holding the expected card, an owned-only query ranks it first.

    The collection is smaller than ``DEFAULT_K``, so every owned card comes back; the first place is
    what proves the real model's ranking survives the filter. Every hit is an owned card carrying
    its count, and the answer is dated by the collection's import time.
    """
    factory, embedder = rag_eval_index
    conn = factory.get_connection()
    query, expected = _OWNED_QUERY

    result = semantic_search_cards(conn, embedder, query, limit=DEFAULT_K, owned_only=True)

    assert result.status == "ok", result.message
    ranked = [hit.card.name for hit in result.cards]
    assert ranked[:1] == [expected], f"{expected!r} not first among the owned results: {ranked}"
    assert set(ranked) <= set(_OWNED)
    assert all(hit.owned_count == _OWNED[hit.card.name] for hit in result.cards)
    assert result.collection_imported_at == _IMPORTED_AT


@pytest.mark.integration
@pytest.mark.parametrize(
    ("query", "expected", "filters", "bar", "observed"),
    [case[1:] for case in _RANK_CASES],
    ids=[case[0] for case in _RANK_CASES],
)
def test_close_match_ranks_at_or_above_its_bar(
    rag_eval_index, query: str, expected: str, filters: dict[str, Any], bar: int, observed: int
) -> None:
    """BUG-02..04, BUG-08, BUG-09: the close match ranks at or above its bar.

    Reads the whole ranking (the corpus is smaller than the largest ``limit``), so a failure names
    the rank the card fell to and the cards above it.
    """
    factory, embedder = rag_eval_index
    conn = factory.get_connection()

    result = semantic_search_cards(conn, embedder, query, limit=_WHOLE_CORPUS, **filters)

    assert result.status == "ok", result.message
    ranked = [hit.card.name for hit in result.cards]
    rank = ranked.index(expected) + 1 if expected in ranked else None
    assert rank is not None and rank <= bar, (
        f"{expected!r} ranked {rank} for {query!r} {filters}; the bar is {bar} and the fix "
        f"measured {observed}. Ranked above it: {ranked[: (rank or len(ranked) + 1) - 1]}"
    )


@pytest.mark.integration
def test_no_query_and_no_seed_returns_a_non_game_card(rag_eval_index) -> None:
    """BUG-05/06: no non-game card comes back from any query, nor as an alternative, and a
    non-game seed is not in the index (the seed-echoing ``not_found``)."""
    factory, embedder = rag_eval_index
    conn = factory.get_connection()
    queries = [
        *((query, {}) for query, _expected, _k in _QUERY_FIXTURE),
        *((query, filters) for _id, query, _expected, filters, _bar, _obs in _RANK_CASES),
    ]

    leaked: list[tuple[str, list[str]]] = []
    for query, filters in queries:
        result = semantic_search_cards(conn, embedder, query, limit=_WHOLE_CORPUS, **filters)
        assert result.status == "ok", result.message
        names = [hit.card.name for hit in result.cards if hit.card.name in _NON_GAME]
        if names:
            leaked.append((query, names))
    similar = find_similar_cards(conn, card_name="Midnight Reaper", limit=_WHOLE_CORPUS)
    assert similar.status == "ok", similar.message
    similar_leaked = [hit.card.name for hit in similar.cards if hit.card.name in _NON_GAME]

    assert leaked == [], f"non-game cards returned: {leaked}"
    assert similar_leaked == [], f"non-game alternatives to Midnight Reaper: {similar_leaked}"

    token_seed = find_similar_cards(conn, card_name="Zombie Knight")
    assert token_seed.status == "not_found", token_seed.message
    assert token_seed.seed is not None
    assert token_seed.seed.name == "Zombie Knight"


# --- Task 3: offline pure-logic guard (no model -> runs in the `-m "not integration"` subset) -


def test_evaluate_hit_rate_and_failure_message() -> None:
    """The harness computes the hit-rate and names misses correctly -- proven without the model.

    Guards the assert-and-name logic deterministically: an all-hit set scores 1.0 with no misses,
    while a below-target set yields the right rate and a message naming each missed query, its
    expected card, and what ranked in its place.
    """
    all_hit: list[CaseResult] = [
        ("burn", "Lightning Bolt", ["Lightning Bolt", "Shock"]),
        ("counter", "Counterspell", ["Negate", "Counterspell"]),
    ]
    rate, misses = evaluate_hit_rate(all_hit)
    assert rate == 1.0
    assert misses == []

    below_target: list[CaseResult] = [
        ("burn", "Lightning Bolt", ["Lightning Bolt", "Shock"]),
        ("counter", "Counterspell", ["Murder", "Negate"]),  # miss
        ("ramp", "Sol Ring", []),  # miss (no hits at all)
    ]
    rate, misses = evaluate_hit_rate(below_target)
    assert rate == pytest.approx(1 / 3)
    assert len(misses) == 2

    message = format_failure(rate, misses)
    assert "Counterspell" in message  # the expected card of a miss is named
    assert "Murder, Negate" in message  # what ranked instead is shown
    assert "(no hits)" in message  # the empty top-K case is reported, not silently dropped
    assert "composite-text weighting" in message  # points at the AC3 tuning lever
