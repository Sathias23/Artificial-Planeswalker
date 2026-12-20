"""``import_collection`` and ``lookup_card_by_name(include_owned=...)``, through a real MCP session.

Every file here is written by the test under ``tmp_path`` and holds made-up rows only (INV-2): the
card names are the three of ``seeded_card_db`` (Lightning Bolt, Thunderbolt, Counterspell, of which
``bolt`` names two) plus names no card has. The Moxfield fixture copies only that site's export
header, read off a real export on 2026-12-19 (epic Notes); its rows are invented.

The stored collection is read back with raw ``sqlite3`` on the same file, so "unchanged" means the
rows on disk, not what a tool chooses to report.
"""

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.mcp_server.server import build_server

#: Moxfield's own collection-export header (epic Notes), every field quoted.
_MOXFIELD_HEADER = (
    '"Count","Tradelist Count","Name","Edition","Condition","Language","Foil","Tags",'
    '"Last Modified","Collector Number","Alter","Proxy","Purchase Price"'
)

#: A name no seeded card has; it appears in every rejected file and must never come back.
_SENTINEL = "Zzyzx Sentinel Of The File"

_LOOKUP_KEYS = {"status", "card", "matches", "message"}


def _write(tmp_path: Path, filename: str, text: str, *, encoding: str = "utf-8") -> str:
    path = tmp_path / filename
    path.write_bytes(text.encode(encoding))
    return str(path)


def _owned(db_path: Path) -> dict[str, int]:
    """The stored owned counts, read straight off the file ({} when the table is absent)."""
    with closing(sqlite3.connect(db_path)) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master")}
        if "owned_cards" not in tables:
            return {}
        return dict(conn.execute("SELECT oracle_id, quantity FROM owned_cards").fetchall())


def _meta(db_path: Path) -> list[tuple[Any, ...]]:
    with closing(sqlite3.connect(db_path)) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master")}
        if "collection_meta" not in tables:
            return []
        return conn.execute("SELECT * FROM collection_meta").fetchall()


async def _call(
    session_factory: async_sessionmaker[AsyncSession], tool: str, args: dict[str, Any]
) -> dict[str, Any]:
    server = build_server(session_factory=session_factory)
    async with create_connected_server_and_client_session(server) as client:
        result = await client.call_tool(tool, args)
    assert result.isError is False, result.content
    assert result.structuredContent is not None
    return result.structuredContent


async def _import(session_factory: async_sessionmaker[AsyncSession], path: str) -> dict[str, Any]:
    return await _call(session_factory, "import_collection", {"path": path})


async def _lookup(
    session_factory: async_sessionmaker[AsyncSession], name: str, **args: Any
) -> dict[str, Any]:
    return await _call(session_factory, "lookup_card_by_name", {"card_name": name, **args})


