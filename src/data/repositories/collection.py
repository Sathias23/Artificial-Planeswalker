"""Repository over the operator's imported collection of owned cards.

The collection is one set of owned counts keyed by Oracle id plus a single import record
(:mod:`src.data.models.collection`). A database made before the collection existed has neither
table; every read here treats a missing table as "nothing imported" (a ``sqlite_master`` probe,
as :mod:`src.data.import_state` does), and the one write creates the tables itself.

Only ``src/mcp_server/`` calls the write methods (AD-2); the companion never does, which
``tests/unit/companion/test_import_boundary.py`` enforces.
"""

from collections.abc import Mapping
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
