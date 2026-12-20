"""SQLAlchemy ORM models for the operator's imported collection of owned cards.

One collection per database (the server is local, with one operator). ``owned_cards`` holds one
owned count per card, keyed by the card's **Oracle id** rather than by a ``cards`` row id, and
with no foreign key to ``cards``: a card database refresh can move a card's row to a new printing
(``reconcile_oracle_identities``), but it never changes the card's Oracle id, so the counts
survive a refresh untouched and the refresh's FK-guarded delete never meets a reference to them.

``collection_meta`` is the single-row import record (``id`` pinned to 1, as ``import_state`` and
``combo_snapshot_meta`` are): when the collection was imported and its totals. A database made
before these tables existed reads as "nothing imported"; the import creates them itself
(:meth:`~src.data.repositories.collection.CollectionRepository.replace_collection`) and
``scripts/migrate_add_owned_cards.py`` adds them ahead of time.
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Integer, String, Table
from sqlalchemy.orm import Mapped, mapped_column

from src.data.models.base import Base


class OwnedCardModel(Base):
    """One card the operator owns, and how many copies, keyed by the card's Oracle id."""

    __tablename__ = "owned_cards"
    __table_args__ = (CheckConstraint("quantity >= 1", name="owned_cards_quantity_positive"),)

    oracle_id: Mapped[str] = mapped_column(String, primary_key=True, init=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, init=True)

    def __repr__(self) -> str:
        """String representation of the owned-card row."""
        return f"<OwnedCardModel(oracle_id='{self.oracle_id}', quantity={self.quantity})>"


class CollectionMetaModel(Base):
    """The single collection-import record (``id`` pinned to 1).

    ``imported_at`` is stored naive UTC (SQLite's ``DateTime`` keeps no offset);
    :class:`~src.data.schemas.collection.CollectionState` reads it back as aware UTC.
    """

    __tablename__ = "collection_meta"
    __table_args__ = (CheckConstraint("id = 1", name="collection_meta_single_row"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1, init=False)
    imported_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, init=True)
    cards: Mapped[int] = mapped_column(Integer, nullable=False, init=True)
    copies: Mapped[int] = mapped_column(Integer, nullable=False, init=True)

    def __repr__(self) -> str:
        """String representation of the collection-import record."""
        return (
            f"<CollectionMetaModel(imported_at='{self.imported_at}', cards={self.cards}, "
            f"copies={self.copies})>"
        )


#: The collection's tables, for a ``create_all(tables=...)`` that creates only them.
COLLECTION_TABLES: tuple[Table, ...] = (
    Base.metadata.tables[OwnedCardModel.__tablename__],
    Base.metadata.tables[CollectionMetaModel.__tablename__],
)
