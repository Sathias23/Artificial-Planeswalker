"""The ``report_set_coverage`` MCP tool: how much of each booster set the operator owns.

Answers "which packs should I buy to get new cards?": for a format, every released set sold in
packs, with how many of its cards the imported collection holds, least-owned first by default.
Which sets belong to the format and the ranking are :mod:`src.logic.set_coverage`; the per-rarity
counts are one query (:meth:`~src.data.repositories.card_set.CardSetRepository.get_set_tallies`).
This module validates the inputs, answers the not-ready cases and shapes the report.

**Owned means owned in any printing.** The collection records cards, not printings, so a card
counts as owned in every set whose packs hold it. That is the question asked (a reprint the
operator already has is not a new card), but it means the report cannot say how many packs of a
set were opened; the message says so. Nor does it work out the odds of a new card in a pack, which
depend on the rarities in it: ``by_rarity`` is there for that.
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Final, Literal

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.data.database import is_database_initialized
from src.data.repositories.card_set import CardSetRepository
from src.data.repositories.collection import CollectionRepository
from src.logic.deck_validator import KNOWN_FORMATS
from src.logic.set_coverage import CoverageOrder, SetCoverage, rank_set_coverage
from src.mcp_server.tools.messages import (
    COLLECTION_NOT_IMPORTED_MESSAGE,
    DATABASE_NOT_INITIALIZED_MESSAGE,
    SET_DATA_MISSING_MESSAGE,
)

_VALID_GAMES: Final = frozenset({"paper", "arena", "mtgo"})
#: The most sets one report lists; a wide format has well over a hundred.
MAX_SETS: Final = 100


class RarityCoverageSummary(BaseModel):
    """One rarity's line in a set's coverage.

    Attributes:
        rarity: The rarity in this set.
        cards: Cards of that rarity in the set's packs that are playable in the format.
        owned: How many of them the collection holds at least one copy of.
    """

    rarity: str
    cards: int
    owned: int


class SetCoverageSummary(BaseModel):
    """One set's coverage. Every count is of distinct cards playable in the format.

    Attributes:
        set_code: Scryfall's set code.
        set_name: The set's name.
        set_type: Scryfall's set type. ``alchemy`` marks an Arena Alchemy set, whose packs take
            their commons from the set it follows; only the Alchemy cards are counted.
        released_at: Its release date, ISO.
        cards: Cards in the set's packs, basic lands left out.
        owned: How many the collection holds at least one copy of, in any printing.
        missing: The rest: the cards a pack of this set could newly add.
        percent_owned: ``owned`` as a percentage of ``cards``, to one decimal place.
        by_rarity: The same counts by rarity, commons first.
    """

    set_code: str
    set_name: str
    set_type: str
    released_at: str
    cards: int
    owned: int
    missing: int
    percent_owned: float
    by_rarity: list[RarityCoverageSummary]


class SetCoverageResult(BaseModel):
    """Structured result of a set-coverage report.

    Attributes:
        status: ``ok`` (``sets`` populated), ``empty`` (no set sold in packs belongs to the format
            on those platforms), ``invalid`` (an argument failed validation),
            ``database_not_initialized`` (no card data yet — run ``initialize_database``),
            ``collection_not_imported`` (run ``import_collection``), ``set_data_missing`` (the
            card data predates set tracking — run ``initialize_database`` with ``update=true``) or
            ``error`` (the card database could not be read; ``message`` names the cause).
        format: The format reported on, lower-cased.
        games: The platforms counted, or ``None`` for all.
        order: The ranking used.
        sets: The ranked sets, at most ``limit``.
        total_sets: How many sets qualified, listed or not.
        message: Human-facing summary.
        collection_imported_at: With ``ok`` or ``empty``, when the collection was imported (UTC).
    """

    status: Literal[
        "ok",
        "empty",
        "invalid",
        "database_not_initialized",
        "collection_not_imported",
        "set_data_missing",
        "error",
    ]
    format: str = ""
    games: list[str] | None = None
    order: CoverageOrder = "least_owned"
    sets: list[SetCoverageSummary] = Field(default_factory=list)
    total_sets: int = 0
    message: str
    collection_imported_at: datetime | None = None


def _validation_error(format: str, games: Sequence[str] | None, limit: int) -> str | None:
    """A message for the first invalid argument, else ``None``."""
    if format not in KNOWN_FORMATS:
        return f"Unknown format '{format}'. Known formats: {', '.join(sorted(KNOWN_FORMATS))}."
    for game in games or ():
        if game not in _VALID_GAMES:
            return f"Invalid game '{game}'. Valid games are: paper, arena, mtgo."
    if not 1 <= limit <= MAX_SETS:
        return f"limit must be between 1 and {MAX_SETS} (got {limit})."
    return None


def _summary(coverage: SetCoverage) -> SetCoverageSummary:
    """The wire shape of one set's coverage."""
    return SetCoverageSummary(
        set_code=coverage.set_code,
        set_name=coverage.set_name,
        set_type=coverage.set_type,
        released_at=coverage.released_at,
        cards=coverage.cards,
        owned=coverage.owned,
        missing=coverage.missing,
        percent_owned=round(100 * coverage.owned_share, 1),
        by_rarity=[
            RarityCoverageSummary(rarity=line.rarity, cards=line.cards, owned=line.owned)
            for line in coverage.by_rarity
        ],
    )


