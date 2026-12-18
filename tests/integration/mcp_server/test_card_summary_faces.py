"""Card summaries show every face's mana cost and rules text (backlog bug 1).

The import keeps the top-level ``mana_cost`` and ``oracle_text`` empty on transform and modal
double-faced cards (and ``oracle_text`` empty on adventure and split cards), leaving the values on
``card_faces``. ``CardSummary`` omits ``card_faces``, so before the fix those cards read as
costless and textless on every tool that returns summaries. These tests drive each such surface
through its tool helper on one ``tmp_path`` database built by the production engine, with the
vector index built by the deterministic fake embedder.

The seven cards carry the ``card_faces`` shapes read from the real database on 2026-12-18 and
2026-12-19 (rules text verbatim; incidental keys such as artist ids trimmed): a transform card, a
modal double-faced card, an adventure, a split card, a single-faced card, a reversible card whose
two faces repeat one cost and one text, and an art-series ``Card // Card`` row whose faces all lack
a cost and text. Despite living under ``tests/integration/`` these run in the
ordinary ``-m "not integration"`` set: nothing here opens a socket or reads the real database.
"""

from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from src.data.database import create_engine, create_session_factory, init_database
from src.data.models.card import CardModel
from src.data.repositories.deck import DeckRepository
from src.data.schemas.card import CardSummary
from src.mcp_server.tools.card_search import search_cards
from src.mcp_server.tools.deck_import import import_decklist
from src.mcp_server.tools.deck_management import (
    add_card_to_deck,
    load_deck,
    remove_card_from_deck,
    set_card_quantity,
)
from src.mcp_server.tools.find_similar import find_similar_cards
from src.mcp_server.tools.semantic_search import semantic_search_cards
from src.search import ConnectionFactory, build_card_embeddings
from tests.fixtures.embedder import FakeEmbedder

_LANDING_FRONT = (
    "When Legion's Landing enters, create a 1/1 white Vampire creature token with lifelink.\n"
    "When you attack with three or more creatures, transform Legion's Landing."
)
_LANDING_BACK = (
    "(Transforms from Legion's Landing.)\n{T}: Add {W}.\n"
    "{2}{W}, {T}: Create a 1/1 white Vampire creature token with lifelink."
)
_SMASHING_FRONT = (
    "Shatterskull Smashing deals X damage divided as you choose among up to two target "
    "creatures and/or planeswalkers. If X is 6 or more, Shatterskull Smashing deals twice X "
    "damage divided as you choose among them instead."
)
_SMASHING_BACK = (
    "As this land enters, you may pay 3 life. If you don't, it enters tapped.\n{T}: Add {R}."
)
_GIANT = (
    "Whenever this creature becomes the target of a spell, this creature deals 2 damage to that "
    "spell's controller."
)
_STOMP = "Damage can't be prevented this turn. Stomp deals 2 damage to any target."
_FIRE = "Fire deals 2 damage divided as you choose among one or two targets."
_ICE = "Tap target permanent.\nDraw a card."
_BOLT = "Lightning Bolt deals 3 damage to any target."
_BANKBUSTER = (
    "This Vehicle enters with three charge counters on it.\n{2}, {T}, Remove a charge counter "
    "from this Vehicle: Draw a card. Then if there are no charge counters on this Vehicle, create "
    'a Treasure token and a 1/1 colorless Pilot creature token with "This token crews Vehicles '
    'as though its power were 2 greater."\nCrew 3'
)

_IMAGES = {"normal": "https://cards.scryfall.io/normal/front/x.jpg"}


def _face(
    name: str, mana_cost: str, type_line: str, oracle_text: str, **extra: Any
) -> dict[str, Any]:
    return {
        "object": "card_face",
        "name": name,
        "mana_cost": mana_cost,
        "type_line": type_line,
        "oracle_text": oracle_text,
        "artist": "Test Artist",
        **extra,
    }


