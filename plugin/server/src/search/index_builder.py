"""Card embedding index builder: compose text, batch-embed, write vectors + metadata, hash-track."""

import hashlib
import json
import logging
import re
import sqlite3
import time
from typing import NamedTuple

import sqlite_vec

from src.data.import_state import is_import_in_progress_sync
from src.search.build_lock import index_build_lock
from src.search.embedder import EMBEDDING_DIM, MODEL_NAME, Embedder
from src.search.schema import (
    CARD_EMBEDDING_META_TABLE,
    CARD_ID_COL,
    CARD_VEC_TABLE,
    COLOR_COLS,
    CONTENT_HASH_COL,
    EMBEDDING_COL,
    METADATA_COLS,
    clear_card_embedding_meta,
    clear_index_build_incomplete,
    create_card_embedding_meta_table,
    create_card_vec_table,
    drop_card_vec_table,
    mark_index_build_incomplete,
    stored_embedding_dim,
)

logger = logging.getLogger(__name__)

# --- Read/write SQL (built from the schema constants, never string literals) -----------------
#: The eight columns the builder writes per ``card_vec`` row: PK + vector + the six metadata cols.
_VEC_INSERT_COLS = (CARD_ID_COL, EMBEDDING_COL, *METADATA_COLS)
_VEC_INSERT_SQL = (
    f"INSERT INTO {CARD_VEC_TABLE} ({', '.join(_VEC_INSERT_COLS)}) "
    f"VALUES ({', '.join('?' for _ in _VEC_INSERT_COLS)})"
)
#: ``vec0`` rejects ``INSERT OR REPLACE`` (verified) — a changed card is DELETE-then-INSERTed.
_VEC_DELETE_SQL = f"DELETE FROM {CARD_VEC_TABLE} WHERE {CARD_ID_COL} = ?"
#: ``vec0`` *does* accept ``UPDATE`` on its metadata columns (sqlite-vec 0.1.9, verified by probe),
#: so a card whose text is unchanged but whose ``colors``/``cmc`` moved is refreshed in place —
#: no embedder call, no vector re-serialisation.
_VEC_UPDATE_META_SQL = (
    f"UPDATE {CARD_VEC_TABLE} SET {', '.join(f'{col} = ?' for col in METADATA_COLS)} "
    f"WHERE {CARD_ID_COL} = ?"
)
#: Stored filter metadata per row, loaded once so a hash-unchanged card can be compared in O(1).
_READ_VEC_META_SQL = f"SELECT {CARD_ID_COL}, {', '.join(METADATA_COLS)} FROM {CARD_VEC_TABLE}"
#: The companion hash table is *relational*, so a real UPSERT works (it does not on ``card_vec``).
_META_UPSERT_SQL = (
    f"INSERT INTO {CARD_EMBEDDING_META_TABLE} ({CARD_ID_COL}, {CONTENT_HASH_COL}) VALUES (?, ?) "
    f"ON CONFLICT({CARD_ID_COL}) DO UPDATE SET {CONTENT_HASH_COL} = excluded.{CONTENT_HASH_COL}"
)
_META_DELETE_SQL = f"DELETE FROM {CARD_EMBEDDING_META_TABLE} WHERE {CARD_ID_COL} = ?"
#: Raw read over ``cards`` on the *same* sync connection — not the async ``CardRepository``
#: (which has no bulk/stream read and would pull the async engine + ORM into this sync builder).
_READ_CARDS_SQL = (
    "SELECT id, name, type_line, mana_cost, oracle_text, keywords, colors, cmc, card_faces, "
    "legalities FROM cards"
)
#: Colour letters (``W,U,B,R,G``) derived from :data:`COLOR_COLS` so the flag order can never
#: drift from the schema's declared column order.
_COLOR_LETTERS = tuple(col.rsplit("_", 1)[1].upper() for col in COLOR_COLS)