async def report_set_coverage(
    session: AsyncSession,
    format: str,
    *,
    games: list[str] | None = None,
    order: CoverageOrder = "least_owned",
    limit: int = 30,
) -> SetCoverageResult:
    """Rank a format's booster sets by how much of each the imported collection holds.

    Args:
        session: Async database session.
        format: The format whose sets are reported (case and surrounding spaces ignored).
        games: Platforms to count (``paper``/``arena``/``mtgo``); ``None`` or empty for all.
        order: ``least_owned`` (default) or ``most_owned`` first.
        limit: The most sets to list, 1 to :data:`MAX_SETS`.

    Returns:
        A :class:`SetCoverageResult`.
    """
    format = format.strip().lower()
    games = games or None

    def answer(
        status: Literal[
            "ok",
            "empty",
            "invalid",
            "database_not_initialized",
            "collection_not_imported",
            "set_data_missing",
        ],
        message: str,
        ranked: Sequence[SetCoverage] = (),
        imported_at: datetime | None = None,
    ) -> SetCoverageResult:
        return SetCoverageResult(
            status=status,
            format=format,
            games=games,
            order=order,
            sets=[_summary(coverage) for coverage in ranked[:limit]],
            total_sets=len(ranked),
            message=message,
            collection_imported_at=imported_at,
        )

    error = _validation_error(format, games, limit)
    if error is not None:
        return answer("invalid", error)
    if not await is_database_initialized(session):
        return answer("database_not_initialized", DATABASE_NOT_INITIALIZED_MESSAGE)
    state = await CollectionRepository(session).get_collection_state()
    if state is None:
        return answer("collection_not_imported", COLLECTION_NOT_IMPORTED_MESSAGE)
    repo = CardSetRepository(session)
    if not await repo.has_sets():
        return answer("set_data_missing", SET_DATA_MISSING_MESSAGE)

    tallies = await repo.get_set_tallies(
        format=format, games=games, released_by=datetime.now(UTC).date()
    )
    ranked = rank_set_coverage(tallies, order)
    where = f"{format} on {' or '.join(games)}" if games else format
    if not ranked:
        return answer(
            "empty", f"No released set sold in packs belongs to {where}.", (), state.imported_at
        )

    first = ranked[0]
    shown = min(limit, len(ranked))
    more = "raise `limit`" if limit < MAX_SETS else "pass the other `order` or narrow `games`"
    listed = "" if shown == len(ranked) else f" Showing {shown}; {more} for more."
    message = (
        f"{len(ranked)} set(s) in {where}, {order.replace('_', ' ')} first: you own "
        f"{first.owned} of {first.cards} cards in {first.set_name} "
        f"({100 * first.owned_share:.1f}%).{listed} A card counts as owned in every set that "
        "holds it, whichever printing you have, so this shows how much of each set you own, not "
        "how many packs you have opened. From the collection imported at "
        f"{state.imported_at.isoformat()}."
    )
    return answer("ok", message, ranked, state.imported_at)
