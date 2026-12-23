"""Owned counts and the owned-only filter on the three searches, through a real MCP session.

``search_cards``, ``semantic_search_cards`` and ``find_similar_cards`` take ``include_owned`` and
``owned_only``. Most cases call the tools through the in-process MCP client over ``seeded_vec_db``
(four made-up cards with a fake-embedder index); the window cases drive the two sync helpers over
``RankedEmbedder`` cards, as ``test_filtered_semantic_fill.py`` does, because they need thousands of
cards in a strict nearest-first order.

Every collection here is made up (INV-2): it is stored through ``CollectionRepository`` at a fixed
import time, or imported from a CSV the test writes under ``tmp_path``.
"""

import json
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.data.models.card import CardModel
from src.data.repositories.collection import (
    CollectionRepository,
    collection_state_on_connection,
    owned_counts_on_connection,
)
from src.mcp_server.server import build_server
from src.mcp_server.tools.find_similar import find_similar_cards
from src.mcp_server.tools.messages import owned_note, semantic_cap_note
from src.mcp_server.tools.semantic_search import semantic_search_cards
from src.search import ConnectionFactory, build_card_embeddings
from tests.fixtures.embedder import FakeEmbedder, RankedEmbedder, seed_ranked_cards
from tests.integration.conftest import SeededVecDB

#: The made-up collection's import time.
_IMPORTED_AT = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)

#: Two of ``seeded_vec_db``'s four cards are owned; Backstreet Goblin and Verdant Elf are not.
_OWNED = {"oracle-inferno-dragon": 2, "oracle-mind-dissolve": 1}
_COUNT_BY_NAME = {"Inferno Dragon": 2, "Mind Dissolve": 1, "Backstreet Goblin": 0, "Verdant Elf": 0}

# The keys each answer carried before this story (INV-3).
_SEARCH_KEYS = {"status", "cards", "total_count", "page", "page_size", "total_pages", "message"}
_SUMMARY_KEYS = {
    "id",
    "name",
    "mana_cost",
    "cmc",
    "type_line",
    "oracle_text",
    "colors",
    "rarity",
    "set_code",
}
_SEMANTIC_KEYS = {"status", "cards", "total_count", "query", "message"}
_HIT_KEYS = {"card", "distance"}
_SIMILAR_KEYS = {"status", "cards", "total_count", "seed", "matches", "message"}

_SEARCH_TOOLS = ("search_cards", "semantic_search_cards", "find_similar_cards")


async def _store_collection(
    session_factory: async_sessionmaker[AsyncSession], counts: Mapping[str, int] = _OWNED
) -> None:
    async with session_factory() as session:
        await CollectionRepository(session).replace_collection(counts, _IMPORTED_AT)


async def _call(
    session_factory: async_sessionmaker[AsyncSession],
    connection_factory: ConnectionFactory,
    embedder: Any,
    tool: str,
    args: dict[str, Any],
) -> dict[str, Any]:
    server = build_server(
        session_factory=session_factory, connection_factory=connection_factory, embedder=embedder
    )
    async with create_connected_server_and_client_session(server) as client:
        result = await client.call_tool(tool, args)
    assert result.isError is False, result.content
    assert result.structuredContent is not None
    return result.structuredContent


async def _vec_call(vec: SeededVecDB, tool: str, **args: Any) -> dict[str, Any]:
    return await _call(vec.session_factory, vec.connection_factory, vec.embedder, tool, args)


def _base_args(vec: SeededVecDB, tool: str) -> dict[str, Any]:
    """Arguments that make each search return all four cards (find-similar: the other three)."""
    if tool == "semantic_search_cards":
        return {"query": vec.query_text("Inferno Dragon")}
    if tool == "find_similar_cards":
        return {"card_name": "Verdant Elf"}
    return {}