def _card(
    card_id: str,
    name: str,
    *,
    mana_cost: str,
    cmc: float,
    type_line: str,
    oracle_text: str,
    colors: list[str],
    card_faces: list[dict[str, Any]] | None,
    rarity: str = "rare",
) -> CardModel:
    return CardModel(
        id=card_id,
        name=name,
        printed_name=None,
        oracle_id=f"oracle-{card_id}",
        mana_cost=mana_cost,
        cmc=cmc,
        type_line=type_line,
        oracle_text=oracle_text,
        rarity=rarity,
        set_code="TST",
        set_name="Test Set",
        collector_number="1",
        colors=colors,
        color_identity=colors,
        keywords=[],
        legalities={"standard": "legal", "modern": "legal"},
        card_faces=card_faces,
        image_uris=None if card_faces and "image_uris" in card_faces[0] else _IMAGES,
        games=["paper", "arena"],
    )


def _cards() -> list[CardModel]:
    """The seven layouts, top-level values as the importer stores them."""
    return [
        _card(
            "landing",
            "Legion's Landing // Adanto, the First Fort",
            mana_cost="",
            cmc=1.0,
            type_line="Legendary Enchantment // Legendary Land",
            oracle_text="",
            colors=[],
            card_faces=[
                _face(
                    "Legion's Landing",
                    "{W}",
                    "Legendary Enchantment",
                    _LANDING_FRONT,
                    colors=["W"],
                    image_uris=_IMAGES,
                ),
                _face(
                    "Adanto, the First Fort",
                    "",
                    "Legendary Land",
                    _LANDING_BACK,
                    colors=[],
                    image_uris=_IMAGES,
                ),
            ],
        ),
        _card(
            "smashing",
            "Shatterskull Smashing // Shatterskull, the Hammer Pass",
            mana_cost="",
            cmc=2.0,
            type_line="Sorcery // Land",
            oracle_text="",
            colors=[],
            rarity="mythic",
            card_faces=[
                _face(
                    "Shatterskull Smashing",
                    "{X}{R}{R}",
                    "Sorcery",
                    _SMASHING_FRONT,
                    colors=["R"],
                    image_uris=_IMAGES,
                ),
                _face(
                    "Shatterskull, the Hammer Pass",
                    "",
                    "Land",
                    _SMASHING_BACK,
                    colors=[],
                    image_uris=_IMAGES,
                ),
            ],
        ),
        _card(
            "giant",
            "Bonecrusher Giant // Stomp",
            mana_cost="{2}{R} // {1}{R}",
            cmc=3.0,
            type_line="Creature — Giant // Instant — Adventure",
            oracle_text="",
            colors=["R"],
            card_faces=[
                _face(
                    "Bonecrusher Giant",
                    "{2}{R}",
                    "Creature — Giant",
                    _GIANT,
                    power="4",
                    toughness="3",
                ),
                _face("Stomp", "{1}{R}", "Instant — Adventure", _STOMP),
            ],
        ),
        _card(
            "fire-ice",
            "Fire // Ice",
            mana_cost="{1}{R} // {1}{U}",
            cmc=4.0,
            type_line="Instant // Instant",
            oracle_text="",
            colors=["U", "R"],
            rarity="uncommon",
            card_faces=[
                _face("Fire", "{1}{R}", "Instant", _FIRE),
                _face("Ice", "{1}{U}", "Instant", _ICE),
            ],
        ),
        _card(
            "bolt",
            "Lightning Bolt",
            mana_cost="{R}",
            cmc=1.0,
            type_line="Instant",
            oracle_text=_BOLT,
            colors=["R"],
            card_faces=None,
        ),
        # A reversible card: both faces repeat one cost and one text. The importer keeps the
        # top-level cost (Scryfall sends one) and leaves the text empty, as on the real row.
        _card(
            "bankbuster",
            "Reckoner Bankbuster",
            mana_cost="{2}",
            cmc=2.0,
            type_line="Artifact — Vehicle",
            oracle_text="",
            colors=[],
            card_faces=[
                _face(
                    "Reckoner Bankbuster",
                    "{2}",
                    "Artifact — Vehicle",
                    _BANKBUSTER,
                    colors=[],
                    image_uris=_IMAGES,
                ),
                _face(
                    "Reckoner Bankbuster",
                    "{2}",
                    "Artifact — Vehicle",
                    _BANKBUSTER,
                    colors=[],
                    image_uris=_IMAGES,
                ),
            ],
        ),
        # An art-series card (type ``Card // Card``): neither face has a cost or text.
        _card(
            "gearhulk",
            "Brightglass Gearhulk // Brightglass Gearhulk",
            mana_cost="",
            cmc=0.0,
            type_line="Card // Card",
            oracle_text="",
            colors=[],
            rarity="common",
            card_faces=[
                _face("Brightglass Gearhulk", "", "Card", "", colors=[], image_uris=_IMAGES),
                _face("Brightglass Gearhulk", "", "Card", "", colors=[], image_uris=_IMAGES),
            ],
        ),
    ]