async def _import_base(
    session_factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> dict[str, Any]:
    """Store a first collection: 2 Lightning Bolt, 1 Counterspell."""
    answer = await _import(
        session_factory,
        _write(tmp_path, "base.csv", "Count,Name\n2,Lightning Bolt\n1,Counterspell\n"),
    )
    assert answer["status"] == "ok"
    return answer


_BASE = {"oracle-lightning-bolt": 2, "oracle-counterspell": 1}


# --- the happy path, the header variants and the Verify scenario --------------------------------


async def test_a_file_imports_its_counts_summing_rows_that_name_one_card(
    seeded_card_db, card_db_path: Path, tmp_path: Path
) -> None:
    path = _write(
        tmp_path,
        "cards.csv",
        "Set,Count,Foil,Name,Notes\n"
        "LEA,2,no,Lightning Bolt,first\n"
        "M11,1,yes,lightning bolt,second printing\n"
        "LEA,4,no,Counterspell,\n",
    )
    before = datetime.now(UTC)

    answer = await _import(seeded_card_db, path)

    assert answer["status"] == "ok"
    assert (answer["rows_read"], answer["cards_stored"], answer["copies_stored"]) == (3, 2, 7)
    assert answer["rows_skipped"] == 0 and answer["skipped"] == []
    imported_at = datetime.fromisoformat(answer["imported_at"])
    assert imported_at.tzinfo is not None and imported_at.utcoffset().total_seconds() == 0
    assert before <= imported_at <= datetime.now(UTC)
    assert _owned(card_db_path) == {"oracle-lightning-bolt": 3, "oracle-counterspell": 4}


@pytest.mark.parametrize(
    ("text", "encoding"),
    [
        pytest.param("name, COUNT \nLightning Bolt,3\n", "utf-8", id="lowercase-padded-reversed"),
        pytest.param("Count,Name\n3,Lightning Bolt\n", "utf-8-sig", id="byte-order-mark"),
        pytest.param(
            '"Name","Count"\r\n"Lightning Bolt","3"\r\n', "utf-8", id="quoted-crlf-reversed"
        ),
    ],
)
async def test_header_variants_import(
    seeded_card_db, card_db_path: Path, tmp_path: Path, text: str, encoding: str
) -> None:
    answer = await _import(seeded_card_db, _write(tmp_path, "v.csv", text, encoding=encoding))

    assert answer["status"] == "ok", answer["message"]
    assert _owned(card_db_path) == {"oracle-lightning-bolt": 3}


async def test_a_moxfield_shaped_export_imports_and_the_lookup_shows_the_summed_count(
    seeded_card_db, card_db_path: Path, tmp_path: Path
) -> None:
    """The story's Verify scenario: Moxfield's header, a card named twice, then the lookup."""
    path = _write(
        tmp_path,
        "moxfield.csv",
        f"{_MOXFIELD_HEADER}\n"
        '"3","0","Lightning Bolt","lea","Near Mint","English","","","2026-01-02 10:00:00.000000",'
        '"161","False","False",""\n'
        '"1","1","Lightning Bolt","m11","Lightly Played","English","foil","burn",'
        '"2026-01-03 11:00:00.000000","149","False","False","1.50"\n'
        '"2","0","Counterspell","lea","Near Mint","English","","","2026-01-04 12:00:00.000000",'
        '"54","False","False",""\n',
    )

    imported = await _import(seeded_card_db, path)
    looked_up = await _lookup(seeded_card_db, "Lightning Bolt", include_owned=True)

    assert imported["status"] == "ok"
    assert (imported["rows_read"], imported["cards_stored"], imported["copies_stored"]) == (3, 2, 6)
    assert looked_up["status"] == "found"
    assert looked_up["card"]["name"] == "Lightning Bolt"
    assert looked_up["owned_count"] == 4
    assert looked_up["collection_imported_at"] == imported["imported_at"]
    assert _owned(card_db_path) == {"oracle-lightning-bolt": 4, "oracle-counterspell": 2}


# --- bad rows ---------------------------------------------------------------------------------


async def test_bad_rows_are_skipped_with_their_row_and_reason_and_good_rows_stored(
    seeded_card_db, card_db_path: Path, tmp_path: Path
) -> None:
    path = _write(
        tmp_path,
        "bad.csv",
        "Count,Name\n"
        "2,Lightning Bolt\n"  # row 2: good
        "1,   \n"  # row 3: blank name
        "1,Not A Real Card\n"  # row 4: unknown
        "1,bolt\n"  # row 5: Lightning Bolt and Thunderbolt
        "0,Counterspell\n"  # row 6
        "-1,Counterspell\n"  # row 7
        "2.5,Counterspell\n"  # row 8
        "x,Counterspell\n"  # row 9
        "\n"  # wholly empty: not a row, not numbered
        ",\n"  # every field blank: not a row either
        " 3 ,Counterspell\n",  # row 10: good, the count's spaces stripped
    )

    answer = await _import(seeded_card_db, path)

    assert answer["status"] == "ok"
    assert answer["rows_read"] == 9
    assert answer["rows_skipped"] == 7
    assert answer["skipped_unlisted"] == 0
    assert [(row["row"], row["name"], row["reason"]) for row in answer["skipped"]] == [
        (3, "", "blank_name"),
        (4, "Not A Real Card", "unknown_card"),
        (5, "bolt", "several_cards"),
        (6, "Counterspell", "bad_count"),
        (7, "Counterspell", "bad_count"),
        (8, "Counterspell", "bad_count"),
        (9, "Counterspell", "bad_count"),
    ]
    assert _owned(card_db_path) == {"oracle-lightning-bolt": 2, "oracle-counterspell": 3}


async def test_a_blank_line_shifts_no_row_number(
    seeded_card_db, card_db_path: Path, tmp_path: Path
) -> None:
    """Records are numbered among all records, blank ones included; blank ones are not rows."""
    path = _write(
        tmp_path,
        "blanks.csv",
        "\n"  # record 1: blank, above the header
        "Count,Name\n"  # record 2: the header
        "1,Lightning Bolt\n"  # record 3
        "\n"  # record 4: blank
        "x,Counterspell\n",  # record 5: bad count
    )

    answer = await _import(seeded_card_db, path)

    assert answer["status"] == "ok"
    assert answer["rows_read"] == 2
    assert [(row["row"], row["reason"]) for row in answer["skipped"]] == [(5, "bad_count")]
    assert _owned(card_db_path) == {"oracle-lightning-bolt": 1}


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        pytest.param(
            "Count,Set,Name\n3\n1,LEA,Lightning Bolt\n", "blank_name", id="ends-before-name"
        ),
        pytest.param(
            "Name,Set,Count\nCounterspell\nLightning Bolt,LEA,1\n",
            "bad_count",
            id="ends-before-count",
        ),
    ],
)
async def test_a_row_that_ends_before_its_column_is_skipped_and_the_rest_stored(
    seeded_card_db, card_db_path: Path, tmp_path: Path, text: str, reason: str
) -> None:
    answer = await _import(seeded_card_db, _write(tmp_path, "short.csv", text))

    assert answer["status"] == "ok"
    assert [(row["row"], row["reason"]) for row in answer["skipped"]] == [(2, reason)]
    assert _owned(card_db_path) == {"oracle-lightning-bolt": 1}


