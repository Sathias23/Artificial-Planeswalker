"""Structured card-search logic for the ``search_cards`` MCP tool.

Wraps the existing ``CardRepository.search_advanced`` 1:1 (D-1.4a): the tool holds
no SQL — it validates inputs gracefully, awaits the async repository, and projects
each result to a lightweight ``CardSummary`` (D-1.4e) so a single page stays small
for the LLM client. Stateless (D-1.4d): ``format``/``games``/``page`` are per-call
parameters; no search context is retained between calls. Ports the filter set and
the four ``color_mode`` semantics from the original PydanticAI agent's card-search tool while
dropping all presentation/session concerns (HTML, RunContext, session cursors,
the ``max_results`` alias).

With ``include_owned`` or ``owned_only`` the search also reads the imported collection: each card
carries its owned count and the answer the collection's import time, and ``owned_only`` keeps the
query to owned cards. Both fields are left out of the serialized answer whenever they are unset, so
a search that asks for neither answers with exactly the keys it always had (INV-3).
"""

import math
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.data.database import is_database_initialized
from src.data.repositories.card import CardRepository
from src.data.repositories.collection import CollectionRepository
from src.data.schemas.card import CardSummary
from src.mcp_server.tools.messages import (
    COLLECTION_NOT_IMPORTED_MESSAGE,
    DATABASE_NOT_INITIALIZED_MESSAGE,
    owned_note,
)

# Validation vocabularies. Colors are the WUBRG codes as stored on cards;
# rarity/games are matched case-insensitively against these canonical values.
_VALID_COLORS = frozenset({"W", "U", "B", "R", "G"})
_VALID_RARITIES = frozenset({"common", "uncommon", "rare", "mythic", "special", "bonus"})
_VALID_GAMES = frozenset({"paper", "arena", "mtgo"})
# Ceiling on the LLM-supplied page size, equal to the ``search_advanced`` clamp so an accepted
# value is never silently truncated.
_MAX_PAGE_SIZE = 50


class SearchCardSummary(CardSummary):
    """A search result's card summary, with the owned count when the search read the collection.

    Attributes:
        owned_count: With ``include_owned`` or ``owned_only``, how many copies of the card the
            imported collection holds (0 when it holds none); otherwise absent from the serialized
            answer. A subclass rather than a ``CardSummary`` field, so the companion's card
            schemas (``CardSummary`` inside ``DeckCardSummary``) gain nothing.
    """

    owned_count: int | None = Field(default=None, exclude_if=lambda value: value is None)


class CardSearchResult(BaseModel):
    """Structured result of an advanced card search.

    Attributes:
        status: ``ok`` (``cards`` populated), ``empty`` (a valid query with no
            matches), ``invalid`` (a filter value failed validation),
            ``database_not_initialized`` (no card data yet — run ``initialize_database``),
            ``collection_not_imported`` (asked for ``include_owned`` or ``owned_only`` with no
            collection imported — run ``import_collection``; no cards), or
            ``error`` (the card database could not be read — corrupt, unreadable or locked;
            ``message`` names the cause. Answered by the tool edge in ``tools/failures.py``).
        cards: The matching cards on this page as lightweight ``CardSummary``
            rows (empty unless ``status == "ok"``), each with ``owned_count`` when the search
            read the collection.
        total_count: Total number of matches across all pages.
        page: The 1-based page number reflected back to the caller.
        page_size: The effective page size (``search_advanced`` caps it at 50).
        total_pages: Total number of pages for the query.
        message: Human-facing summary — reports the bound and how to page, an
            adjust-your-filters hint when empty, or the bad value when invalid.
        collection_imported_at: When the search read the collection (``ok`` or ``empty`` with
            ``include_owned`` or ``owned_only``), when that collection was imported (UTC);
            otherwise absent.
    """

    status: Literal[
        "ok", "empty", "invalid", "database_not_initialized", "collection_not_imported", "error"
    ]
    cards: list[SearchCardSummary] = []
    total_count: int = 0
    page: int = 1
    page_size: int = 20
    total_pages: int = 0
    message: str
    collection_imported_at: datetime | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


def mana_bounds_error(mana_value_min: float | None, mana_value_max: float | None) -> str | None:
    """Reject a non-finite or negative mana bound before it reaches SQL (NaN never compares).

    Shared by the three search tools so every mana filter fails the same way.
    """
    for label, value in (("mana_value_min", mana_value_min), ("mana_value_max", mana_value_max)):
        if value is None:
            continue
        if not math.isfinite(value):
            return f"{label} must be a finite number (got {value})."
        if value < 0:
            return f"{label} must be >= 0 (got {value})."
    return None


def _validation_error(
    *,
    colors: list[str] | None,
    rarity: str | list[str] | None,
    games: list[str] | None,
    mana_value_min: float | None,
    mana_value_max: float | None,
    page: int,
    page_size: int,
) -> str | None:
    """Return a specific error message for the first invalid filter value, else ``None``.

    Validates the free-form filters that the MCP boundary cannot type-check
    (``color_mode`` is a ``Literal`` validated by FastMCP). Keeps the failure
    graceful and unit-testable: callers surface the message as ``status="invalid"``.
    """
    if colors:
        for color in colors:
            if color not in _VALID_COLORS:
                return f"Invalid color '{color}'. Valid colors are W, U, B, R, G."

    if rarity is not None:
        rarity_list = [rarity] if isinstance(rarity, str) else rarity
        for value in rarity_list:
            if value.lower() not in _VALID_RARITIES:
                return (
                    f"Invalid rarity '{value}'. Valid rarities are: "
                    "common, uncommon, rare, mythic, special, bonus."
                )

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

    if page < 1:
        return f"page must be >= 1 (got {page})."
    if page_size < 1:
        return f"page_size must be >= 1 (got {page_size})."
    if page_size > _MAX_PAGE_SIZE:
        return f"page_size must be <= {_MAX_PAGE_SIZE} (got {page_size})."

    return None


