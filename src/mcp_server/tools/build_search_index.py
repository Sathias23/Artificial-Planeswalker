"""``build_search_index`` MCP tool: in-client, one-time semantic embedding index build.

The companion to ``initialize_database``: once the card data is imported, this builds the
``card_vec`` embedding index that powers ``semantic_search_cards`` / ``find_similar_cards``. It is a
separate, explicit step because it is heavier — it downloads an embedding model (~210 MB) on
first run and embeds every card. Like the relational tools it guards an un-imported database
gracefully (``database_not_initialized``); the build itself is idempotent/incremental (a card
whose composite text hash is unchanged is not re-embedded, and if only its colour flags or mana
value drifted the filter metadata is rewritten in place), so re-running is cheap. The hash also
names the embedding model, so after a model change a plain build re-embeds every card (and
recreates an index of another vector dimension). Non-game cards (tokens, emblems, memorabilia and
the like) are left out, and any already indexed are removed. Every build also drops the vectors of
cards no longer in the database. One build runs at a time per card database: a build that finds
another running (another session, or the ``build_card_embeddings.py`` script) answers
``build_in_progress`` and changes nothing.
"""

import logging
from typing import Literal

from pydantic import BaseModel

from src.mcp_server.tools.messages import DATABASE_NOT_INITIALIZED_MESSAGE
from src.search import (
    ConnectionFactory,
    Embedder,
    IndexBuildInProgressError,
    build_card_embeddings,
    get_embedder,
)
from src.search.query import is_database_initialized

logger = logging.getLogger(__name__)

BUILD_IN_PROGRESS_MESSAGE = (
    "Another search index build is already running on this card database (from another session "
    "or the build_card_embeddings.py script), so this one changed nothing. Wait for it to finish; "
    "until then semantic_search_cards and find_similar_cards may answer index_unavailable. Run "
    "build_search_index again afterwards only if that build was cut off."
)


class BuildSearchIndexResult(BaseModel):
    """Structured result of ``build_search_index``.

    Attributes:
        status: ``ok`` (index built/updated), ``database_not_initialized`` (no cards yet — run
            ``initialize_database`` first), ``build_in_progress`` (another build is running on
            this database; nothing was changed), or ``error`` (the build failed; ``message``
            explains).
        cards_indexed: Cards embedded on this run (new + changed); ``0`` if everything was current.
        cards_skipped: Cards not re-embedded (their text was unchanged).
        cards_refreshed: Cards whose text was unchanged but whose colour flags / mana value were
            rewritten in place (no re-embedding); a subset of ``cards_skipped``.
        cards_excluded: Non-game cards left out of the index (tokens, emblems, memorabilia and
            the like); any of them the index held before are removed on this run.
        cards_pruned: Vectors removed because their card is no longer in the database.
        message: Human-facing summary.
    """

    status: Literal["ok", "database_not_initialized", "build_in_progress", "error"]
    cards_indexed: int = 0
    cards_skipped: int = 0
    cards_refreshed: int = 0
    cards_excluded: int = 0
    cards_pruned: int = 0
    message: str


def build_search_index(
    connection_factory: ConnectionFactory,
    *,
    embedder: Embedder | None = None,
    limit: int | None = None,
    rebuild: bool = False,
) -> BuildSearchIndexResult:
    """Build (or incrementally update) the semantic search index from the imported cards.

    Each build leaves out non-game cards (``cards_excluded``) and removes the vectors of cards no
    longer in ``cards`` (``cards_pruned``).

    Args:
        connection_factory: The sync sqlite-vec :class:`~src.search.connection.ConnectionFactory`
            (reuses the server's; resolves the same DB file as the relational tools).
        embedder: Test seam; defaults to the process-lifetime
            :func:`~src.search.embedder.get_embedder` singleton (loads the model on first call).
        limit: If set, only embed the first ``limit`` cards (fast dev/test runs).
        rebuild: Drop the existing index and re-embed every card. A model change does not need
            it: the content hash names the model, so a plain build re-embeds every card.

    Returns:
        A :class:`BuildSearchIndexResult`. A missing card database returns
        ``database_not_initialized`` (not an error), and a build that finds another build on the
        same database running returns ``build_in_progress`` before touching it; build failures
        are caught as
        ``status="error"`` rather than raised to the MCP client.
    """
    conn = connection_factory.get_connection()
    if not is_database_initialized(conn):
        return BuildSearchIndexResult(
            status="database_not_initialized", message=DATABASE_NOT_INITIALIZED_MESSAGE
        )

    try:
        # Resolve the embedder BEFORE any destructive rebuild: ``get_embedder`` downloads the
        # ~210 MB model on first run, and that download must not be able to fail *after* the
        # existing index has been dropped (by ``rebuild``, or by the build recreating an older
        # model's index) — otherwise a build could destroy a working index and leave nothing in
        # its place. The drop itself happens inside build_card_embeddings, under the database's
        # build lock, so it cannot pull the index out from under another build.
        active_embedder = embedder if embedder is not None else get_embedder()
        stats = build_card_embeddings(conn, active_embedder, limit=limit, rebuild=rebuild)
    except IndexBuildInProgressError:
        logger.info("build_search_index refused: another build holds the database's build lock")
        return BuildSearchIndexResult(status="build_in_progress", message=BUILD_IN_PROGRESS_MESSAGE)
    except Exception as exc:
        logger.exception("build_search_index failed")
        return BuildSearchIndexResult(
            status="error", message=f"Index build failed: {exc}. Try again."
        )

    embedded = stats.embedded_new + stats.embedded_changed
    refreshed_note = (
        f" ({stats.refreshed:,} had only their colour/mana-value filters refreshed)"
        if stats.refreshed
        else ""
    )
    excluded_note = (
        f" Left out {stats.excluded:,} non-game card{'' if stats.excluded == 1 else 's'} "
        "(tokens, emblems, memorabilia and the like)."
        if stats.excluded
        else ""
    )
    pruned_note = (
        f" Removed {stats.pruned:,} vectors of cards no longer in the database."
        if stats.pruned
        else ""
    )
    return BuildSearchIndexResult(
        status="ok",
        cards_indexed=embedded,
        cards_skipped=stats.skipped,
        cards_refreshed=stats.refreshed,
        cards_excluded=stats.excluded,
        cards_pruned=stats.pruned,
        message=(
            f"Semantic search index built: {embedded:,} cards embedded, "
            f"{stats.skipped:,} already current{refreshed_note}.{excluded_note}{pruned_note} "
            "Semantic search is ready."
        ),
    )