#: One ``cards`` row as :data:`_READ_CARDS_SQL` reads it: ``id, name, type_line, mana_cost,
#: oracle_text, keywords, colors, cmc, card_faces, legalities``.
_CardRow = tuple[str, str, str, str, str, str | None, str | None, float, str | None, str | None]


class _PendingCard(NamedTuple):
    """One new/changed card staged for embedding + write within the current chunk."""

    card_id: str
    mana_value: int
    color_flags: tuple[int, ...]
    content_hash: str
    changed: bool  # True → already had a (different) hash → DELETE old vector before INSERT


class BuildStatistics:
    """Track counts + timing across an index build (mirrors ``ImportStatistics``).

    Distinguishes the four classification outcomes the incremental builder produces —
    ``embedded_new`` (no stored hash), ``embedded_changed`` (stored hash differed), ``skipped``
    (hash unchanged) and ``excluded`` (a non-game card, never embedded; see
    :func:`is_non_game_card`) — plus ``pruned`` (orphan vectors whose card is gone, removed at
    the end of every build unless a first-run import is still in progress).
    ``processed`` is every card read from ``cards`` (= new + changed + skipped + excluded).
    ``refreshed`` counts the subset of ``skipped`` whose filter metadata (``mana_value`` / colour
    flags) was rewritten in place because ``colors`` or ``cmc`` changed while the text did not.

    Example:
        >>> stats = BuildStatistics()
        >>> stats.processed = 3
        >>> stats.embedded_new = 3
        >>> "3 processed" in stats.summary()
        True
    """

    def __init__(self) -> None:
        self.processed = 0
        self.embedded_new = 0
        self.embedded_changed = 0
        self.skipped = 0
        self.excluded = 0
        self.refreshed = 0
        self.pruned = 0
        self.start_time = time.time()

    def elapsed_time(self) -> float:
        """Return seconds elapsed since this statistics object was created.

        Returns:
            Wall-clock seconds since ``__init__``.
        """
        return time.time() - self.start_time

    def cards_per_second(self) -> float:
        """Return processing throughput in cards per second (0.0 before any time elapses).

        Returns:
            ``processed / elapsed`` cards/sec, or ``0.0`` if no measurable time has passed.
        """
        elapsed = self.elapsed_time()
        return self.processed / elapsed if elapsed > 0 else 0.0

    def summary(self) -> str:
        """Return a one-line human-readable summary of the build.

        Returns:
            A formatted string with processed / new / changed / skipped / refreshed / excluded /
            pruned counts plus elapsed time and throughput.
        """
        return (
            f"Build complete: {self.processed:,} processed, "
            f"{self.embedded_new:,} new, {self.embedded_changed:,} changed, "
            f"{self.skipped:,} skipped ({self.refreshed:,} metadata refreshed), "
            f"{self.excluded:,} non-game excluded, {self.pruned:,} pruned, "
            f"{self.elapsed_time():.1f}s ({self.cards_per_second():.1f} cards/sec)"
        )


#: A single-line parenthetical span = MTG *reminder text* (mana/costs use ``{...}``, never parens),
#: e.g. Menace's ``(This creature can't be blocked except by two or more creatures.)``. The inner
#: class **excludes ``\n``** so an unbalanced ``(`` can never swallow a following ability line — it
#: also excludes ``()`` so nested reminders are peeled innermost-first by the fixed-point loop.
_REMINDER_TEXT_RE = re.compile(r"\([^()\n]*\)")
#: Runs of ASCII spaces left behind after a reminder span is removed mid-line.
_MULTISPACE_RE = re.compile(r" {2,}")