@pytest.mark.parametrize(
    ("count", "stored"),
    [
        pytest.param("007", 7, id="two-leading-zeros"),
        pytest.param("0" * 5000 + "1", 1, id="zeros-past-pythons-int-digit-limit"),
    ],
)
async def test_a_count_with_leading_zeros_is_stored_as_its_value(
    seeded_card_db, card_db_path: Path, tmp_path: Path, count: str, stored: int
) -> None:
    path = _write(tmp_path, "zeros.csv", f"Count,Name\n{count},Counterspell\n")

    answer = await _import(seeded_card_db, path)

    assert answer["status"] == "ok"
    assert answer["skipped"] == []
    assert _owned(card_db_path) == {"oracle-counterspell": stored}


@pytest.mark.parametrize(
    "count",
    [
        pytest.param(str(2**63), id="past-sqlite-integer"),
        pytest.param("1" * 20, id="twenty-digits"),
        pytest.param("9" * 5000, id="past-pythons-int-digit-limit"),
        pytest.param("0" * 5000 + str(2**63), id="zero-padded-past-sqlite-integer"),
        pytest.param("٣", id="non-ascii-digit"),
    ],
)
async def test_a_count_sqlite_cannot_store_is_a_bad_count(
    seeded_card_db, card_db_path: Path, tmp_path: Path, count: str
) -> None:
    path = _write(tmp_path, "big.csv", f"Count,Name\n{count},Counterspell\n1,Lightning Bolt\n")

    answer = await _import(seeded_card_db, path)

    assert answer["status"] == "ok"
    assert [(row["row"], row["reason"]) for row in answer["skipped"]] == [(2, "bad_count")]
    assert _owned(card_db_path) == {"oracle-lightning-bolt": 1}


@pytest.mark.parametrize(
    "second",
    [
        pytest.param("Counterspell", id="same-card"),
        pytest.param("Lightning Bolt", id="another-card-past-the-total"),
    ],
)
async def test_the_largest_storable_count_is_kept_and_a_row_past_it_skipped(
    seeded_card_db, card_db_path: Path, tmp_path: Path, second: str
) -> None:
    """The bound is SQLite's INTEGER range, applied to the card's sum and to the total copies."""
    most = 2**63 - 1
    path = _write(tmp_path, "max.csv", f"Count,Name\n{most},Counterspell\n1,{second}\n")

    answer = await _import(seeded_card_db, path)

    assert answer["status"] == "ok"
    assert [(row["row"], row["reason"]) for row in answer["skipped"]] == [(3, "bad_count")]
    assert answer["copies_stored"] == most
    assert _owned(card_db_path) == {"oracle-counterspell": most}


