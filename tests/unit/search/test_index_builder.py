"""Unit tests for the card embedding index builder (compose/hash + idempotent incremental build).

These run the **real** bundled sqlite-vec C extension via ``ConnectionFactory`` on a ``tmp_path``
DB but inject a **fake embedder** (deterministic one-hot vectors, no model load / no network), so
they are fast unit tests — *not* ``@pytest.mark.integration`` (one optional integration test at the
bottom drives the real fastembed model and is marked accordingly). Mirrors ``test_schema.py``:
``tmp_path`` DB, positional row indexing, ``factory.close()`` teardown.
"""

import json
import sqlite3
import subprocess
import sys
import textwrap

import numpy as np
import pytest
import sqlite_vec
from numpy.typing import NDArray

import src.search.index_builder as index_builder_module
from src.search import (
    ConnectionFactory,
    build_card_embeddings,
    card_rules_text,
    clear_card_embedding_meta,
    compose_card_text,
    content_hash,
    create_card_vec_table,
    drop_card_vec_table,
    get_embedder,
    is_non_game_card,
    stored_embedding_dim,
    strip_reminder_text,
)
from src.search.build_lock import IndexBuildInProgressError, build_lock_path, index_build_lock
from src.search.embedder import EMBEDDING_DIM, reset_embedder
from src.search.query import hybrid_search
from src.search.schema import (
    CARD_EMBEDDING_META_TABLE,
    CARD_ID_COL,
    CARD_VEC_TABLE,
    COLOR_COLS,
    CONTENT_HASH_COL,
    EMBEDDING_COL,
    MANA_VALUE_COL,
    METADATA_COLS,
    create_card_embedding_meta_table,
    index_build_incomplete,
    mark_index_build_incomplete,
)
from tests.fixtures.embedder import FakeEmbedder


def _make_factory(tmp_path) -> ConnectionFactory:
    """Build a ConnectionFactory on a tmp DB and create a minimal ``cards`` read-table on it.

    Carries the builder's read columns (``card_faces`` and ``legalities`` among them) plus the
    three ``hybrid_search`` JOINs for its ``CardHit`` (``oracle_id``, ``rarity``, ``set_code``),
    so the same table serves both the build and a real filtered search over the result.
    """
    factory = ConnectionFactory(db_path=str(tmp_path / "cards.db"))
    conn = factory.get_connection()
    conn.execute(
        "CREATE TABLE cards ("
        "id TEXT PRIMARY KEY, name TEXT NOT NULL, type_line TEXT, mana_cost TEXT, "
        "oracle_text TEXT, keywords TEXT, colors TEXT, cmc REAL, "
        "oracle_id TEXT NOT NULL, rarity TEXT, set_code TEXT, card_faces TEXT, legalities TEXT)"
    )
    conn.commit()
    return factory


def _seed_card(
    conn: sqlite3.Connection,
    card_id: str,
    *,
    name: str,
    type_line: str = "Creature — Test",
    mana_cost: str = "{1}",
    oracle_text: str = "Does a thing.",
    keywords: list[str] | None = None,
    colors: list[str] | None = None,
    cmc: float = 1.0,
    legalities: dict[str, str] | None = None,
    card_faces: list[dict[str, str]] | None = None,
) -> None:
    """Insert one synthetic card. JSON columns are stored as JSON text (``None`` → NULL).

    ``oracle_id`` is the card id itself (one printing per oracle), so ``hybrid_search``'s
    oracle de-dup keeps every seeded card.
    """
    conn.execute(
        "INSERT INTO cards (id, name, type_line, mana_cost, oracle_text, keywords, colors, cmc, "
        "oracle_id, rarity, set_code, legalities, card_faces) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            card_id,
            name,
            type_line,
            mana_cost,
            oracle_text,
            json.dumps(keywords) if keywords is not None else None,
            json.dumps(colors) if colors is not None else None,
            cmc,
            f"oracle-{card_id}",
            "common",
            "TST",
            json.dumps(legalities) if legalities is not None else None,
            json.dumps(card_faces) if card_faces is not None else None,
        ),
    )
    conn.commit()


def _vec_count(conn: sqlite3.Connection) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {CARD_VEC_TABLE}").fetchone()[0])


def _knn(
    conn: sqlite3.Connection, query: NDArray[np.float32], k: int, *, where: str = ""
) -> list[tuple[str, float]]:
    """KNN over card_vec (``k`` mandatory on vec0), optionally with a metadata pre-filter."""
    sql = (
        f"SELECT {CARD_ID_COL}, distance FROM {CARD_VEC_TABLE} "
        f"WHERE {EMBEDDING_COL} MATCH ? AND k = ? {where} ORDER BY distance"
    )
    return conn.execute(sql, (sqlite_vec.serialize_float32(query), k)).fetchall()


def _metadata_row(conn: sqlite3.Connection, card_id: str) -> tuple[int, ...]:
    """Return ``(mana_value, color_w, color_u, color_b, color_r, color_g)`` for a card_vec row."""
    cols = f"{MANA_VALUE_COL}, {', '.join(COLOR_COLS)}"
    return conn.execute(
        f"SELECT {cols} FROM {CARD_VEC_TABLE} WHERE {CARD_ID_COL} = ?", (card_id,)
    ).fetchone()


# --- compose_card_text / content_hash: pure & stable --------------------------------------


