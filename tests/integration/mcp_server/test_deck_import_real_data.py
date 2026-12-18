"""Plain and qualified import lines against the real Clearwater Pathway rows (backlog story 2).

The real corpus holds an art-series twin of Clearwater Pathway: ``Clearwater Pathway // Clearwater
Pathway`` (``aznr`` 25, type ``Card // Card``, its own Oracle id) beside the playable ``Clearwater
Pathway // Murkwater Pathway`` (``Land // Land``). Neither name equals ``Clearwater Pathway``, so
the resolver's exact step misses and, before the art-card exclusion, the partial step answered
``ambiguous``. This module copies both real rows into a ``tmp_path`` database and drives the
import and the lookup through the MCP server, so a Scryfall change to either row fails here by
name.

Environment policy, as in ``tests/integration/logic/test_copy_exceptions_real_data.py``: no or
uninitialised central ``cards.db`` (fresh checkout, CI) skips the module; the real database is
opened read-only and immutable through :func:`~tests.fixtures.real_data.read_only_url` and never
written.
"""

import asyncio
from pathlib import Path
from typing import Any

import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from sqlalchemy import inspect, select

from src.data.database import (
    create_engine,
    create_session_factory,
    init_database,
    is_database_initialized,
)
from src.data.models.card import CardModel
from src.mcp_server.server import build_server
from tests.fixtures.real_data import REAL_DATABASE_FILE, read_only_url

pytestmark = pytest.mark.integration

_PLAYABLE = "Clearwater Pathway // Murkwater Pathway"
_ART = "Clearwater Pathway // Clearwater Pathway"


async def _read_rows() -> list[dict[str, Any]] | None:
    """The two real Clearwater rows as column dicts, or None when there is no real database."""
    if not REAL_DATABASE_FILE.is_file():
        return None
    engine = create_engine(read_only_url(REAL_DATABASE_FILE), ensure_indexes=False)
    try:
        async with create_session_factory(engine)() as session:
            if not await is_database_initialized(session):
                return None
            found = await session.execute(
                select(CardModel).where(CardModel.name.in_((_PLAYABLE, _ART)))
            )
            attrs = [attr.key for attr in inspect(CardModel).column_attrs]
            return [{key: getattr(model, key) for key in attrs} for model in found.scalars()]
    finally:
        await engine.dispose()


@pytest.fixture(scope="module")
def clearwater_rows() -> dict[str, dict[str, Any]]:
    """Read the real rows once; skip without a database, fail when either row is gone."""
    rows = asyncio.run(_read_rows())
    if rows is None:
        pytest.skip("cards.db not initialized — run initialize_database (fresh checkout has no DB)")
    by_name = {row["name"]: row for row in rows}
    missing = sorted({_PLAYABLE, _ART} - set(by_name))
    if missing:
        pytest.fail(f"this cards.db has no {missing}; Scryfall renamed or dropped a row")
    return by_name


async def _call_many(
    db_path: Path, rows: list[dict[str, Any]], calls: list[tuple[str, dict[str, Any]]]
) -> list[dict[str, Any]]:
    """Seed ``rows`` into a fresh ``db_path`` and run each ``(tool, args)`` in one MCP session.

    A ``{deck_id}`` placeholder in a string argument is replaced by a deck created first.
    """
    engine = create_engine(f"sqlite+aiosqlite:///{db_path.as_posix()}")
    await init_database(engine)
    session_factory = create_session_factory(engine)
    try:
        async with session_factory() as session:
            session.add_all(CardModel(**row) for row in rows)
            await session.commit()
        answers = []
        server = build_server(session_factory=session_factory)
        async with create_connected_server_and_client_session(server) as client:
            created = await client.call_tool("create_deck", {"name": "Clearwater"})
            deck_id = created.structuredContent["deck"]["id"]
            for tool, args in calls:
                bound = {
                    key: value.replace("{deck_id}", deck_id) if isinstance(value, str) else value
                    for key, value in args.items()
                }
                result = await client.call_tool(tool, bound)
                assert not result.isError, (tool, result.content)
                answers.append(result.structuredContent)
        return answers
    finally:
        await engine.dispose()


async def test_plain_and_qualified_clearwater_lines_import_the_playable_card(
    tmp_path: Path, clearwater_rows: dict[str, dict[str, Any]]
) -> None:
    """R6 on real rows: both line shapes resolve to the playable card, never ``ambiguous``."""
    playable_id = clearwater_rows[_PLAYABLE]["id"]
    assert clearwater_rows[_ART]["type_line"] == "Card // Card"

    (imported,) = await _call_many(
        tmp_path / "clearwater.db",
        list(clearwater_rows.values()),
        [
            (
                "import_decklist",
                {
                    "deck_id": "{deck_id}",
                    "arena_export": (
                        "Deck\n1 Clearwater Pathway\n\nSideboard\n1 Clearwater Pathway (ZNR) 260\n"
                    ),
                },
            )
        ],
    )

    assert imported["status"] == "ok", imported["message"]
    assert [line["status"] for line in imported["results"]] == ["ok", "ok"]
    assert [line["card_id"] for line in imported["results"]] == [playable_id, playable_id]


async def test_lookup_clearwater_pathway_finds_the_playable_card(
    tmp_path: Path, clearwater_rows: dict[str, dict[str, Any]]
) -> None:
    """The shared-resolver fix reaches ``lookup_card_by_name``; the art card keeps its full name."""
    partial, full_art = await _call_many(
        tmp_path / "clearwater.db",
        list(clearwater_rows.values()),
        [
            ("lookup_card_by_name", {"card_name": "Clearwater Pathway"}),
            ("lookup_card_by_name", {"card_name": _ART}),
        ],
    )

    assert partial["status"] == "found", partial["message"]
    assert partial["card"]["id"] == clearwater_rows[_PLAYABLE]["id"]
    assert full_art["status"] == "found", full_art["message"]
    assert full_art["card"]["id"] == clearwater_rows[_ART]["id"]
