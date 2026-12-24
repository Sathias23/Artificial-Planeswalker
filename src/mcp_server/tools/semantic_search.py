"""Structured semantic-search logic for the ``semantic_search_cards`` MCP tool.

The **first sync tool helper**: it validates inputs gracefully (mirroring ``card_search.py``'s
``ok``/``empty``/``invalid`` contract), embeds the natural-language query via the
:class:`~src.search.embedder.Embedder` (``encode_query``: the model's search instruction in front
of the query, while card text is embedded as is), runs
:func:`~src.search.query.hybrid_search` (KNN + ``vec0`` metadata pre-filter + JOIN-to-``cards``
legality/games + oracle de-dup), and projects each
:class:`~src.search.query.CardHit` to a lightweight ``CardSummary`` wrapped with its vec0
``distance``. Unlike the card and deck tools this is **synchronous** over a
:class:`~src.search.connection.ConnectionFactory` connection (the vector index is reachable only on
the sync sqlite-vec connection), not ``async`` over an ``AsyncSession``. Stateless (D5):
``format``/``games`` and every filter are per-call parameters; nothing is retained between calls.

With ``include_owned`` or ``owned_only`` the search also reads the imported collection on the same
connection: each hit carries its owned count beside ``distance`` and the answer the collection's
import time, and ``owned_only`` is one more JOIN-side filter of the one hybrid query, so the
window widening and the cap note work as for ``format``. Both fields are left out of the serialized
answer whenever they are unset (INV-3).
"""

import logging
import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from src.data.repositories.collection import (
    collection_state_on_connection,
    owned_counts_on_connection,
)
from src.data.schemas.card import CardSummary
from src.mcp_server.tools.card_search import mana_bounds_error
from src.mcp_server.tools.messages import (
    COLLECTION_NOT_IMPORTED_MESSAGE,
    DATABASE_NOT_INITIALIZED_MESSAGE,
    INDEX_BUILD_INCOMPLETE_MESSAGE,
    INDEX_NOT_BUILT_MESSAGE,
    INDEX_STALE_MESSAGE,
    owned_note,
    semantic_cap_note,
)
from src.search.embedder import Embedder
from src.search.query import (
    ColorMode,
    hybrid_search,
    index_is_populated,
    index_is_stale,
    is_database_initialized,
)
from src.search.schema import index_build_incomplete

logger = logging.getLogger(__name__)

# Validation vocabularies (mirror ``card_search.py`` so the modules stay decoupled — the colour /
# games codes are stable domain constants, deliberately replicated rather than importing a private
# name from the async card-search module).
_VALID_COLORS = frozenset({"W", "U", "B", "R", "G"})
_VALID_GAMES = frozenset({"paper", "arena", "mtgo"})

# Upper bound on ``limit``: kept well under ``hybrid_search``'s first KNN window (200 vectors,
# widened once to 4,096 when the filters leave it short), so ``limit`` never starves the over-fetch.
_MAX_LIMIT = 50


class SemanticCardHit(BaseModel):
    """One ranked semantic hit: a lightweight ``CardSummary`` plus its vec0 ``distance``.

    Wraps a ``CardSummary`` (like ``DeckCardSummary`` does) so the projection stays lightweight —
    omitting ``legalities`` / ``image_uris`` / ``card_faces`` — while still carrying the raw vec0
    L2 ``distance`` as a relevance signal (nearer = more similar). Callers needing full card detail
    follow up with ``lookup_card_by_name``.

    Attributes:
        card: The lightweight card projection.
        distance: Raw vec0 L2 distance from the query embedding (smaller = more similar).
        owned_count: With ``include_owned`` or ``owned_only``, how many copies of the card the
            imported collection holds (0 when it holds none); otherwise absent.
    """

    card: CardSummary
    distance: float
    owned_count: int | None = Field(default=None, exclude_if=lambda value: value is None)


class SemanticSearchResult(BaseModel):
    """Structured result of a semantic (hybrid) card search.

    Attributes:
        status: ``ok`` (``cards`` populated), ``empty`` (a valid query/filters with no surviving
            matches), ``invalid`` (a query/filter value failed validation),
            ``index_unavailable`` (the ``card_vec`` semantic index has not been built yet, or
            was built by an older embedding model),
            ``database_not_initialized`` (no card data yet), ``collection_not_imported`` (asked
            for ``include_owned`` or ``owned_only`` with no collection imported — run
            ``import_collection``; no cards), or ``error`` (the card database, the
            sqlite-vec extension or the embedding model could not be used — ``message`` names
            which; answered by the tool edge in ``tools/failures.py``).
        cards: The ranked hits, nearest-first (empty unless ``status == "ok"``).
        total_count: Number of hits returned (after oracle de-dup and ``limit``).
        query: The natural-language query reflected back to the caller.
        message: Human-facing summary — a nearest-first count, an adjust-your-query hint when
            empty, or the offending value when invalid.
        collection_imported_at: When the search read the collection (``ok`` or ``empty`` with
            ``include_owned`` or ``owned_only``), when that collection was imported (UTC);
            otherwise absent.
    """

    status: Literal[
        "ok",
        "empty",
        "invalid",
        "index_unavailable",
        "database_not_initialized",
        "collection_not_imported",
        "error",
    ]
    cards: list[SemanticCardHit] = []
    total_count: int = 0
    query: str
    message: str
    collection_imported_at: datetime | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