def test_compose_card_text_is_stable_and_never_empty() -> None:
    """compose_card_text is deterministic, order-stable, and never empty (name is NOT NULL)."""
    a = compose_card_text("Bolt", "Instant", "{R}", "Deal 3 damage.", ["Flash"])
    b = compose_card_text("Bolt", "Instant", "{R}", "Deal 3 damage.", ["Flash"])
    assert a == b
    # Even with every other field empty, the name keeps the composite non-empty.
    assert compose_card_text("Onlyname", "", "", "", []).strip() != ""


def test_content_hash_is_pure_and_field_sensitive() -> None:
    """Same composite text → same hash; any field change → different hash."""
    base = compose_card_text("Bolt", "Instant", "{R}", "Deal 3 damage.", [])
    assert content_hash(base) == content_hash(base)
    changed_text = compose_card_text("Bolt", "Instant", "{R}", "Deal 4 damage.", [])
    assert content_hash(base) != content_hash(changed_text)
    changed_kw = compose_card_text("Bolt", "Instant", "{R}", "Deal 3 damage.", ["Flash"])
    assert content_hash(base) != content_hash(changed_kw)


# --- strip_reminder_text: removes parenthetical reminder text before embedding --------------


@pytest.mark.parametrize(
    ("oracle_text", "expected"),
    [
        # Trailing keyword reminder — the polluting "blocked" vocabulary is gone.
        (
            "Menace (This creature can't be blocked except by two or more creatures.)",
            "Menace",
        ),
        # Mid-text reminder, internal newline between surviving abilities preserved.
        (
            "Convoke (Your creatures can help cast this spell.)\nFlying",
            "Convoke\nFlying",
        ),
        # Multiple parentheticals collapse to single spaces.
        ("Trample (a) Haste (b)", "Trample Haste"),
        # Whole-text reminder (basic land) strips to empty.
        ("({T}: Add {G}.)", ""),
        # No parentheses — unchanged.
        ("Deal 3 damage to any target.", "Deal 3 damage to any target."),
        # Empty input — unchanged.
        ("", ""),
        # Braces are not parens — mana/tap costs survive untouched.
        ("{T}: Add {G}.", "{T}: Add {G}."),
        # Nested reminder (rare joke cards): peeled innermost-first, no dangling outer span.
        ("Flying (can fly (mostly) high)", "Flying"),
    ],
)
def test_strip_reminder_text(oracle_text: str, expected: str) -> None:
    """Parenthetical reminder text is removed; braces and non-parenthetical rules text survive."""
    assert strip_reminder_text(oracle_text) == expected


def test_strip_reminder_text_unbalanced_paren_is_fail_safe() -> None:
    """A stray/unbalanced ``(`` never swallows a following ability line — text is kept, not dropped.

    The span pattern excludes ``\\n``, so malformed data can't delete real rules text across a line
    break (which a newline-matching pattern would do silently).
    """
    result = strip_reminder_text("Draw a card. (see rule\nGain 1 life.")
    # Both real ability lines survive; only the stray "(" clutters line one.
    assert "Draw a card." in result
    assert "Gain 1 life." in result


def test_compose_card_text_strips_reminder_text_and_changes_hash() -> None:
    """A reminder-bearing card embeds without the reminder vocabulary; its hash differs from raw.

    The hash difference is what makes an incremental build re-embed exactly the reminder-text
    cards (and skip the rest) — no ``--rebuild`` needed.
    """
    reminder = "Menace (This creature can't be blocked except by two or more creatures.)"
    composed = compose_card_text("Sneaky", "Creature — Rogue", "{1}{B}", reminder, [])
    assert "Menace" in composed
    assert "blocked" not in composed
    # Same card composed from already-stripped text hashes identically (the recipe is canonical)...
    stripped_equiv = compose_card_text("Sneaky", "Creature — Rogue", "{1}{B}", "Menace", [])
    assert content_hash(composed) == content_hash(stripped_equiv)


def test_compose_card_text_unchanged_for_reminderless_card() -> None:
    """A card with no parenthetical text hashes identically to a manual join — zero re-embed."""
    manual = "\n".join(["Bolt", "Instant", "{R}", "Deal 3 damage.", ""])
    assert compose_card_text("Bolt", "Instant", "{R}", "Deal 3 damage.", []) == manual


# --- AC1: first build inserts vectors + populates metadata ----------------------------------


def test_first_build_inserts_and_populates_metadata(tmp_path) -> None:
    """AC1: first build embeds every card, writes one card_vec row each, populates metadata."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    _seed_card(conn, "id-r", name="Red Card", colors=["R"], cmc=3.0)
    _seed_card(conn, "id-wu", name="Azorius Card", colors=["W", "U"], cmc=4.0)
    _seed_card(conn, "id-colorless", name="Artifact Card", colors=[], cmc=2.0)

    stats = build_card_embeddings(conn, FakeEmbedder())

    assert stats.processed == 3
    assert stats.embedded_new == 3
    assert stats.embedded_changed == 0
    assert stats.skipped == 0
    assert _vec_count(conn) == 3

    # mana_value = int(cmc); colours map from cards.colors in COLOR_COLS order (W,U,B,R,G).
    assert _metadata_row(conn, "id-r") == (3, 0, 0, 0, 1, 0)  # color_r set
    assert _metadata_row(conn, "id-wu") == (4, 1, 1, 0, 0, 0)  # color_w + color_u set
    assert _metadata_row(conn, "id-colorless") == (2, 0, 0, 0, 0, 0)

    factory.close()


def test_metadata_filtered_knn_returns_expected_card(tmp_path) -> None:
    """AC1: a metadata-filtered KNN over the built index returns the matching card."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    _seed_card(conn, "id-r", name="Red Card", oracle_text="Burn.", colors=["R"], cmc=3.0)
    _seed_card(conn, "id-u", name="Blue Card", oracle_text="Draw.", colors=["U"], cmc=3.0)
    build_card_embeddings(conn, fake)

    # Query with the red card's own embedding, filtered to red cards → it comes back at distance 0.
    red_text = compose_card_text("Red Card", "Creature — Test", "{1}", "Burn.", [])
    rows = _knn(conn, fake.encode_batch([red_text])[0], k=2, where="AND color_r = 1")
    returned = {row[0] for row in rows}
    assert returned == {"id-r"}  # color_u card excluded by the pre-filter
    assert rows[0][1] == pytest.approx(0.0, abs=1e-6)

    factory.close()