def strip_reminder_text(oracle_text: str) -> str:
    """Remove parenthetical *reminder text* from a card's oracle text (embedding-time only).

    Reminder text is the italic, parenthetical restatement of a keyword/ability
    (Menace's ``(This creature can't be blocked except by two or more creatures.)``, Convoke's
    ``(Your creatures can help cast this spell...)``). Embedded verbatim it pollutes semantic
    queries — its vocabulary ("blocked", "help cast") makes menace cards surface for "unblockable"
    and convoke cards for "ramp". In tournament-legal MTG sets a parenthetical is reminder text
    (mana symbols and costs use ``{...}``), so every ``(...)`` span is stripped; Un-set/playtest
    cards can carry payload text in parens, an accepted rare exception.

    Nested reminders (rare, e.g. joke cards) are peeled innermost-first by substituting to a fixed
    point, so no dangling outer span survives. The span pattern excludes ``\\n``, so an unbalanced
    ``(`` in malformed data strips nothing across the line break rather than deleting the
    intervening ability (fail-safe: keep text, never silently drop rules). Removal leaves stray
    double spaces and, for whole-line reminders, blank lines; both are tidied. Internal newlines
    between surviving abilities are preserved. A card whose oracle text is *entirely* reminder text
    (e.g. a basic land's ``({T}: Add {G}.)``) becomes ``""`` — safe, because
    :func:`compose_card_text` still has the non-empty ``name``/``type_line``.

    Args:
        oracle_text: The raw oracle rules text (``cards.oracle_text``; may be ``""``).

    Returns:
        The oracle text with all parenthetical reminder spans removed and whitespace tidied.

    Example:
        >>> strip_reminder_text("Menace (This creature can't be blocked by one creature.)")
        'Menace'
    """
    without = oracle_text
    while True:
        stripped = _REMINDER_TEXT_RE.sub("", without)
        if stripped == without:  # fixed point: no (more) removable spans (handles nesting)
            break
        without = stripped
    lines = [_MULTISPACE_RE.sub(" ", line).strip() for line in without.split("\n")]
    return "\n".join(line for line in lines if line)


#: The type words that mark a card nobody puts in a deck: memorabilia (``Card``), tokens, and the
#: Vanguard, Planechase, Archenemy, Conspiracy and dungeon cards. Matched as whole words before the
#: em dash of any face, so ``Planeswalker`` never matches ``Plane``.
NON_GAME_TYPES = frozenset(
    {
        "Card",
        "Token",
        "Vanguard",
        "Hero",
        "Emblem",
        "Scheme",
        "Plane",
        "Phenomenon",
        "Conspiracy",
        "Dungeon",
    }
)
#: The legality values that put a card in a deck; any one of them in any format keeps a card in.
_PLAYABLE_LEGALITIES = frozenset({"legal", "restricted"})


def is_non_game_card(type_line: str | None, legalities_json: str | None) -> bool:
    """Return whether a card is a non-game card, which the semantic index leaves out.

    Non-game iff a type word before the em dash on any face (the type line split on ``" // "``)
    is one of :data:`NON_GAME_TYPES` **and** the card is legal or restricted in no format. The
    second condition is the safety check: a card any format lets you play is never left out,
    whatever its type line says.

    Args:
        type_line: The card's type line (``cards.type_line``; ``None`` reads as empty).
        legalities_json: The ``cards.legalities`` JSON text (format -> status); ``None``, empty or
            JSON ``null`` read as "legal nowhere".

    Returns:
        ``True`` for a non-game card.

    Example:
        >>> is_non_game_card("Token Creature — Zombie Knight", '{"standard": "not_legal"}')
        True
        >>> is_non_game_card("Legendary Planeswalker — Jace", '{"standard": "not_legal"}')
        False
    """
    words: set[str] = set()
    for face in (type_line or "").split(" // "):
        words.update(face.split("\u2014", 1)[0].split())
    if not words & NON_GAME_TYPES:
        return False
    legalities: dict[str, str] | None = json.loads(legalities_json) if legalities_json else None
    return not any(status in _PLAYABLE_LEGALITIES for status in (legalities or {}).values())


