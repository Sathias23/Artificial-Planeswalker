"""Helper-level tests for ``semantic_search_cards`` (``src/mcp_server/tools/semantic_search.py``).

Drive the sync helper directly — ``semantic_search_cards(conn, fake_embedder, query, …)`` — against
a ``tmp_path`` ``card_vec`` populated through the **real** sqlite-vec extension but a **fake one-hot
embedder** (no model download), so the fast path is offline. The fake maps each distinct composite
text to a distinct one-hot vector, so querying with a card's exact composed text ranks that card at
distance 0 — the offline analogue of semantic similarity. Covers the ok / empty / invalid contract,
filter composition, the lightweight ``CardSummary`` projection, and the per-hit distance.
One ``@pytest.mark.integration`` test drives the **real** embedder for honest semantic ranking.
"""

import json
import math
import sqlite3

import pytest
import sqlite_vec

from src.mcp_server.tools.build_search_index import build_search_index
from src.mcp_server.tools.semantic_search import SemanticSearchResult, semantic_search_cards
from src.search import (
    ConnectionFactory,
    build_card_embeddings,
    compose_card_text,
    create_card_vec_table,
    get_embedder,
)
from src.search.embedder import reset_embedder
from src.search.schema import mark_index_build_incomplete
from tests.fixtures.embedder import FakeEmbedder


def _make_factory(tmp_path) -> ConnectionFactory:
    factory = ConnectionFactory(db_path=str(tmp_path / "cards.db"))
    conn = factory.get_connection()
    conn.execute(
        "CREATE TABLE cards ("
        "id TEXT PRIMARY KEY, oracle_id TEXT NOT NULL, name TEXT NOT NULL, type_line TEXT, "
        "mana_cost TEXT, oracle_text TEXT, keywords TEXT, colors TEXT, cmc REAL, "
        "rarity TEXT, set_code TEXT, legalities TEXT, games TEXT, card_faces TEXT)"
    )
    conn.commit()
    return factory


def _seed_card(
    conn: sqlite3.Connection,
    card_id: str,
    *,
    name: str,
    oracle_id: str | None = None,
    type_line: str = "Creature — Test",
    mana_cost: str = "{1}",
    oracle_text: str = "Does a thing.",
    keywords: list[str] | None = None,
    colors: list[str] | None = None,
    cmc: float = 1.0,
    rarity: str = "common",
    set_code: str = "TST",
    legalities: dict[str, str] | None = None,
    games: list[str] | None = None,
) -> None:
    conn.execute(
        "INSERT INTO cards (id, oracle_id, name, type_line, mana_cost, oracle_text, keywords, "
        "colors, cmc, rarity, set_code, legalities, games) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            card_id,
            oracle_id if oracle_id is not None else f"oracle-{card_id}",
            name,
            type_line,
            mana_cost,
            oracle_text,
            json.dumps(keywords) if keywords is not None else None,
            json.dumps(colors) if colors is not None else None,
            cmc,
            rarity,
            set_code,
            json.dumps(legalities) if legalities is not None else None,
            json.dumps(games) if games is not None else None,
        ),
    )
    conn.commit()


def _query_text(
    name: str,
    *,
    type_line: str = "Creature — Test",
    mana_cost: str = "{1}",
    oracle_text: str = "Does a thing.",
    keywords: list[str] | None = None,
) -> str:
    """The composed text a seeded card embeds to — pass as the query to rank that card first."""
    return compose_card_text(name, type_line, mana_cost, oracle_text, keywords or [])


# --- status="ok": ranked hits, distance carried, lightweight projection ---------------------


def test_ok_returns_ranked_hits_with_distance(tmp_path) -> None:
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    _seed_card(conn, "id-r", name="Red Card", oracle_text="Burn.", colors=["R"], cmc=3.0)
    _seed_card(conn, "id-u", name="Blue Card", oracle_text="Draw.", colors=["U"], cmc=2.0)
    build_card_embeddings(conn, fake)

    result = semantic_search_cards(
        conn, fake, _query_text("Red Card", oracle_text="Burn."), limit=5
    )

    assert isinstance(result, SemanticSearchResult)
    assert result.status == "ok"
    assert result.total_count == len(result.cards)
    assert result.cards[0].card.name == "Red Card"
    assert result.cards[0].distance == pytest.approx(0.0, abs=1e-6)
    # Lightweight CardSummary projection: heavy detail fields are not present.
    dumped = result.cards[0].card.model_dump()
    assert "legalities" not in dumped
    assert "image_uris" not in dumped
    assert "card_faces" not in dumped
    factory.close()


