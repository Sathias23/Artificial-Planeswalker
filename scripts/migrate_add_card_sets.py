"""Idempotent migration: add the booster-set tables (``card_sets``, ``set_cards``).

The tables record which cards each set's packs hold, for the ``report_set_coverage`` tool. They are
filled by the card import, which also creates them, so this script is optional: it only adds the
empty tables. To fill them on a database made before they existed, refresh the card data
(``initialize_database`` with ``update=true``, or ``uv run scripts/import_scryfall_data.py``).

Idempotent: tables that already exist are left as they are, rows included. Nothing else in the
database is touched.

Run with: uv run python scripts/migrate_add_card_sets.py
"""

import asyncio
import logging

from src.data.database import create_engine
from src.data.models.base import Base
from src.data.models.card_set import CARD_SET_TABLES

logger = logging.getLogger(__name__)


async def migrate() -> None:
    """Create the booster-set tables on the default database if they are missing."""
    engine = create_engine()
    try:
        async with engine.begin() as connection:
            await connection.run_sync(
                lambda sync_connection: Base.metadata.create_all(
                    sync_connection, tables=list(CARD_SET_TABLES), checkfirst=True
                )
            )
        logger.info("The card_sets and set_cards tables are present.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(migrate())