def card_rules_text(oracle_text: str | None, card_faces_json: str | None) -> str:
    """Return the rules text the index embeds for a card.

    A card's own ``oracle_text`` when it has one; otherwise, for a multi-faced card whose rules
    text lives only on its faces (a transforming or modal double-faced card), each face's
    non-empty ``oracle_text`` in face order, joined with a newline.

    Args:
        oracle_text: ``cards.oracle_text`` (``None`` reads as empty).
        card_faces_json: ``cards.card_faces`` JSON text (a list of face objects; ``None``, empty
            or JSON ``null`` for a single-faced card).

    Returns:
        The rules text, ``""`` when neither the card nor its faces have any.

    Example:
        >>> card_rules_text("", '[{"oracle_text": "Flying"}, {"oracle_text": "Haste"}]')
        'Flying\\nHaste'
    """
    if oracle_text:
        return oracle_text
    faces: list[dict[str, object]] | None = json.loads(card_faces_json) if card_faces_json else None
    face_texts = [face.get("oracle_text") for face in faces or []]
    return "\n".join(text for text in face_texts if isinstance(text, str) and text)


def compose_card_text(
    name: str,
    type_line: str,
    mana_cost: str,
    oracle_text: str,
    keywords: list[str],
) -> str:
    """Compose the canonical per-card embedding text (FR14).

    Joins the five card fields in a **fixed, documented order** with a newline separator;
    ``keywords`` (a ``list[str]``) is first joined on a single space. ``oracle_text`` is passed
    through :func:`strip_reminder_text` first, so parenthetical reminder text never reaches the
    embedding (it dilutes semantic recall). The ordering and separators are deliberately stable
    because :func:`content_hash` of this string is the incremental builder's change-detection
    signal — any change here invalidates every stored hash. Because stripping only alters the text
    of cards that *have* reminder text, a normal incremental build re-embeds exactly those cards
    and skips the rest (no ``--rebuild`` needed). The RAG eval must embed *queries* against
    vectors built from this exact recipe, so it is the single canonical composition.

    The result is **never empty**: ``cards.name`` is ``NOT NULL`` and non-empty, so the embedder
    (whose single-string :meth:`~src.search.embedder.Embedder.encode` raises on empty input) is
    always given content — even for a card whose oracle text is entirely reminder text.

    Args:
        name: The card name (``cards.name``; always present).
        type_line: The type line (``cards.type_line``).
        mana_cost: The mana cost string, e.g. ``"{3}{G}"`` (``cards.mana_cost``; ``""`` for lands).
        oracle_text: The rules text (:func:`card_rules_text`: ``cards.oracle_text``, or a
            multi-faced card's face texts; may be ``""`` for vanilla cards). Parenthetical
            reminder text is stripped before composition.
        keywords: The keyword ability list (``cards.keywords``); ``None`` must be coerced to ``[]``
            by the caller before calling this function.

    Returns:
        The composite text, e.g. ``"Lightning Bolt\\nInstant\\n{R}\\nDeal 3 damage…\\n"``.

    Example:
        >>> compose_card_text("Llanowar Elves", "Creature — Elf Druid", "{G}", "{T}: Add {G}.", [])
        'Llanowar Elves\\nCreature — Elf Druid\\n{G}\\n{T}: Add {G}.\\n'
    """
    return "\n".join(
        [name, type_line, mana_cost, strip_reminder_text(oracle_text), " ".join(keywords)]
    )


def content_hash(text: str) -> str:
    """Return the per-card change-detection signal: SHA-256 of the model, dimension and ``text``.

    It answers "was this card's stored vector made from this text by this model?". The text is
    one input, so a card whose embeddable text changed re-embeds; :data:`MODEL_NAME` and
    :data:`EMBEDDING_DIM` are the others (``B6-D3`` option a), so a model swap re-embeds every
    card on the next plain build, with no ``--rebuild`` — even a swap that keeps the dimension.

    Args:
        text: The composite text from :func:`compose_card_text`.

    Returns:
        A 64-character lowercase hex SHA-256 digest of
        ``f"{MODEL_NAME}\\n{EMBEDDING_DIM}\\n{text}"``.

    Example:
        >>> content_hash("Lightning Bolt") == content_hash("Lightning Bolt")
        True
    """
    return hashlib.sha256(f"{MODEL_NAME}\n{EMBEDDING_DIM}\n{text}".encode()).hexdigest()


