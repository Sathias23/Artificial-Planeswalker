"""Copy exceptions read against the real Scryfall corpus (backlog bug 13).

``validate_deck`` reads a card's own copy limit from two oracle wordings ("A deck can have any
number of cards named <it>." / "A deck can have up to <word> cards named <it>."). The unit tests
pin the parse on synthetic text; this module pins it on the operator's real ``cards.db``, so a
new printing that words its exception differently, or a lookalike that starts to parse, fails by
name here instead of silently flipping a verdict.

Environment policy, as in ``test_assessment_benchmark.py``: no or uninitialised central
``cards.db`` (fresh checkout, CI) skips the module; the database is opened read-only and
immutable through :func:`~tests.fixtures.real_data.read_only_url`.
"""

import asyncio
from datetime import UTC, datetime
from typing import Final, Literal

import pytest
from sqlalchemy import String, cast, or_, select

from src.data.database import create_engine, create_session_factory, is_database_initialized
from src.data.models.card import CardModel
from src.data.schemas.card import Card
from src.data.schemas.deck import Deck
from src.logic.deck_validator import _KNOWN_FORMATS, copy_exception, validate_deck
from tests.fixtures.assessment import make_deck_card
from tests.fixtures.real_data import REAL_DATABASE_FILE, read_only_url

pytestmark = pytest.mark.integration

#: The copy-exception cards in the corpus and the limit each one's text sets (measured
#: 2026-12-18: thirteen cards, every one in one of the two wordings, each naming itself).
_EXCEPTIONS: Final[dict[str, int | Literal["any"]]] = {
    "Cid, Timeless Artificer": "any",
    "Dragon's Approach": "any",
    "Hare Apparent": "any",
    "Persistent Petitioners": "any",
    "Rat Colony": "any",
    "Relentless Rats": "any",
    "Shadowborn Apostle": "any",
    "Slime Against Humanity": "any",
    "Sphinx's Approach": "any",
    "Tempest Hawk": "any",
    "Templar Knight": "any",
    "Nazgûl": 9,
    "Seven Dwarves": 7,
}

#: Cards whose text holds "deck can have" without being a copy exception: they keep the
#: format's limit.
_LOOKALIKES: Final[frozenset[str]] = frozenset(
    {
        "Once More with Feeling",  # "DCI ruling — A deck can have only one card named ..."
        "Vazal, the Compleat",  # "Megalegendary (Your deck can have only one copy ...)"
        "Tolabow, Loch Rascal",  # "... your deck can have any basic land cards."
    }
)

#: Copies of an "any number" card the deck holds, well above every format's limit.
_MANY: Final = 30
_DECK_SIZE: Final = 100


async def _load() -> tuple[dict[str, Card], Card] | None:
    """Every card whose oracle or face text holds "deck can have", by name, plus Wastes as filler.

    Face text is searched too: a multi-faced card keeps its text on ``card_faces``, so a new
    multi-faced exception must fail by name here rather than slip past the survey.
    """
    if not REAL_DATABASE_FILE.is_file():
        return None
    engine = create_engine(read_only_url(REAL_DATABASE_FILE), ensure_indexes=False)
    try:
        session_factory = create_session_factory(engine)
        async with session_factory() as session:
            if not await is_database_initialized(session):
                return None
            rows = await session.execute(
                select(CardModel).where(
                    or_(
                        CardModel.oracle_text.ilike("%deck can have%"),
                        cast(CardModel.card_faces, String).ilike("%deck can have%"),
                    )
                )
            )
            cards = {model.name: Card.model_validate(model) for model in rows.scalars().all()}
            wastes = await session.execute(select(CardModel).where(CardModel.name == "Wastes"))
            filler = wastes.scalars().first()
            if filler is None:
                pytest.fail("the real cards.db has no Wastes to fill test decks with")
            return cards, Card.model_validate(filler)
    finally:
        await engine.dispose()


@pytest.fixture(scope="module")
def corpus() -> tuple[dict[str, Card], Card]:
    """Read the real database once; skip the module when it is absent or empty."""
    loaded = asyncio.run(_load())
    if loaded is None:
        pytest.skip("cards.db not initialized — run initialize_database (fresh checkout has no DB)")
    return loaded


def _deck(card: Card, copies: int, filler: Card) -> Deck:
    """*copies* of *card*, then Wastes up to a 100-card mainboard."""
    return Deck(
        id="deck-real",
        name="Copy exception",
        format=None,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
        deck_cards=[
            make_deck_card(card, quantity=copies),
            make_deck_card(filler, quantity=_DECK_SIZE - copies),
        ],
    )


def test_every_deck_can_have_card_is_a_known_exception_or_lookalike(
    corpus: tuple[dict[str, Card], Card],
) -> None:
    """A new card naming "deck can have" must be classified here before it can change a
    verdict, and each known card must parse to exactly its recorded limit."""
    cards, _ = corpus

    unknown = sorted(set(cards) - set(_EXCEPTIONS) - _LOOKALIKES)
    assert not unknown, f"unclassified 'deck can have' cards: {unknown}"
    parsed = {name: copy_exception(card) for name, card in cards.items()}
    assert parsed == {name: _EXCEPTIONS.get(name) for name in cards}, (
        "a card's own copy limit parsed differently from the recorded corpus"
    )


@pytest.mark.parametrize("name", sorted(_EXCEPTIONS))
def test_an_exception_card_at_its_own_limit_is_legal_and_one_over_is_not(
    corpus: tuple[dict[str, Card], Card], name: str
) -> None:
    """In every format where the card and Wastes are both legal, the card at its own limit
    passes, and an "up to N" card at N + 1 is one ``copy_limit`` violation naming N."""
    cards, filler = corpus
    card = cards.get(name)
    if card is None:
        pytest.skip(f"{name} is not in this cards.db snapshot")
    formats = sorted(
        format
        for format in _KNOWN_FORMATS
        if card.legalities.get(format) == "legal" and filler.legalities.get(format) == "legal"
    )
    assert formats, f"{name} is legal in no format alongside Wastes"
    limit = _EXCEPTIONS[name]

    for format in formats:
        at_limit = _MANY if limit == "any" else limit
        report = validate_deck(_deck(card, at_limit, filler), format=format)
        assert report.violations == [], (format, report.violations)

        if limit == "any":
            continue
        over = validate_deck(_deck(card, limit + 1, filler), format=format)
        assert [(v.rule, v.card_name, v.detail) for v in over.violations] == [
            (
                "copy_limit",
                name,
                f"{limit + 1} copies of '{name}'; its own text allows up to {limit}.",
            )
        ], format
