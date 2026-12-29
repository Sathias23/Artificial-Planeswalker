"""``report_set_coverage`` through a real MCP session, over a real import of a made-up bulk file.

The bulk file goes through :func:`~src.data.importers.scryfall.import_scryfall_bulk_data` with only
its network seams stood in, and the collection through ``import_collection``, so these cover the
whole path: which printings each set's packs hold, stored by the import, then counted against the
format, the platform and the collection. Every card, set and collection here is made up.
"""

from pathlib import Path
from typing import Any

import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.data.importers.importer import ImportStatistics
from src.data.importers.scryfall import import_scryfall_bulk_data
from src.data.models.card_set import CardSetModel, SetCardModel
from src.data.repositories.card_set import CardSetRepository
from src.mcp_server.server import build_server
from src.mcp_server.tools.initialize_database import initialize_database
from tests.fixtures.scryfall_bulk import import_through_orchestrator, serve_bulk_file

type SessionFactory = async_sessionmaker[AsyncSession]

_LEGAL = {"standard": "legal", "modern": "legal"}
_MODERN_ONLY = {"standard": "not_legal", "modern": "legal"}
_SETS = {
    "new": ("Newest Set", "2026-08-14"),
    "mid": ("Middle Set", "2025-01-10"),
    "old": ("Old Set", "2015-01-10"),
    "fut": ("Future Set", "2999-01-01"),
}


def _printing(name: str, code: str, rarity: str = "common", **extra: Any) -> dict[str, Any]:
    """One raw Scryfall printing of ``name`` in set ``code``, in its packs and on every platform."""
    set_name, released_at = _SETS[code]
    return {
        "id": f"{code}-{name}",
        "oracle_id": f"oracle-{name}",
        "name": name,
        "lang": "en",
        "mana_cost": "{G}",
        "cmc": 1.0,
        "type_line": "Creature — Elf",
        "oracle_text": "",
        "rarity": rarity,
        "set": code,
        "set_name": set_name,
        "set_type": "expansion",
        "released_at": released_at,
        "collector_number": "1",
        "colors": ["G"],
        "color_identity": ["G"],
        "keywords": [],
        "legalities": _LEGAL,
        "games": ["paper", "arena"],
        "booster": True,
        **extra,
    }


def _bulk() -> list[dict[str, Any]]:
    """Three released sets and one unreleased.

    ``Shared Elf`` is printed in ``mid`` and reprinted in ``new``, and the import keeps the ``new``
    printing only. ``new`` carries no booster flag, as Scryfall's 2026 sets do not. ``old`` is
    Modern-only but for one reprinted Standard card.
    """
    return [
        _printing("Shared Elf", "mid"),
        _printing("Mid Common", "mid"),
        _printing("Mid Rare", "mid", "rare"),
        _printing("Mid Banned", "mid", "rare", legalities={"standard": "banned"}),
        _printing("Shared Elf", "new", booster=False),
        _printing("New Common", "new", booster=False),
        _printing("New Paper Only", "new", booster=False, games=["paper"]),
        _printing("New Mythic", "new", "mythic", booster=False),
        _printing("New Bundle Card", "new", "rare", booster=False, promo_types=["bundle"]),
        _printing("Shared Elf", "old"),
        *(_printing(f"Old Card {n}", "old", legalities=_MODERN_ONLY) for n in range(4)),
        _printing("Future Card", "fut"),
    ]


async def _call(session_factory: SessionFactory, **args: Any) -> dict[str, Any]:
    async with create_connected_server_and_client_session(
        build_server(session_factory=session_factory)
    ) as client:
        result = await client.call_tool("report_set_coverage", args)
    assert result.isError is False, result.content
    assert result.structuredContent is not None
    return result.structuredContent


