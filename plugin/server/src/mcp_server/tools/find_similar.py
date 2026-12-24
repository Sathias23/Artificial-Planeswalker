"""Structured find-similar logic for the ``find_similar_cards`` MCP tool.

The **second sync search tool**. Unlike
``semantic_search_cards`` it **never embeds** — it takes a *seed card* (by ``card_name`` or
``card_id``), resolves it on ``cards`` over the sync sqlite-vec connection (the async session is
unreachable there, so the name path runs the shared resolver's statements compiled for SQLite),
reads that card's **already-stored** vector back via
:func:`~src.search.query.get_card_vector` (a primary-key point lookup, not an ``encode``), and
seeds :func:`~src.search.query.hybrid_search` with it. The seed's **whole Oracle
identity** is excluded (``exclude_oracle_id``) so the results are genuine alternatives — never the
seed plus its reprints. Optional relational filters (``format``/``colors``/``mana_value_*``/
``games``) compose into the same hybrid path. Each surviving :class:`~src.search.query.CardHit` is
projected to the shared :class:`~src.mcp_server.tools.semantic_search.SemanticCardHit`.

Like ``semantic_search_cards`` this is **synchronous** over a
:class:`~src.search.connection.ConnectionFactory` connection (the vector index is reachable only on
the sync sqlite-vec connection) and **stateless** (D5): ``format``/``games`` and every filter are
per-call parameters. Seed resolution by name is ``card_lookup``'s: the same statements, buckets and
``ambiguous`` wording.

With ``include_owned`` or ``owned_only`` the tool also reads the imported collection: the resolved
seed and each alternative carry their owned counts and the answer the collection's import time,
while an ``ambiguous`` seed's candidates carry none, as on the lookup. ``owned_only`` filters the
alternatives, never the seed, so an unowned seed still finds owned alternatives. Both fields are
left out of the serialized answer whenever they are unset (INV-3).
"""

import json
import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from src.data.models.card import CardModel
from src.data.repositories.card import resolve_name_on_connection
from src.data.repositories.collection import (
    collection_state_on_connection,
    owned_counts_on_connection,
)
from src.data.schemas.card import CardSummary
from src.mcp_server.tools.card_search import SearchCardSummary, mana_bounds_error
from src.mcp_server.tools.messages import (
    COLLECTION_NOT_IMPORTED_MESSAGE,
    DATABASE_NOT_INITIALIZED_MESSAGE,
    INDEX_BUILD_INCOMPLETE_MESSAGE,
    INDEX_NOT_BUILT_MESSAGE,
    INDEX_STALE_MESSAGE,
    ambiguous_lookup_message,
    owned_note,
    semantic_cap_note,
)
from src.mcp_server.tools.semantic_search import SemanticCardHit
from src.search.query import (
    ColorMode,
    decode_card_faces,
    get_card_vector,
    hybrid_search,
    index_is_populated,
    index_is_stale,
    is_database_initialized,
)
from src.search.schema import CARD_ID_COL, CARD_VEC_TABLE, index_build_incomplete

logger = logging.getLogger(__name__)

# Validation vocabularies (replicated from ``semantic_search.py`` so the modules stay decoupled —
# the colour / games codes are stable domain constants).
_VALID_COLORS = frozenset({"W", "U", "B", "R", "G"})
_VALID_GAMES = frozenset({"paper", "arena", "mtgo"})

# Upper bound on ``limit``: kept well under ``hybrid_search``'s first KNN window (200 vectors,
# widened once to 4,096 when the filters leave it short), so ``limit`` never starves the over-fetch.
# This also bounds the seed-printing exclusion, which consumes KNN slots before the limit is filled.
_MAX_LIMIT = 50

# The ``cards`` columns the seed resolver reads — id + oracle_id (the exclusion key) plus the
# lightweight ``CardSummary`` projection fields, in the order ``_summary_from_row`` reads them, and
# last the faces a multi-faced card's summary joins its mana cost and rules text from.
# The name path hands them to the shared resolver; the id path's point lookup names them in SQL.
_SEED_COLUMNS = (
    CardModel.id,
    CardModel.oracle_id,
    CardModel.name,
    CardModel.mana_cost,
    CardModel.cmc,
    CardModel.type_line,
    CardModel.oracle_text,
    CardModel.colors,
    CardModel.rarity,
    CardModel.set_code,
    CardModel.card_faces,
)
_SEED_COLUMN_SQL = ", ".join(column.key for column in _SEED_COLUMNS)