async def search_cards(
    session: AsyncSession,
    *,
    colors: list[str] | None = None,
    color_mode: Literal["any", "all", "exact", "at_most"] = "any",
    types: list[str] | None = None,
    keywords: list[str] | None = None,
    oracle_text: list[str] | None = None,
    mana_value_min: float | None = None,
    mana_value_max: float | None = None,
    rarity: str | list[str] | None = None,
    format: str | None = None,
    games: list[str] | None = None,
    page: int = 1,
    page_size: int = 20,
    include_owned: bool = False,
    owned_only: bool = False,
) -> CardSearchResult:
    """Search cards by relational filters and return a structured, paginated result.

    Validates inputs first (returning ``status="invalid"`` rather than raising),
    then delegates to ``CardRepository.search_advanced`` and projects each match
    to a lightweight ``CardSummary``. Stateless: every call is self-contained.

    Args:
        session: Async database session to query against.
        colors: Color codes (W/U/B/R/G) interpreted per ``color_mode``.
        color_mode: How ``colors`` is matched — ``any`` (has any), ``all`` (has
            all), ``exact`` (exactly these), ``at_most`` (subset of these).
        types: Type substrings to match in ``type_line`` (AND logic).
        keywords: Keywords to match in oracle text / keyword array (AND logic).
        oracle_text: Oracle-text phrases that must all appear (AND logic).
        mana_value_min: Inclusive minimum mana value (CMC).
        mana_value_max: Inclusive maximum mana value (CMC).
        rarity: A rarity, or list of rarities (OR logic), case-insensitive.
        format: Optional MTG format to restrict to legal cards (e.g. ``"standard"``).
        games: Optional platforms to filter by (``paper``/``arena``/``mtgo``).
        page: 1-based page number.
        page_size: Items per page (default 20, capped at 50 by the repository).
        include_owned: Also answer each card's owned count and the collection's import time.
        owned_only: Keep the search to cards the imported collection holds (the totals count
            owned cards only); also answers the counts, whatever ``include_owned`` says.

    Returns:
        A ``CardSearchResult`` with ``status`` of ``ok`` / ``empty`` / ``invalid`` /
        ``database_not_initialized`` (the card database hasn't been set up — run
        ``initialize_database``) / ``collection_not_imported`` (counts or the owned-only filter
        were asked and no collection is imported).
    """
    # Normalize degenerate inputs: empty rarity list would produce or_() with no args in the repo
    # (SQLAlchemy renders it as a false clause, silently filtering every row). Empty/whitespace
    # format bypasses the None guard in _apply_format_filter and fires a malformed JSON path.
    if isinstance(rarity, list) and not rarity:
        rarity = None
    if format is not None and not format.strip():
        format = None

    error = _validation_error(
        colors=colors,
        rarity=rarity,
        games=games,
        mana_value_min=mana_value_min,
        mana_value_max=mana_value_max,
        page=page,
        page_size=page_size,
    )
    if error is not None:
        return CardSearchResult(status="invalid", page=page, page_size=page_size, message=error)

    if not await is_database_initialized(session):
        return CardSearchResult(
            status="database_not_initialized",
            page=page,
            page_size=page_size,
            message=DATABASE_NOT_INITIALIZED_MESSAGE,
        )

    collection = CollectionRepository(session)
    state = await collection.get_collection_state() if include_owned or owned_only else None
    if (include_owned or owned_only) and state is None:
        return CardSearchResult(
            status="collection_not_imported",
            page=page,
            page_size=page_size,
            message=COLLECTION_NOT_IMPORTED_MESSAGE,
        )
    note = owned_note(state.imported_at, owned_only) if state is not None else ""
    imported_at = state.imported_at if state is not None else None

    repo = CardRepository(session)
    result = await repo.search_advanced(
        colors=colors,
        types=types,
        keywords=keywords,
        oracle_text_phrases=oracle_text,
        mana_value_min=mana_value_min,
        mana_value_max=mana_value_max,
        rarity=rarity,
        page=page,
        page_size=page_size,
        format_filter=format,
        games=games,
        color_mode=color_mode,
        owned_only=owned_only,
    )

    if not result.items:
        return CardSearchResult(
            status="empty",
            total_count=result.total_count,
            page=result.page,
            page_size=result.page_size,
            total_pages=result.total_pages,
            message=(
                "No cards matched the given filters. Try relaxing or adjusting them "
                "(e.g. widen the mana range, drop a color, or remove the format filter)."
                f"{note}"
            ),
            collection_imported_at=imported_at,
        )

    cards = [SearchCardSummary.model_validate(card) for card in result.items]
    if state is not None:
        counts = await collection.get_owned_counts(card.oracle_id for card in result.items)
        for summary, card in zip(cards, result.items, strict=True):
            summary.owned_count = counts[card.oracle_id]
    start = (result.page - 1) * result.page_size + 1
    end = start + len(cards) - 1
    message = (
        f"Showing cards {start}-{end} of {result.total_count} "
        f"(page {result.page}/{result.total_pages})."
    )
    if result.page < result.total_pages:
        message += f" Call again with page={result.page + 1} for more."
    message += note

    return CardSearchResult(
        status="ok",
        cards=cards,
        total_count=result.total_count,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
        message=message,
        collection_imported_at=imported_at,
    )