async def test_many_bad_rows_list_fifty_state_the_limit_and_count_the_rest(
    seeded_card_db, tmp_path: Path
) -> None:
    long_name = "Q" * 300
    lines = ["Count,Name", f"1,{long_name}", *(f"1,Unknown Card {i}" for i in range(59))]
    lines.append("1,Counterspell")
    path = _write(tmp_path, "many.csv", "\n".join(lines) + "\n")

    answer = await _import(seeded_card_db, path)

    assert answer["status"] == "ok"
    assert answer["rows_read"] == 61
    assert answer["rows_skipped"] == 60
    assert answer["skipped_limit"] == 50
    assert len(answer["skipped"]) == 50
    assert answer["skipped_unlisted"] == 10
    assert answer["skipped"][0] == {"row": 2, "name": "Q" * 100, "reason": "unknown_card"}
    assert answer["skipped"][-1]["row"] == 51


# --- replace, and the files that store nothing ------------------------------------------------


async def test_a_second_import_replaces_the_whole_collection(
    seeded_card_db, card_db_path: Path, tmp_path: Path
) -> None:
    await _import_base(seeded_card_db, tmp_path)

    second = await _import(seeded_card_db, _write(tmp_path, "b.csv", "Count,Name\n5,Thunderbolt\n"))
    counterspell = await _lookup(seeded_card_db, "Counterspell", include_owned=True)

    assert second["status"] == "ok"
    assert _owned(card_db_path) == {"oracle-thunderbolt": 5}
    assert counterspell["status"] == "found"
    assert counterspell["owned_count"] == 0
    assert counterspell["collection_imported_at"] == second["imported_at"]


@pytest.mark.parametrize(
    ("text", "rows_read", "rows_skipped"),
    [
        pytest.param("Count,Name\n0,Counterspell\n1,Not A Real Card\n", 2, 2, id="all-rows-bad"),
        pytest.param("Count,Name\n", 0, 0, id="header-only"),
        pytest.param("Count,Name\n\n,\n", 0, 0, id="header-and-empty-records"),
    ],
)
async def test_a_file_that_stores_nothing_keeps_the_old_collection(
    seeded_card_db, card_db_path: Path, tmp_path: Path, text: str, rows_read: int, rows_skipped: int
) -> None:
    await _import_base(seeded_card_db, tmp_path)
    meta = _meta(card_db_path)

    answer = await _import(seeded_card_db, _write(tmp_path, "nothing.csv", text))

    assert answer["status"] == "nothing_stored"
    assert (answer["rows_read"], answer["rows_skipped"]) == (rows_read, rows_skipped)
    assert answer["cards_stored"] == 0 and answer["imported_at"] is None
    assert "Nothing was stored" in answer["message"]
    assert ("skipped" in answer["message"]) == (rows_skipped > 0)
    assert _owned(card_db_path) == _BASE
    assert _meta(card_db_path) == meta


# --- rejected files ---------------------------------------------------------------------------


def _rejected_file(tmp_path: Path, case: str) -> str:
    """The path for one rejection case; every file that exists names the sentinel."""
    row = f"1,{_SENTINEL}\n"
    if case == "missing":
        return str(tmp_path / "no-such-file.csv")
    if case == "blank":
        return "   "
    if case == "directory":
        folder = tmp_path / "a-folder.csv"
        folder.mkdir()
        return str(folder)
    if case == "not_utf8":
        return _write(tmp_path, "latin.csv", f"Count,Name\n{row}1,Jötun Grunt\n", encoding="cp1252")
    if case == "too_large":
        # Just over 10,000,000 bytes and under 10 MiB: the limit is decimal megabytes.
        path = tmp_path / "huge.csv"
        head = f"Count,Name\n{row}"
        padding = 10_000_001 - len(head)
        path.write_bytes(f"{head}1,{'x' * (padding - 3)}\n".encode())
        assert 10_000_000 < path.stat().st_size < 10 * 1024 * 1024
        return str(path)
    if case == "field_too_long":
        return _write(tmp_path, "field.csv", f"Count,Name\n{row}1,{'x' * 200_000}\n")
    if case == "unclosed_quote":
        # A lenient reader folds every row after the open quote into one cell and stores the rest.
        body = f'2,Lightning Bolt,ok\n4,Counterspell,"unfinished\n1,{_SENTINEL},ok\n'
        return _write(tmp_path, "unclosed.csv", f"Count,Name,Notes\n{body}")
    if case == "stray_quote":
        return _write(tmp_path, "stray.csv", f'Count,Name\n2,"Lightning Bolt"x\n{row}')
    if case == "name_twice":
        return _write(tmp_path, "twice.csv", f"Count,Name,name\n1,{_SENTINEL},x\n")
    if case == "count_twice":
        return _write(tmp_path, "twice.csv", f"Count, count ,Name\n1,1,{_SENTINEL}\n")
    if case == "tradelist_only":
        return _write(tmp_path, "trade.csv", f"Tradelist Count,Name\n{row}")
    if case == "no_name_column":
        return _write(tmp_path, "noname.csv", f"Count,Card Name\n{row}")
    if case == "empty_file":
        return _write(tmp_path, "empty.csv", "")
    if case == "semicolons":
        return _write(tmp_path, "semi.csv", f"Count;Name\n1;{_SENTINEL}\n")
    raise AssertionError(case)