def test_ok_filters_compose_color_mana_format_games(tmp_path) -> None:
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    # A standard-legal arena red 3-drop, and an off-filter blue card.
    _seed_card(
        conn,
        "id-r",
        name="Red Card",
        oracle_text="Burn.",
        colors=["R"],
        cmc=3.0,
        legalities={"standard": "legal"},
        games=["arena", "paper"],
    )
    _seed_card(
        conn,
        "id-u",
        name="Blue Card",
        oracle_text="Draw.",
        colors=["U"],
        cmc=2.0,
        legalities={"standard": "legal"},
        games=["arena"],
    )
    build_card_embeddings(conn, fake)

    # Query nearest the blue card, but the composed hybrid filter narrows to the red 3-drop.
    result = semantic_search_cards(
        conn,
        fake,
        _query_text("Blue Card", oracle_text="Draw."),
        colors=["R"],
        mana_value_min=3,
        mana_value_max=4,
        format="standard",
        games=["arena"],
    )
    assert result.status == "ok"
    assert {hit.card.name for hit in result.cards} == {"Red Card"}
    factory.close()


def test_limit_is_forwarded_to_the_search(tmp_path) -> None:
    """Four cards survive every filter; ``limit=2`` returns two of them, not all four."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    for i in range(4):
        _seed_card(conn, f"id-{i}", name=f"Card {i}", oracle_text=f"Text {i}.")
    build_card_embeddings(conn, fake)

    result = semantic_search_cards(
        conn, fake, _query_text("Card 0", oracle_text="Text 0."), limit=2
    )

    assert result.status == "ok"
    assert result.total_count == 2
    assert len(result.cards) == 2
    factory.close()


def test_color_mode_is_forwarded_to_the_search(tmp_path) -> None:
    """``all`` with W+U drops the mono-white card that ``any`` keeps."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    _seed_card(conn, "id-wu", name="Azorius Card", oracle_text="WU.", colors=["W", "U"])
    _seed_card(conn, "id-w", name="White Card", oracle_text="W.", colors=["W"])
    build_card_embeddings(conn, fake)
    q = _query_text("White Card", oracle_text="W.")

    every = semantic_search_cards(conn, fake, q, colors=["W", "U"], color_mode="all")
    either = semantic_search_cards(conn, fake, q, colors=["W", "U"], color_mode="any")

    assert {hit.card.id for hit in every.cards} == {"id-wu"}
    assert {hit.card.id for hit in either.cards} == {"id-wu", "id-w"}
    factory.close()


# --- status="empty": valid query/filters, nothing survives ----------------------------------


def test_empty_when_filters_exclude_all(tmp_path) -> None:
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    _seed_card(conn, "id-r", name="Red Card", oracle_text="Burn.", colors=["R"], cmc=3.0)
    build_card_embeddings(conn, fake)

    result = semantic_search_cards(
        conn, fake, _query_text("Red Card", oracle_text="Burn."), colors=["G"]
    )
    assert result.status == "empty"
    assert result.cards == []
    assert result.total_count == 0
    assert result.message
    factory.close()


# --- status="invalid": graceful, never raises -----------------------------------------------


def test_invalid_empty_query_does_not_call_encode(tmp_path) -> None:
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    _seed_card(conn, "id-r", name="Red Card", oracle_text="Burn.", colors=["R"], cmc=3.0)
    build_card_embeddings(conn, fake)

    for bad_query in ("", "   "):
        result = semantic_search_cards(conn, fake, bad_query)
        assert result.status == "invalid"
        assert result.cards == []
        assert "query" in result.message.lower()
    factory.close()