async def _own(session_factory: SessionFactory, tmp_path: Path, *names: str) -> None:
    path = tmp_path / "owned.csv"
    rows = "".join(f"1,{name}\n" for name in names)
    path.write_text(f"Count,Name\n{rows}", encoding="utf-8")
    async with create_connected_server_and_client_session(
        build_server(session_factory=session_factory)
    ) as client:
        result = await client.call_tool("import_collection", {"path": str(path)})
    assert result.structuredContent is not None
    assert result.structuredContent["cards_stored"] == len(names)


@pytest.fixture
async def imported_db(
    empty_card_db: SessionFactory, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> SessionFactory:
    """The made-up bulk file imported, and nothing owned yet."""
    async with empty_card_db() as session:
        await import_through_orchestrator(session, monkeypatch, _bulk(), temp_dir=tmp_path)
    return empty_card_db


def _shares(answer: dict[str, Any]) -> list[tuple[str, int, int]]:
    return [(entry["set_code"], entry["owned"], entry["cards"]) for entry in answer["sets"]]


async def test_the_report_ranks_the_formats_sets_least_owned_first(
    imported_db: SessionFactory, tmp_path: Path
) -> None:
    await _own(imported_db, tmp_path, "Shared Elf", "Mid Common")

    answer = await _call(imported_db, format="Standard ")

    assert answer["status"] == "ok"
    assert answer["format"] == "standard"
    # Shared Elf is one card of each set, though the card table keeps only its newest printing. The
    # banned and bundle-only cards are not counted, and neither `old` nor `fut` is listed.
    assert _shares(answer) == [("new", 1, 4), ("mid", 2, 3)]
    assert answer["total_sets"] == 2
    assert answer["sets"][0] == {
        "set_code": "new",
        "set_name": "Newest Set",
        "set_type": "expansion",
        "released_at": "2026-08-14",
        "cards": 4,
        "owned": 1,
        "missing": 3,
        "percent_owned": 25.0,
        "by_rarity": [
            {"rarity": "common", "cards": 3, "owned": 1},
            {"rarity": "mythic", "cards": 1, "owned": 0},
        ],
    }
    assert "1 of 4 cards in Newest Set (25.0%)" in answer["message"]
    assert answer["collection_imported_at"] is not None


async def test_most_owned_first_and_the_limit(imported_db: SessionFactory, tmp_path: Path) -> None:
    await _own(imported_db, tmp_path, "Shared Elf", "Mid Common")

    answer = await _call(imported_db, format="standard", order="most_owned", limit=1)

    assert _shares(answer) == [("mid", 2, 3)]
    assert answer["total_sets"] == 2
    assert "Showing 1; raise `limit`" in answer["message"]


async def test_at_the_largest_limit_the_message_does_not_say_to_raise_it(
    imported_db: SessionFactory, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    await _own(imported_db, tmp_path, "Shared Elf")
    monkeypatch.setattr("src.mcp_server.tools.set_coverage.MAX_SETS", 1)

    answer = await _call(imported_db, format="standard", limit=1)

    assert answer["total_sets"] == 2
    assert "raise `limit`" not in answer["message"]
    assert "Showing 1; pass the other `order` or narrow `games`" in answer["message"]


async def test_games_counts_only_cards_on_those_platforms(
    imported_db: SessionFactory, tmp_path: Path
) -> None:
    await _own(imported_db, tmp_path, "Shared Elf", "New Paper Only")

    arena = await _call(imported_db, format="standard", games=["arena"])
    either = await _call(imported_db, format="standard", games=["arena", "paper"])

    assert _shares(arena) == [("new", 1, 3), ("mid", 1, 3)]
    assert dict((code, cards) for code, _, cards in _shares(either)) == {"new": 4, "mid": 3}


async def test_a_wider_format_brings_the_older_set_in(
    imported_db: SessionFactory, tmp_path: Path
) -> None:
    await _own(imported_db, tmp_path, "Old Card 0")

    answer = await _call(imported_db, format="modern")

    assert ("old", 1, 5) in _shares(answer)


async def test_no_set_in_the_format_answers_empty(
    imported_db: SessionFactory, tmp_path: Path
) -> None:
    await _own(imported_db, tmp_path, "Shared Elf")

    answer = await _call(imported_db, format="oldschool", games=["mtgo"])

    assert answer["status"] == "empty"
    assert "oldschool on mtgo" in answer["message"]


@pytest.mark.parametrize(
    ("args", "named"),
    [
        ({"format": "potato"}, "potato"),
        ({"format": ""}, "Unknown format"),
        ({"format": "standard", "games": ["arena", "xbox"]}, "xbox"),
        ({"format": "standard", "limit": 0}, "limit"),
        ({"format": "standard", "limit": 101}, "limit"),
    ],
)
async def test_a_bad_argument_is_invalid_before_the_database_is_read(
    empty_card_db: SessionFactory, args: dict[str, Any], named: str
) -> None:
    answer = await _call(empty_card_db, **args)

    assert answer["status"] == "invalid"
    assert named in answer["message"]


async def test_an_empty_database_says_to_initialize_it(empty_card_db: SessionFactory) -> None:
    assert (await _call(empty_card_db, format="standard"))["status"] == "database_not_initialized"


async def test_no_collection_says_to_import_one(imported_db: SessionFactory) -> None:
    answer = await _call(imported_db, format="standard")

    assert answer["status"] == "collection_not_imported"
    assert "import_collection" in answer["message"]


async def test_a_database_from_before_the_set_tables_says_to_refresh_then_reports(
    imported_db: SessionFactory, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The upgrade path: the refresh the message asks for makes the tables and keeps the cards."""
    await _own(imported_db, tmp_path, "Shared Elf")
    async with imported_db() as session:
        await session.execute(text("DROP TABLE set_cards"))
        await session.execute(text("DROP TABLE card_sets"))
        await session.commit()

    before = await _call(imported_db, format="standard")
    assert before["status"] == "set_data_missing"
    assert "`initialize_database`" in before["message"] and "update=true" in before["message"]

    async with imported_db() as session:
        await import_through_orchestrator(session, monkeypatch, _bulk(), temp_dir=tmp_path)

    assert _shares(await _call(imported_db, format="standard")) == [("new", 1, 4), ("mid", 1, 3)]


async def test_a_refresh_replaces_the_stored_sets(
    imported_db: SessionFactory, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    async with imported_db() as session:
        await import_through_orchestrator(
            session, monkeypatch, [_printing("Mid Common", "mid")], temp_dir=tmp_path
        )
        assert (await session.execute(select(CardSetModel.code))).scalars().all() == ["mid"]
        assert (await session.execute(select(SetCardModel.oracle_id))).scalars().all() == [
            "oracle-Mid Common"
        ]


async def _stored_sets(session: AsyncSession) -> list[str]:
    rows = await session.execute(select(CardSetModel.code).order_by(CardSetModel.code))
    return list(rows.scalars().all())


async def test_a_bulk_file_without_every_printing_leaves_the_stored_sets_alone(
    imported_db: SessionFactory, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """``oracle_cards`` holds one printing per card, so its sets would be missing most cards."""
    serve_bulk_file(monkeypatch, [_printing("Mid Common", "mid")], bulk_type="oracle_cards")
    async with imported_db() as session:
        await import_scryfall_bulk_data(session, bulk_type="oracle_cards", temp_dir=tmp_path)
        assert await _stored_sets(session) == ["fut", "mid", "new", "old"]


async def test_a_failed_set_write_keeps_the_import_and_the_old_sets_and_says_so(
    imported_db: SessionFactory, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def locked(*_: Any) -> Any:
        raise OperationalError("INSERT", {}, Exception("database is locked"))

    monkeypatch.setattr("src.data.repositories.card_set.insert", locked)
    async with imported_db() as session:
        stats = await import_through_orchestrator(
            session, monkeypatch, [_printing("Added Later", "mid")], temp_dir=tmp_path
        )
        assert stats.set_data_failed is True
        assert stats.total_inserted == 1
        assert await _stored_sets(session) == ["fut", "mid", "new", "old"], "the delete rolled back"


async def test_initialize_database_passes_the_failure_on() -> None:
    async def importer(session: AsyncSession, *, bulk_type: str) -> ImportStatistics:
        stats = ImportStatistics()
        stats.set_data_failed = True
        return stats

    result = await initialize_database(import_fn=importer)

    assert result.status == "ok"
    assert "`report_set_coverage`" in result.message and "update=true" in result.message


async def test_a_restricted_card_counts_and_a_banned_common_does_not(
    empty_card_db: SessionFactory, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Both belong to the format, so neither keeps the set out of it."""
    bulk = [
        _printing("Plain", "mid", legalities={"vintage": "legal"}),
        _printing("One Copy", "mid", legalities={"vintage": "restricted"}),
        _printing("Gone", "mid", legalities={"vintage": "banned"}),
    ]
    async with empty_card_db() as session:
        await import_through_orchestrator(session, monkeypatch, bulk, temp_dir=tmp_path)
    await _own(empty_card_db, tmp_path, "One Copy", "Gone")

    assert _shares(await _call(empty_card_db, format="vintage")) == [("mid", 1, 2)]


async def test_sets_larger_than_one_insert_are_stored_whole(
    empty_card_db: SessionFactory, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr("src.data.repositories.card_set._INSERT_CHUNK_SIZE", 2)
    async with empty_card_db() as session:
        await import_through_orchestrator(session, monkeypatch, _bulk(), temp_dir=tmp_path)
    await _own(empty_card_db, tmp_path, "Shared Elf")

    answer = await _call(empty_card_db, format="modern")

    assert _shares(answer) == [("old", 1, 5), ("new", 1, 4), ("mid", 1, 3)]


async def test_a_file_that_names_no_booster_set_leaves_the_stored_sets_alone(
    imported_db: SessionFactory, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    async with imported_db() as session:
        stats = await import_through_orchestrator(
            session,
            monkeypatch,
            [_printing("Promo", "mid", set_type="promo")],
            temp_dir=tmp_path,
        )
        assert stats.set_data_failed is False
        assert await _stored_sets(session) == ["fut", "mid", "new", "old"]


async def test_a_stale_rows_ban_is_not_hidden_by_the_other_row(
    imported_db: SessionFactory, tmp_path: Path
) -> None:
    """Of a card's two rows the stricter one holds: `banned` sorts before `legal` as text."""
    await _own(imported_db, tmp_path, "Shared Elf")
    async with imported_db() as session:
        await session.execute(
            text("CREATE TEMP TABLE dup AS SELECT * FROM cards WHERE name = 'Mid Banned'")
        )
        await session.execute(
            text("UPDATE dup SET id = 'stale-' || id, legalities = '{\"standard\": \"legal\"}'")
        )
        await session.execute(text("INSERT INTO cards SELECT * FROM dup"))
        await session.commit()

    assert ("mid", 1, 3) in _shares(await _call(imported_db, format="standard"))


async def test_two_rows_of_one_card_count_once(imported_db: SessionFactory, tmp_path: Path) -> None:
    """A skipped reconcile can leave a stale printing beside the kept one."""
    await _own(imported_db, tmp_path, "Mid Common")
    async with imported_db() as session:
        await session.execute(text("CREATE TEMP TABLE dup AS SELECT * FROM cards"))
        await session.execute(text("UPDATE dup SET id = 'stale-' || id"))
        await session.execute(text("INSERT INTO cards SELECT * FROM dup"))
        await session.commit()

    assert _shares(await _call(imported_db, format="standard")) == [("new", 0, 4), ("mid", 1, 3)]


async def test_has_sets_is_false_until_a_set_is_stored(empty_card_db: SessionFactory) -> None:
    async with empty_card_db() as session:
        assert await CardSetRepository(session).has_sets() is False