@pytest.mark.parametrize(
    ("case", "check"),
    [
        pytest.param("missing", "missing", id="missing-path"),
        pytest.param("blank", "missing", id="blank-path"),
        pytest.param("directory", "unreadable", id="directory"),
        pytest.param("not_utf8", "not_utf8", id="not-utf8"),
        pytest.param("too_large", "too_large", id="over-10-mb"),
        pytest.param("field_too_long", "unreadable", id="csv-error"),
        pytest.param("unclosed_quote", "unreadable", id="unclosed-quote"),
        pytest.param("stray_quote", "unreadable", id="text-after-closing-quote"),
        pytest.param("name_twice", "bad_header", id="name-twice"),
        pytest.param("count_twice", "bad_header", id="count-twice"),
        pytest.param("tradelist_only", "bad_header", id="tradelist-count-only"),
        pytest.param("no_name_column", "bad_header", id="no-name-column"),
        pytest.param("empty_file", "bad_header", id="empty-file"),
        pytest.param("semicolons", "bad_header", id="semicolon-separated"),
    ],
)
async def test_a_rejected_file_names_its_check_stores_nothing_and_echoes_nothing(
    seeded_card_db, card_db_path: Path, tmp_path: Path, case: str, check: str
) -> None:
    await _import_base(seeded_card_db, tmp_path)
    meta = _meta(card_db_path)

    answer = await _import(seeded_card_db, _rejected_file(tmp_path, case))

    assert answer["status"] == "rejected"
    assert answer["rejected_check"] == check
    assert answer["rows_read"] == 0 and answer["skipped"] == []
    if check == "bad_header":
        assert "comma-separated" in answer["message"]
    if check == "missing":
        assert "full path" in answer["message"]
    wire = json.dumps(answer)
    assert _SENTINEL not in wire and "Jötun" not in wire and "xxxxxxxx" not in wire
    assert "0xf6" not in wire.lower() and "\\xf6" not in wire.lower(), "no decoder text"
    assert _owned(card_db_path) == _BASE
    assert _meta(card_db_path) == meta