def _entries(tool: str, answer: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Each ``cards`` entry as (card name, the dict that carries ``owned_count``).

    ``search_cards`` puts the count on the card; the semantic tools beside the hit's ``distance``.
    """
    if tool == "search_cards":
        return [(card["name"], card) for card in answer["cards"]]
    return [(hit["card"]["name"], hit) for hit in answer["cards"]]


def _imported_at(answer: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(answer["collection_imported_at"])


# --- counts on every entry, dated once --------------------------------------------------------


@pytest.mark.parametrize("tool", _SEARCH_TOOLS)
async def test_include_owned_counts_every_entry_and_dates_the_answer(
    seeded_vec_db: SeededVecDB, tool: str
) -> None:
    await _store_collection(seeded_vec_db.session_factory)

    answer = await _vec_call(
        seeded_vec_db, tool, **_base_args(seeded_vec_db, tool), include_owned=True
    )

    assert answer["status"] == "ok", answer["message"]
    entries = _entries(tool, answer)
    names = {name for name, _ in entries}
    assert {"Mind Dissolve", "Backstreet Goblin"} <= names  # owned and unowned mixed
    for name, entry in entries:
        assert entry["owned_count"] == _COUNT_BY_NAME[name], name
    assert _imported_at(answer) == _IMPORTED_AT
    # Once, on the answer: never repeated inside a card or hit.
    assert all("collection_imported_at" not in json.dumps(entry) for _, entry in entries)
    assert answer["message"].endswith(owned_note(_IMPORTED_AT, False))


async def test_find_similar_counts_an_owned_seed(seeded_vec_db: SeededVecDB) -> None:
    await _store_collection(seeded_vec_db.session_factory)

    answer = await _vec_call(
        seeded_vec_db, "find_similar_cards", card_name="Inferno Dragon", include_owned=True
    )

    assert answer["status"] == "ok"
    assert answer["seed"]["name"] == "Inferno Dragon"
    assert answer["seed"]["owned_count"] == 2
    assert _imported_at(answer) == _IMPORTED_AT


@pytest.mark.parametrize("option", ["include_owned", "owned_only"])
async def test_ambiguous_seed_candidates_carry_no_count(
    seeded_vec_db: SeededVecDB, option: str
) -> None:
    await _store_collection(seeded_vec_db.session_factory)

    # "in": Inferno Dragon, Mind Dissolve, Backstreet Goblin.
    answer = await _vec_call(seeded_vec_db, "find_similar_cards", card_name="in", **{option: True})

    assert answer["status"] == "ambiguous"
    assert len(answer["matches"]) == 3
    assert all(set(match) == _SUMMARY_KEYS for match in answer["matches"])
    assert answer["seed"] is None
    assert set(answer) == _SIMILAR_KEYS


# --- owned only ----------------------------------------------------------------------------------


@pytest.mark.parametrize("tool", _SEARCH_TOOLS)
async def test_owned_only_returns_owned_cards_with_counts(
    seeded_vec_db: SeededVecDB, tool: str
) -> None:
    await _store_collection(seeded_vec_db.session_factory)

    answer = await _vec_call(
        seeded_vec_db, tool, **_base_args(seeded_vec_db, tool), owned_only=True
    )

    assert answer["status"] == "ok", answer["message"]
    counts = {name: entry["owned_count"] for name, entry in _entries(tool, answer)}
    assert counts == {"Inferno Dragon": 2, "Mind Dissolve": 1}
    assert _imported_at(answer) == _IMPORTED_AT
    assert answer["message"].endswith(owned_note(_IMPORTED_AT, True))


async def test_owned_only_search_cards_totals_count_owned_cards_only(
    seeded_vec_db: SeededVecDB,
) -> None:
    await _store_collection(seeded_vec_db.session_factory)

    first = await _vec_call(seeded_vec_db, "search_cards", owned_only=True, page_size=1)
    second = await _vec_call(seeded_vec_db, "search_cards", owned_only=True, page_size=1, page=2)

    assert (first["total_count"], first["total_pages"]) == (2, 2)
    assert [card["name"] for card in first["cards"]] == ["Mind Dissolve"]  # cmc order
    assert "page=2" in first["message"]
    assert [card["name"] for card in second["cards"]] == ["Inferno Dragon"]
    assert (second["total_count"], second["total_pages"]) == (2, 2)


async def test_owned_only_find_similar_with_an_unowned_seed_returns_owned_alternatives(
    seeded_vec_db: SeededVecDB,
) -> None:
    await _store_collection(seeded_vec_db.session_factory)

    answer = await _vec_call(
        seeded_vec_db, "find_similar_cards", card_name="Verdant Elf", owned_only=True
    )

    assert answer["status"] == "ok"
    assert answer["seed"]["name"] == "Verdant Elf"
    assert answer["seed"]["owned_count"] == 0
    assert {hit["card"]["name"] for hit in answer["cards"]} == {"Inferno Dragon", "Mind Dissolve"}


@pytest.mark.parametrize("tool", _SEARCH_TOOLS)
async def test_owned_only_with_no_owned_match_is_empty_and_says_the_filter_was_on(
    seeded_vec_db: SeededVecDB, tool: str
) -> None:
    await _store_collection(seeded_vec_db.session_factory)
    args = _base_args(seeded_vec_db, tool)
    if tool == "find_similar_cards":
        args = {"card_name": "Inferno Dragon"}

    # Green holds only Verdant Elf, which is not owned.
    answer = await _vec_call(seeded_vec_db, tool, **args, colors=["G"], owned_only=True)

    assert answer["status"] == "empty"
    assert answer["cards"] == []
    assert "The owned-only filter was on" in answer["message"]
    assert "Drop `owned_only` to search every card." in answer["message"]
    assert _imported_at(answer) == _IMPORTED_AT
    if tool == "find_similar_cards":
        assert answer["seed"]["owned_count"] == 2


async def test_verify_scenario_imported_file_then_owned_only_semantic_search(
    seeded_vec_db: SeededVecDB, tmp_path: Path
) -> None:
    """The story's Verify line, with the collection imported through ``import_collection``."""
    csv = tmp_path / "made-up.csv"
    csv.write_text("Count,Name\n3,Inferno Dragon\n1,Mind Dissolve\n", encoding="utf-8")
    imported = await _vec_call(seeded_vec_db, "import_collection", path=str(csv))
    assert imported["status"] == "ok"

    answer = await _vec_call(
        seeded_vec_db,
        "semantic_search_cards",
        query=seeded_vec_db.query_text("Inferno Dragon"),
        owned_only=True,
    )

    assert answer["status"] == "ok"
    assert answer["cards"][0]["card"]["name"] == "Inferno Dragon"
    counts = {hit["card"]["name"]: hit["owned_count"] for hit in answer["cards"]}
    assert counts == {"Inferno Dragon": 3, "Mind Dissolve": 1}
    assert answer["collection_imported_at"] == imported["imported_at"]


# --- nothing imported, and the status order ------------------------------------------------------


@pytest.mark.parametrize("option", ["include_owned", "owned_only"])
@pytest.mark.parametrize("tool", _SEARCH_TOOLS)
async def test_nothing_imported_answers_collection_not_imported(
    seeded_vec_db: SeededVecDB, tool: str, option: str
) -> None:
    answer = await _vec_call(
        seeded_vec_db, tool, **_base_args(seeded_vec_db, tool), **{option: True}
    )

    assert answer["status"] == "collection_not_imported"
    assert answer["cards"] == []
    assert "`import_collection`" in answer["message"]
    assert "collection_imported_at" not in answer
    if tool == "find_similar_cards":
        assert answer["seed"] is None
        assert answer["matches"] == []


@pytest.mark.parametrize("option", ["include_owned", "owned_only"])
@pytest.mark.parametrize(
    "card_name", ["in", "No Such Card Anywhere"], ids=["ambiguous-name", "unknown-name"]
)
async def test_nothing_imported_find_similar_answers_before_resolving_the_seed(
    seeded_vec_db: SeededVecDB, card_name: str, option: str
) -> None:
    # The collection check runs before the seed resolves, so a name that would answer
    # ``ambiguous`` or ``not_found`` still answers ``collection_not_imported``.
    answer = await _vec_call(
        seeded_vec_db, "find_similar_cards", card_name=card_name, **{option: True}
    )

    assert answer["status"] == "collection_not_imported"
    assert answer["seed"] is None
    assert answer["matches"] == []
    assert answer["cards"] == []


@pytest.mark.parametrize("option", ["include_owned", "owned_only"])
async def test_find_similar_with_an_unindexed_seed_counts_the_seed_and_dates_the_answer(
    seeded_vec_db: SeededVecDB, option: str
) -> None:
    # A card added after the index build: it resolves on ``cards`` but has no ``card_vec`` row.
    async with seeded_vec_db.session_factory() as session:
        session.add(
            CardModel(
                id="vec-ghost",
                name="Ghost Wanderer",
                printed_name=None,
                oracle_id="oracle-ghost",
                mana_cost="{1}{W}",
                cmc=2.0,
                type_line="Creature — Spirit",
                oracle_text="Flying.",
                rarity="common",
                set_code="TST",
                set_name="Test Set",
                collector_number="99",
                colors=["W"],
                color_identity=["W"],
            )
        )
        await session.commit()
    await _store_collection(seeded_vec_db.session_factory, {**_OWNED, "oracle-ghost": 3})

    answer = await _vec_call(
        seeded_vec_db, "find_similar_cards", card_name="Ghost Wanderer", **{option: True}
    )

    assert answer["status"] == "not_found"
    assert answer["cards"] == []
    assert answer["seed"]["name"] == "Ghost Wanderer"
    assert answer["seed"]["owned_count"] == 3
    assert _imported_at(answer) == _IMPORTED_AT
    # Nothing was searched, so the note only dates the seed's count, even under owned_only.
    assert answer["message"].endswith(owned_note(_IMPORTED_AT, False))


@pytest.mark.parametrize("tool", _SEARCH_TOOLS)
async def test_a_database_without_the_collection_tables_reads_as_nothing_imported(
    seeded_vec_db: SeededVecDB, tool: str
) -> None:
    conn = seeded_vec_db.connection_factory.get_connection()
    conn.execute("DROP TABLE owned_cards")
    conn.execute("DROP TABLE collection_meta")
    conn.commit()

    answer = await _vec_call(
        seeded_vec_db, tool, **_base_args(seeded_vec_db, tool), owned_only=True
    )

    assert answer["status"] == "collection_not_imported"


@pytest.mark.parametrize("tool", _SEARCH_TOOLS)
async def test_an_invalid_filter_comes_before_collection_not_imported(
    seeded_vec_db: SeededVecDB, tool: str
) -> None:
    answer = await _vec_call(
        seeded_vec_db, tool, **_base_args(seeded_vec_db, tool), colors=["X"], owned_only=True
    )

    assert answer["status"] == "invalid"


@pytest.fixture
def card_db_connections(card_db_path: Path) -> Iterator[ConnectionFactory]:
    """A sync connection factory on the file ``empty_card_db`` / ``seeded_card_db`` builds."""
    factory = ConnectionFactory(db_path=str(card_db_path))
    try:
        yield factory
    finally:
        factory.close()


@pytest.mark.parametrize("tool", _SEARCH_TOOLS)
async def test_an_empty_card_database_comes_before_collection_not_imported(
    empty_card_db: async_sessionmaker[AsyncSession],
    card_db_connections: ConnectionFactory,
    tool: str,
) -> None:
    args: dict[str, Any] = {"owned_only": True}
    if tool == "semantic_search_cards":
        args["query"] = "anything"
    if tool == "find_similar_cards":
        args["card_name"] = "anything"

    answer = await _call(empty_card_db, card_db_connections, FakeEmbedder(), tool, args)

    assert answer["status"] == "database_not_initialized"


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("semantic_search_cards", {"query": "anything"}),
        ("find_similar_cards", {"card_name": "Lightning Bolt"}),
    ],
)
async def test_an_unbuilt_index_comes_before_collection_not_imported(
    seeded_card_db: async_sessionmaker[AsyncSession],
    card_db_connections: ConnectionFactory,
    tool: str,
    args: dict[str, Any],
) -> None:
    answer = await _call(
        seeded_card_db, card_db_connections, FakeEmbedder(), tool, {**args, "include_owned": True}
    )

    assert answer["status"] == "index_unavailable"