def _validation_error(
    *,
    query: str,
    colors: list[str] | None,
    games: list[str] | None,
    mana_value_min: float | None,
    mana_value_max: float | None,
    limit: int,
) -> str | None:
    """Return a specific message for the first invalid input, else ``None``.

    Guards the inputs the MCP boundary cannot type-check (``color_mode`` is a ``Literal`` validated
    by FastMCP). Crucially, the **empty/whitespace query** is caught here so the embedder's
    ``encode`` is never called with ``""`` (which raises ``ValueError`` per the embedder's
    hardening). Keeps failures graceful and unit-testable — callers surface the message as
    ``status="invalid"``.
    """
    if not query or not query.strip():
        return "query must be a non-empty string describing what to search for."

    if colors:
        for color in colors:
            if color not in _VALID_COLORS:
                return f"Invalid color '{color}'. Valid colors are W, U, B, R, G."

    if games:
        for game in games:
            if game not in _VALID_GAMES:
                return f"Invalid game '{game}'. Valid games are: paper, arena, mtgo."

    mana_error = mana_bounds_error(mana_value_min, mana_value_max)
    if mana_error is not None:
        return mana_error
    if (
        mana_value_min is not None
        and mana_value_max is not None
        and mana_value_min > mana_value_max
    ):
        return (
            f"mana_value_min ({mana_value_min}) must not exceed mana_value_max ({mana_value_max})."
        )

    if limit < 1:
        return f"limit must be >= 1 (got {limit})."
    if limit > _MAX_LIMIT:
        return f"limit must be <= {_MAX_LIMIT} (got {limit})."

    return None