def build_card_embeddings(
    conn: sqlite3.Connection,
    embedder: Embedder,
    *,
    batch_size: int = 1000,
    limit: int | None = None,
    rebuild: bool = False,
) -> BuildStatistics:
    """Build (or incrementally update) the ``card_vec`` semantic index from the ``cards`` table.

    The whole build, ``rebuild``'s drop included, runs under the database's build lock
    (:func:`~src.search.build_lock.index_build_lock`): a second build on the same database, from
    this process or another, raises
    :class:`~src.search.build_lock.IndexBuildInProgressError` before it reads or writes anything.
    Two overlapping builds would each classify cards against the hashes they loaded at the start,
    and the one that finished first would clear the build-incomplete flag while the other was
    still filling the index.

    Self-bootstrapping (ensures both ``card_vec`` and ``card_embedding_meta`` exist; a stored
    ``card_vec`` whose vector dimension is not :data:`~src.search.embedder.EMBEDDING_DIM`, left by
    an older embedding model, is dropped and its hashes cleared first, so every card re-embeds),
    then streams ``cards`` in chunks of ``batch_size``. A non-game card (:func:`is_non_game_card`)
    is never embedded, and a vector one already has is deleted. Every other card is composed by
    :func:`compose_card_text` from its :func:`card_rules_text`, hashed (:func:`content_hash`),
    and classified against the stored hashes as **new**,
    **changed**, or **unchanged**. Only new + changed cards are embedded (so a re-run re-embeds
    nothing if nothing changed). An unchanged card's stored filter metadata (``mana_value`` and
    the colour flags) is still compared against the current ``cmc``/``colors``, and rewritten
    in place when it drifted — the text hash cannot see those columns, and without this a
    colour or mana-value correction would leave the KNN pre-filter stale forever. Each chunk's
    writes happen in **one transaction** committed per chunk: changed cards are
    DELETE-then-INSERTed (``vec0`` rejects ``INSERT OR REPLACE``), new cards are plain INSERTs,
    metadata-only refreshes are in-place ``UPDATE`` statements, and every embedded card's hash
    is UPSERTed into ``card_embedding_meta`` — atomically, so a card is hash-recorded iff its
    current vector is written. An interruption between chunks leaves completed chunks durable
    and the index converges with no duplicates or orphan hashes on the next run. A build that
    starts from an empty index (no stored hash, or the recreate above) first sets the
    build-incomplete flag (:func:`~src.search.schema.mark_index_build_incomplete`), which the
    search tools answer as ``index_unavailable``; every build that returns clears it, so a cut-off
    build leaves it set until the next build finishes.

    Every build then **prunes**: it removes the ``card_vec``/``card_embedding_meta`` rows whose
    ``card_id`` is no longer in ``cards`` (cards an update's reconcile removed), so those
    vectors stop taking KNN slots. It never prunes while the first-run import marker is set
    (:func:`~src.data.import_state.is_import_in_progress_sync`): a half-imported ``cards``
    table would make every not-yet-imported card's vector look orphaned.

    Both collaborators are **injected** so unit tests can pass a ``tmp_path`` DB connection and a
    fake embedder (no model load / no network); the CLI is the composition root that wires the
    real :class:`~src.search.connection.ConnectionFactory` connection and
    :func:`~src.search.embedder.get_embedder` singleton.

    Args:
        conn: A ``sqlite3.Connection`` from
            :class:`~src.search.connection.ConnectionFactory` (sqlite-vec loaded, WAL on). The
            builder both reads ``cards`` and writes ``card_vec``/``card_embedding_meta`` on it.
        embedder: An :class:`~src.search.embedder.Embedder`; its
            :meth:`~src.search.embedder.Embedder.encode_batch` is called once per chunk on only
            the new/changed subset (``batch_size`` is honoured by chunking the read here, not
            by modifying ``Embedder``).
        batch_size: Cards read (and upper-bounded per ``encode_batch`` call) per chunk.
        limit: If set, only the first ``limit`` cards are processed (fast dev/test runs). The
            prune still runs: it removes only rows whose card is gone, never unprocessed ones.
        rebuild: Drop ``card_vec`` and clear the content hashes first, so every card re-embeds as
            new. A model change does not need it: the hash names the model.

    Returns:
        A :class:`BuildStatistics` with processed / new / changed / skipped / excluded /
        refreshed / pruned counts and timing.

    Raises:
        IndexBuildInProgressError: If another build holds the database's build lock; nothing has
            been read or written.
        sqlite3.OperationalError: If ``conn`` lacks the sqlite-vec extension, or on a write error
            (the in-flight chunk is rolled back and the error re-raised).
        ValueError: If the embedder returns a vector whose dimensionality is not
            :data:`~src.search.embedder.EMBEDDING_DIM`.

    Example:
        >>> from src.search import ConnectionFactory, get_embedder
        >>> factory = ConnectionFactory(db_path="./data/cards.db")
        >>> stats = build_card_embeddings(factory.get_connection(), get_embedder(), limit=200)
        >>> stats.processed
        200
    """
    with index_build_lock(conn):
        return _build_locked(conn, embedder, batch_size=batch_size, limit=limit, rebuild=rebuild)