def test_invalid_bad_filter_values(tmp_path) -> None:
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    _seed_card(conn, "id-r", name="Red Card", oracle_text="Burn.", colors=["R"], cmc=3.0)
    build_card_embeddings(conn, fake)
    q = _query_text("Red Card", oracle_text="Burn.")

    bad_color = semantic_search_cards(conn, fake, q, colors=["X"])
    assert bad_color.status == "invalid" and "X" in bad_color.message

    bad_game = semantic_search_cards(conn, fake, q, games=["xbox"])
    assert bad_game.status == "invalid" and "xbox" in bad_game.message

    bad_range = semantic_search_cards(conn, fake, q, mana_value_min=5, mana_value_max=2)
    assert bad_range.status == "invalid"

    # Non-finite bounds are rejected before the embedder or SQL sees them.
    nan_min = semantic_search_cards(conn, fake, q, mana_value_min=math.nan)
    assert nan_min.status == "invalid" and "finite" in nan_min.message
    inf_max = semantic_search_cards(conn, fake, q, mana_value_max=math.inf)
    assert inf_max.status == "invalid" and "finite" in inf_max.message

    bad_limit = semantic_search_cards(conn, fake, q, limit=0)
    assert bad_limit.status == "invalid"

    # G2: limit above the 50 ceiling is rejected (keeps it under hybrid_search's over_fetch_k).
    high_limit = semantic_search_cards(conn, fake, q, limit=51)
    assert high_limit.status == "invalid" and "50" in high_limit.message
    factory.close()


# --- status="index_unavailable": G3 graceful "index not built" guard ------------------------


def test_index_unavailable_when_card_vec_missing(tmp_path) -> None:
    """A fresh DB has no ``card_vec`` — return a build-the-index hint, not an OperationalError."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    _seed_card(conn, "id-r", name="Red Card", oracle_text="Burn.", colors=["R"], cmc=3.0)
    # NB: build_card_embeddings is deliberately NOT called, so ``card_vec`` never exists.

    result = semantic_search_cards(conn, fake, _query_text("Red Card", oracle_text="Burn."))
    assert result.status == "index_unavailable"
    assert result.cards == []
    assert "build_search_index" in result.message
    factory.close()


def test_index_unavailable_when_card_vec_empty(tmp_path) -> None:
    """An existing-but-empty ``card_vec`` is index_unavailable, not a no-match ``empty``."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    _seed_card(
        conn, "id-r", name="Red Card"
    )  # cards present, so the DB-not-initialized guard passes
    create_card_vec_table(conn)  # table exists, zero vectors

    result = semantic_search_cards(conn, fake, "anything")
    assert result.status == "index_unavailable"
    factory.close()


def _older_model_index(conn: sqlite3.Connection, card_id: str) -> None:
    """Leave ``card_vec`` as the 384-dim model built it: one vector, for ``card_id``."""
    conn.execute(
        "CREATE VIRTUAL TABLE card_vec USING vec0(card_id TEXT PRIMARY KEY, embedding float[384], "
        "mana_value integer, color_w integer, color_u integer, color_b integer, "
        "color_r integer, color_g integer)"
    )
    conn.execute(
        "INSERT INTO card_vec VALUES (?, ?, 1, 0, 0, 0, 0, 0)",
        (card_id, sqlite_vec.serialize_float32([0.1] * 384)),
    )
    conn.commit()


def test_index_unavailable_when_the_index_holds_an_older_models_vectors(tmp_path) -> None:
    """BUG-13: an upgraded install whose index is not rebuilt gets a run-the-build hint, before
    the model loads, rather than sqlite-vec's dimension-mismatch error."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    _seed_card(conn, "id-r", name="Red Card")
    _older_model_index(conn, "id-r")

    def _no_model() -> FakeEmbedder:
        raise AssertionError("the model must not load for an index it cannot query")

    result = semantic_search_cards(conn, _no_model, "draws cards when creatures die")

    assert result.status == "index_unavailable"
    assert result.cards == []
    assert "build_search_index" in result.message
    assert "older embedding model" in result.message
    factory.close()


def test_index_unavailable_while_a_build_from_empty_is_unfinished(tmp_path) -> None:
    """A running or cut-off build that fills the index from empty: the part it wrote is not
    searched, and the model does not load; the answer names the tool that resumes the build."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    _seed_card(conn, "id-r", name="Red Card")
    build_card_embeddings(conn, FakeEmbedder())
    mark_index_build_incomplete(conn)

    def _no_model() -> FakeEmbedder:
        raise AssertionError("the model must not load for an index still being built")

    result = semantic_search_cards(conn, _no_model, "draws cards when creatures die")

    assert result.status == "index_unavailable"
    assert result.cards == []
    assert "cut off" in result.message
    assert "build_search_index" in result.message
    factory.close()