# --- not asked, nothing changed (INV-3) ----------------------------------------------------------


@pytest.mark.parametrize("asked", [{}, {"include_owned": False, "owned_only": False}])
@pytest.mark.parametrize("imported", [False, True])
async def test_a_search_that_does_not_ask_answers_with_the_keys_it_always_had(
    seeded_vec_db: SeededVecDB, imported: bool, asked: dict[str, bool]
) -> None:
    if imported:
        await _store_collection(seeded_vec_db.session_factory)

    search = await _vec_call(seeded_vec_db, "search_cards", **asked)
    semantic = await _vec_call(
        seeded_vec_db,
        "semantic_search_cards",
        **_base_args(seeded_vec_db, "semantic_search_cards"),
        **asked,
    )
    similar = await _vec_call(seeded_vec_db, "find_similar_cards", card_name="Verdant Elf", **asked)

    assert set(search) == _SEARCH_KEYS
    assert search["cards"] and all(set(card) == _SUMMARY_KEYS for card in search["cards"])
    assert set(semantic) == _SEMANTIC_KEYS
    assert semantic["cards"] and all(set(hit) == _HIT_KEYS for hit in semantic["cards"])
    assert all(set(hit["card"]) == _SUMMARY_KEYS for hit in semantic["cards"])
    assert set(similar) == _SIMILAR_KEYS
    assert set(similar["seed"]) == _SUMMARY_KEYS
    assert similar["cards"] and all(set(hit) == _HIT_KEYS for hit in similar["cards"])
    for answer in (search, semantic, similar):
        assert "collection" not in answer["message"]