#: What each card's summary shows: ``(mana_cost, oracle_text)``.
_EXPECTED: dict[str, tuple[str, str]] = {
    "landing": ("{W}", f"{_LANDING_FRONT} // {_LANDING_BACK}"),
    "smashing": ("{X}{R}{R}", f"{_SMASHING_FRONT} // {_SMASHING_BACK}"),
    "giant": ("{2}{R} // {1}{R}", f"{_GIANT} // {_STOMP}"),
    "fire-ice": ("{1}{R} // {1}{U}", f"{_FIRE} // {_ICE}"),
    "bolt": ("{R}", _BOLT),
    "bankbuster": ("{2}", _BANKBUSTER),
    "gearhulk": ("", ""),
}

_ALL = pytest.mark.parametrize("card_id", list(_EXPECTED))
#: The cards whose name holds ``//`` (every one but Lightning Bolt and Reckoner Bankbuster).
_SLASHED_IDS = [card.id for card in _cards() if "//" in card.name]
_SLASHED = pytest.mark.parametrize("card_id", _SLASHED_IDS)
#: The cards a partial ``//`` name matches: the art-series row is left out, since the resolver's
#: partial step may skip ``Card // Card`` rows (backlog story 2), while its exact name still finds
#: it (``test_find_similar_seed_resolved_by_name_shows_every_face``).
_AMBIGUOUS = pytest.mark.parametrize("card_id", [c for c in _SLASHED_IDS if c != "gearhulk"])


def _shown(summary: CardSummary) -> tuple[str, str]:
    return summary.mana_cost, summary.oracle_text


@dataclass
class World:
    """One ``tmp_path`` card database, seeded and indexed, and the two seams onto it."""

    session_factory: async_sessionmaker[AsyncSession]
    connection_factory: ConnectionFactory
    embedder: FakeEmbedder
    deck_id: str


@pytest.fixture
async def world(tmp_path: Path) -> AsyncIterator[World]:
    db_path = tmp_path / "cards.db"
    engine: AsyncEngine = create_engine(f"sqlite+aiosqlite:///{db_path.as_posix()}")
    await init_database(engine)
    session_factory = create_session_factory(engine)
    async with session_factory() as session:
        session.add_all(_cards())
        await session.commit()
    async with session_factory() as session:
        repo = DeckRepository(session)
        deck = await repo.create_deck(name="Faces", format="modern")
        for card_id in _EXPECTED:
            await repo.add_card_to_deck(deck.id, card_id, 1)

    connection_factory = ConnectionFactory(db_path=str(db_path))
    embedder = FakeEmbedder()
    build_card_embeddings(connection_factory.get_connection(), embedder)
    try:
        yield World(session_factory, connection_factory, embedder, deck.id)
    finally:
        connection_factory.close()
        await engine.dispose()


@pytest.fixture
def conn(world: World) -> Iterator[Any]:
    yield world.connection_factory.get_connection()


@_ALL
async def test_load_deck_summary_shows_every_face(world: World, card_id: str) -> None:
    async with world.session_factory() as session:
        result = await load_deck(session, deck_id=world.deck_id)

    assert result.status == "ok" and result.deck is not None
    by_id = {dc.card_id: dc.card for dc in result.deck.cards}
    assert _shown(by_id[card_id]) == _EXPECTED[card_id]


