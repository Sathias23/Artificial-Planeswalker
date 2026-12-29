#!/usr/bin/env python3
"""CLI script to import Scryfall bulk data into the database."""

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from src.data.database import create_engine, create_session_factory, init_database
from src.data.importers.scryfall import import_scryfall_bulk_data
from src.paths import database_file, database_url

logger = logging.getLogger(__name__)

#: Cap on individually listed rejected cards in the CLI summary (full list in the logs).
_MAX_REJECT_LINES = 50


async def main() -> int:
    """Main entry point for Scryfall data import."""
    parser = argparse.ArgumentParser(
        description="Import Scryfall bulk data into the Magic: The Gathering card database.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
The importer deduplicates any bulk type to one row per oracle identity and stores
`games` as the union across all printings (so Arena/MTGO availability is never
masked by a paper-only printing). Pre-existing rows from older imports are
reconciled as a final step: stale duplicate printings are removed, deck references
are repointed to the surviving canonical row, and `games` is rewritten to the union.

Examples:
  # Import default cards (default; ~500 MB, all printings -> deduped rows w/ union games)
  uv run scripts/import_scryfall_data.py

  # Import oracle cards into a throwaway DB (dedup/union is a natural no-op)
  uv run scripts/import_scryfall_data.py --type oracle_cards --db-path /tmp/cards.db

  # Import with custom temp directory
  uv run scripts/import_scryfall_data.py --temp-dir /tmp/scryfall
        """,
    )

    parser.add_argument(
        "--type",
        type=str,
        default="default_cards",
        choices=["oracle_cards", "default_cards", "unique_artwork"],
        help=(
            "Bulk data type to import (default: default_cards — all printings, deduplicated "
            "to one row per oracle identity with union-of-printings games)"
        ),
    )

    parser.add_argument(
        "--db-path",
        type=str,
        default=None,
        help=(
            "Path to SQLite database file. Defaults to the shared central database "
            "(CARDS_DATABASE_URL / PLANESWALKER_DATA_DIR aware) — the same file the MCP "
            "server and setup.py use — so a refresh actually updates the data the tools read."
        ),
    )

    parser.add_argument(
        "--temp-dir",
        type=str,
        default=None,
        help="Directory for temporary download files (default: system temp)",
    )

    args = parser.parse_args()

    try:
        # Resolve the database: an explicit --db-path wins; otherwise the file the server opens.
        # The engine gets `database_url()` itself, so it opens exactly the URL the server opens,
        # and an exported CARDS_DATABASE_URL is honoured rather than silently refreshing the
        # data dir's cards.db (a file the server then never reads).
        if args.db_path:
            db_path = Path(args.db_path)
            url = f"sqlite+aiosqlite:///{db_path.absolute().as_posix()}"
        else:
            url = database_url()
            db_path = Path(database_file())
        db_path.parent.mkdir(parents=True, exist_ok=True)

        logger.info("Database path: %s", db_path.absolute())
        logger.info("Bulk data type: %s", args.type)

        # Create database engine
        engine = create_engine(url)

        # Initialize database schema
        logger.info("Initializing database schema...")
        await init_database(engine)

        # Create session factory
        session_factory = create_session_factory(engine)

        # Parse temp directory
        temp_dir = Path(args.temp_dir) if args.temp_dir else None

        # Import bulk data
        async with session_factory() as session:
            stats = await import_scryfall_bulk_data(
                session=session,
                bulk_type=args.type,
                temp_dir=temp_dir,
            )

        # Print final summary
        print("\n" + "=" * 70)
        print("IMPORT SUMMARY")
        print("=" * 70)
        print(f"Total processed: {stats.total_processed:,} cards")
        print(f"Successfully inserted: {stats.total_inserted:,} cards")
        print(f"Errors: {stats.total_errors}")
        print(f"Elapsed time: {stats.elapsed_time():.1f} seconds")
        print(f"Throughput: {stats.cards_per_second():.1f} cards/second")
        reconcile = stats.reconcile
        if reconcile.failed:
            print(
                "WARNING: reconcile stage failed - stale duplicates may remain; "
                "re-run the import (or initialize_database update=true) to retry"
            )
        else:
            print(
                f"Reconcile: {reconcile.rows_deleted:,} stale row(s) deleted, "
                f"{reconcile.deck_cards_repointed:,} deck reference(s) repointed, "
                f"{reconcile.deck_cards_merged:,} merged, "
                f"{reconcile.games_updated:,} games update(s)"
            )
        if stats.set_data_failed:
            print("WARNING: storing the booster sets failed; re-run the import to retry")
        if stats.rejects:
            print(f"Rejected cards ({len(stats.rejects)}):")
            for reject in stats.rejects[:_MAX_REJECT_LINES]:
                print(f"  - {reject.identity}: {reject.reason}")
            n_more = len(stats.rejects) - _MAX_REJECT_LINES
            if n_more > 0:
                print(f"  ... and {n_more} more (see logs)")
        if reconcile.stale_remaining > 0:
            noun = "identity" if reconcile.stale_remaining == 1 else "identities"
            print(
                f"WARNING: {reconcile.stale_remaining} oracle {noun} kept pre-existing "
                "rows because their current printing was rejected this run"
            )
            for oracle_id in reconcile.stale_sample:
                print(f"  - {oracle_id}")
        print("=" * 70)

        # Cleanup engine
        await engine.dispose()

        logger.info("Import completed successfully")
        return 0

    except KeyboardInterrupt:
        logger.warning("Import interrupted by user")
        return 130  # Standard exit code for SIGINT

    except Exception as e:
        logger.error("Import failed: %s", e, exc_info=True)
        return 1


if __name__ == "__main__":
    # Configured here rather than at import, so importing this module (the tests drive `main()`)
    # never reconfigures the importer's root logger.
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
    )
    sys.exit(asyncio.run(main()))