# --- AC2: incremental — idempotent skip, changed re-embed, new card ------------------------


def test_rerun_skips_all_unchanged_cards(tmp_path) -> None:
    """AC2: a second build with identical cards re-embeds 0 and leaves the row count stable."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    for i in range(5):
        _seed_card(conn, f"id-{i}", name=f"Card {i}", oracle_text=f"Text {i}", cmc=float(i))
    build_card_embeddings(conn, fake)
    embedded_after_first = fake.total_embedded

    stats = build_card_embeddings(conn, fake)

    assert stats.processed == 5
    assert stats.embedded_new == 0
    assert stats.embedded_changed == 0
    assert stats.skipped == 5
    assert fake.total_embedded == embedded_after_first  # encode_batch not called again
    assert _vec_count(conn) == 5  # no duplicates

    factory.close()


def test_changed_card_reembeds_without_duplicate(tmp_path) -> None:
    """AC2/AC3: mutating one card's text re-embeds only it (DELETE-then-INSERT), no duplicate."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    _seed_card(conn, "id-a", name="Card A", oracle_text="Original.", cmc=1.0)
    _seed_card(conn, "id-b", name="Card B", oracle_text="Stable.", cmc=2.0)
    build_card_embeddings(conn, fake)

    conn.execute("UPDATE cards SET oracle_text = ? WHERE id = ?", ("Mutated text.", "id-a"))
    conn.commit()
    stats = build_card_embeddings(conn, fake)

    assert stats.embedded_changed == 1
    assert stats.embedded_new == 0
    assert stats.skipped == 1
    assert _vec_count(conn) == 2  # still one row per card — DELETE-then-INSERT, not a duplicate

    # The stored hash now matches the NEW composite text, and the NEW vector is what KNN finds.
    new_text = compose_card_text("Card A", "Creature — Test", "{1}", "Mutated text.", [])
    stored_hash = conn.execute(
        f"SELECT {CONTENT_HASH_COL} FROM {CARD_EMBEDDING_META_TABLE} WHERE {CARD_ID_COL} = ?",
        ("id-a",),
    ).fetchone()[0]
    assert stored_hash == content_hash(new_text)
    rows = _knn(conn, fake.encode_batch([new_text])[0], k=1)
    assert rows[0][0] == "id-a"
    assert rows[0][1] == pytest.approx(0.0, abs=1e-6)

    factory.close()


def _statements(conn: sqlite3.Connection) -> list[str]:
    """Record every statement SQLite executes on ``conn`` from now on (trace callback)."""
    seen: list[str] = []
    conn.set_trace_callback(seen.append)
    return seen


def _updates(statements: list[str]) -> list[str]:
    return [s for s in statements if s.lstrip().upper().startswith("UPDATE CARD_VEC")]