async def test_a_path_starting_with_a_tilde_is_read_from_the_home_folder(
    seeded_card_db, card_db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # ``HOME`` on POSIX, ``USERPROFILE`` on Windows.
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    _write(tmp_path, "home.csv", "Count,Name\n2,Counterspell\n")

    answer = await _import(seeded_card_db, "~/home.csv")

    assert answer["status"] == "ok"
    assert _owned(card_db_path) == {"oracle-counterspell": 2}


# --- a failed write, an empty card database, an older database --------------------------------


async def test_a_write_that_fails_partway_leaves_the_old_collection(
    seeded_card_db, card_db_path: Path, tmp_path: Path
) -> None:
    await _import_base(seeded_card_db, tmp_path)
    meta = _meta(card_db_path)
    with closing(sqlite3.connect(card_db_path)) as conn:
        conn.execute(
            "CREATE TRIGGER planted_failure BEFORE INSERT ON owned_cards "
            "WHEN NEW.oracle_id = 'oracle-thunderbolt' "
            "BEGIN SELECT RAISE(ABORT, 'planted failure'); END"
        )
        conn.commit()

    # Counterspell's row is inserted first; Thunderbolt's then aborts the statement.
    answer = await _import(
        seeded_card_db, _write(tmp_path, "c.csv", "Count,Name\n9,Counterspell\n9,Thunderbolt\n")
    )

    assert answer["status"] == "error"
    assert "unchanged" in answer["message"]
    assert "planted failure" in answer["message"], "the database's own reason"
    assert "INSERT" not in answer["message"], "no SQL statement echoed"
    assert _owned(card_db_path) == _BASE
    assert _meta(card_db_path) == meta


async def test_an_empty_card_database_answers_database_not_initialized_from_both_tools(
    empty_card_db, card_db_path: Path, tmp_path: Path
) -> None:
    path = _write(tmp_path, "cards.csv", "Count,Name\n1,Lightning Bolt\n")

    imported = await _import(empty_card_db, path)
    looked_up = await _lookup(empty_card_db, "Lightning Bolt", include_owned=True)

    assert imported["status"] == "database_not_initialized"
    assert looked_up["status"] == "database_not_initialized"
    assert _owned(card_db_path) == {} and _meta(card_db_path) == []


async def test_a_database_without_the_collection_tables_creates_them_on_first_import(
    seeded_card_db, card_db_path: Path, tmp_path: Path
) -> None:
    with closing(sqlite3.connect(card_db_path)) as conn:
        conn.execute("DROP TABLE owned_cards")
        conn.execute("DROP TABLE collection_meta")
        conn.commit()

    before = await _lookup(seeded_card_db, "Counterspell", include_owned=True)
    answer = await _import(
        seeded_card_db, _write(tmp_path, "c.csv", "Count,Name\n2,Counterspell\n")
    )
    after = await _lookup(seeded_card_db, "Counterspell", include_owned=True)

    assert before["status"] == "collection_not_imported"
    assert answer["status"] == "ok"
    assert _owned(card_db_path) == {"oracle-counterspell": 2}
    assert after["owned_count"] == 2


# --- the lookup -------------------------------------------------------------------------------


async def test_an_include_owned_lookup_of_an_unowned_card_answers_zero_and_the_import_time(
    seeded_card_db, tmp_path: Path
) -> None:
    imported = await _import_base(seeded_card_db, tmp_path)

    answer = await _lookup(seeded_card_db, "Thunderbolt", include_owned=True)

    assert answer["status"] == "found"
    assert answer["owned_count"] == 0
    assert answer["collection_imported_at"] == imported["imported_at"]
    assert datetime.fromisoformat(imported["imported_at"]).isoformat() in answer["message"]


async def test_an_ambiguous_include_owned_lookup_carries_no_count(
    seeded_card_db, tmp_path: Path
) -> None:
    await _import_base(seeded_card_db, tmp_path)

    answer = await _lookup(seeded_card_db, "bolt", include_owned=True)

    assert answer["status"] == "ambiguous"
    assert set(answer) == _LOOKUP_KEYS
    assert {match["name"] for match in answer["matches"]} == {"Lightning Bolt", "Thunderbolt"}
    assert all("owned_count" not in match for match in answer["matches"])


async def test_an_include_owned_lookup_with_nothing_imported_names_the_import(
    seeded_card_db,
) -> None:
    answer = await _lookup(seeded_card_db, "Lightning Bolt", include_owned=True)

    assert answer["status"] == "collection_not_imported"
    assert answer["card"] is None
    assert "import_collection" in answer["message"]
    assert set(answer) == _LOOKUP_KEYS


@pytest.mark.parametrize("args", [{}, {"include_owned": False}], ids=["omitted", "false"])
async def test_a_lookup_that_does_not_ask_answers_exactly_as_before(
    seeded_card_db, tmp_path: Path, args: dict[str, Any]
) -> None:
    """INV-3: no new keys, with or without a collection imported."""
    without = await _lookup(seeded_card_db, "Lightning Bolt", **args)
    await _import_base(seeded_card_db, tmp_path)
    with_collection = await _lookup(seeded_card_db, "Lightning Bolt", **args)

    assert set(without) == _LOOKUP_KEYS
    assert with_collection == without
    assert without["message"] == "Found 'Lightning Bolt'."