class SimilarCardsResult(BaseModel):
    """Structured result of a find-similar query.

    Attributes:
        status: ``ok`` (``cards`` populated), ``empty`` (seed resolved/indexed but nothing survived
            the filters/exclusion), ``invalid`` (a parameter failed validation), ``not_found`` (the
            seed matched no card, or matched a card that isn't in the semantic index: a non-game
            card, which the index leaves out, or a card added since the last build), or
            ``ambiguous`` (the name matched multiple distinct Oracle cards — see ``matches``),
            ``index_unavailable`` (the ``card_vec`` semantic index has not been built yet, or
            was built by an older embedding model),
            ``database_not_initialized`` (no card data yet), ``collection_not_imported`` (asked
            for ``include_owned`` or ``owned_only`` with no collection imported — run
            ``import_collection``; no cards and no seed), or ``error`` (the card database or the
            sqlite-vec extension could not be used — ``message`` names which; answered by the tool
            edge in ``tools/failures.py``).
        cards: The ranked alternatives, nearest-first (empty unless ``status == "ok"``).
        total_count: Number of alternatives returned (after oracle de-dup, exclusion, ``limit``).
        seed: The resolved seed card. Echoed back for ``ok`` and ``empty`` (seed found and
            indexed). Also populated for the "found but not yet indexed" ``not_found`` sub-case
            (the card exists in ``cards`` but has no ``card_vec`` row — the caller can use it to
            confirm which card was matched). ``None`` for ``not_found`` when the name/id could not
            be resolved at all, and for ``ambiguous`` (use ``matches`` instead). Carries
            ``owned_count`` when the tool read the collection.
        matches: Candidate seed cards when ``status == "ambiguous"`` (one per distinct Oracle id),
            so the caller can re-invoke with a specific ``card_id``. Never carry an owned count.
        message: Human-facing summary — a count of alternatives, an adjust-your-filters hint, the
            disambiguation prompt, or the offending value when invalid.
        collection_imported_at: When the tool read the collection (a resolved seed with
            ``include_owned`` or ``owned_only``: ``ok``, ``empty``, or the seed-echoing
            ``not_found``), when that collection was imported (UTC); otherwise absent.
    """

    status: Literal[
        "ok",
        "empty",
        "invalid",
        "not_found",
        "ambiguous",
        "index_unavailable",
        "database_not_initialized",
        "collection_not_imported",
        "error",
    ]
    cards: list[SemanticCardHit] = []
    total_count: int = 0
    seed: SearchCardSummary | None = None
    matches: list[CardSummary] = []
    message: str
    collection_imported_at: datetime | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


@dataclass(frozen=True)
class _SeedResolution:
    """Outcome of resolving a seed identifier to a card (internal to this module)."""

    status: Literal["found", "not_found", "ambiguous"]
    card_id: str | None = None
    oracle_id: str | None = None
    summary: SearchCardSummary | None = None
    matches: list[CardSummary] = field(default_factory=list)
    message: str = ""


def _decode_colors(raw: str | None) -> list[str]:
    """Decode the nullable ``cards.colors`` JSON-text column to a ``list[str]``.

    ``None`` / empty / a JSON ``null`` all coerce to ``[]``.
    """
    if not raw:
        return []
    value: list[str] | None = json.loads(raw)
    return value if value is not None else []


def _summary_from_row[SummaryT: CardSummary](row: Any, model: type[SummaryT]) -> SummaryT:
    """Build a lightweight ``model`` summary from a :data:`_SEED_COLUMNS` row (positional).

    The default tuple row factory is in use (``ConnectionFactory`` does not set ``row_factory``),
    so columns are indexed positionally. ``CardSummary``'s validators coerce a NULL
    ``mana_cost`` / ``oracle_text`` to ``""`` and fill an empty one from ``card_faces``;
    ``colors`` and ``card_faces`` are decoded from JSON text here. The resolved seed is built as
    a :class:`SearchCardSummary` (it may carry an owned count), the candidates as plain
    :class:`CardSummary`.
    """
    return model.model_validate(
        {
            "id": row[0],
            "name": row[2],
            "mana_cost": row[3],
            "cmc": row[4],
            "type_line": row[5],
            "oracle_text": row[6],
            "colors": _decode_colors(row[7]),
            "rarity": row[8],
            "set_code": row[9],
            "card_faces": decode_card_faces(row[10]),
        }
    )