def test_colours_only_change_refreshes_metadata_without_reembedding(tmp_path) -> None:
    """CAP-5: ``colors`` moved, text did not — the filter flags are rewritten, the embedder idle."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    _seed_card(conn, "id-a", name="Card A", oracle_text="Burn.", colors=["R"], cmc=1.0)
    _seed_card(conn, "id-b", name="Card B", oracle_text="Stable.", colors=["U"], cmc=2.0)
    build_card_embeddings(conn, fake)
    embedded_after_first = fake.total_embedded
    assert _metadata_row(conn, "id-a") == (1, 0, 0, 0, 1, 0)

    conn.execute("UPDATE cards SET colors = ? WHERE id = ?", (json.dumps(["G"]), "id-a"))
    conn.commit()
    stats = build_card_embeddings(conn, fake)

    assert stats.processed == 2
    assert stats.embedded_new == 0
    assert stats.embedded_changed == 0
    assert stats.skipped == 2  # refreshed cards are a counted subset of skipped
    assert stats.refreshed == 1
    assert fake.total_embedded == embedded_after_first  # encode_batch never called
    assert _vec_count(conn) == 2
    assert _metadata_row(conn, "id-a") == (1, 0, 0, 0, 0, 1)

    # The KNN pre-filter (the same vec0 WHERE hybrid_search issues) sees the new colour only.
    text_a = compose_card_text("Card A", "Creature — Test", "{1}", "Burn.", [])
    query = fake.encode_batch([text_a])[0]
    assert {row[0] for row in _knn(conn, query, k=2, where="AND color_g = 1")} == {"id-a"}
    assert "id-a" not in {row[0] for row in _knn(conn, query, k=2, where="AND color_r = 1")}

    # And through the real filtered entry point.
    green = hybrid_search(conn, query, limit=2, colors=["G"])
    assert [hit.card_id for hit in green] == ["id-a"]
    red = hybrid_search(conn, query, limit=2, colors=["R"])
    assert "id-a" not in {hit.card_id for hit in red}

    factory.close()


def test_mana_value_only_change_refreshes_metadata_without_reembedding(tmp_path) -> None:
    """CAP-5: ``cmc`` 1 -> 3 with unchanged text updates ``mana_value`` in place."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    _seed_card(conn, "id-a", name="Card A", oracle_text="Burn.", colors=["R"], cmc=1.0)
    build_card_embeddings(conn, fake)
    embedded_after_first = fake.total_embedded

    conn.execute("UPDATE cards SET cmc = ? WHERE id = ?", (3.0, "id-a"))
    conn.commit()
    stats = build_card_embeddings(conn, fake)

    assert stats.refreshed == 1
    assert stats.skipped == 1
    assert stats.embedded_new == stats.embedded_changed == 0
    assert fake.total_embedded == embedded_after_first
    assert _metadata_row(conn, "id-a")[0] == 3

    text_a = compose_card_text("Card A", "Creature — Test", "{1}", "Burn.", [])
    query = fake.encode_batch([text_a])[0]
    assert {row[0] for row in _knn(conn, query, k=1, where="AND mana_value >= 3")} == {"id-a"}
    assert _knn(conn, query, k=1, where="AND mana_value <= 1") == []

    # And through the real filtered entry point.
    assert [hit.card_id for hit in hybrid_search(conn, query, limit=1, mana_value_min=3)] == [
        "id-a"
    ]
    assert hybrid_search(conn, query, limit=1, mana_value_max=1) == []

    factory.close()


def test_unchanged_rerun_refreshes_nothing_and_issues_no_update(tmp_path) -> None:
    """A rerun with no edits reports ``refreshed == 0`` and never writes to ``card_vec``."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    _seed_card(conn, "id-a", name="Card A", colors=["R"], cmc=1.0)
    _seed_card(conn, "id-b", name="Card B", colors=[], cmc=0.0)
    build_card_embeddings(conn, fake)

    statements = _statements(conn)
    stats = build_card_embeddings(conn, fake)
    conn.set_trace_callback(None)

    assert stats.refreshed == 0
    assert stats.skipped == 2
    assert _updates(statements) == []
    assert "refreshed" in stats.summary()

    factory.close()


def test_text_and_metadata_change_together_is_a_reembed_not_a_refresh(tmp_path) -> None:
    """A card whose text *and* colours changed is re-embedded once; the new row carries the
    new metadata and it is not double-counted as refreshed."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    _seed_card(conn, "id-a", name="Card A", oracle_text="Old.", colors=["R"], cmc=1.0)
    build_card_embeddings(conn, fake)

    conn.execute(
        "UPDATE cards SET oracle_text = ?, colors = ? WHERE id = ?",
        ("New.", json.dumps(["W"]), "id-a"),
    )
    conn.commit()
    stats = build_card_embeddings(conn, fake)

    assert stats.embedded_changed == 1
    assert stats.refreshed == 0
    assert _metadata_row(conn, "id-a") == (1, 1, 0, 0, 0, 0)

    factory.close()


def test_new_card_added_only_it_is_embedded(tmp_path) -> None:
    """AC2: adding a card and re-running embeds only the new one; existing cards are skipped."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    _seed_card(conn, "id-a", name="Card A")
    _seed_card(conn, "id-b", name="Card B")
    build_card_embeddings(conn, fake)

    _seed_card(conn, "id-c", name="Card C")
    stats = build_card_embeddings(conn, fake)

    assert stats.embedded_new == 1
    assert stats.embedded_changed == 0
    assert stats.skipped == 2
    assert _vec_count(conn) == 3

    factory.close()


# --- AC3: convergence across chunk boundaries ----------------------------------------------


def test_small_batch_size_converges_to_complete_index(tmp_path) -> None:
    """AC3/AC4: chunked builds (batch_size < card count) still produce one row per card."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    for i in range(7):
        _seed_card(conn, f"id-{i}", name=f"Card {i}", oracle_text=f"Text {i}")

    stats = build_card_embeddings(conn, fake, batch_size=2)

    assert stats.processed == 7
    assert stats.embedded_new == 7
    assert _vec_count(conn) == 7

    factory.close()


# --- AC5: rebuild path / limit / prune -----------------------------------------------------


def test_rebuild_clears_hashes_and_full_reembeds(tmp_path) -> None:
    """AC5: drop card_vec + clear hashes ⇒ next build treats every card as new (rebuild path)."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    for i in range(4):
        _seed_card(conn, f"id-{i}", name=f"Card {i}", oracle_text=f"Text {i}")
    build_card_embeddings(conn, fake)

    # The schema helpers alone (an older caller's --rebuild sequence) still force a full re-embed.
    drop_card_vec_table(conn)
    create_card_vec_table(conn)
    clear_card_embedding_meta(conn)

    stats = build_card_embeddings(conn, fake)

    assert stats.embedded_new == 4  # nothing skipped — the silent-skip trap is avoided
    assert stats.skipped == 0
    assert _vec_count(conn) == 4

    factory.close()


def test_rebuild_argument_reembeds_every_card(tmp_path) -> None:
    """``rebuild=True`` drops the index and its hashes itself, so every card re-embeds as new."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    for i in range(3):
        _seed_card(conn, f"id-{i}", name=f"Card {i}", oracle_text=f"Text {i}")
    build_card_embeddings(conn, fake)

    stats = build_card_embeddings(conn, fake, rebuild=True)

    assert (stats.embedded_new, stats.skipped) == (3, 0)
    assert _vec_count(conn) == 3
    assert not index_build_incomplete(conn)
    factory.close()