def _build_locked(
    conn: sqlite3.Connection,
    embedder: Embedder,
    *,
    batch_size: int,
    limit: int | None,
    rebuild: bool,
) -> BuildStatistics:
    """The body of :func:`build_card_embeddings`, run while it holds the database's build lock."""
    create_card_embedding_meta_table(conn)
    stored_dim = stored_embedding_dim(conn)
    recreate = stored_dim is not None and stored_dim != EMBEDDING_DIM
    if rebuild or recreate or _has_no_hashes(conn):
        # Filling the index from empty (a first build, a rebuild, or the recreate below): flag it
        # first, so the search tools answer index_unavailable rather than search the part written
        # so far; the flag outlives a cut-off build and the next completed build clears it.
        mark_index_build_incomplete(conn)
    if rebuild or recreate:
        # vec0 cannot ALTER a vector column: recreate it, and drop the hashes of the old vectors
        # so every card re-embeds as new.
        if recreate:
            logger.info(
                "Recreating %s: it holds %d-dim vectors from an older embedding model; this "
                "model makes %d-dim vectors",
                CARD_VEC_TABLE,
                stored_dim,
                EMBEDDING_DIM,
            )
        else:
            logger.info("Rebuilding %s: dropping it and clearing its hashes", CARD_VEC_TABLE)
        drop_card_vec_table(conn)
        clear_card_embedding_meta(conn)
    create_card_vec_table(conn)

    # 38k hashes is small — load them all once into memory for O(1) classification per card.
    stored_hashes: dict[str, str] = dict(
        conn.execute(
            f"SELECT {CARD_ID_COL}, {CONTENT_HASH_COL} FROM {CARD_EMBEDDING_META_TABLE}"
        ).fetchall()
    )

    # The stored filter metadata, keyed the same way, so a hash-unchanged card's colours and
    # mana value can be checked without touching the embedder.
    stored_meta: dict[str, tuple[int, ...]] = {
        row[0]: tuple(int(value) for value in row[1:])
        for row in conn.execute(_READ_VEC_META_SQL).fetchall()
    }

    stats = BuildStatistics()
    read_cursor = conn.cursor()  # dedicated read cursor; writes go on conn directly
    if limit is not None:
        read_cursor.execute(f"{_READ_CARDS_SQL} LIMIT ?", (limit,))
    else:
        read_cursor.execute(_READ_CARDS_SQL)

    while True:
        rows = read_cursor.fetchmany(batch_size)
        if not rows:
            break
        _process_chunk(conn, embedder, rows, stored_hashes, stored_meta, stats)
        logger.info(
            "Processed %d cards (new=%d changed=%d skipped=%d refreshed=%d excluded=%d) - "
            "%.1f cards/sec",
            stats.processed,
            stats.embedded_new,
            stats.embedded_changed,
            stats.skipped,
            stats.refreshed,
            stats.excluded,
            stats.cards_per_second(),
        )

    if is_import_in_progress_sync(conn):
        logger.info("Skipped the orphan-vector prune: a first-run card import is in progress")
    else:
        _prune_orphans(conn, stats)

    clear_index_build_incomplete(conn)
    logger.info(stats.summary())
    return stats