# --- the owned-only filter inside the widening window (sync helpers) ----------------------------

#: The seed sits on the query vector (rank 0) and is never owned.
_SEED = "seed"


async def _ranked_index(
    session_factory: async_sessionmaker[AsyncSession],
    factory: ConnectionFactory,
    *,
    last_rank: int,
    owned: list[int],
) -> RankedEmbedder:
    """Seed ranks 1..``last_rank`` (owned at the ``owned`` ranks) plus the seed; index; import."""
    conn = factory.get_connection()
    ranks = {_SEED: 0}
    for rank in range(1, last_rank + 1):
        ranks[f"{'own' if rank in owned else 'not'}-{rank:04d}"] = rank
    embedder = seed_ranked_cards(conn, ranks)
    build_card_embeddings(conn, embedder)
    await _store_collection(
        session_factory, {f"oracle-own-{rank:04d}": rank % 4 + 1 for rank in owned}
    )
    return embedder


async def test_owned_matches_past_the_first_window_are_returned(
    empty_card_db: async_sessionmaker[AsyncSession], card_db_connections: ConnectionFactory
) -> None:
    """300 nearer unowned cards: both tools still return all ten owned ones, and no cap note."""
    owned = list(range(301, 311))
    embedder = await _ranked_index(empty_card_db, card_db_connections, last_rank=310, owned=owned)
    conn = card_db_connections.get_connection()
    expected = [f"own-{rank:04d}" for rank in owned]

    search = semantic_search_cards(conn, embedder, "query", owned_only=True, limit=10)
    similar = find_similar_cards(conn, card_id=_SEED, owned_only=True, limit=10)

    for answer in (search, similar):
        assert answer.status == "ok"
        assert [hit.card.id for hit in answer.cards] == expected
        assert [hit.owned_count for hit in answer.cards] == [rank % 4 + 1 for rank in owned]
        assert answer.collection_imported_at == _IMPORTED_AT
        assert "search_cards" not in answer.message
    assert similar.seed is not None and similar.seed.owned_count == 0