def test_a_cut_off_rebuild_leaves_the_index_flagged_incomplete(tmp_path) -> None:
    """A rebuild sets the flag before it drops the index, even though hashes were stored."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    for i in range(4):
        _seed_card(conn, f"id-{i}", name=f"Card {i}", oracle_text=f"Text {i}")
    build_card_embeddings(conn, FakeEmbedder())

    with pytest.raises(RuntimeError, match="cut off"):
        build_card_embeddings(conn, _FailsOnSecondChunk(), batch_size=2, rebuild=True)

    assert _vec_count(conn) == 2
    assert index_build_incomplete(conn)
    factory.close()


def test_limit_processes_only_first_n_cards(tmp_path) -> None:
    """AC5: --limit N processes only the first N cards."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    for i in range(6):
        _seed_card(conn, f"id-{i}", name=f"Card {i}", oracle_text=f"Text {i}")

    stats = build_card_embeddings(conn, FakeEmbedder(), limit=4)

    assert stats.processed == 4
    assert _vec_count(conn) == 4

    factory.close()


def test_default_build_prunes_orphan_vectors(tmp_path) -> None:
    """A card removed from cards leaves no orphan vector/hash after a plain re-build."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    _seed_card(conn, "id-keep", name="Keeper")
    _seed_card(conn, "id-drop", name="Doomed")
    build_card_embeddings(conn, fake)
    assert _vec_count(conn) == 2

    conn.execute("DELETE FROM cards WHERE id = ?", ("id-drop",))
    conn.commit()
    stats = build_card_embeddings(conn, fake)

    assert stats.pruned == 1
    assert _vec_count(conn) == 1
    meta_ids = {
        row[0]
        for row in conn.execute(f"SELECT {CARD_ID_COL} FROM {CARD_EMBEDDING_META_TABLE}").fetchall()
    }
    assert meta_ids == {"id-keep"}

    factory.close()


# --- JSON None coercion --------------------------------------------------------------------


def test_null_keywords_and_colors_coerce_to_empty(tmp_path) -> None:
    """AC1: a card with NULL keywords/colors builds without error (coerced to [])."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    _seed_card(conn, "id-null", name="Null Card", keywords=None, colors=None, cmc=5.0)

    stats = build_card_embeddings(conn, FakeEmbedder())

    assert stats.embedded_new == 1
    assert _metadata_row(conn, "id-null") == (5, 0, 0, 0, 0, 0)  # no colour flags set

    factory.close()


# --- Non-game cards are left out of the index (BUG-05..07) --------------------------------

_NOT_LEGAL = {"standard": "not_legal", "vintage": "not_legal"}


@pytest.mark.parametrize(
    ("type_line", "legalities", "expected"),
    [
        ("Token Creature — Zombie Knight", _NOT_LEGAL, True),
        ("Card", _NOT_LEGAL, True),
        ("Vanguard", _NOT_LEGAL, True),
        ("Hero — Warrior", _NOT_LEGAL, True),
        ("Emblem — Jace", _NOT_LEGAL, True),
        ("Ongoing Scheme", _NOT_LEGAL, True),
        ("Plane — Ravnica", _NOT_LEGAL, True),
        ("Phenomenon", _NOT_LEGAL, True),
        ("Conspiracy", _NOT_LEGAL, True),
        ("Dungeon", _NOT_LEGAL, True),
        # A type word on the second face counts as much as one on the first.
        ("Instant // Card", _NOT_LEGAL, True),
        # Legalities absent read as "legal nowhere".
        ("Token Artifact — Treasure", None, True),
        # Whole words only: Planeswalker is not Plane, and subtypes after the dash never count.
        ("Legendary Planeswalker — Jace", _NOT_LEGAL, False),
        ("Creature — Card Shark", _NOT_LEGAL, False),
        # BUG-07: a card any format lets you play is never non-game, whatever its type line says.
        ("Conspiracy", {"vintage": "restricted"}, False),
        ("Token Creature — Construct", {"legacy": "legal"}, False),
        # Legal nowhere but no non-game type word (an Un-set or Attraction card): it stays in.
        ("Artifact — Attraction", _NOT_LEGAL, False),
        ("Creature — Elf", _NOT_LEGAL, False),
    ],
)
def test_is_non_game_card(
    type_line: str, legalities: dict[str, str] | None, expected: bool
) -> None:
    """Non-game iff a non-game type word before the dash on any face and legal in no format."""
    raw = json.dumps(legalities) if legalities is not None else None
    assert is_non_game_card(type_line, raw) is expected


def test_is_non_game_card_reads_a_json_null_as_legal_nowhere() -> None:
    assert is_non_game_card("Token Creature — Spirit", "null") is True
    assert is_non_game_card(None, None) is False