def _has_no_hashes(conn: sqlite3.Connection) -> bool:
    """Whether ``card_embedding_meta`` is empty (no vector recorded): the build starts empty."""
    row = conn.execute(f"SELECT EXISTS(SELECT 1 FROM {CARD_EMBEDDING_META_TABLE})").fetchone()
    return not row[0]


def _coerce_json_list(raw: str | None) -> list[str]:
    """Parse a nullable JSON-text column (``keywords``/``colors``) into a ``list[str]``.

    Both columns are nullable at the DB level and stored as JSON text over raw ``sqlite3``
    (e.g. ``'["R"]'``, ``'[]'``, or ``NULL``), so ``None`` (and the empty string) coerce to ``[]``.

    Args:
        raw: The raw column value (JSON text, or ``None``).

    Returns:
        The decoded list of strings (``[]`` for ``None``/empty).
    """
    if not raw:
        return []
    value: list[str] = json.loads(raw)
    return value


def _color_flags(colors: list[str]) -> tuple[int, ...]:
    """Map a card's ``colors`` array to the 0/1 flags in :data:`COLOR_COLS` order.

    Uses ``cards.colors`` (e.g. ``["R"]`` → ``color_r=1``), matching how ``search_cards`` reads
    "a red card" — deliberately **not** ``color_identity``.

    Args:
        colors: The card's colour letters, a subset of ``W,U,B,R,G``.

    Returns:
        Five ints (one per :data:`COLOR_COLS` entry), each 0 or 1.
    """
    present = set(colors)
    return tuple(1 if letter in present else 0 for letter in _COLOR_LETTERS)