def _validation_error(
    *,
    card_name: str | None,
    card_id: str | None,
    colors: list[str] | None,
    games: list[str] | None,
    mana_value_min: float | None,
    mana_value_max: float | None,
    limit: int,
) -> str | None:
    """Return a specific message for the first invalid input, else ``None``.

    Guards the inputs the MCP boundary cannot type-check. ``card_name`` / ``card_id`` are expected
    already normalized (blank → ``None``) by the caller, so the exactly-one rule is a plain
    None-check. The filter checks mirror ``semantic_search``. Keeps failures graceful and
    unit-testable — callers surface the message as ``status="invalid"``.
    """
    has_name = card_name is not None
    has_id = card_id is not None
    if has_name == has_id:
        if has_name and has_id:
            return "Provide exactly one of card_name or card_id, not both."
        return (
            "Provide exactly one of card_name or card_id (the seed card to find alternatives to)."
        )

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


def _resolve_seed(
    conn: sqlite3.Connection, card_name: str | None, card_id: str | None
) -> _SeedResolution:
    """Resolve a seed identifier to ``(card_id, oracle_id, CardSummary)`` on ``cards``.

    By ``card_id``: a primary-key point lookup (``not_found`` if absent). By ``card_name``: the
    shared resolver's statements (:func:`~src.data.repositories.card.resolve_name_on_connection`),
    so the seed resolves exactly as ``lookup_card_by_name`` would: a ``COLLATE NOCASE`` match on
    ``name`` OR ``printed_name`` (index-served, first printing by id), then a literal substring
    match, one candidate per Oracle id, in name order, at most ten — bucketed ``not_found`` (0) /
    ``found`` (1) / ``ambiguous`` (>1). Every value is bound as a parameter. Assumes the inputs
    were normalized + validated (exactly one of ``card_name`` / ``card_id`` non-``None``).

    One departure from ``lookup_card_by_name``: when the exact match is a card the index does not
    hold, another exact match it does hold wins (:func:`_indexed_exact_match`). A token, emblem or
    other non-game card can share its name with a playable card (Darkstar Augur, Inferno), and the
    first by id may be the non-game one, which is never indexed; without this the seed would answer
    ``not_found`` for a playable card the index holds.

    Args:
        conn: The sync sqlite-vec ``ConnectionFactory`` connection (also sees ``cards``).
        card_name: The seed name (exact-or-partial), or ``None`` when resolving by id.
        card_id: The seed printing id, or ``None`` when resolving by name.

    Returns:
        A :class:`_SeedResolution` describing the outcome.
    """
    if card_id is not None:
        row = conn.execute(
            f"SELECT {_SEED_COLUMN_SQL} FROM cards WHERE id = ?", (card_id,)
        ).fetchone()
        if row is None:
            return _SeedResolution(
                status="not_found",
                message=(
                    f"No card found with id '{card_id}'. "
                    "Check the id, or look the card up by name first."
                ),
            )
        return _SeedResolution(
            status="found",
            card_id=row[0],
            oracle_id=row[1],
            summary=_summary_from_row(row, SearchCardSummary),
        )

    assert card_name is not None  # guaranteed by _validation_error before call
    resolution = resolve_name_on_connection(conn, card_name, _SEED_COLUMNS)
    if resolution.card is not None:
        only = resolution.card
        if not _is_indexed(conn, only[0]):
            only = _indexed_exact_match(conn, card_name.strip()) or only
        return _SeedResolution(
            status="found",
            card_id=only[0],
            oracle_id=only[1],
            summary=_summary_from_row(only, SearchCardSummary),
        )
    if not resolution.matches:
        return _SeedResolution(
            status="not_found",
            message=(
                f"No card found matching '{card_name}'. Check the spelling or try a different name."
            ),
        )
    return _SeedResolution(
        status="ambiguous",
        matches=[_summary_from_row(row, CardSummary) for row in resolution.matches],
        message=ambiguous_lookup_message(card_name, resolution, card_id_hint=True),
    )


def _is_indexed(conn: sqlite3.Connection, card_id: str) -> bool:
    """Whether ``card_vec`` holds a vector for ``card_id`` (a primary-key point lookup)."""
    row = conn.execute(
        f"SELECT 1 FROM {CARD_VEC_TABLE} WHERE {CARD_ID_COL} = ?", (card_id,)
    ).fetchone()
    return row is not None