def test_the_query_is_embedded_with_the_search_instruction(tmp_path) -> None:
    """The tool embeds the query through ``encode_query`` (the model's search instruction), not
    ``encode``: an embedder whose two methods land on different cards shows which one ran."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    _seed_card(conn, "id-query", name="Query Card", oracle_text="Q.")
    _seed_card(conn, "id-plain", name="Plain Card", oracle_text="P.")
    fake = FakeEmbedder()
    build_card_embeddings(conn, fake)
    query_card = _query_text("Query Card", oracle_text="Q.")
    plain_card = _query_text("Plain Card", oracle_text="P.")

    class _TwoWayEmbedder(FakeEmbedder):
        def encode(self, text: str):
            return fake.encode(plain_card)

        def encode_query(self, text: str):
            return fake.encode(query_card)

    result = semantic_search_cards(conn, _TwoWayEmbedder(), "anything", limit=1)

    assert result.status == "ok"
    assert [hit.card.id for hit in result.cards] == ["id-query"]
    factory.close()


def test_never_returns_a_non_game_card(tmp_path) -> None:
    """BUG-05: a token whose text is the query itself is still not a result; the game card is."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    token_type = "Token Creature — Zombie Knight"
    _seed_card(
        conn,
        "id-token",
        name="Zombie Knight",
        type_line=token_type,
        oracle_text="Menace",
        legalities={"standard": "not_legal"},
    )
    _seed_card(conn, "id-game", name="Midnight Reaper", legalities={"modern": "legal"})
    build_card_embeddings(conn, fake)

    result = semantic_search_cards(
        conn, fake, _query_text("Zombie Knight", type_line=token_type, oracle_text="Menace")
    )

    assert result.status == "ok"
    assert [hit.card.name for hit in result.cards] == ["Midnight Reaper"]
    factory.close()


def test_build_search_index_reports_the_non_game_cards_it_left_out(tmp_path) -> None:
    """The build tool counts the left-out cards in ``cards_excluded`` and says so."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    _seed_card(
        conn,
        "id-token",
        name="Zombie Knight",
        type_line="Token Creature — Zombie Knight",
        legalities={"standard": "not_legal"},
    )
    _seed_card(conn, "id-game", name="Midnight Reaper", legalities={"modern": "legal"})

    result = build_search_index(factory, embedder=FakeEmbedder())

    assert result.status == "ok"
    assert (result.cards_indexed, result.cards_excluded) == (1, 1)
    assert "Left out 1 non-game card (tokens" in result.message
    factory.close()


def test_empty_format_normalized_to_no_filter(tmp_path) -> None:
    """A whitespace ``format`` must not fire a malformed json_extract path — treated as None."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    _seed_card(
        conn,
        "id-r",
        name="Red Card",
        oracle_text="Burn.",
        colors=["R"],
        cmc=3.0,
        legalities={"modern": "legal"},  # NOT standard-legal: a real format filter would exclude it
    )
    build_card_embeddings(conn, fake)

    result = semantic_search_cards(
        conn, fake, _query_text("Red Card", oracle_text="Burn."), format="   "
    )
    assert result.status == "ok"  # blank format ignored -> the (non-standard) card still returns
    assert {hit.card.name for hit in result.cards} == {"Red Card"}
    factory.close()


# --- Optional: real fastembed semantic ranking ----------------------------------------------


@pytest.mark.integration
def test_real_embedder_ranks_relevant_card_first(tmp_path) -> None:
    """Integration: the real model ranks a flying red dragon first for a natural-language query."""
    reset_embedder()
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    _seed_card(
        conn,
        "id-dragon",
        name="Inferno Dragon",
        type_line="Creature — Dragon",
        mana_cost="{3}{R}{R}",
        oracle_text="Flying. When this attacks, it deals 3 damage to any target.",
        keywords=["Flying"],
        colors=["R"],
        cmc=5.0,
    )
    _seed_card(
        conn,
        "id-counter",
        name="Dissolve",
        type_line="Instant",
        mana_cost="{U}{U}",
        oracle_text="Counter target spell.",
        colors=["U"],
        cmc=2.0,
    )
    _seed_card(
        conn,
        "id-elf",
        name="Verdant Elf",
        type_line="Creature — Elf Druid",
        mana_cost="{G}",
        oracle_text="{T}: Add {G}.",
        colors=["G"],
        cmc=1.0,
    )

    embedder = get_embedder()
    build_card_embeddings(conn, embedder)

    result = semantic_search_cards(conn, embedder, "flying red dragon that deals damage", limit=3)

    assert result.status == "ok"
    assert result.cards[0].card.name == "Inferno Dragon"  # honest semantic ranking
    factory.close()
    reset_embedder()