def test_build_leaves_non_game_cards_out(tmp_path) -> None:
    """A non-game card is counted excluded and never embedded; a game card beside it is."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    _seed_card(conn, "id-game", name="Midnight Reaper", legalities={"modern": "legal"})
    _seed_card(
        conn,
        "id-token",
        name="Zombie Knight",
        type_line="Token Creature — Zombie Knight",
        legalities=_NOT_LEGAL,
    )
    _seed_card(conn, "id-vanguard", name="Rofellos", type_line="Vanguard", legalities=_NOT_LEGAL)

    stats = build_card_embeddings(conn, fake)

    assert (stats.processed, stats.embedded_new, stats.excluded) == (3, 1, 2)
    assert fake.total_embedded == 1
    stored = {row[0] for row in conn.execute(f"SELECT {CARD_ID_COL} FROM {CARD_VEC_TABLE}")}
    assert stored == {"id-game"}
    assert "2 non-game excluded" in stats.summary()

    # A re-run leaves them out again, embedding nothing.
    again = build_card_embeddings(conn, fake)
    assert (again.skipped, again.excluded, fake.total_embedded) == (1, 2, 1)

    factory.close()


def test_plain_build_removes_a_non_game_card_the_index_already_holds(tmp_path) -> None:
    """BUG-13: an index built before the rule loses the card's vector and hash on a plain build.

    The prior index is the one the old builder would have written: every card embedded, the
    token included. The build runs with the first-run import marker set, which skips the prune,
    so the removal is shown to come from the classification, not the orphan sweep.
    """
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    _seed_card(conn, "id-game", name="Midnight Reaper", legalities={"modern": "legal"})
    _seed_card(
        conn,
        "id-token",
        name="Zombie Knight",
        type_line="Token Creature — Zombie Knight",
        legalities={"modern": "legal"},  # legal for now, so the first build indexes it
    )
    build_card_embeddings(conn, fake)
    assert _vec_count(conn) == 2

    conn.execute(
        "UPDATE cards SET legalities = ? WHERE id = ?", (json.dumps(_NOT_LEGAL), "id-token")
    )
    # The first-run import marker, set: the prune is skipped while it is.
    conn.execute("CREATE TABLE import_state (id INTEGER PRIMARY KEY, in_progress INTEGER)")
    conn.execute("INSERT INTO import_state VALUES (1, 1)")
    conn.commit()
    stats = build_card_embeddings(conn, fake)

    assert stats.excluded == 1
    assert stats.pruned == 0
    assert {row[0] for row in conn.execute(f"SELECT {CARD_ID_COL} FROM {CARD_VEC_TABLE}")} == {
        "id-game"
    }
    meta_ids = {
        row[0] for row in conn.execute(f"SELECT {CARD_ID_COL} FROM {CARD_EMBEDDING_META_TABLE}")
    }
    assert meta_ids == {"id-game"}

    factory.close()


# --- Multi-faced cards embed their face text (BUG-08) -------------------------------------

_AZCANTA_FACES = [
    {
        "name": "Search for Azcanta",
        "oracle_text": "At the beginning of your upkeep, surveil 1.",
    },
    {"name": "Azcanta, the Sunken Ruin", "oracle_text": ""},
    {
        "name": "Azcanta, the Sunken Ruin",
        "oracle_text": "{2}{U}, {T}: Look at the top four cards of your library.",
    },
]


def test_card_rules_text_prefers_the_card_text_then_joins_the_faces() -> None:
    faces = json.dumps(_AZCANTA_FACES)
    assert card_rules_text("Flying", faces) == "Flying"
    assert card_rules_text("", faces) == (
        "At the beginning of your upkeep, surveil 1.\n"
        "{2}{U}, {T}: Look at the top four cards of your library."
    )
    assert card_rules_text(None, faces) == card_rules_text("", faces)
    assert card_rules_text("", "null") == ""
    assert card_rules_text("", None) == ""
    assert card_rules_text("", json.dumps([{"name": "Art Card"}])) == ""


def test_multi_faced_card_embeds_its_face_text(tmp_path) -> None:
    """A card with no top-level rules text is embedded with its faces' text, so a query
    describing its back face lands on it."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    name = "Search for Azcanta // Azcanta, the Sunken Ruin"
    type_line = "Legendary Enchantment // Legendary Land"
    _seed_card(
        conn,
        "id-azcanta",
        name=name,
        type_line=type_line,
        mana_cost="",
        oracle_text="",
        card_faces=_AZCANTA_FACES,
        legalities={"modern": "legal"},
    )
    build_card_embeddings(conn, fake)

    face_text = card_rules_text("", json.dumps(_AZCANTA_FACES))
    expected = compose_card_text(name, type_line, "", face_text, [])
    stored_hash = conn.execute(
        f"SELECT {CONTENT_HASH_COL} FROM {CARD_EMBEDDING_META_TABLE} WHERE {CARD_ID_COL} = ?",
        ("id-azcanta",),
    ).fetchone()[0]
    assert stored_hash == content_hash(expected)
    assert "Look at the top four cards" in expected
    rows = _knn(conn, fake.encode(expected), k=1)
    assert rows[0] == ("id-azcanta", pytest.approx(0.0, abs=1e-6))

    factory.close()


# --- The model is part of the hash; an older model's index is recreated (BUG-14, B6-D3 a) --


def test_content_hash_names_the_model_and_dimension(monkeypatch) -> None:
    text = compose_card_text("Bolt", "Instant", "{R}", "Deal 3 damage.", [])
    current = content_hash(text)
    monkeypatch.setattr(index_builder_module, "MODEL_NAME", "BAAI/bge-small-en-v1.5")
    assert content_hash(text) != current
    monkeypatch.undo()
    monkeypatch.setattr(index_builder_module, "EMBEDDING_DIM", 384)
    assert content_hash(text) != current


