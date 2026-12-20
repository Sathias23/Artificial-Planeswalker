"""Repository over the operator's imported collection of owned cards.

The collection is one set of owned counts keyed by Oracle id plus a single import record
(:mod:`src.data.models.collection`). A database made before the collection existed has neither
table; every read here treats a missing table as "nothing imported" (a ``sqlite_master`` probe,
as :mod:`src.data.import_state` does), and the one write creates the tables itself.

The sqlite-vec search tools run on a plain ``sqlite3`` connection, not the async session, so the
two reads they need have sync counterparts here: :func:`collection_state_on_connection` and
:func:`owned_counts_on_connection` (as :func:`~src.data.import_state.is_import_in_progress_sync`
is for the import record).

Only ``src/mcp_server/`` calls the write methods (AD-2); the companion never does, which
``tests/unit/companion/test_import_boundary.py`` enforces.
"""

import sqlite3
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime

from sqlalchemy import delete, insert, select, text
from sqlalchemy.exc import DatabaseError, IntegrityError

from src.data.models.base import Base
from src.data.models.collection import COLLECTION_TABLES, CollectionMetaModel, OwnedCardModel
from src.data.repositories.base import BaseRepository
from src.data.schemas.collection import CollectionState

_META_TABLE_EXISTS = text(
    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'collection_meta'"
)
_META_SELECT = text("SELECT imported_at, cards, copies FROM collection_meta")


def _distinct(oracle_ids: Iterable[str]) -> list[str]:
    """The ids in first-seen order, each once."""
    return list(dict.fromkeys(oracle_ids))


class CollectionRepository(BaseRepository):
    """Read and replace the stored collection of owned cards."""

    async def _create_tables(self) -> None:
        """Create the collection tables that are missing (``CREATE TABLE`` only when absent)."""
        connection = await self.session.connection()
        await connection.run_sync(
            lambda sync_connection: Base.metadata.create_all(
                sync_connection, tables=list(COLLECTION_TABLES), checkfirst=True
            )
        )

    async def ensure_collection_tables(self) -> None:
        """Create the collection tables on a database that lacks them, and commit.

        Idempotent: tables that exist are left as they are, rows included.

        Raises:
            DatabaseError: Re-raised after rollback when the DDL fails.
        """
        try:
            await self._create_tables()
            await self.session.commit()
        except DatabaseError:
            await self.session.rollback()
            raise

    async def replace_collection(
        self, counts: Mapping[str, int], imported_at: datetime
    ) -> CollectionState:
        """Replace the whole stored collection with ``counts``, in one transaction.

        Creates the tables first when the database predates them. On SQLite that DDL commits on
        its own, ahead of the replace; an empty table with no import record reads as nothing
        imported, so a replace that then fails leaves the database as it was in every way a reader
        can see. The delete of the old rows, the insert of the new ones and the new import record
        commit together or not at all.

        Args:
            counts: Owned count per Oracle id; every count is at least 1.
            imported_at: The import time (aware; stored as naive UTC).

        Returns:
            The new :class:`CollectionState`.

        Raises:
            IntegrityError: Re-raised after rollback on a constraint failure.
            DatabaseError: Re-raised after rollback on any other database failure.
        """
        stamp = imported_at.astimezone(UTC)
        state = CollectionState(imported_at=stamp, cards=len(counts), copies=sum(counts.values()))
        try:
            await self._create_tables()
            await self.session.execute(delete(OwnedCardModel))
            await self.session.execute(delete(CollectionMetaModel))
            if counts:
                await self.session.execute(
                    insert(OwnedCardModel),
                    [
                        {"oracle_id": oracle_id, "quantity": quantity}
                        for oracle_id, quantity in counts.items()
                    ],
                )
            self.session.add(
                CollectionMetaModel(
                    imported_at=stamp.replace(tzinfo=None),
                    cards=state.cards,
                    copies=state.copies,
                )
            )
            await self.session.commit()
        except (IntegrityError, DatabaseError):
            await self.session.rollback()
            raise
        return state

    async def get_collection_state(self) -> CollectionState | None:
        """Return the stored collection's import record, or ``None`` when nothing is imported.

        ``None`` both when the import record is absent and when the table itself is (a database
        made before the collection existed).
        """
        if (await self.session.execute(_META_TABLE_EXISTS)).first() is None:
            return None
        meta = (await self.session.execute(select(CollectionMetaModel))).scalar_one_or_none()
        if meta is None:
            return None
        return CollectionState.model_validate(meta)

    async def get_owned_count(self, oracle_id: str) -> int:
        """Return how many copies of the card with ``oracle_id`` the collection holds (0 if none).

        Call after :meth:`get_collection_state` has answered a state: on a database without the
        collection tables this raises the driver's "no such table".
        """
        quantity = (
            await self.session.execute(
                select(OwnedCardModel.quantity).where(OwnedCardModel.oracle_id == oracle_id)
            )
        ).scalar_one_or_none()
        return quantity or 0

    async def get_owned_counts(self, oracle_ids: Iterable[str]) -> dict[str, int]:
        """Return the owned count of every card in ``oracle_ids`` (0 for a card not held).

        One ``WHERE oracle_id IN (...)`` read, the ids bound as parameters; the search tools pass
        one page or hit list, at most 50 ids. Call after :meth:`get_collection_state` has answered
        a state: on a database without the collection tables this raises the driver's "no such
        table".

        Args:
            oracle_ids: The cards' Oracle ids; repeats are read once.

        Returns:
            Oracle id -> owned count, one entry per distinct id given; ``{}`` for no ids.
        """
        ids = _distinct(oracle_ids)
        if not ids:
            return {}
        rows = await self.session.execute(
            select(OwnedCardModel.oracle_id, OwnedCardModel.quantity).where(
                OwnedCardModel.oracle_id.in_(ids)
            )
        )
        held: dict[str, int] = {oracle_id: quantity for oracle_id, quantity in rows.tuples()}
        return {oracle_id: held.get(oracle_id, 0) for oracle_id in ids}


