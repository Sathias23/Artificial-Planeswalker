"""FastMCP server builder for Artificial-Planeswalker.

Constructs the ``FastMCP`` server and registers the tool surface. The card and deck tools are
``async def`` and ``await`` the async ``src/data`` repositories directly on the FastMCP event
loop, closing over a ``session_factory`` so the server is test-injectable; the default factory
reuses the data-layer engine.

The search tools' helpers are **sync** because the vector index is reachable only on the sync
``sqlite-vec`` ``ConnectionFactory`` connection; the async aiosqlite engine never loads the
extension. FastMCP calls a sync tool inline on its event loop (it does not threadpool them), so
each of these tools is an ``async def`` closure that runs its helper, connection acquisition
included, in ``asyncio.to_thread``; otherwise a five-minute index build would stall every other
call and the MCP ping. The per-thread sqlite-vec connection is taken on the worker thread, never on
the loop thread (NFR6). ``semantic_search_cards`` also closes over an optional ``embedder`` (a test
seam; the production embedder is resolved lazily inside the worker via :func:`get_embedder`, never
at build time); ``find_similar_cards`` is seeded by a card's **stored** vector and never embeds.

``initialize_database`` (the one-time Scryfall import a packaged install depends on, since it ships
no data) and ``build_search_index`` offload their heavy passes the same way. Every card/deck tool
guards an un-imported database with a ``database_not_initialized`` status that points at
``initialize_database`` rather than leaking a raw "no such table" error.

What a helper cannot guard is the work before its own ``try``, so every database-backed tool
(the session tools and the three sqlite-vec tools; not ``initialize_database``, which catches its
own failures, nor the companion push tools and ``companion_status``, which read no database) runs
under one edge guard (``tools/failures.py``): a corrupt, unreadable or locked ``cards.db``, a
missing sqlite-vec extension or an embedding model that cannot load answers the tool's own
``status="error"``. A failure the edge catches carries the driver's or loader's own reason in its
message; one a helper's own ``DatabaseError`` arm catches (the analysis tools, the deck writes,
assess/compare) carries that helper's generic database-error message. Only those failures: a
``ProgrammingError`` or any other exception is a bug and still surfaces as an MCP error.

``view_deck`` renders a saved deck to a self-contained HTML page and best-effort opens it in the
host's browser (the file path is always returned, so a headless host degrades gracefully). **It is
deprecated (AD-15)**: the companion app superseded it, ``src/viewer`` is frozen, and nothing new is
built on it.

The ``companion_*`` tools reach the companion backend through the leaf client
(``src/companion/client.py``), importable from this package by design (AD-3): it reaches only
``httpx`` and ``pydantic``, so a stdio session never transitively loads a web framework. Like every
other tool they never raise: a companion that is closed, restarting or wedged is a ``status``, not
an exception (FR-12).

Registration is transport-agnostic: the transport string is selected only at the entry point
(``src/mcp_server/__main__.py``), never here.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.companion.client import aclose_shared_client
from src.companion.client import notify_deck_changed as _notify_deck_changed
from src.companion.contracts import (
    GroupsPayload,
    SuggestionsPayload,
    SwapsPayload,
    TierListPayload,
)
from src.data.database import create_engine, create_session_factory
from src.mcp_server.tools.assess_deck_power import AssessDeckPowerResult
from src.mcp_server.tools.assess_deck_power import (
    assess_deck_power as _assess_deck_power_helper,
)
from src.mcp_server.tools.build_search_index import BuildSearchIndexResult
from src.mcp_server.tools.build_search_index import build_search_index as _build_search_index_helper
from src.mcp_server.tools.card_lookup import CardLookupResult, lookup_card
from src.mcp_server.tools.card_search import CardSearchResult
from src.mcp_server.tools.card_search import search_cards as _search_cards_helper
from src.mcp_server.tools.collection_import import CollectionImportResult
from src.mcp_server.tools.collection_import import (
    import_collection as _import_collection_helper,
)
from src.mcp_server.tools.companion import (
    CompanionStatusResult,
    SetActiveDeckResult,
    ShowGroupsResult,
    ShowSuggestionsResult,
    ShowSwapsResult,
    ShowTierListResult,
)
from src.mcp_server.tools.companion import companion_status as _companion_status_helper
from src.mcp_server.tools.companion import set_active_deck as _set_active_deck_helper
from src.mcp_server.tools.companion import set_active_deck_error as _set_active_deck_error
from src.mcp_server.tools.companion import show_groups as _show_groups_helper
from src.mcp_server.tools.companion import show_suggestions as _show_suggestions_helper
from src.mcp_server.tools.companion import show_swaps as _show_swaps_helper
from src.mcp_server.tools.companion import show_tier_list as _show_tier_list_helper
from src.mcp_server.tools.compare_deck_power import CompareDeckPowerResult
from src.mcp_server.tools.compare_deck_power import (
    compare_deck_power as _compare_deck_power_helper,
)
from src.mcp_server.tools.deck_analysis import (
    ManaCurveResult,
    SynergyResult,
    ValidateDeckResult,
)
from src.mcp_server.tools.deck_analysis import analyze_mana_curve as _analyze_mana_curve_helper
from src.mcp_server.tools.deck_analysis import detect_synergies as _detect_synergies_helper
from src.mcp_server.tools.deck_analysis import validate_deck as _validate_deck_helper
from src.mcp_server.tools.deck_import import DeckImportResult
from src.mcp_server.tools.deck_import import import_decklist as _import_decklist_helper
from src.mcp_server.tools.deck_management import (
    DeckCardResult,
    DeckDeleteResult,
    DeckListResult,
    DeckMetadataUpdate,
    DeckResult,
)
from src.mcp_server.tools.deck_management import add_card_to_deck as _add_card_to_deck_helper
from src.mcp_server.tools.deck_management import clone_deck as _clone_deck_helper
from src.mcp_server.tools.deck_management import create_deck as _create_deck_helper
from src.mcp_server.tools.deck_management import delete_deck as _delete_deck_helper
from src.mcp_server.tools.deck_management import list_decks as _list_decks_helper
from src.mcp_server.tools.deck_management import load_deck as _load_deck_helper
from src.mcp_server.tools.deck_management import (
    remove_card_from_deck as _remove_card_from_deck_helper,
)
from src.mcp_server.tools.deck_management import set_card_quantity as _set_card_quantity_helper
from src.mcp_server.tools.deck_management import update_deck as _update_deck_helper
from src.mcp_server.tools.failures import answer_infrastructure_failures
from src.mcp_server.tools.find_similar import SimilarCardsResult
from src.mcp_server.tools.find_similar import find_similar_cards as _find_similar_helper
from src.mcp_server.tools.initialize_database import InitializeDatabaseResult
from src.mcp_server.tools.initialize_database import (
    initialize_database as _initialize_database_helper,
)
from src.mcp_server.tools.semantic_search import SemanticSearchResult
from src.mcp_server.tools.semantic_search import semantic_search_cards as _semantic_search_helper
from src.mcp_server.tools.set_coverage import SetCoverageResult
from src.mcp_server.tools.set_coverage import report_set_coverage as _report_set_coverage_helper
from src.mcp_server.tools.view_deck import ViewDeckResult
from src.mcp_server.tools.view_deck import view_deck as _view_deck_helper
from src.search import ConnectionFactory, Embedder, get_embedder

logger = logging.getLogger(__name__)


async def _emit_deck_changed(deck_id: str | None) -> None:
    """Tell the companion a deck's contents changed, after the commit and never inside it.

    The one wire between the deck-mutation tools and the shared notifier
    (:func:`src.companion.client.notify_deck_changed`). Each mutation wrapper awaits this *after*
    its guarded ``_in_session`` call has returned (the session block lives inside it), so every
    commit has landed and the pooled connection is released before the up-to-~1 s notify window
    opens, and only when its result proves a write actually happened. A plain bounded await, never a
    detached task (``create_task``/``ensure_future``/``TaskGroup``/``gather`` are banned on this
    path: a task outliving the tool call can be torn down before it runs, silently losing the
    event). The outcome never alters the tool's own result; the notifier never raises (AD-9), and
    all this function does with the :class:`~src.companion.client.PushOutcome` is debug-log it.

    **The accepted staleness window (AD-9, ``ARCHITECTURE-SPINE.md:211``)**, stated at both sites
    that swallow (here and on :func:`src.companion.client.notify_deck_changed`), so an amendment
    starts at the spine and changes both. When this emit does not land, the database has already
    changed and the glass has not heard about it: the deck view is **stale until the next event or
    a WebSocket reconnect**, and that is expected behaviour, not a defect to repair here.
    Out-of-band change detection is FR-16's, and until it ships the UI shows **no staleness
    warning of any kind** (``EXPERIENCE.md``'s Flow 1 failure path states the same promise).
    Nothing in this function may grow a retry loop, a queue, a status field or a user-visible
    warning to close that window; the mutation's own result stays identical either way.
    """
    outcome = await _notify_deck_changed(deck_id)
    logger.debug(
        "deck_changed emit for deck_id=%s -> %s (clients=%s)",
        deck_id,
        outcome.outcome,
        outcome.clients,
    )


def build_server(
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    connection_factory: ConnectionFactory | None = None,
    embedder: Embedder | None = None,
) -> FastMCP:
    """Build the FastMCP server with every tool registered.

    Args:
        session_factory: Async session factory the card and deck tools use for DB access. If
            ``None``, a default factory is built from the data-layer engine
            (``create_engine`` / ``create_session_factory``).
        connection_factory: Sync :class:`~src.search.connection.ConnectionFactory` the
            ``semantic_search_cards`` and ``find_similar_cards`` tools use to reach the
            ``sqlite-vec`` index. If ``None``, a default is constructed that resolves the **same**
            DB file as the async engine via ``src.paths.database_file()``
            (single-file topology).
        embedder: Optional :class:`~src.search.embedder.Embedder` override (a **test seam**) used
            only by ``semantic_search_cards``. In production this stays ``None`` and the tool
            resolves the process-lifetime singleton lazily via
            :func:`~src.search.embedder.get_embedder` on first call; the model is never loaded at
            build time.

    Returns:
        A configured ``FastMCP`` instance.
    """
    if session_factory is None:
        session_factory = create_session_factory(create_engine())
    if connection_factory is None:
        connection_factory = ConnectionFactory()

    @asynccontextmanager
    async def _lifespan(_server: FastMCP) -> AsyncIterator[None]:
        """Close the companion client's shared connection pool when the server's run ends."""
        try:
            yield
        finally:
            await aclose_shared_client()

    mcp = FastMCP("artificial-planeswalker", lifespan=_lifespan)

    async def _in_session[ResultT](
        tool: str,
        run: Callable[[AsyncSession], Awaitable[ResultT]],
        on_error: Callable[[str], ResultT],
    ) -> ResultT:
        """Run a session tool's body under the infrastructure guard (``tools/failures.py``).

        The session is opened *inside* the guard, so a fault while it opens, while the helper's
        readiness probe runs, or while it closes answers ``on_error(message)`` like any other.
        """

        async def call() -> ResultT:
            async with session_factory() as session:
                return await run(session)

        return await answer_infrastructure_failures(tool, call, on_error)

    async def _in_thread[ResultT](
        tool: str, run: Callable[[], ResultT], on_error: Callable[[str], ResultT]
    ) -> ResultT:
        """Run a sync search tool's body in a worker thread, under the infrastructure guard."""
        return await answer_infrastructure_failures(tool, lambda: asyncio.to_thread(run), on_error)

    @mcp.tool()
    async def lookup_card_by_name(
        card_name: str,
        format: str | None = None,
        games: list[str] | None = None,
        include_owned: bool = False,
    ) -> CardLookupResult:
        """Look up a Magic: The Gathering card by exact or fuzzy name.

        Tries an exact (case-insensitive) match on the card's name or printed name
        first, then falls back to a partial substring match (``%`` and ``_`` are
        ordinary characters, not wildcards). Returns structured data the caller can
        act on.

        Args:
            card_name: Exact or partial card name (e.g. "Lightning Bolt" or "bolt").
            format: Optional MTG format (e.g. "standard") to restrict to legal cards.
            games: Optional platforms to filter by (e.g. ["arena", "paper"]).
            include_owned: Also report how many copies of the found card the operator's
                imported collection holds (default False). A ``found`` answer then carries
                ``owned_count`` (0 when the collection holds none) and
                ``collection_imported_at`` (when that collection was imported, UTC); the
                candidates of an ``ambiguous`` answer carry no count.

        Returns:
            A result whose ``status`` is ``found`` (single ``card``),
            ``ambiguous`` (up to 10 ``matches`` to choose from, in name order; the
            message says "more than 10" when more matched, so refine the name),
            ``not_found``, ``database_not_initialized`` (run ``initialize_database``),
            ``collection_not_imported`` (``include_owned`` was asked and no collection has
            been imported — run ``import_collection``; no card is returned), or
            ``error`` (the local card database could not be read or written — see ``message``).
        """
        return await _in_session(
            "lookup_card_by_name",
            lambda session: lookup_card(
                session, card_name, format=format, games=games, include_owned=include_owned
            ),
            lambda message: CardLookupResult(status="error", message=message),
        )

    @mcp.tool(annotations=ToolAnnotations(destructiveHint=True))
    async def import_collection(path: str) -> CollectionImportResult:
        """Replace the operator's stored collection of owned cards with a CSV file's cards.

        Reads the comma-separated (CSV) file at ``path`` on this machine; give the
        file's full path (a leading ``~`` is expanded). Its first row is a header that
        must name one ``Count`` column and one ``Name`` column, in any order and any
        letter case; every other column is ignored. The file must be UTF-8 (a
        byte-order mark is fine) and at most 10 MB. Each row's name resolves the way
        ``lookup_card_by_name`` resolves one, with no format or games filter, and rows
        naming the same card are summed into one owned count. A row is skipped, and the
        others still import, when its name is blank (``blank_name``), names no card
        (``unknown_card``) or matches several cards (``several_cards`` — write the name
        in full), or its count is not a whole number of 1 or more or is too large to
        store (``bad_count``). The
        answer lists the first 50 skipped rows (row number, the header being row 1;
        the name, cut to 100 characters; the reason) and counts the rest in
        ``skipped_unlisted``.

        A successful import replaces the whole stored collection: cards the previous
        file held and this one does not are no longer owned. A file with no rows below
        its header, or whose every row is skipped, stores nothing and keeps the old
        collection. Owned counts are read back by ``lookup_card_by_name`` with
        ``include_owned`` set, and by ``search_cards``, ``semantic_search_cards`` and
        ``find_similar_cards`` with ``include_owned`` or ``owned_only`` set. Stateless:
        pass ``path`` every call.

        Args:
            path: Path to the CSV file on this machine (e.g. "C:/Users/me/cards.csv").

        Returns:
            A result whose ``status`` is ``ok`` (stored — ``rows_read``, ``cards_stored``,
            ``copies_stored``, ``rows_skipped`` and ``imported_at``, the import time in
            UTC), ``nothing_stored`` (no rows, or every row skipped; the old collection is
            kept — ``message`` says why), ``rejected`` (the file failed the check named in
            ``rejected_check``: ``missing``, ``too_large``, ``unreadable``, ``not_utf8`` or
            ``bad_header``; nothing stored and none of the file quoted),
            ``database_not_initialized`` (run ``initialize_database`` first), or ``error``
            (the local card database could not be read or written; the old collection is
            kept — see ``message``).
        """
        return await _in_session(
            "import_collection",
            lambda session: _import_collection_helper(session, path),
            lambda message: CollectionImportResult(status="error", message=message),
        )

    @mcp.tool()
    async def report_set_coverage(
        format: str,
        games: list[str] | None = None,
        order: Literal["least_owned", "most_owned"] = "least_owned",
        limit: int = 30,
    ) -> SetCoverageResult:
        """Report how much of each booster set in a format the operator already owns.

        Use it to answer "which packs should I buy to get new cards?" (the default
        order puts the least-owned set first) and "which sets do I have the most of?"
        (``most_owned``). It compares the collection stored by ``import_collection``
        with every released set sold in booster packs that belongs to the format, and
        counts distinct cards playable in that format, basic lands left out.

        A card is owned when the collection holds at least one copy in any printing,
        so it counts in every set that holds it. The report shows the share of each set
        owned, not how many packs were opened. Packs are mostly commons, so read
        ``by_rarity`` when the user is after rares and mythics. It does not know when a
        set rotates out of a format; ``released_at`` shows which are oldest. Cards from
        another set that a pack can hold (bonus sheets such as Special Guests) are not
        counted. A set with ``set_type`` "alchemy" lists only its Alchemy cards: its packs
        take their commons from the set it follows, so say so when it ranks high.
        Stateless: pass ``format`` and ``games`` every call.

        Args:
            format: The format whose sets to report (e.g. "standard", "historic").
            games: Count only cards on these platforms (any of "paper", "arena",
                "mtgo"), leaving out sets mostly not on them. Pass ["arena"] for an
                MTG Arena player and ["paper"] for a paper one; omit for every platform.
            order: ``least_owned`` (default) or ``most_owned`` first.
            limit: Most sets to list (default 30, 1 to 100); ``total_sets`` counts all.

        Returns:
            A result whose ``status`` is ``ok`` (ranked ``sets``, each with ``cards``,
            ``owned``, ``missing``, ``percent_owned`` and ``by_rarity``; plus
            ``collection_imported_at``), ``empty`` (no such set in the format on those
            platforms), ``invalid`` (``message`` names the bad argument),
            ``database_not_initialized`` (run ``initialize_database``),
            ``collection_not_imported`` (run ``import_collection``),
            ``set_data_missing`` (the card data predates this report — run
            ``initialize_database`` with ``update=true``), or ``error`` (the local card
            database could not be read — see ``message``).
        """
        return await _in_session(
            "report_set_coverage",
            lambda session: _report_set_coverage_helper(
                session, format, games=games, order=order, limit=limit
            ),
            lambda message: SetCoverageResult(status="error", message=message),
        )

    @mcp.tool()
    async def search_cards(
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
        """Search Magic: The Gathering cards by relational filters.

        All supplied filters combine with AND logic. Results are bounded to one
        page of lightweight summaries (a multi-faced card shows every face's mana
        cost and rules text, joined with " // ") — use ``lookup_card_by_name`` for
        full detail on a chosen card. The tool is stateless: pass ``format``/``games``
        and ``page`` on every call (nothing is remembered between calls).

        Args:
            colors: Color codes (W/U/B/R/G), interpreted by ``color_mode``.
            color_mode: How ``colors`` is matched — ``any`` (has any of them),
                ``all`` (has all of them), ``exact`` (exactly these and no others),
                ``at_most`` (only these colors or fewer, i.e. a subset).
            types: Type substrings to match in the type line (e.g. ["Creature"]).
            keywords: Keyword abilities to match (e.g. ["flying"]).
            oracle_text: Oracle-text phrases that must all appear.
            mana_value_min: Inclusive minimum mana value (CMC).
            mana_value_max: Inclusive maximum mana value (CMC).
            rarity: A rarity or list of rarities (common/uncommon/rare/mythic/...).
            format: Restrict to cards legal in this format (e.g. "standard").
            games: Restrict to platforms (any of "paper", "arena", "mtgo").
            page: 1-based page number (default 1).
            page_size: Results per page (default 20, max 50).
            include_owned: Also report how many copies of each card the operator's imported
                collection holds (default False): each card then carries ``owned_count`` (0 when
                the collection holds none) and the answer ``collection_imported_at`` (when that
                collection was imported, UTC).
            owned_only: Return only cards the operator's imported collection holds (default
                False); ``total_count`` and ``total_pages`` then count owned cards only. Also
                reports the counts and ``collection_imported_at``, as ``include_owned`` does.
                This search filters the whole database, so it is the exact, paged answer when
                an owned-only semantic search comes back short.

        Returns:
            A result whose ``status`` is ``ok`` (``cards`` plus pagination
            metadata), ``empty`` (no matches — a graceful hint; with ``owned_only`` the
            message says the filter was on), ``invalid``
            (a filter value failed validation, with a message naming it),
            ``database_not_initialized`` (no card data yet — run the ``initialize_database``
            tool), ``collection_not_imported`` (``include_owned`` or ``owned_only`` was asked
            and no collection has been imported — run ``import_collection``; no cards), or
            ``error`` (the local card database could not be read or written — see ``message``).
        """
        return await _in_session(
            "search_cards",
            lambda session: _search_cards_helper(
                session,
                colors=colors,
                color_mode=color_mode,
                types=types,
                keywords=keywords,
                oracle_text=oracle_text,
                mana_value_min=mana_value_min,
                mana_value_max=mana_value_max,
                rarity=rarity,
                format=format,
                games=games,
                page=page,
                page_size=page_size,
                include_owned=include_owned,
                owned_only=owned_only,
            ),
            lambda message: CardSearchResult(
                status="error", page=page, page_size=page_size, message=message
            ),
        )

    @mcp.tool()
    async def list_decks(format: str | None = None) -> DeckListResult:
        """List saved decks, optionally filtered by format.

        Returns lightweight deck summaries (metadata plus mainboard/sideboard/
        distinct-card counts) — no card lists. Use ``load_deck`` for a deck's full
        contents. Stateless: pass ``format`` on every call.

        Args:
            format: Optional MTG format to filter by (e.g. "standard").

        Returns:
            A result whose ``status`` is ``ok`` (``decks`` populated), ``empty``, or
            ``error`` (the local card database could not be read or written — see ``message``).
        """
        return await _in_session(
            "list_decks",
            lambda session: _list_decks_helper(session, format=format),
            lambda message: DeckListResult(status="error", message=message),
        )

    @mcp.tool()
    async def create_deck(
        name: str,
        format: str = "standard",
        strategy: str | None = None,
        tags: list[str] | None = None,
    ) -> DeckResult:
        """Create a new deck and return its details (including its new ``id``).

        Track the returned ``id`` to act on the deck later (add cards, load,
        delete) — the server keeps no "active deck" state. Deck names need not be
        unique. This does not add any cards.

        Args:
            name: Deck name (must be non-blank).
            format: Deck format (default "standard").
            strategy: Optional free-text strategy description.
            tags: Optional list of tags / win conditions.

        Returns:
            A result whose ``status`` is ``ok`` (``deck`` populated), ``invalid``, or
            ``error`` (the local card database could not be read or written — see ``message``).
        """
        result = await _in_session(
            "create_deck",
            lambda session: _create_deck_helper(
                session, name=name, format=format, strategy=strategy, tags=tags
            ),
            lambda message: DeckResult(status="error", message=message),
        )
        if result.status == "ok" and result.deck is not None:
            await _emit_deck_changed(result.deck.id)
        return result

    @mcp.tool()
    async def clone_deck(deck_id: str, name: str | None = None) -> DeckResult:
        """Copy a saved deck, preserving metadata, cards, boards and commander flags.

        Returns an independent deck with a new id and fresh timestamps. The source
        stays untouched. Use before experimenting or comparing deck versions.
        Stateless: pass the source deck_id every call. Omit name for exactly
        '<source name> (copy)'; explicit names must be nonblank and at most 100 characters.
        """
        result = await _in_session(
            "clone_deck",
            lambda session: _clone_deck_helper(session, deck_id=deck_id, name=name),
            lambda message: DeckResult(status="error", message=message),
        )
        if result.status == "ok" and result.deck is not None:
            await _emit_deck_changed(result.deck.id)
        return result

    @mcp.tool()
    async def load_deck(deck_id: str) -> DeckResult:
        """Load a deck and its cards by id.

        Cards are returned as lightweight summaries (quantity, sideboard flag, and
        a card summary; a multi-faced card shows every face's mana cost and rules
        text, joined with " // ") — use ``lookup_card_by_name`` for full card
        detail. Get the ``deck_id`` from ``create_deck`` or ``list_decks``.

        Args:
            deck_id: The deck id to load.

        Returns:
            A result whose ``status`` is ``ok`` (``deck`` populated), ``not_found``, or
            ``error`` (the local card database could not be read or written — see ``message``).
        """
        return await _in_session(
            "load_deck",
            lambda session: _load_deck_helper(session, deck_id=deck_id),
            lambda message: DeckResult(status="error", message=message),
        )

    @mcp.tool()
    async def update_deck(deck_id: str, changes: DeckMetadataUpdate) -> DeckResult:
        """Rename a deck or set/clear its strategy and tags. Cards are never touched.

        Send only the fields you want to change inside ``changes``: a field you
        leave out keeps its current value, and ``strategy`` or ``tags`` sent as
        ``null`` is cleared (a blank ``strategy`` string clears it too). ``name``
        can be replaced but not cleared (``null`` or blank is ``invalid``), an
        empty ``changes`` is ``invalid`` rather than a no-op, and an unknown key
        in ``changes`` is rejected. Returns the reloaded deck. Stateless: pass ``deck_id`` every
        call. Get the ``deck_id`` from ``create_deck`` or ``list_decks``.

        Args:
            deck_id: The deck id to update.
            changes: The edits to apply — any of ``name`` (1 to 100 characters),
                ``strategy`` (up to 2000 characters, ``null`` or blank clears) and
                ``tags`` (up to 20 tags of 50 characters, ``null`` clears).

        Returns:
            A result whose ``status`` is ``ok`` (``deck`` populated, or ``None`` if the
            committed change could not be reloaded — call ``load_deck``), ``not_found``,
            ``invalid`` (empty ``changes``, blank ``name``, or a value over its cap), or
            ``error`` (the local card database could not be read or written — see ``message``).
        """
        result = await _in_session(
            "update_deck",
            lambda session: _update_deck_helper(session, deck_id=deck_id, changes=changes),
            lambda message: DeckResult(status="error", message=message),
        )
        if result.status == "ok":
            # ``ok`` means the write committed, even when the post-commit reload failed and
            # ``deck`` is absent — so the emit keys on the caller's deck_id, not on the payload.
            await _emit_deck_changed(deck_id.strip())
        return result

    @mcp.tool()
    async def delete_deck(deck_id: str) -> DeckDeleteResult:
        """Delete a deck by id.

        This is destructive and irreversible — confirm with the user before
        calling. Get the ``deck_id`` from ``create_deck`` or ``list_decks``.

        Args:
            deck_id: The deck id to delete.

        Returns:
            A result whose ``status`` is ``ok`` (deleted), ``not_found``, or
            ``error`` (the local card database could not be read or written — see ``message``).
        """
        result = await _in_session(
            "delete_deck",
            lambda session: _delete_deck_helper(session, deck_id=deck_id),
            lambda message: DeckDeleteResult(status="error", deck_id=deck_id, message=message),
        )
        if result.status == "ok":
            await _emit_deck_changed(result.deck_id)
        return result

    @mcp.tool()
    async def add_card_to_deck(
        deck_id: str,
        card_id: str | None = None,
        name: str | None = None,
        quantity: int = 1,
        sideboard: bool = False,
        commander: bool = False,
    ) -> DeckCardResult:
        """Add a card to a deck, identified by ``card_id`` OR ``name`` (exactly one).

        Pure persistence — no legality, 4-copy-limit, or deck-size checking (use
        ``validate_deck`` for that). Adding a card already in that exact location
        returns ``status="exists"`` (quantities are not merged). A ``name`` is matched
        exactly (name or printed name, any case), then as a substring; one that
        matches multiple cards returns ``status="ambiguous"`` with up to 10 candidate
        ``matches`` in name order (the message says "more than 10" when more
        matched; a multi-faced match shows every face's mana cost and rules text,
        joined with " // ") — re-call with a specific ``card_id``. Stateless: pass
        ``deck_id`` every call.

        Args:
            deck_id: The target deck id.
            card_id: The card id to add (provide this OR ``name``, not both).
            name: A card name to resolve and add (provide this OR ``card_id``).
            quantity: Number of copies to add (1 to 250; default 1).
            sideboard: Add to the sideboard instead of the mainboard (default False).
            commander: Mark this card as the deck's commander (default False;
                flag two cards for partners).

        Returns:
            A result whose ``status`` reports the outcome (``ok``/``exists``/
            ``deck_not_found``/``card_not_found``/``ambiguous``/``invalid``), or
            ``error`` (the local card database could not be read or written — see ``message``).
        """
        result = await _in_session(
            "add_card_to_deck",
            lambda session: _add_card_to_deck_helper(
                session,
                deck_id=deck_id,
                card_id=card_id,
                name=name,
                quantity=quantity,
                sideboard=sideboard,
                commander=commander,
            ),
            lambda message: DeckCardResult(
                status="error", deck_id=deck_id.strip(), message=message
            ),
        )
        if result.status == "ok":
            await _emit_deck_changed(result.deck_id)
        return result

    @mcp.tool()
    async def set_card_quantity(
        deck_id: str,
        quantity: int,
        card_id: str | None = None,
        name: str | None = None,
        sideboard: bool = False,
    ) -> DeckCardResult:
        """Set the number of copies of a card already in a deck; ``0`` removes it.

        Absolute, not additive: ``quantity`` replaces the stored count for that
        card in that board. The card must already be in the board — this never
        adds a card (use ``add_card_to_deck``), so a card that is not there
        returns ``status="card_not_found"`` for any quantity, ``0`` included.
        Asking for the count already stored returns ``status="unchanged"`` and
        writes nothing. Pure persistence — no legality, copy-limit or deck-size
        checking (use ``validate_deck``). Identify the card by ``card_id`` OR
        ``name`` (exactly one); a ``name`` matching multiple cards returns
        ``status="ambiguous"`` with up to 10 candidate ``matches`` in name order (the
        message says "more than 10" when more matched; a multi-faced match shows
        every face's mana cost and rules text, joined with " // "). Stateless: pass
        ``deck_id`` every call.

        Args:
            deck_id: The target deck id.
            quantity: Required. The new number of copies (0 to 250); ``0`` removes
                the card from that board.
            card_id: The card id to adjust (provide this OR ``name``, not both).
            name: A card name to resolve and adjust (provide this OR ``card_id``).
            sideboard: Adjust the sideboard entry instead of the mainboard one
                (default False).

        Returns:
            A result whose ``status`` reports the outcome (``ok``/``unchanged``/
            ``deck_not_found``/``card_not_found``/``ambiguous``/``invalid``, or ``error``
            — the local card database could not be read or written, ``message`` describes it);
            on ``ok`` and ``unchanged`` its ``quantity`` is the stored count.
        """
        result = await _in_session(
            "set_card_quantity",
            lambda session: _set_card_quantity_helper(
                session,
                deck_id=deck_id,
                card_id=card_id,
                name=name,
                quantity=quantity,
                sideboard=sideboard,
            ),
            lambda message: DeckCardResult(
                status="error", deck_id=deck_id.strip(), message=message
            ),
        )
        if result.status == "ok":
            await _emit_deck_changed(result.deck_id)
        return result

    @mcp.tool()
    async def import_decklist(deck_id: str, arena_export: str) -> DeckImportResult:
        """Bulk-add a decklist (an MTG Arena export or a plain card list) to a saved deck.

        Card lines sit under ``Commander`` / ``Deck`` / ``Sideboard`` / ``Companion``
        header lines, shaped like ``1 Card Name (SET) 123`` or plain ``1 Card Name``
        (a plain line reports ``set_code`` and ``collector_number`` as null). A card
        line before any header is ``invalid``, so add a ``Deck`` header above a bare
        list. A blank line does not end a section: put a ``Sideboard`` header above a
        sideboard, or its cards import into the mainboard. A line with a set code but
        no collector number, such as ``1 Card Name (SET)``, is ``invalid``, never read
        as a name; a card whose name holds a one-word parenthetical needs the
        qualified form (``1 Hazmat Suit (Used) (UST) 12``). The optional
        ``About`` / ``Name`` metadata block is skipped. Commander
        entries become mainboard cards **flagged as commanders**; Deck entries
        become unflagged mainboard cards; Sideboard and Companion entries
        become sideboard cards.
        The import is additive: it never clears the deck or silently merges an
        existing quantity. Each nonblank card line gets an ordered result such as
        ``ok``, ``ambiguous`` (up to 10 candidate ``matches`` in name order; the
        message says "more than 10" when more matched; a multi-faced match shows
        every face's mana cost and rules text, joined with " // "), ``not_found``,
        ``invalid`` (malformed, or a quantity outside 1 to 250), or ``exists`` (the card was
        already in that board of the deck; its quantity is left unchanged — use
        ``set_card_quantity``). Set codes do not pick a printing, so lines naming
        the same card for the same board (two Arena printings of a basic land, or
        a card under both Commander and Deck) are summed into one deck row and all
        answer ``ok``; if their sum passes 250 copies every one of those lines is
        ``invalid`` and none of their copies is added. Every
        line is resolved first and all resolvable lines are written in one
        transaction: a line that fails to resolve never blocks the others, but
        if that single write fails nothing is added and the status is ``error``
        (as it is when the local card database cannot be read at all — ``message``
        describes the failure). ``imported_lines`` counts the ``ok`` lines and
        ``imported_copies`` sums their quantities.

        Args:
            deck_id: Existing saved deck id from ``create_deck`` or ``list_decks``.
            arena_export: The complete decklist text (Arena export or plain list) to
                parse and import.

        Returns:
            A structured summary with imported line/copy totals and per-line outcomes.
        """
        result = await _in_session(
            "import_decklist",
            lambda session: _import_decklist_helper(
                session, deck_id=deck_id, arena_export=arena_export
            ),
            lambda message: DeckImportResult(
                status="error", deck_id=deck_id.strip(), message=message
            ),
        )
        # One emit per tool call: the helper commits its resolvable lines in one transaction, and
        # the glass needs to hear "changed" exactly once, after that commit has landed.
        if result.imported_lines > 0:
            await _emit_deck_changed(result.deck_id)
        return result

    @mcp.tool()
    async def remove_card_from_deck(
        deck_id: str,
        card_id: str | None = None,
        name: str | None = None,
        sideboard: bool = False,
    ) -> DeckCardResult:
        """Remove a card from a deck, identified by ``card_id`` OR ``name`` (exactly one).

        A ``name`` matching multiple cards returns ``status="ambiguous"`` with up to
        10 candidate ``matches`` in name order (the message says "more than 10" when
        more matched; a multi-faced match shows every face's mana cost and rules
        text, joined with " // ");
        removing a card not present in that location returns
        ``status="not_in_deck"``. Stateless: pass ``deck_id`` every call.

        Args:
            deck_id: The target deck id.
            card_id: The card id to remove (provide this OR ``name``, not both).
            name: A card name to resolve and remove (provide this OR ``card_id``).
            sideboard: Remove from the sideboard instead of the mainboard (default False).

        Returns:
            A result whose ``status`` reports the outcome (``ok``/``not_in_deck``/
            ``deck_not_found``/``card_not_found``/``ambiguous``/``invalid``), or
            ``error`` (the local card database could not be read or written — see ``message``).
        """
        result = await _in_session(
            "remove_card_from_deck",
            lambda session: _remove_card_from_deck_helper(
                session,
                deck_id=deck_id,
                card_id=card_id,
                name=name,
                sideboard=sideboard,
            ),
            lambda message: DeckCardResult(
                status="error", deck_id=deck_id.strip(), message=message
            ),
        )
        if result.status == "ok":
            await _emit_deck_changed(result.deck_id)
        return result

    @mcp.tool()
    async def view_deck(deck_id: str, open_browser: bool = True) -> ViewDeckResult:
        """DEPRECATED — renders a saved deck as static HTML; superseded by the companion app.

        Prefer ``companion_set_active_deck``: it puts the deck on a running companion
        window that follows the conversation, instead of writing a one-shot HTML file.
        This tool keeps working unchanged for anyone not running the companion, and
        nothing about it will change before it is removed.

        Loads the deck by id, renders the read-only HTML deck viewer, writes it to a
        temp file, and (by default) opens it in this machine's default browser — the
        server runs locally, so the page opens on the user's own desktop. Opening is
        best-effort: ``file_path`` is always returned, so the page is reachable even
        when no browser can be launched (set ``open_browser=False`` to render only).
        Read-only and stateless — pass ``deck_id`` (from ``create_deck`` /
        ``list_decks``) every call.

        Args:
            deck_id: The deck id to view.
            open_browser: Open the rendered page in the default browser (default
                True); set False to render the file without opening it.

        Returns:
            A result whose ``status`` is ``ok`` (``file_path`` set,
            ``opened_in_browser`` reports whether a browser launched), ``not_found``,
            ``error``, or ``database_not_initialized``.
        """
        return await _in_session(
            "view_deck",
            lambda session: _view_deck_helper(session, deck_id=deck_id, open_browser=open_browser),
            lambda message: ViewDeckResult(status="error", message=message),
        )

    @mcp.tool()
    async def companion_status() -> CompanionStatusResult:
        """Report whether the companion app is running, and how to open it if not.

        Use this when the user asks to open or see the companion, or when a
        companion tool answered ``app_not_running`` and you want to offer to
        start it. Read-only: it sends nothing to the companion and changes
        nothing. To actually open it, run the returned ``launch_command`` in a
        background shell (the ``companion`` skill walks through it): the
        companion starts in the foreground, prints its URL, and opens a browser
        tab on it itself. Run the command as returned — add ``--port N`` only
        when the user asked for a specific port — and never in the foreground:
        it serves until interrupted.

        Returns:
            A result whose ``status`` is ``running`` (``url`` is the companion's
            address and ``clients`` counts the open browser tabs — with one or
            more, there is nothing to do; with zero, run ``launch_command``,
            whose ``--open`` opens a tab on the running instance, and give the
            user ``url`` only if no browser could open) or ``not_running`` (run
            ``launch_command``). ``launch_command`` is set on every status.
        """
        return await _companion_status_helper()

    @mcp.tool()
    async def companion_set_active_deck(deck_id: str) -> SetActiveDeckResult:
        """Show a saved deck in the companion app's live browser view.

        Use this when the user says which deck they want to look at, or when the
        conversation moves to a different deck — the companion follows the
        conversation instead of the user switching it by hand. It changes only what
        is displayed: nothing about the deck is modified. Get the ``deck_id`` from
        ``create_deck`` or ``list_decks``.

        The companion app has to be running; if it is not, this reports that and
        nothing else happens — ``companion_status`` tells you how to open it.
        Stateless — pass ``deck_id`` every call.

        Args:
            deck_id: The deck id to display.

        Returns:
            A result whose ``status`` is ``displayed`` (showing now — ``clients``
            counts the browser tabs that updated), ``no_clients_connected`` (set, but
            no tab is open to see it), ``deck_not_found`` (no such deck; the
            companion was not contacted), ``app_not_running`` (the companion isn't
            running), ``payload_rejected``, ``backend_error``,
            ``database_not_initialized``, or ``error``.
        """
        return await _in_session(
            "companion_set_active_deck",
            lambda session: _set_active_deck_helper(session, deck_id=deck_id),
            lambda message: _set_active_deck_error(deck_id, message),
        )

    @mcp.tool()
    async def companion_show_suggestions(payload: SuggestionsPayload) -> ShowSuggestionsResult:
        """Show a list of suggested cards in the companion app's live browser view.

        Use this when you have card suggestions for the user — cards to add,
        consider, or look at — so they can see the actual cards instead of
        reading a list of names. Send the suggestions here **and** give your
        normal answer in the conversation as you always would; this adds a
        visual channel, it does not replace the reply.

        Name each card by its Scryfall printing id, which ``lookup_card_by_name``
        or any of this server's search tools returns as the card's ``id``. A
        card name in ``card_id`` will not render. An empty ``items`` list is a
        legitimate push meaning "I looked and found nothing" — send it rather
        than skipping the call.

        The companion app has to be running; if it is not, this reports that,
        nothing is sent, and your written answer still stands on its own
        (``companion_status`` tells you how to open it).
        Stateless and cumulative in nothing — each call carries its whole
        payload, and the companion shows what the latest call sent.

        Args:
            payload: The suggestions to display. ``payload.items`` is a list of
                at most 60 suggestions, shown in the order you send them, each
                with ``card_id`` (the Scryfall printing id, required),
                ``reason`` (one short line saying why, required, up to 200
                characters), ``category`` (an optional short badge such as
                "Curve" or "Removal" — a label on the row, not a heading that
                groups anything, up to 80 characters), and ``confidence``
                (optional, one of ``low``, ``medium``, ``high``).
                ``payload.title`` is an optional header for the list, up to 80
                characters; omit it to let the companion use its own.
                ``payload.deck_id`` is the id of the saved deck this push is about
                (from ``create_deck`` or ``list_decks``) — optional, but pass it
                whenever the push concerns a deck: the companion labels the view with
                that deck's name and marks it stale once the deck changes or another
                deck is shown. It is not checked against the database.

        Returns:
            A result whose ``status`` is ``displayed`` (delivered to at least
            one connected browser tab now — ``clients`` counts how many;
            whether that tab currently renders suggestions on screen is its
            own concern, not this tool's), ``no_clients_connected`` (the
            companion took it but no tab is open to see it — do not send it
            again), ``app_not_running`` (the companion isn't running, and
            nothing was sent), ``payload_rejected`` (the companion refused the
            suggestions themselves), or ``backend_error`` (the companion is
            running and the push did not land). ``items_pushed`` reports how
            many suggestions the call attempted to push, on every status —
            including the ones where nothing actually reached the wire.
        """
        return await _show_suggestions_helper(payload=payload)

    @mcp.tool()
    async def companion_show_swaps(payload: SwapsPayload) -> ShowSwapsResult:
        """Show a list of proposed card swaps in the companion app's live browser view.

        Use this when you propose trading cards out of a deck for cards into it —
        "cut X for Y" — so the user sees both actual cards side by side instead of
        reading a list of names. Send the swaps here **and** give your normal
        answer in the conversation as you always would; this adds a visual
        channel, it does not replace the reply.

        Name each card by its Scryfall printing id, which ``lookup_card_by_name``
        or any of this server's search tools returns as the card's ``id``. A card
        name in ``out_card_id`` or ``in_card_id`` will not render. An empty
        ``items`` list is a legitimate push meaning "I looked and found no trade
        worth proposing" — send it rather than skipping the call.

        The companion app has to be running; if it is not, this reports that,
        nothing is sent, and your written answer still stands on its own
        (``companion_status`` tells you how to open it).
        Stateless and cumulative in nothing — each call carries its whole
        payload, and the companion shows what the latest call sent.

        Args:
            payload: The swaps to display. ``payload.items`` is a list of at
                most 60 swaps, shown in the order you send them, each with
                ``out_card_id`` (the Scryfall printing id of the card leaving
                the deck, required), ``in_card_id`` (the Scryfall printing id
                of the card entering it, required), ``rationale`` (why the
                trade is worth making, required, non-blank, up to 600
                characters),
                ``out_qty`` and ``in_qty`` (how many copies leave and enter,
                required, zero or more — zero is legal), and ``confidence``
                (optional, one of ``low``, ``medium``, ``high``).
                ``payload.title`` is an optional header for the list, up to 80
                characters; omit it to let the companion use its own.
                ``payload.deck_id`` is the id of the saved deck this push is about
                (from ``create_deck`` or ``list_decks``) — optional, but pass it
                whenever the push concerns a deck: the companion labels the view with
                that deck's name and marks it stale once the deck changes or another
                deck is shown. It is not checked against the database.
                Note the total envelope is capped at 64 KB: a payload that maxes every
                field cap at once (60 swaps, each with a full 600-character
                rationale) exceeds it and comes back ``payload_rejected``, so
                keep large pushes comfortably inside the caps rather than at
                them.

        Returns:
            A result whose ``status`` is ``displayed`` (delivered to at least
            one connected browser tab now — ``clients`` counts how many),
            ``no_clients_connected`` (the companion took it but no tab is open
            to see it — do not send it again), ``app_not_running`` (the
            companion isn't running, and nothing was sent), ``payload_rejected``
            (the companion refused the envelope itself), or ``backend_error``
            (the companion is running and the push did not land).
            ``items_pushed`` counts the swap pairs the call attempted to push,
            on every status — including the ones where nothing reached the wire.
        """
        return await _show_swaps_helper(payload=payload)

    @mcp.tool()
    async def companion_show_tier_list(payload: TierListPayload) -> ShowTierListResult:
        """Show a tier list — cards ranked into named tiers — in the companion app's
        live browser view.

        Use this when you rank cards into tiers — "which creatures earn their slot",
        "how do these removal spells stack up" — so the user sees the actual cards
        grouped under each rank instead of reading a list of names. Send the tier
        list here **and** give your normal answer in the conversation as you always
        would; this adds a visual channel, it does not replace the reply.

        Name each card by its Scryfall printing id, which ``lookup_card_by_name``
        or any of this server's search tools returns as the card's ``id``. A card
        name in ``card_ids`` will not render. An empty ``items`` list is a
        legitimate push meaning "I found nothing worth tiering" — send it rather
        than skipping the call.

        The companion app has to be running; if it is not, this reports that,
        nothing is sent, and your written answer still stands on its own
        (``companion_status`` tells you how to open it).
        Stateless and cumulative in nothing — each call carries its whole
        payload, and the companion shows what the latest call sent.

        Args:
            payload: The tiers to display. ``payload.items`` is a list of at most
                12 tiers, shown in the order you send them, each with ``letter``
                (one of ``S``, ``A``, ``B``, ``C``, ``D`` — a closed set), ``name``
                (what the tier means in MTG terms, such as "Auto-include" or
                "Filler" — required, non-blank, up to 40 characters; the letter
                never stands alone), ``note`` (an optional line of commentary, up
                to 200 characters), and ``card_ids`` (the Scryfall printing ids in
                that tier, up to 60, shown in the order you send them — may be
                empty). Repeating a letter under a different name is legal: the
                12-tier cap and the 5-letter vocabulary are different quantities.
                ``payload.title`` is an optional header for the list, up to 80
                characters; omit it to let the companion use its own.
                ``payload.deck_id`` is the id of the saved deck this push is about
                (from ``create_deck`` or ``list_decks``) — optional, but pass it
                whenever the push concerns a deck: the companion labels the view with
                that deck's name and marks it stale once the deck changes or another
                deck is shown. It is not checked against the database.
                Note the total envelope is capped at 64 KB: a payload that maxes every
                field cap at once (12 tiers of 60 ids with full names and
                notes) exceeds it and comes back ``payload_rejected``, so keep
                large pushes comfortably inside the caps rather than at them.

        Returns:
            A result whose ``status`` is ``displayed`` (delivered to at least one
            connected browser tab now — ``clients`` counts how many),
            ``no_clients_connected`` (the companion took it but no tab is open to
            see it — do not send it again), ``app_not_running`` (the companion
            isn't running, and nothing was sent), ``payload_rejected`` (the
            companion refused the envelope itself), or ``backend_error`` (the
            companion is running and the push did not land). ``items_pushed``
            counts the **tiers** the call attempted to push — never the cards
            inside them — on every status, including the ones where nothing
            reached the wire.
        """
        return await _show_tier_list_helper(payload=payload)

    @mcp.tool()
    async def companion_show_groups(payload: GroupsPayload) -> ShowGroupsResult:
        """Show titled card groups — cards gathered under named headings, each with a
        paragraph of reasoning — in the companion app's live browser view.

        Use this when you organise cards into themed groups — "the ramp package",
        "budget substitutes", "answers you are not running" — so the user sees the
        actual cards under each heading instead of reading a list of names. Send
        the groups here **and** give your normal answer in the conversation as you
        always would; this adds a visual channel, it does not replace the reply.

        Name each card by its Scryfall printing id, which ``lookup_card_by_name``
        or any of this server's search tools returns as the card's ``id``. A card
        name in ``card_ids`` will not render. A group may legitimately name cards
        the active deck does not run — grouping is an argument about cards, not an
        inventory of the deck. An empty ``card_ids`` list is legal (the group is
        not displayed at all), and an empty ``items`` list is a legitimate
        push meaning "I found no grouping worth drawing" — send it rather than
        skipping the call.

        The companion app has to be running; if it is not, this reports that,
        nothing is sent, and your written answer still stands on its own
        (``companion_status`` tells you how to open it).
        Stateless and cumulative in nothing — each call carries its whole
        payload, and the companion shows what the latest call sent.

        Args:
            payload: The groups to display. ``payload.items`` is a list of at most
                12 groups, shown in the order you send them, each with ``title``
                (the group's own heading — required, non-blank, up to 80
                characters; this is the per-group heading, distinct from the
                optional ``payload.title`` below), ``rationale`` (the paragraph
                explaining the group — required, non-blank, up to 600 characters),
                and ``card_ids`` (the Scryfall printing ids in that group, up to
                60, each up to 128 characters, shown in the order you send them —
                may be empty). ``payload.title`` is an optional header for the
                whole view, up to 80 characters; omit it to let the companion use
                its own.
                ``payload.deck_id`` is the id of the saved deck this push is about
                (from ``create_deck`` or ``list_decks``) — optional, but pass it
                whenever the push concerns a deck: the companion labels the view with
                that deck's name and marks it stale once the deck changes or another
                deck is shown. It is not checked against the database.
                Note the total envelope is capped at 64 KB: a payload
                that maxes every field cap at once (12 groups of 60 ids with full
                titles and rationales) exceeds it and comes back
                ``payload_rejected``, so keep large pushes comfortably inside the
                caps rather than at them.

        Returns:
            A result whose ``status`` is ``displayed`` (delivered to at least one
            connected browser tab now — ``clients`` counts how many),
            ``no_clients_connected`` (the companion took it but no tab is open to
            see it — do not send it again), ``app_not_running`` (the companion
            isn't running, and nothing was sent), ``payload_rejected`` (the
            companion refused the envelope itself), or ``backend_error`` (the
            companion is running and the push did not land). ``items_pushed``
            counts the **groups** the call attempted to push — never the cards
            inside them — on every status, including the ones where nothing
            reached the wire.
        """
        return await _show_groups_helper(payload=payload)

    @mcp.tool()
    async def analyze_mana_curve(deck_id: str) -> ManaCurveResult:
        """Analyze a deck's mana curve by id.

        Loads the deck and analyzes its mainboard only (sideboard excluded; the
        commander counts), returning the mana-value distribution, land/spell
        counts, colour pips, average CMC, turn-by-turn playability, land ratio,
        and any detected issues with recommendations. ``distribution`` always
        has all seven buckets ``"1"`` … ``"7"``: mana values round half up, a
        0-cost spell counts in ``"1"``, and ``"7"`` means 7 or more. A card is a
        land when its FRONT face's type has the word "Land", so a modal
        double-faced card whose front is a spell counts as a spell.
        ``colour_pips`` lists W, U, B, R, G, C (colourless) in that order, zeros
        kept: the mana symbols in non-land front-face costs crediting each colour,
        by quantity — a hybrid symbol credits both of its colours, a Phyrexian
        symbol its colour, generic and ``{X}`` none. ``distribution`` and
        ``colour_pips`` are what the companion's curve and colour panels draw;
        ``total_lands``/``total_spells`` use the same rule as the deck payload's
        statistics. The companion's deck-list type groups (e.g. "Lands") file a
        card under its first matching type group, so they can differ from
        ``total_lands`` (an Artifact Land or Dryad Arbor is a land here, not in
        "Lands").
        ``average_cmc`` and ``playable_cards_by_turn`` use each spell's exact
        CMC. Observational — it does not modify the deck. Use ``load_deck`` for
        the card list. Stateless: pass ``deck_id`` every call.

        Args:
            deck_id: The deck id (from ``create_deck`` or ``list_decks``).

        Returns:
            A result whose ``status`` is ``ok`` (analysis populated), ``empty``
            (no mainboard cards), ``deck_not_found``, or ``error``.
        """
        return await _in_session(
            "analyze_mana_curve",
            lambda session: _analyze_mana_curve_helper(session, deck_id=deck_id),
            lambda message: ManaCurveResult(
                status="error", deck_id=deck_id.strip(), message=message
            ),
        )

    @mcp.tool()
    async def detect_synergies(deck_id: str) -> SynergyResult:
        """Detect synergy patterns in a deck by id.

        Loads the deck and analyzes its mainboard only (sideboard excluded),
        returning detected tribal/keyword/mechanic synergies (each naming the
        cards involved), a count, and an overall cohesion rating. Observational —
        it does not modify the deck. Stateless: pass ``deck_id`` every call.

        Args:
            deck_id: The deck id (from ``create_deck`` or ``list_decks``).

        Returns:
            A result whose ``status`` is ``ok`` (synergies populated), ``empty``
            (no mainboard cards), ``deck_not_found``, or ``error``.
        """
        return await _in_session(
            "detect_synergies",
            lambda session: _detect_synergies_helper(session, deck_id=deck_id),
            lambda message: SynergyResult(status="error", deck_id=deck_id.strip(), message=message),
        )

    @mcp.tool()
    async def validate_deck(
        deck_id: str, format: str = "standard", games: list[str] | None = None
    ) -> ValidateDeckResult:
        """Validate a deck's construction legality (size, copy limits, format legality).

        Loads the deck and checks the constructed rules: mainboard size, sideboard
        size, the copy limit (combined across both boards, basics exempt, snow
        basics and Wastes included — 4 copies normally, 1 copy in the singleton
        formats brawl / standardbrawl / commander / gladiator / competitivebrawl /
        duel / oathbreaker / paupercommander / predh, reported as a
        ``singleton`` violation), per-card legality in ``format``, and — when
        ``games`` is given — card availability on those platforms (union of games
        across all printings). A restricted card is legal at 1 copy; more than one
        is a ``restricted_card`` violation (``singleton`` in a singleton format). A
        card whose own text sets a copy limit ("A deck can have any number of
        cards named ..." / "up to nine cards named ...", the line naming the card
        itself) uses that limit instead of 4 or 1; over an "up to N" limit is
        ``copy_limit`` in every format, and a restricted card stays at 1. Any
        other wording (another card's grant, "only one card named") keeps the
        format's limit. A banned card is a ``banned_card`` violation
        and a card not in the format a ``format_legality`` one. ``format`` is
        case-insensitive (lowercased before use); ``format``/``games`` are
        per-call parameters (no server-side state). Returns a report listing
        every violation; ``report.is_legal`` is the overall verdict.
        ``report.unchecked`` lists the format's known rules that were NOT checked
        (each ``{rule, detail}``: ``deck_size``, ``sideboard_size``,
        ``commander_eligibility``, ``color_identity``, ``rotation``), and
        ``message`` names them after "Not checked:" — a legal verdict covers only
        the rules checked, never the ones listed there.

        Args:
            deck_id: The deck id (from ``create_deck`` or ``list_decks``).
            format: The MTG format to validate against (default "standard");
                case-insensitive.
            games: Optional platforms ("paper"/"arena"/"mtgo") the deck must be
                playable on; omit to skip the availability check.

        Returns:
            A result whose ``status`` is ``ok`` (``report`` populated),
            ``deck_not_found``, ``invalid`` (a bad ``games`` value), or ``error``.
        """
        return await _in_session(
            "validate_deck",
            lambda session: _validate_deck_helper(
                session, deck_id=deck_id, format=format, games=games
            ),
            lambda message: ValidateDeckResult(
                status="error", deck_id=deck_id.strip(), message=message
            ),
        )

    @mcp.tool()
    async def assess_deck_power(deck_id: str, format: str | None = None) -> AssessDeckPowerResult:
        """Assess a saved deck's power level by id — deterministic 0-100 score with evidence.

        Loads the deck (mainboard only), resolves the scoring format (explicit
        ``format`` param first, else the deck's stored format, else a flagged
        commander implies commander) and the commander(s) (flagged rows first,
        else a sole legendary creature in a commander deck, else
        unidentified), then scores the deck and returns a structured
        ``assessment`` block: a 7-dimension integer vector (speed, consistency,
        resilience, interaction, mana_efficiency, card_advantage,
        combo_potential), a ``for_format_score`` (0-100) with its descriptive
        ``tier`` label, the Commander ``bracket`` floor (``null`` for
        standard), ``data_vintage`` (combo-snapshot age + profile version — the
        only "as of" facts), a ``confidence`` level with named reasons, and
        explainability ``flags`` (Game Changer names, matched combos with
        included/almost_included buckets, structural gaps, cEDH candidacy).
        Deterministic: the same deck against the same card + combo data
        serializes byte-identically, so two results can be diffed. Missing
        inputs (no combo snapshot, unidentified commander, unknown Game Changer
        data) degrade ``confidence`` with named reasons — the deck is still
        scored. Supported formats: ``commander`` and ``standard``; anything
        else (e.g. brawl) returns ``unsupported_format`` — pass ``format``
        explicitly to force a profile. Observational — it does not modify the
        deck. Stateless: pass ``deck_id`` every call.

        Args:
            deck_id: The deck id (from ``create_deck`` or ``list_decks``).
            format: Optional format override ("commander" or "standard",
                case-insensitive); omit to infer from the deck.

        Returns:
            A result whose ``status`` is ``ok`` (``assessment`` populated,
            ``summary`` its human projection), ``deck_not_found``,
            ``unsupported_format``, ``database_not_initialized``, or
            ``error``.
        """
        return await _in_session(
            "assess_deck_power",
            lambda session: _assess_deck_power_helper(session, deck_id=deck_id, format=format),
            lambda message: AssessDeckPowerResult(
                status="error", deck_id=deck_id.strip(), summary=message
            ),
        )

    @mcp.tool()
    async def compare_deck_power(
        deck_id_a: str, deck_id_b: str, format: str | None = None
    ) -> CompareDeckPowerResult:
        """Compare two saved decks' power assessments — deterministic server-side deltas.

        Runs the same assessment pipeline as ``assess_deck_power`` on both
        decks and returns a structured ``comparison`` block of every
        difference, so no caller ever re-derives the arithmetic. Delta
        direction is **b − a**: ``deck_id_a`` is the baseline ("before"),
        ``deck_id_b`` the candidate ("after") — a positive delta means the
        candidate is higher. The block carries the 7-dimension
        ``vector_delta``, the ``for_format_score`` delta with both endpoints
        and tiers, the Commander bracket pair (``bracket_a``/``bracket_b`` —
        endpoints, never subtracted; ``null`` for standard), sorted
        added/removed lists for Game Changers, structural gaps, and combos
        (plus ``combos_bucket_changed`` for variants whose
        included/almost_included bucket flipped), per-side booleans, and both
        sides' ``data_vintage`` and ``confidence`` blocks verbatim.
        Deterministic: identical inputs serialize byte-identically; comparing
        a deck with itself (legal) yields all-zero deltas and empty lists. To
        compare two versions of ONE deck, use ``clone_deck`` to freeze the "before" copy,
        edit the original, and compare the two ids. If the two decks resolve
        to different formats the result is ``format_mismatch`` — pass
        ``format`` explicitly to force both sides. A side that fails to
        assess yields ``deck_a_failed`` / ``deck_b_failed`` /
        ``both_decks_failed`` with the underlying reason in ``summary``.
        Observational — modifies nothing. Stateless: pass both deck ids every
        call.

        Args:
            deck_id_a: The baseline deck id (from ``create_deck`` or
                ``list_decks``).
            deck_id_b: The candidate deck id; may equal ``deck_id_a``.
            format: Optional format override ("commander" or "standard",
                case-insensitive) applied to BOTH decks; omit to let each
                deck resolve its own format.

        Returns:
            A result whose ``status`` is ``ok`` (``comparison`` populated,
            ``summary`` its human projection), ``deck_a_failed``,
            ``deck_b_failed``, ``both_decks_failed``, ``format_mismatch``,
            ``database_not_initialized``, or ``error``.
        """
        return await _in_session(
            "compare_deck_power",
            lambda session: _compare_deck_power_helper(
                session, deck_id_a=deck_id_a, deck_id_b=deck_id_b, format=format
            ),
            lambda message: CompareDeckPowerResult(
                status="error",
                deck_id_a=deck_id_a.strip(),
                deck_id_b=deck_id_b.strip(),
                summary=message,
            ),
        )

    @mcp.tool()
    async def semantic_search_cards(
        query: str,
        colors: list[str] | None = None,
        color_mode: Literal["any", "all", "exact", "at_most"] = "any",
        mana_value_min: float | None = None,
        mana_value_max: float | None = None,
        format: str | None = None,
        games: list[str] | None = None,
        limit: int = 10,
        include_owned: bool = False,
        owned_only: bool = False,
    ) -> SemanticSearchResult:
        """Search Magic: The Gathering cards by *meaning* (semantic similarity), with filters.

        Embeds your natural-language ``query`` and finds the nearest cards by vector similarity,
        then composes any optional relational filters into the **same hybrid query** — so one call
        answers things like *"semantically like Glorybringer, Standard-legal red 4-drops"*. The
        filters are applied to the nearest cards by meaning, widened up to the nearest 4,096 when
        results run short; a filter with fewer matches than that can return fewer than ``limit``,
        and the ``message`` then says so (``search_cards`` filters the whole database). Results
        are ranked nearest-first, de-duplicated to one entry per card, and returned as lightweight
        summaries (each with a ``distance`` relevance signal; a multi-faced card shows every face's
        mana cost and rules text, joined with " // ") — use ``lookup_card_by_name`` for full
        detail. Prefer this over ``search_cards`` when the intent is conceptual ("aggressive red
        one-drops", "graveyard recursion") rather than exact keyword/type filters. Non-game cards
        (tokens, emblems, memorabilia, Vanguard, planes, schemes, conspiracies, dungeons and the
        like, legal in no format) are left out of the semantic index, so they are never results;
        ``search_cards`` and ``lookup_card_by_name`` still find them. Stateless: pass
        ``format``/``games`` and every filter on each call (nothing is remembered between calls).

        Args:
            query: Natural-language description of what to search for (must be non-empty).
            colors: Color codes (W/U/B/R/G), interpreted by ``color_mode``.
            color_mode: How ``colors`` is matched — ``any`` (has any), ``all`` (has all),
                ``exact`` (exactly these and no others), ``at_most`` (only these or fewer).
            mana_value_min: Inclusive minimum mana value (CMC).
            mana_value_max: Inclusive maximum mana value (CMC).
            format: Restrict to cards legal in this format (e.g. "standard").
            games: Restrict to platforms (any of "paper", "arena", "mtgo").
            limit: Maximum number of cards to return (default 10).
            include_owned: Also report how many copies of each card the operator's imported
                collection holds (default False): each entry in ``cards`` then carries
                ``owned_count`` beside its ``distance`` (0 when the collection holds none) and
                the answer ``collection_imported_at`` (when that collection was imported, UTC).
            owned_only: Return only cards the operator's imported collection holds (default
                False), with the counts and ``collection_imported_at`` as ``include_owned``
                gives them. Like any filter it applies to the nearest cards by meaning, so it can
                come back short; the ``message`` then says so, and ``search_cards`` with
                ``owned_only`` gives the exact, paged set of owned cards.

        Returns:
            A result whose ``status`` is ``ok`` (``cards`` ranked nearest-first, each with a
            ``distance``), ``empty`` (a valid query with no surviving matches — a graceful hint;
            with ``owned_only`` the message says the filter was on),
            ``invalid`` (a query/filter value failed validation, with a message naming it),
            ``database_not_initialized`` (no card data yet — run the ``initialize_database``
            tool), ``index_unavailable`` (the semantic index has not been built yet, its build
            is still running or was cut off, or it was built by an older embedding model — run
            the ``build_search_index`` tool),
            ``collection_not_imported`` (``include_owned`` or
            ``owned_only`` was asked and no collection has been imported — run
            ``import_collection``; no cards), or ``error`` (the card database, the sqlite-vec
            extension or the embedding model could not be used — ``message`` names which; the
            other card and deck tools may still work).
        """

        # Off the loop: the per-thread sqlite-vec connection (NFR6) is taken inside the worker,
        # and the embedder is handed over *uncalled* so the helper loads the model only after its
        # database and index guards pass: an unbuilt index never triggers a model download.
        def _run() -> SemanticSearchResult:
            conn = connection_factory.get_connection()
            return _semantic_search_helper(
                conn,
                embedder if embedder is not None else get_embedder,
                query,
                colors=colors,
                color_mode=color_mode,
                mana_value_min=mana_value_min,
                mana_value_max=mana_value_max,
                format=format,
                games=games,
                limit=limit,
                include_owned=include_owned,
                owned_only=owned_only,
            )

        return await _in_thread(
            "semantic_search_cards",
            _run,
            lambda message: SemanticSearchResult(status="error", query=query, message=message),
        )

    @mcp.tool()
    async def find_similar_cards(
        card_name: str | None = None,
        card_id: str | None = None,
        colors: list[str] | None = None,
        color_mode: Literal["any", "all", "exact", "at_most"] = "any",
        mana_value_min: float | None = None,
        mana_value_max: float | None = None,
        format: str | None = None,
        games: list[str] | None = None,
        limit: int = 10,
        include_owned: bool = False,
        owned_only: bool = False,
    ) -> SimilarCardsResult:
        """Find Magic: The Gathering cards similar to a *seed card* you already have.

        Give a concrete card by ``card_name`` OR ``card_id`` (exactly one); this reads that card's
        stored semantic vector and returns the nearest *other* cards by meaning, then composes any
        optional relational filters into the **same hybrid query**. The seed itself — and every
        other printing of it — is excluded, so results are genuine **alternatives, not the seed
        echoed back**: use it for "more cards like this", replacements, or synergy pieces. The
        filters are applied to the nearest cards by meaning, widened up to the nearest 4,096 when
        results run short; a filter with fewer matches than that can return fewer than ``limit``,
        and the ``message`` then says so (``search_cards`` filters the whole database). Results
        are ranked nearest-first, de-duplicated to one entry per card, and returned as lightweight
        summaries (each with a ``distance`` relevance signal; a multi-faced card shows every face's
        mana cost and rules text, joined with " // ") — use ``lookup_card_by_name`` for full
        detail. Prefer this over ``semantic_search_cards`` when you have a specific card in hand
        rather than a natural-language description. Non-game cards (tokens, emblems, memorabilia,
        Vanguard, planes, schemes, conspiracies, dungeons and the like, legal in no format) are
        left out of the semantic index: they are never alternatives, and a non-game seed answers
        ``not_found`` with the seed echoed. Stateless: pass ``format``/``games`` and every filter
        on each call (nothing is remembered between calls).

        Args:
            card_name: The seed card's name (exact or fuzzy) — provide this OR ``card_id``, not
                both.
            card_id: The seed card's id — provide this OR ``card_name``, not both.
            colors: Color codes (W/U/B/R/G), interpreted by ``color_mode``.
            color_mode: How ``colors`` is matched — ``any`` (has any), ``all`` (has all),
                ``exact`` (exactly these and no others), ``at_most`` (only these or fewer).
            mana_value_min: Inclusive minimum mana value (CMC).
            mana_value_max: Inclusive maximum mana value (CMC).
            format: Restrict to cards legal in this format (e.g. "standard").
            games: Restrict to platforms (any of "paper", "arena", "mtgo").
            limit: Maximum number of alternatives to return (default 10).
            include_owned: Also report how many copies the operator's imported collection holds
                (default False): the resolved ``seed`` and each entry in ``cards`` (beside its
                ``distance``) then carry ``owned_count`` (0 when the collection holds none), and
                the answer ``collection_imported_at`` (when that collection was imported, UTC).
                The candidates in an ``ambiguous`` answer's ``matches`` carry no count.
            owned_only: Return only alternatives the operator's imported collection holds
                (default False); the seed itself need not be owned. Gives the counts and
                ``collection_imported_at`` as ``include_owned`` does. Like any filter it applies
                to the nearest cards by meaning, so it can come back short; the ``message`` then
                says so, and ``search_cards`` with ``owned_only`` gives the exact, paged set of
                owned cards.

        Returns:
            A result whose ``status`` is ``ok`` (``cards`` ranked nearest-first, each with a
            ``distance``, plus the resolved ``seed``), ``empty`` (seed found but no alternatives
            survived the filters; with ``owned_only`` the message says the filter was on),
            ``not_found`` (no such card, or the card isn't in the semantic index: a non-game card,
            or one added since the last build), ``ambiguous`` (the name matched multiple cards —
            see ``matches``, up to 10 in name order, the message saying "more than 10" when more
            matched; re-call with a ``card_id``), ``invalid`` (a parameter failed validation),
            ``database_not_initialized`` (no card data yet — run the ``initialize_database``
            tool), ``index_unavailable`` (the semantic index has not been built yet, its build
            is still running or was cut off, or it was built by an older embedding model — run
            the ``build_search_index`` tool),
            ``collection_not_imported`` (``include_owned`` or
            ``owned_only`` was asked and no collection has been imported — run
            ``import_collection``; no cards and no seed), or ``error`` (the card database or the
            sqlite-vec extension could not be used — ``message`` names which; the other card and
            deck tools may still work).
        """

        # Off the loop: the per-thread sqlite-vec connection (NFR6) is taken inside the worker.
        # This tool never embeds — it reads the seed's stored vector — so it needs no embedder.
        def _run() -> SimilarCardsResult:
            conn = connection_factory.get_connection()
            return _find_similar_helper(
                conn,
                card_name=card_name,
                card_id=card_id,
                colors=colors,
                color_mode=color_mode,
                mana_value_min=mana_value_min,
                mana_value_max=mana_value_max,
                format=format,
                games=games,
                limit=limit,
                include_owned=include_owned,
                owned_only=owned_only,
            )

        return await _in_thread(
            "find_similar_cards",
            _run,
            lambda message: SimilarCardsResult(status="error", message=message),
        )

    # Both tools below wipe-and-rebuild local state (the card tables / the embedding index), so
    # they carry an honest destructive hint for clients that gate such tools behind confirmation.
    @mcp.tool(annotations=ToolAnnotations(destructiveHint=True))
    async def initialize_database(update: bool = False) -> InitializeDatabaseResult:
        """Download the Magic card data and set up — or update — the local database.

        Run this once on a fresh install before using the card/deck tools: a packaged install ships
        with **no card data**, so the first card or deck call returns ``database_not_initialized``
        until this has run. It downloads the latest Scryfall ``default_cards`` set (a **~500 MB**
        download; allow a few minutes) into this machine's local data directory and creates the
        schema. The import deduplicates to one row per card (oracle identity) and stores each
        card's ``games`` as the union across all printings, so Arena/MTGO availability is accurate
        even when a card's newest printing is paper-only. It also stores which cards each booster
        set's packs hold, for ``report_set_coverage``. Idempotent — if the cards are already
        present it returns ``already_initialized`` and downloads nothing.

        When a **new set releases**, run it again with ``update=true`` to refresh the database: it
        re-downloads the latest set and upserts it, adding new cards, refreshing existing ones
        (errata, banlist/legality changes), and reconciling older rows' ``games`` to the
        cross-printing union, without dropping anything. This imports the cards only; to enable
        (or refresh) semantic search, follow up with ``build_search_index``.

        Args:
            update: When ``true``, refresh an already-populated database with the latest card data
                (use this after a new set comes out). Default ``false`` — a one-time first-run
                import that does nothing if cards are already present.

        Returns:
            A result whose ``status`` is ``ok`` (first-run import — see ``cards_imported`` /
            ``cards_total``), ``updated`` (an ``update=true`` run — ``cards_imported`` is the count
            of new cards added), ``already_initialized`` (cards were already present and ``update``
            was not requested), or ``error`` (the import failed; ``message`` explains).
        """
        return await _initialize_database_helper(update=update)

    @mcp.tool(annotations=ToolAnnotations(destructiveHint=True))
    async def build_search_index(rebuild: bool = False) -> BuildSearchIndexResult:
        """Build the semantic search index (one-time step that enables semantic_search_cards).

        Run this after ``initialize_database`` to enable ``semantic_search_cards`` and
        ``find_similar_cards``: it downloads an embedding model (~210 MB) on first run and
        indexes every card (~30 minutes). Until that build has finished, those two tools return
        ``index_unavailable``; a build that is cut off picks up where it stopped when run again.
        Idempotent and incremental — re-running only re-embeds cards whose
        text changed (a card whose colours or mana value alone changed has its search filters
        refreshed without re-embedding), so it is cheap to repeat; after an upgrade that changes
        the embedding model, a plain run re-embeds every card (the full ~30 minutes). Non-game
        cards (tokens, emblems, memorabilia, Vanguard, planes, schemes and the like, legal in no
        format) are left out of the index, and any it held are removed. Each build also removes
        the vectors of cards no longer in the database (after an ``initialize_database`` update
        has dropped rows). If the card data hasn't been imported yet it returns
        ``database_not_initialized`` (run ``initialize_database`` first). One build runs at a
        time per card database: if another is already running (another session, or the
        command-line script), it returns ``build_in_progress`` and changes nothing.

        Args:
            rebuild: Drop and fully rebuild the index from scratch (normally leave ``False``: an
                embedding-model change is picked up by a plain run).

        Returns:
            A result whose ``status`` is ``ok`` (index built — see ``cards_indexed`` /
            ``cards_skipped`` / ``cards_refreshed`` / ``cards_excluded`` / ``cards_pruned``),
            ``database_not_initialized`` (import the cards first), ``build_in_progress`` (another
            build is running; wait for it), or ``error``.
        """
        # Off the loop: the whole build (connection, embedder resolution, embedding) runs in a
        # worker thread so other tool calls are answered while it works.
        return await _in_thread(
            "build_search_index",
            lambda: _build_search_index_helper(
                connection_factory, embedder=embedder, rebuild=rebuild
            ),
            lambda message: BuildSearchIndexResult(status="error", message=message),
        )

    return mcp