def test_plain_build_reembeds_every_card_after_a_model_change(tmp_path, monkeypatch) -> None:
    """A swap that keeps the dimension: the stored hashes name the old model, so a plain build
    (no rebuild) re-embeds every card instead of skipping them."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    fake = FakeEmbedder()
    for i in range(3):
        _seed_card(conn, f"id-{i}", name=f"Card {i}", oracle_text=f"Text {i}")
    with monkeypatch.context() as mp:
        mp.setattr(index_builder_module, "MODEL_NAME", "an-older-model")
        build_card_embeddings(conn, fake)

    stats = build_card_embeddings(conn, fake)

    assert (stats.embedded_changed, stats.skipped) == (3, 0)
    assert _vec_count(conn) == 3

    factory.close()


def test_plain_build_recreates_an_index_of_another_dimension(tmp_path) -> None:
    """BUG-14: an index of an older model's 384-dim vectors is recreated at ``EMBEDDING_DIM``,
    and every card is embedded into it as new."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    for i in range(3):
        _seed_card(conn, f"id-{i}", name=f"Card {i}", oracle_text=f"Text {i}")
    # The table and hashes as the 384-dim model left them.
    conn.execute(
        f"CREATE VIRTUAL TABLE {CARD_VEC_TABLE} USING vec0({CARD_ID_COL} TEXT PRIMARY KEY, "
        f"{EMBEDDING_COL} float[384], " + ", ".join(f"{col} integer" for col in METADATA_COLS) + ")"
    )
    create_card_embedding_meta_table(conn)
    for i in range(3):
        conn.execute(
            f"INSERT INTO {CARD_VEC_TABLE} VALUES (?, ?, 1, 0, 0, 0, 0, 0)",
            (f"id-{i}", sqlite_vec.serialize_float32([0.0] * 384)),
        )
        conn.execute(
            f"INSERT INTO {CARD_EMBEDDING_META_TABLE} VALUES (?, ?)", (f"id-{i}", "old-hash")
        )
    conn.commit()
    assert stored_embedding_dim(conn) == 384

    stats = build_card_embeddings(conn, FakeEmbedder())

    assert stored_embedding_dim(conn) == EMBEDDING_DIM
    assert (stats.embedded_new, stats.embedded_changed, stats.skipped) == (3, 0, 0)
    assert _vec_count(conn) == 3
    vector = conn.execute(f"SELECT {EMBEDDING_COL} FROM {CARD_VEC_TABLE} LIMIT 1").fetchone()[0]
    assert len(vector) == EMBEDDING_DIM * 4  # float32

    factory.close()


class _FailsOnSecondChunk(FakeEmbedder):
    """Embeds the first chunk, then raises: a build cut off part-way."""

    def encode_batch(self, texts: list[str]) -> list[NDArray[np.float32]]:
        if self.total_embedded:
            raise RuntimeError("cut off")
        return super().encode_batch(texts)


def test_a_cut_off_build_from_empty_leaves_the_index_flagged_incomplete(tmp_path) -> None:
    """A build that fills the index from empty flags it before writing; when it is cut off after
    a chunk the flag stays, and the next completed build (which picks up where it stopped) clears
    it."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    for i in range(4):
        _seed_card(conn, f"id-{i}", name=f"Card {i}", oracle_text=f"Text {i}")

    with pytest.raises(RuntimeError, match="cut off"):
        build_card_embeddings(conn, _FailsOnSecondChunk(), batch_size=2)

    assert _vec_count(conn) == 2
    assert index_build_incomplete(conn)

    stats = build_card_embeddings(conn, FakeEmbedder(), batch_size=2)

    assert (stats.embedded_new, stats.skipped) == (2, 2)
    assert not index_build_incomplete(conn)
    factory.close()


def test_the_recreate_of_an_older_models_index_is_flagged_while_it_runs(tmp_path) -> None:
    """The flag is set before the recreate drops the older model's table, so a build cut off right
    after it still reads as incomplete."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    for i in range(2):
        _seed_card(conn, f"id-{i}", name=f"Card {i}", oracle_text=f"Text {i}")
    conn.execute(
        f"CREATE VIRTUAL TABLE {CARD_VEC_TABLE} USING vec0({CARD_ID_COL} TEXT PRIMARY KEY, "
        f"{EMBEDDING_COL} float[384], " + ", ".join(f"{col} integer" for col in METADATA_COLS) + ")"
    )
    create_card_embedding_meta_table(conn)
    conn.execute(f"INSERT INTO {CARD_EMBEDDING_META_TABLE} VALUES ('id-0', 'old-hash')")
    conn.commit()

    with pytest.raises(RuntimeError, match="cut off"):
        build_card_embeddings(conn, _FailsOnSecondChunk(), batch_size=1)

    assert stored_embedding_dim(conn) == EMBEDDING_DIM
    assert index_build_incomplete(conn)
    factory.close()