async def test_owned_only_short_at_the_cap_says_so_after_the_owned_note(
    empty_card_db: async_sessionmaker[AsyncSession], card_db_connections: ConnectionFactory
) -> None:
    """Three owned cards inside the nearest 4,096, the rest past it: ``ok`` plus the cap note."""
    owned = [1000, 2000, 3000, *range(4101, 4111)]
    embedder = await _ranked_index(empty_card_db, card_db_connections, last_rank=4110, owned=owned)
    conn = card_db_connections.get_connection()

    search = semantic_search_cards(conn, embedder, "query", owned_only=True, limit=10)
    similar = find_similar_cards(conn, card_id=_SEED, owned_only=True, limit=10)

    for answer in (search, similar):
        assert answer.status == "ok"
        assert [hit.card.id for hit in answer.cards] == ["own-1000", "own-2000", "own-3000"]
        assert answer.message.endswith(owned_note(_IMPORTED_AT, True) + semantic_cap_note(3))


# --- the sync reads agree with the async ones -----------------------------------------------------


async def test_sync_collection_reads_match_the_repository(seeded_vec_db: SeededVecDB) -> None:
    conn = seeded_vec_db.connection_factory.get_connection()
    assert collection_state_on_connection(conn) is None

    await _store_collection(seeded_vec_db.session_factory)
    ids = ["oracle-mind-dissolve", "oracle-verdant-elf", "oracle-mind-dissolve"]
    async with seeded_vec_db.session_factory() as session:
        repository = CollectionRepository(session)
        state = await repository.get_collection_state()
        counts = await repository.get_owned_counts(ids)
        assert await repository.get_owned_counts([]) == {}

    assert collection_state_on_connection(conn) == state
    assert state is not None and state.imported_at == _IMPORTED_AT
    assert owned_counts_on_connection(conn, ids) == counts
    assert counts == {"oracle-mind-dissolve": 1, "oracle-verdant-elf": 0}
    assert owned_counts_on_connection(conn, []) == {}