def collection_state_on_connection(conn: sqlite3.Connection) -> CollectionState | None:
    """:meth:`CollectionRepository.get_collection_state` for the sync sqlite-vec connection.

    The same ``sqlite_master`` probe, so a database made before the collection existed reads as
    nothing imported rather than raising. SQLite hands ``imported_at`` back as the naive UTC text
    the async engine wrote; :class:`CollectionState` makes it aware.

    Args:
        conn: A ``sqlite3`` connection on the card database.

    Returns:
        The stored import record, or ``None`` when nothing is imported.
    """
    if conn.execute(str(_META_TABLE_EXISTS)).fetchone() is None:
        return None
    row = conn.execute(str(_META_SELECT)).fetchone()
    if row is None:
        return None
    raw_imported_at, cards, copies = row
    imported_at = (
        datetime.fromisoformat(raw_imported_at)
        if isinstance(raw_imported_at, str)
        else raw_imported_at
    )
    return CollectionState(imported_at=imported_at, cards=cards, copies=copies)


def owned_counts_on_connection(
    conn: sqlite3.Connection, oracle_ids: Iterable[str]
) -> dict[str, int]:
    """:meth:`CollectionRepository.get_owned_counts` for the sync sqlite-vec connection.

    One ``WHERE oracle_id IN (?, ...)`` read with every id bound as a parameter (the semantic
    tools pass at most 50 hits plus a seed). Call after :func:`collection_state_on_connection`
    has answered a state: without the collection tables this raises ``sqlite3.OperationalError``.

    Args:
        conn: A ``sqlite3`` connection on the card database.
        oracle_ids: The cards' Oracle ids; repeats are read once.

    Returns:
        Oracle id -> owned count, one entry per distinct id given (0 when not held); ``{}`` for
        no ids.
    """
    ids = _distinct(oracle_ids)
    if not ids:
        return {}
    placeholders = ", ".join("?" for _ in ids)
    rows = conn.execute(
        f"SELECT oracle_id, quantity FROM {OwnedCardModel.__tablename__} "
        f"WHERE oracle_id IN ({placeholders})",
        ids,
    ).fetchall()
    held: dict[str, int] = {oracle_id: quantity for oracle_id, quantity in rows}
    return {oracle_id: held.get(oracle_id, 0) for oracle_id in ids}