def _indexed_exact_match(conn: sqlite3.Connection, name: str) -> Any | None:
    """The first card by id whose ``name`` or ``printed_name`` is ``name`` (``NOCASE``) and that
    the index holds, or ``None``. Exact matches are few (one row per Oracle card that shares the
    name), so each is checked with a point lookup."""
    rows = conn.execute(
        f"SELECT {_SEED_COLUMN_SQL} FROM cards "
        "WHERE name = ? COLLATE NOCASE OR printed_name = ? COLLATE NOCASE ORDER BY id",
        (name, name),
    ).fetchall()
    return next((row for row in rows if _is_indexed(conn, row[0])), None)


def find_similar_cards(
    conn: sqlite3.Connection,
    *,
    card_name: str | None = None,
    card_id: str | None = None,
    colors: list[str] | None = None,
    color_mode: ColorMode = "any",
    mana_value_min: float | None = None,
    mana_value_max: float | None = None,
    format: str | None = None,
    games: list[str] | None = None,
    limit: int = 10,
    include_owned: bool = False,
    owned_only: bool = False,
) -> SimilarCardsResult:
    """Find cards similar to a seed card by its **stored** vector, excluding the seed's own oracle.

    Resolves the seed (``card_name`` **or** ``card_id``, exactly one) on ``cards``, reads
    that card's already-stored embedding back via :func:`~src.search.query.get_card_vector` (a
    point lookup — **no embedding happens**), and seeds :func:`~src.search.query.hybrid_search` with
    it while excluding the seed's whole ``oracle_id`` so the results are genuine alternatives. Any
    optional relational filters compose into the same hybrid path. Validates first (returning
    ``status="invalid"`` rather than raising) and never surfaces an exception for a
    missing / ambiguous / unindexed seed. Stateless: every call is self-contained.

    Args:
        conn: A sync ``sqlite3.Connection`` from
            :class:`~src.search.connection.ConnectionFactory` (sqlite-vec loaded; sees both
            ``card_vec`` and ``cards`` in the single DB file).
        card_name: The seed card's name (exact-or-fuzzy) — provide this OR ``card_id``, not both.
        card_id: The seed card's printing id — provide this OR ``card_name``, not both.
        colors: Colour codes (W/U/B/R/G) matched per ``color_mode`` (vec0 metadata pre-filter).
        color_mode: How ``colors`` is matched — ``any`` / ``all`` / ``exact`` / ``at_most``.
        mana_value_min: Inclusive minimum mana value (floored to int in the pre-filter).
        mana_value_max: Inclusive maximum mana value (ceiled to int in the pre-filter).
        format: Restrict alternatives to cards legal in this MTG format (JOIN-side legality
            post-filter); empty/whitespace is normalized to ``None``.
        games: Restrict to platforms (``paper``/``arena``/``mtgo``) — JOIN-side availability filter.
        limit: Maximum number of alternatives to return (default 10).
        include_owned: Also answer the seed's and each alternative's owned count and the
            collection's import time (an ``ambiguous`` seed's candidates carry none).
        owned_only: Keep the alternatives to cards the imported collection holds (the seed need
            not be owned); also answers the counts, whatever ``include_owned`` says.

    Returns:
        A :class:`SimilarCardsResult` with ``status`` of ``ok`` / ``empty`` / ``invalid`` /
        ``not_found`` / ``ambiguous`` / ``index_unavailable`` (the ``card_vec`` index is not built)
        / ``collection_not_imported``.

    Example:
        >>> from src.search import ConnectionFactory
        >>> conn = ConnectionFactory(db_path="./data/cards.db").get_connection()
        >>> result = find_similar_cards(conn, card_name="Glorybringer", format="standard", limit=5)
        >>> result.status  # doctest: +SKIP
        'ok'
    """
    # Normalize identifiers: blank / whitespace counts as "not provided".
    card_name = card_name.strip() if card_name is not None else None
    card_name = card_name or None
    card_id = card_id.strip() if card_id is not None else None
    card_id = card_id or None
    # Empty/whitespace format would fire a malformed json_extract path — normalize to "no filter".
    if format is not None and not format.strip():
        format = None

    error = _validation_error(
        card_name=card_name,
        card_id=card_id,
        colors=colors,
        games=games,
        mana_value_min=mana_value_min,
        mana_value_max=mana_value_max,
        limit=limit,
    )
    if error is not None:
        return SimilarCardsResult(status="invalid", message=error)

    # Guard an un-imported database first: with no ``cards`` the user hasn't run the one-time
    # ``initialize_database`` step, so point there rather than at the index.
    if not is_database_initialized(conn):
        return SimilarCardsResult(
            status="database_not_initialized", message=DATABASE_NOT_INITIALIZED_MESSAGE
        )

    # A build filling the index from empty is running or was cut off: the index holds only part of
    # the cards, so the alternatives would silently miss the rest.
    if index_build_incomplete(conn):
        return SimilarCardsResult(
            status="index_unavailable", message=INDEX_BUILD_INCOMPLETE_MESSAGE
        )

    # Guard the unbuilt/empty index up front: without ``card_vec`` the seed still resolves on the
    # ``cards`` table, but ``get_card_vector`` would then raise a raw OperationalError. Surface a
    # build-the-index hint instead so the skills suite stays graceful (G3).
    if not index_is_populated(conn):
        return SimilarCardsResult(status="index_unavailable", message=INDEX_NOT_BUILT_MESSAGE)
    # An older model's vectors are not comparable with what the next build writes: rebuild first.
    if index_is_stale(conn):
        return SimilarCardsResult(status="index_unavailable", message=INDEX_STALE_MESSAGE)

    # Before the seed resolves: an answer that cannot read the collection names no seed.
    state = collection_state_on_connection(conn) if include_owned or owned_only else None
    if (include_owned or owned_only) and state is None:
        return SimilarCardsResult(
            status="collection_not_imported", message=COLLECTION_NOT_IMPORTED_MESSAGE
        )
    imported_at = state.imported_at if state is not None else None

    seed = _resolve_seed(conn, card_name, card_id)
    if seed.status == "not_found":
        return SimilarCardsResult(status="not_found", message=seed.message)
    if seed.status == "ambiguous":
        return SimilarCardsResult(status="ambiguous", matches=seed.matches, message=seed.message)

    # seed.status == "found" — all three fields are guaranteed by _resolve_seed, but guard
    # explicitly rather than assert so python -O cannot strip the check.
    if seed.card_id is None or seed.oracle_id is None or seed.summary is None:
        return SimilarCardsResult(
            status="not_found",
            message="Seed resolution returned an inconsistent state. Please try again.",
        )

    vector = get_card_vector(conn, seed.card_id)
    if vector is None:
        # Nothing was searched, so the note only dates the seed's count, whatever owned_only says.
        seed_note = ""
        if state is not None:
            counted = owned_counts_on_connection(conn, [seed.oracle_id])
            seed.summary.owned_count = counted[seed.oracle_id]
            seed_note = owned_note(state.imported_at, False)
        return SimilarCardsResult(
            status="not_found",
            seed=seed.summary,
            message=(
                f"Found '{seed.summary.name}' but it isn't in the semantic index, so similar cards "
                "can't be computed. Non-game cards (tokens, emblems, memorabilia, Vanguard, "
                "planes, schemes and the like) are never indexed; any other card is indexed by "
                f"the next `build_search_index`.{seed_note}"
            ),
            collection_imported_at=imported_at,
        )

    hits = hybrid_search(
        conn,
        vector,
        limit=limit,
        colors=colors,
        color_mode=color_mode,
        mana_value_min=mana_value_min,
        mana_value_max=mana_value_max,
        format_legal=format,
        games=games,
        exclude_oracle_id=seed.oracle_id,
        owned_only=owned_only,
    )

    # The search stopped at its widest window with the filters still short: say so, so the caller
    # knows to reach for ``search_cards`` rather than read the short list as the whole answer.
    cap_note = semantic_cap_note(len(hits)) if hits.cap_reached else ""
    note = owned_note(state.imported_at, owned_only) if state is not None else ""
    counts: dict[str, int] = {}
    if state is not None:
        # One read for the seed and every alternative.
        counts = owned_counts_on_connection(
            conn, [seed.oracle_id, *(hit.oracle_id for hit in hits)]
        )
        seed.summary.owned_count = counts[seed.oracle_id]
    if not hits:
        return SimilarCardsResult(
            status="empty",
            seed=seed.summary,
            total_count=0,
            message=(
                f"Found '{seed.summary.name}' but no other cards survived the filters. Try "
                "relaxing them (widen the mana range, drop a color, or remove the format filter)."
                f"{note}{cap_note}"
            ),
            collection_imported_at=imported_at,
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
            owned_count=counts[hit.oracle_id] if state is not None else None,
        )
        for hit in hits
    ]
    logger.debug("find_similar_cards: seed=%r -> %d alternatives", seed.summary.name, len(cards))
    return SimilarCardsResult(
        status="ok",
        cards=cards,
        total_count=len(cards),
        seed=seed.summary,
        message=(
            f"Found {len(cards)} cards similar to '{seed.summary.name}' (nearest first)."
            f"{note}{cap_note}"
        ),
        collection_imported_at=imported_at,
    )