def _process_chunk(
    conn: sqlite3.Connection,
    embedder: Embedder,
    rows: list[_CardRow],
    stored_hashes: dict[str, str],
    stored_meta: dict[str, tuple[int, ...]],
    stats: BuildStatistics,
) -> None:
    """Classify one chunk, embed the new/changed subset, and write it in a single transaction.

    A hash-unchanged card is never embedded, but its current ``(mana_value, *colour flags)`` is
    compared with the stored ``card_vec`` row and an in-place ``UPDATE`` is staged on mismatch,
    inside the same per-chunk transaction as the inserts. A non-game card is counted
    ``excluded`` and never embedded; if the index already holds it, its vector and hash are
    deleted in that same transaction (unlike the prune, this runs while an import is in
    progress, since the card is present in ``cards``).

    Args:
        conn: The shared sync connection (reads + writes).
        embedder: The embedder whose ``encode_batch`` is called on the new/changed texts only.
        rows: One chunk of ``cards`` rows
            (``id, name, type_line, mana_cost, oracle_text, keywords, colors, cmc, card_faces,
            legalities``).
        stored_hashes: ``{card_id: content_hash}`` loaded once at the start of the build.
        stored_meta: ``{card_id: (mana_value, color_w, …, color_g)}`` from ``card_vec``, loaded
            once at the start of the build.
        stats: Mutated in place with this chunk's processed / new / changed / skipped /
            excluded / refreshed counts.
    """
    texts: list[str] = []
    pending: list[_PendingCard] = []
    refresh_params: list[tuple[object, ...]] = []
    removal_params: list[tuple[str]] = []
    new_count = 0
    changed_count = 0
    skipped_count = 0
    excluded_count = 0

    for row in rows:
        card_id, name, type_line, mana_cost, oracle_text, kw_raw, colors_raw, cmc = row[:8]
        faces_raw, legalities_raw = row[8], row[9]
        if is_non_game_card(type_line, legalities_raw):
            excluded_count += 1
            if card_id in stored_hashes or card_id in stored_meta:
                removal_params.append((card_id,))
            continue
        keywords = _coerce_json_list(kw_raw)
        colors = _coerce_json_list(colors_raw)
        rules_text = card_rules_text(oracle_text, faces_raw)
        text = compose_card_text(name, type_line, mana_cost, rules_text, keywords)
        chash = content_hash(text)
        metadata = (int(cmc), *_color_flags(colors))

        prior = stored_hashes.get(card_id)
        if prior == chash:
            skipped_count += 1
            stored = stored_meta.get(card_id)
            if stored is not None and stored != metadata:
                refresh_params.append((*metadata, card_id))
            continue

        changed = prior is not None  # had a different hash → changed; else brand new
        if changed:
            changed_count += 1
        else:
            new_count += 1
        texts.append(text)
        pending.append(_PendingCard(card_id, metadata[0], metadata[1:], chash, changed))

    stats.processed += len(rows)
    stats.embedded_new += new_count
    stats.embedded_changed += changed_count
    stats.skipped += skipped_count
    stats.excluded += excluded_count

    if not pending and not refresh_params and not removal_params:
        return

    delete_params: list[tuple[str]] = [(p.card_id,) for p in pending if p.changed]
    delete_params.extend(removal_params)
    insert_params: list[tuple[object, ...]] = []
    meta_params: list[tuple[str, str]] = []
    if pending:
        # Bounded by batch_size (default 1000 → ~1.5 MB float32); the bound lives at the
        # builder, without modifying Embedder. Never called for a metadata-only refresh.
        vectors = embedder.encode_batch(texts)
        for pending_card, vector in zip(pending, vectors, strict=True):
            if vector.shape != (EMBEDDING_DIM,):
                raise ValueError(
                    f"embedder returned a {vector.shape} vector for card "
                    f"{pending_card.card_id!r}; expected ({EMBEDDING_DIM},)"
                )
            insert_params.append(
                (
                    pending_card.card_id,
                    sqlite_vec.serialize_float32(vector),
                    pending_card.mana_value,
                    *pending_card.color_flags,
                )
            )
            meta_params.append((pending_card.card_id, pending_card.content_hash))

    try:
        if delete_params:
            conn.executemany(_VEC_DELETE_SQL, delete_params)
        if removal_params:
            conn.executemany(_META_DELETE_SQL, removal_params)
        if insert_params:
            conn.executemany(_VEC_INSERT_SQL, insert_params)
            conn.executemany(_META_UPSERT_SQL, meta_params)
        if refresh_params:
            conn.executemany(_VEC_UPDATE_META_SQL, refresh_params)
        conn.commit()
    except Exception:
        conn.rollback()  # roll the in-flight chunk back; completed chunks stay durable
        raise
    stats.refreshed += len(refresh_params)


def _prune_orphans(conn: sqlite3.Connection, stats: BuildStatistics) -> None:
    """Remove ``card_vec``/``card_embedding_meta`` rows whose card no longer exists in ``cards``.

    Computes the orphan set in Python from the *relational* ``card_embedding_meta`` table (the
    invariant "hash-recorded iff vector written" means its ids equal ``card_vec``'s), then deletes
    by id from both tables — avoiding a ``NOT IN (subquery)`` against the ``vec0`` table.

    Args:
        conn: The shared sync connection.
        stats: Mutated in place with the pruned-row count.
    """
    card_ids = {row[0] for row in conn.execute("SELECT id FROM cards").fetchall()}
    meta_ids = {
        row[0]
        for row in conn.execute(f"SELECT {CARD_ID_COL} FROM {CARD_EMBEDDING_META_TABLE}").fetchall()
    }
    orphans = meta_ids - card_ids
    if not orphans:
        return
    orphan_params = [(card_id,) for card_id in orphans]
    try:
        conn.executemany(_VEC_DELETE_SQL, orphan_params)
        conn.executemany(_META_DELETE_SQL, orphan_params)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    stats.pruned += len(orphans)
    logger.info("Pruned %d orphan vectors no longer present in cards", stats.pruned)