def test_an_incremental_build_leaves_the_flag_as_it_found_it(tmp_path) -> None:
    """A build over an index that already holds hashes does not flag it; a completed build clears
    a flag left by an earlier cut-off one."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    _seed_card(conn, "id-0", name="Card 0", oracle_text="Text 0")
    fake = FakeEmbedder()
    build_card_embeddings(conn, fake)
    assert not index_build_incomplete(conn)

    mark_index_build_incomplete(conn)
    build_card_embeddings(conn, fake)

    assert not index_build_incomplete(conn)
    factory.close()


# --- One build at a time per database ------------------------------------------------------


def test_a_plain_build_refuses_while_another_build_holds_the_lock(tmp_path) -> None:
    """The overlap that let a plain build clear a rebuild's flag: while another build holds the
    database's lock (a rebuild part-way through, flag set), a plain build changes nothing, and in
    particular leaves the flag set."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    for i in range(3):
        _seed_card(conn, f"id-{i}", name=f"Card {i}", oracle_text=f"Text {i}")
    fake = FakeEmbedder()
    build_card_embeddings(conn, fake)
    mark_index_build_incomplete(conn)  # the other build is filling the index

    other = sqlite3.connect(tmp_path / "cards.db")
    try:
        with index_build_lock(other):
            with pytest.raises(IndexBuildInProgressError):
                build_card_embeddings(conn, fake)
    finally:
        other.close()

    assert index_build_incomplete(conn)
    assert fake.total_embedded == 3  # only the first build embedded anything
    factory.close()


def test_a_rebuild_refuses_while_another_build_holds_the_lock(tmp_path) -> None:
    """A refused rebuild drops nothing: the other build's index and hashes stay."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    for i in range(3):
        _seed_card(conn, f"id-{i}", name=f"Card {i}", oracle_text=f"Text {i}")
    build_card_embeddings(conn, FakeEmbedder())

    other = sqlite3.connect(tmp_path / "cards.db")
    try:
        with index_build_lock(other):
            with pytest.raises(IndexBuildInProgressError):
                build_card_embeddings(conn, FakeEmbedder(), rebuild=True)
    finally:
        other.close()

    assert _vec_count(conn) == 3
    assert conn.execute(f"SELECT COUNT(*) FROM {CARD_EMBEDDING_META_TABLE}").fetchone()[0] == 3
    assert not index_build_incomplete(conn)
    factory.close()


def test_a_build_releases_the_lock_when_it_returns_or_raises(tmp_path) -> None:
    """The lock is held only for the build: after a completed and after a cut-off build, the next
    build takes it."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    for i in range(4):
        _seed_card(conn, f"id-{i}", name=f"Card {i}", oracle_text=f"Text {i}")

    with pytest.raises(RuntimeError, match="cut off"):
        build_card_embeddings(conn, _FailsOnSecondChunk(), batch_size=2)
    build_card_embeddings(conn, FakeEmbedder())

    with index_build_lock(conn):
        pass
    factory.close()


def test_a_build_refuses_while_another_process_holds_the_lock(tmp_path) -> None:
    """The lock is the OS's, not the process's: a build in another process (a second MCP session,
    or the CLI) holding it makes this one refuse, and its exit frees it."""
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    _seed_card(conn, "id-0", name="Card 0", oracle_text="Text 0")
    holder = textwrap.dedent(
        """
        import sqlite3, sys
        from src.search.build_lock import index_build_lock
        with index_build_lock(sqlite3.connect(sys.argv[1])):
            print("held", flush=True)
            sys.stdin.readline()
        """
    )
    process = subprocess.Popen(
        [sys.executable, "-c", holder, str(tmp_path / "cards.db")],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert process.stdout is not None
        assert process.stdout.readline().strip() == "held"
        with pytest.raises(IndexBuildInProgressError):
            build_card_embeddings(conn, FakeEmbedder())
    finally:
        process.communicate(input="\n", timeout=30)

    assert build_card_embeddings(conn, FakeEmbedder()).embedded_new == 1
    factory.close()


def test_the_lock_sits_beside_the_database_file(tmp_path) -> None:
    """One lock per database file, named after it; an in-memory database has none."""
    conn = sqlite3.connect(tmp_path / "cards.db")
    memory = sqlite3.connect(":memory:")
    try:
        path = build_lock_path(conn)
        assert path is not None
        assert path.name == "cards.db.index-build.lock"
        assert path.parent.resolve() == tmp_path.resolve()
        assert build_lock_path(memory) is None
    finally:
        conn.close()
        memory.close()


# --- Optional: real fastembed end-to-end ---------------------------------------------------


@pytest.mark.integration
def test_real_embedder_end_to_end(tmp_path) -> None:
    """Integration: real fastembed → serialize → KNN finds the embedded card (model download)."""
    reset_embedder()
    factory = _make_factory(tmp_path)
    conn = factory.get_connection()
    _seed_card(
        conn,
        "id-bolt",
        name="Lightning Bolt",
        type_line="Instant",
        mana_cost="{R}",
        oracle_text="Lightning Bolt deals 3 damage to any target.",
        colors=["R"],
        cmc=1.0,
    )
    _seed_card(
        conn,
        "id-counter",
        name="Counterspell",
        type_line="Instant",
        mana_cost="{U}{U}",
        oracle_text="Counter target spell.",
        colors=["U"],
        cmc=2.0,
    )

    embedder = get_embedder()
    stats = build_card_embeddings(conn, embedder)
    assert stats.embedded_new == 2

    query = embedder.encode(
        compose_card_text(
            "Lightning Bolt",
            "Instant",
            "{R}",
            "Lightning Bolt deals 3 damage to any target.",
            [],
        )
    )
    rows = _knn(conn, query, k=2)
    assert rows[0][0] == "id-bolt"  # its own text embeds nearest to itself

    factory.close()
    reset_embedder()