def semantic_search_cards(
    conn: sqlite3.Connection,
    embedder: Embedder | Callable[[], Embedder],
    query: str,
    *,
    colors: list[str] | None = None,
    color_mode: ColorMode = "any",
    mana_value_min: float | None = None,
    mana_value_max: float | None = None,
    format: str | None = None,
    games: list[str] | None = None,
    limit: int = 10,
    include_owned: bool = False,
    owned_only: bool = False,
) -> SemanticSearchResult:
    """Embed a natural-language query and return ranked, hybrid-filtered card hits.

    Validates first (returning ``status="invalid"`` rather than raising), embeds the query via
    :meth:`~src.search.embedder.Embedder.encode_query` (the model's search instruction plus the
    query; the index builder embeds card text without it), then delegates to
    :func:`~src.search.query.hybrid_search` and projects each
    :class:`~src.search.query.CardHit` to a :class:`SemanticCardHit`. Stateless: every call is
    self-contained (``format``/``games`` are per-call parameters).

    Args:
        conn: A sync ``sqlite3.Connection`` from
            :class:`~src.search.connection.ConnectionFactory` (sqlite-vec loaded; sees both
            ``card_vec`` and ``cards`` in the single DB file).
        embedder: The :class:`~src.search.embedder.Embedder` used to embed ``query``, or a
            zero-argument callable returning one (the server passes
            :func:`~src.search.embedder.get_embedder` uncalled). A callable is resolved only after
            the database and index guards pass, so an unbuilt index never loads — or downloads —
            the model.
        query: The natural-language search query (must be non-empty / non-whitespace).
        colors: Colour codes (W/U/B/R/G) matched per ``color_mode`` (vec0 metadata pre-filter).
        color_mode: How ``colors`` is matched — ``any`` / ``all`` / ``exact`` / ``at_most``.
        mana_value_min: Inclusive minimum mana value (floored to int in the pre-filter).
        mana_value_max: Inclusive maximum mana value (ceiled to int in the pre-filter).
        format: Restrict to cards legal in this MTG format (JOIN-side legality post-filter);
            empty/whitespace is normalized to ``None``.
        games: Restrict to platforms (``paper``/``arena``/``mtgo``) — JOIN-side availability filter.
        limit: Maximum number of de-duplicated hits to return (default 10).
        include_owned: Also answer each hit's owned count and the collection's import time.
        owned_only: Keep the hits to cards the imported collection holds; also answers the
            counts, whatever ``include_owned`` says.

    Returns:
        A :class:`SemanticSearchResult` with ``status`` of ``ok`` / ``empty`` / ``invalid`` /
        ``index_unavailable`` (the ``card_vec`` index has not been built yet, or holds an older
        model's vectors) /
        ``database_not_initialized`` / ``collection_not_imported``.

    Raises:
        EmbeddingModelUnavailableError: If resolving ``embedder`` cannot load the model.
        sqlite3.DatabaseError: If the database file is unreadable or locked.

    Example:
        >>> from src.search import ConnectionFactory, get_embedder
        >>> conn = ConnectionFactory(db_path="./data/cards.db").get_connection()
        >>> result = semantic_search_cards(
        ...     conn, get_embedder(), "flying red dragon that deals damage",
        ...     colors=["R"], format="standard", limit=5,
        ... )
        >>> result.status  # doctest: +SKIP
        'ok'
    """
    # Empty/whitespace format would fire a malformed json_extract path — normalize to "no filter".
    if format is not None and not format.strip():
        format = None

    error = _validation_error(
        query=query,
        colors=colors,
        games=games,
        mana_value_min=mana_value_min,
        mana_value_max=mana_value_max,
        limit=limit,
    )
    if error is not None:
        return SemanticSearchResult(status="invalid", query=query, message=error)

    # Guard an un-imported database first: with no ``cards`` the user hasn't run the one-time
    # ``initialize_database`` step, so point there rather than at the index.
    if not is_database_initialized(conn):
        return SemanticSearchResult(
            status="database_not_initialized",
            query=query,
            message=DATABASE_NOT_INITIALIZED_MESSAGE,
        )

    # A build filling the index from empty is running or was cut off: the index holds only part of
    # the cards, so answering from it would silently miss the rest.
    if index_build_incomplete(conn):
        return SemanticSearchResult(
            status="index_unavailable",
            query=query,
            message=INDEX_BUILD_INCOMPLETE_MESSAGE,
        )

    # Guard the unbuilt/empty index BEFORE embedding: cards exist but ``card_vec`` has not been
    # built (it is built by ``build_search_index``, never committed). Surface a usable status so the
    # skills suite gets a build-the-index hint instead of a raw OperationalError (G3).
    if not index_is_populated(conn):
        return SemanticSearchResult(
            status="index_unavailable",
            query=query,
            message=INDEX_NOT_BUILT_MESSAGE,
        )
    # An index of an older model's vectors cannot be queried with this model's: a KNN across the
    # two dimensions fails inside sqlite-vec. Point at the build that recreates it.
    if index_is_stale(conn):
        return SemanticSearchResult(
            status="index_unavailable",
            query=query,
            message=INDEX_STALE_MESSAGE,
        )

    # The collection last, still before the model loads: counts or the filter need one imported.
    state = collection_state_on_connection(conn) if include_owned or owned_only else None
    if (include_owned or owned_only) and state is None:
        return SemanticSearchResult(
            status="collection_not_imported",
            query=query,
            message=COLLECTION_NOT_IMPORTED_MESSAGE,
        )
    note = owned_note(state.imported_at, owned_only) if state is not None else ""
    imported_at = state.imported_at if state is not None else None

    # Resolved only now, past every guard: loading the model is the expensive (first run: a
    # download) step, and an install whose index is not built yet must not pay it to learn that.
    resolved_embedder = embedder() if callable(embedder) else embedder
    query_vector = resolved_embedder.encode_query(query)
    hits = hybrid_search(
        conn,
        query_vector,
        limit=limit,
        colors=colors,
        color_mode=color_mode,
        mana_value_min=mana_value_min,
        mana_value_max=mana_value_max,
        format_legal=format,
        games=games,
        owned_only=owned_only,
    )

    # The search stopped at its widest window with the filters still short: say so, so the caller
    # knows to reach for ``search_cards`` rather than read the short list as the whole answer.
    cap_note = semantic_cap_note(len(hits)) if hits.cap_reached else ""
    if not hits:
        return SemanticSearchResult(
            status="empty",
            query=query,
            total_count=0,
            message=(
                "No cards matched the query and filters. Try a broader description or relax the "
                "filters (e.g. widen the mana range, drop a color, or remove the format filter)."
                f"{note}{cap_note}"
            ),
            collection_imported_at=imported_at,
        )

    counts = (
        owned_counts_on_connection(conn, (hit.oracle_id for hit in hits))
        if state is not None
        else {}
    )
    cards = [
        SemanticCardHit(
            card=CardSummary.model_validate(
                {
                    "id": hit.card_id,
                    "name": hit.name,
                    "mana_cost": hit.mana_cost or "",
                    "cmc": hit.cmc,
                    "type_line": hit.type_line,
                    "oracle_text": hit.oracle_text or "",
                    "colors": hit.colors,
                    "rarity": hit.rarity,
                    "set_code": hit.set_code,
                    "card_faces": hit.card_faces,
                }
            ),
            distance=hit.distance,
            owned_count=counts.get(hit.oracle_id) if state is not None else None,
        )
        for hit in hits
    ]
    logger.debug("semantic_search_cards: query=%r -> %d hits", query, len(cards))
    return SemanticSearchResult(
        status="ok",
        cards=cards,
        total_count=len(cards),
        query=query,
        message=(
            f"Found {len(cards)} cards semantically matching the query (nearest first)."
            f"{note}{cap_note}"
        ),
        collection_imported_at=imported_at,
    )
