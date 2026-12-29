"""Shared user-facing copy: the first-run / not-initialized responses and the name-lookup buckets.

Centralized so every tool's ``database_not_initialized`` (and the semantic tools' index-not-built)
message stays consistent and — crucially — names the in-client **tool** to run next, never a
terminal command. A packaged plugin / Claude Desktop user has no shell to run
``scripts/build_card_embeddings.py``; they ask the assistant to call the tool. The ``ambiguous``
wording ``lookup_card_by_name`` and ``find_similar_cards`` share lives here for the same reason, as
does the note both semantic tools append when a filtered search stopped at the widest window, and
the note the three searches append when they read the imported collection.
"""

from datetime import datetime
from typing import Any

from src.data.repositories.card import MAX_NAME_MATCHES, NameResolution
from src.search.query import MAX_OVER_FETCH_K

#: Surfaced by every relational + semantic tool when the ``cards`` table is missing or empty.
#: Names the ``initialize_database`` tool (the in-client, consent-gated card import).
DATABASE_NOT_INITIALIZED_MESSAGE = (
    "The card database isn't set up on this machine yet. Ask me to run the `initialize_database` "
    "tool — it downloads the latest Magic card data into the local data directory (a one-time "
    "step, roughly 2-3 minutes). Then retry this."
)

#: Surfaced by the semantic tools when the cards exist but the ``card_vec`` embedding index has not
#: been built. Names the ``build_search_index`` tool (the in-client index build).
INDEX_NOT_BUILT_MESSAGE = (
    "The semantic search index isn't built yet. Ask me to run the `build_search_index` tool — it "
    "downloads an embedding model (~210 MB) and indexes the cards (a one-time step, roughly 30 "
    "minutes). Then retry this."
)

#: Surfaced by the semantic tools when ``card_vec`` holds vectors of an older embedding model (an
#: upgraded install whose index has not been rebuilt). Names the ``build_search_index`` tool, whose
#: plain run recreates the index for the current model.
INDEX_STALE_MESSAGE = (
    "The semantic search index was built by an older embedding model. Ask me to run the "
    "`build_search_index` tool — it downloads the current model and re-indexes the cards (a "
    "one-time step, roughly 30 minutes). Then retry this."
)

#: Surfaced by the semantic tools while a build that fills the index from empty (a first build, a
#: ``rebuild``, or an upgrade's recreate) is running or was cut off: the index holds only part of
#: the cards. Names the ``build_search_index`` tool, which picks up where a cut-off build stopped.
INDEX_BUILD_INCOMPLETE_MESSAGE = (
    "The semantic search index is still being built, or its last build was cut off before it "
    "finished, so it holds only some of the cards. If a build is running, wait for it to finish; "
    "otherwise ask me to run the `build_search_index` tool — it picks up where the last build "
    "stopped. Then retry this."
)

#: Surfaced by a tool asked for owned counts (``include_owned``, or a search's ``owned_only``) when
#: no collection of owned cards has been imported. Names the ``import_collection`` tool and the two
#: columns its file needs.
COLLECTION_NOT_IMPORTED_MESSAGE = (
    "No collection of owned cards has been imported yet. Ask me to run the `import_collection` "
    "tool with the path to a CSV file of your cards that has a `Count` and a `Name` column. Then "
    "retry this."
)

#: Surfaced by ``report_set_coverage`` when the card data was imported before the import kept which
#: cards each set's packs hold. Names the ``initialize_database`` refresh that fills it.
SET_DATA_MISSING_MESSAGE = (
    "The card data on this machine doesn't say which cards each set holds yet. Ask me to run the "
    "`initialize_database` tool with `update=true` — it downloads the latest card data (a few "
    "minutes; your decks and collection are kept). Then retry this."
)

#: Above this many candidates, an ``ambiguous`` lookup asks the caller to refine rather than choose.
REFINE_THRESHOLD = 5


def ambiguous_lookup_message(
    name: str, resolution: NameResolution[Any], *, card_id_hint: bool
) -> str:
    """The ``ambiguous`` message ``lookup_card_by_name`` and ``find_similar_cards`` share.

    Three buckets: up to :data:`REFINE_THRESHOLD` candidates asks which one; more asks the caller
    to refine; a list cut at :data:`~src.data.repositories.card.MAX_NAME_MATCHES` says "more than"
    rather than reporting the cut length as the count.

    Args:
        name: The name as resolved (stripped).
        resolution: An ambiguous resolution (``matches`` populated).
        card_id_hint: Also point at re-calling with a ``card_id`` (``find_similar_cards`` takes
            one; ``lookup_card_by_name`` does not).
    """
    shown = len(resolution.matches)
    count = f"more than {MAX_NAME_MATCHES}" if resolution.more else str(shown)
    found = f"Found {count} cards matching '{name}'."
    if resolution.more or shown > REFINE_THRESHOLD:
        alternative = ", or re-call with a specific card_id" if card_id_hint else ""
        showing = f"; showing the first {shown}" if resolution.more else ""
        return f"{found} Please refine your search{alternative}{showing}."
    pick = " Re-call with a specific card_id." if card_id_hint else ""
    return f"{found} Which one did you mean?{pick}"


def semantic_cap_note(matched: int) -> str:
    """The sentence ``semantic_search_cards`` and ``find_similar_cards`` append at the cap.

    Appended to an ``ok`` or ``empty`` message when :func:`~src.search.query.hybrid_search`
    reports ``cap_reached``: the filters left fewer than ``limit`` hits among the nearest
    :data:`~src.search.query.MAX_OVER_FETCH_K` vectors, so more matches may exist further out.

    Args:
        matched: How many hits survived the filters (``0`` for an ``empty`` result).

    Returns:
        One sentence with a leading space, ready to append.
    """
    count = "None" if matched == 0 else f"Only {matched}"
    return (
        f" {count} of the nearest {MAX_OVER_FETCH_K:,} cards matched the filters; "
        "`search_cards` filters the whole database, so use it for the full filtered set."
    )


def owned_note(imported_at: datetime, owned_only: bool) -> str:
    """The sentence a search appends when it read the imported collection.

    Goes before :func:`semantic_cap_note` when both apply, so the cap note still ends the message.

    Args:
        imported_at: When the collection the counts came from was imported (aware UTC).
        owned_only: Whether the search kept to owned cards; the sentence then says the filter was
            on and how to search every card, so an ``empty`` answer is not read as "no such card
            exists".

    Returns:
        One sentence with a leading space, ready to append.
    """
    stamp = imported_at.isoformat()
    if owned_only:
        return (
            " The owned-only filter was on: only cards in the collection imported at "
            f"{stamp} were searched. Drop `owned_only` to search every card."
        )
    return f" Owned counts are from the collection imported at {stamp}."
