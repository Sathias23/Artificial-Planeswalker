"""Idempotent migration: add the collection tables (``owned_cards``, ``collection_meta``).

The tables hold the operator's imported collection of owned cards (epic-owned-cards). A database
made before them reads as "nothing imported", and the ``import_collection`` tool creates them on
its first run, so this script is optional: it adds the storage ahead of that first import.

Idempotent: tables that already exist are left as they are, rows included. Nothing else in the
database is touched.

Run with: uv run python scripts/migrate_add_owned_cards.py
"""

import asyncio
import logging

from src.data.database import create_engine, create_session_factory
from src.data.repositories.collection import CollectionRepository

logger = logging.getLogger(__name__)


async def migrate() -> None:
    """Create the collection tables on the default database if they are missing."""
    engine = create_engine()
    try:
        async with create_session_factory(engine)() as session:
            await CollectionRepository(session).ensure_collection_tables()
        logger.info("The owned_cards and collection_meta tables are present.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(migrate())
