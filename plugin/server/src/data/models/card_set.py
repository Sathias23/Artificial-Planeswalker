"""SQLAlchemy ORM models for the sets sold as booster packs and the cards found in each.

``cards`` keeps one printing per card, so its ``set_code`` names one of the sets that printed the
card and never the others. These two tables keep what the import otherwise drops: ``card_sets``
holds one row per set sold in packs, and ``set_cards`` one row per card in that set's packs, keyed
by the card's **Oracle id** (with no foreign key to ``cards``, as ``owned_cards`` is, so a card row
moving to another printing never touches them).

Both are derived data, replaced whole by every full card import
(:meth:`~src.data.repositories.card_set.CardSetRepository.replace_sets`). A database last
imported before they existed reads as "no set data" until its next import.
"""

from sqlalchemy import JSON, String, Table
from sqlalchemy.orm import Mapped, mapped_column

from src.data.models.base import Base


class CardSetModel(Base):
    """One set sold in booster packs."""

    __tablename__ = "card_sets"

    code: Mapped[str] = mapped_column(String, primary_key=True, init=True)
    name: Mapped[str] = mapped_column(String, nullable=False, init=True)
    # Scryfall's ``set_type``: ``expansion``, ``core``, ``alchemy`` and so on.
    set_type: Mapped[str] = mapped_column(String, nullable=False, init=True)
    # ISO date (``2026-08-14``), kept as text: ISO dates compare correctly as strings.
    released_at: Mapped[str] = mapped_column(String, nullable=False, init=True)

    def __repr__(self) -> str:
        """String representation of the set."""
        return f"<CardSetModel(code='{self.code}', name='{self.name}')>"


class SetCardModel(Base):
    """One card found in a set's packs, with its rarity and platforms in that set."""

    __tablename__ = "set_cards"

    set_code: Mapped[str] = mapped_column(String, primary_key=True, init=True)
    oracle_id: Mapped[str] = mapped_column(String, primary_key=True, init=True)
    rarity: Mapped[str] = mapped_column(String, nullable=False, init=True)
    games: Mapped[list[str]] = mapped_column(JSON, nullable=False, init=True)

    def __repr__(self) -> str:
        """String representation of the set's card."""
        return f"<SetCardModel(set_code='{self.set_code}', oracle_id='{self.oracle_id}')>"


#: The set tables, for a ``create_all(tables=...)`` that creates only them.
CARD_SET_TABLES: tuple[Table, ...] = (
    Base.metadata.tables[CardSetModel.__tablename__],
    Base.metadata.tables[SetCardModel.__tablename__],
)