@_ALL
async def test_search_cards_summary_shows_every_face(world: World, card_id: str) -> None:
    async with world.session_factory() as session:
        result = await search_cards(session, page_size=50)

    assert result.status == "ok"
    by_id = {card.id: card for card in result.cards}
    assert _shown(by_id[card_id]) == _EXPECTED[card_id]


@_ALL
def test_find_similar_seed_shows_every_face(conn: Any, card_id: str) -> None:
    result = find_similar_cards(conn, card_id=card_id, limit=50)

    assert result.status == "ok" and result.seed is not None
    assert _shown(result.seed) == _EXPECTED[card_id]


@_SLASHED
def test_find_similar_seed_resolved_by_name_shows_every_face(conn: Any, card_id: str) -> None:
    """The name path reads the seed through the shared resolver's statements, not by id."""
    name = next(card.name for card in _cards() if card.id == card_id)

    result = find_similar_cards(conn, card_name=name, limit=50)

    assert result.status == "ok" and result.seed is not None
    assert result.seed.id == card_id
    assert _shown(result.seed) == _EXPECTED[card_id]


@_ALL
def test_find_similar_hits_show_every_face(conn: Any, card_id: str) -> None:
    seed = "fire-ice" if card_id == "bolt" else "bolt"

    result = find_similar_cards(conn, card_id=seed, limit=50)

    assert result.status == "ok"
    by_id = {hit.card.id: hit.card for hit in result.cards}
    assert _shown(by_id[card_id]) == _EXPECTED[card_id]


@_ALL
def test_semantic_search_hits_show_every_face(world: World, conn: Any, card_id: str) -> None:
    # A query no card was indexed under: every one-hot card vector ties, so all seven come back.
    result = semantic_search_cards(conn, world.embedder, "a card with two faces", limit=50)

    assert result.status == "ok"
    by_id = {hit.card.id: hit.card for hit in result.cards}
    assert _shown(by_id[card_id]) == _EXPECTED[card_id]


@_AMBIGUOUS
async def test_ambiguous_add_card_matches_show_every_face(world: World, card_id: str) -> None:
    async with world.session_factory() as session:
        result = await add_card_to_deck(session, deck_id=world.deck_id, name="//")

    assert result.status == "ambiguous"
    by_id = {match.id: match for match in result.matches}
    assert _shown(by_id[card_id]) == _EXPECTED[card_id]


@_AMBIGUOUS
async def test_ambiguous_remove_card_matches_show_every_face(world: World, card_id: str) -> None:
    async with world.session_factory() as session:
        result = await remove_card_from_deck(session, deck_id=world.deck_id, name="//")

    assert result.status == "ambiguous"
    by_id = {match.id: match for match in result.matches}
    assert _shown(by_id[card_id]) == _EXPECTED[card_id]


@_AMBIGUOUS
async def test_ambiguous_set_quantity_matches_show_every_face(world: World, card_id: str) -> None:
    async with world.session_factory() as session:
        result = await set_card_quantity(session, deck_id=world.deck_id, quantity=2, name="//")

    assert result.status == "ambiguous"
    by_id = {match.id: match for match in result.matches}
    assert _shown(by_id[card_id]) == _EXPECTED[card_id]


@_AMBIGUOUS
async def test_ambiguous_import_line_matches_show_every_face(world: World, card_id: str) -> None:
    async with world.session_factory() as session:
        result = await import_decklist(
            session, deck_id=world.deck_id, arena_export="Deck\n1 // (TST) 1"
        )

    (line,) = result.results
    assert line.status == "ambiguous"
    by_id = {match.id: match for match in line.matches}
    assert _shown(by_id[card_id]) == _EXPECTED[card_id]


async def test_summaries_still_omit_faces(world: World) -> None:
    """The fill reads ``card_faces`` from its source but never adds it to the summary."""
    async with world.session_factory() as session:
        result = await load_deck(session, deck_id=world.deck_id)

    assert result.deck is not None
    for dc in result.deck.cards:
        assert "card_faces" not in dc.card.model_dump()
