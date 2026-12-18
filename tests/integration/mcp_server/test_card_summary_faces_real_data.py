"""Card summaries of multi-faced cards, read against the real Scryfall corpus (backlog bug 1).

The reproduction on real rows: ``load_deck`` over a deck of a transform card, a modal
double-faced card, an adventure, a split card and Lightning Bolt shows each multi-faced card's
mana cost and rules text joined across its real faces, and Bolt exactly as stored.

Environment policy, as in ``test_copy_exceptions_real_data.py``: no or uninitialised central
``cards.db`` (fresh checkout, CI) skips the module. The real database is opened read-only and
immutable (the same URI :func:`~tests.fixtures.real_data.read_only_url` builds) and copied into
``tmp_path`` with the SQLite backup API; the deck is written to the copy, never to the real file.
Beside the join itself, known values of the real rows are pinned, so a mistake shared by the code
and this module's own join still fails.
"""

import sqlite3
from pathlib import Path
from typing import Any, Final
from urllib.parse import quote

import pytest
from sqlalchemy import select

from src.data.database import create_engine, create_session_factory, is_database_initialized
from src.data.models.card import CardModel
from src.data.repositories.deck import DeckRepository
from src.mcp_server.tools.deck_management import load_deck
from tests.fixtures.real_data import REAL_DATABASE_FILE

pytestmark = pytest.mark.integration

#: Transform, modal double-faced, adventure, split.
_MULTI_FACED: Final = (
    "Legion's Landing // Adanto, the First Fort",
    "Shatterskull Smashing // Shatterskull, the Hammer Pass",
    "Bonecrusher Giant // Stomp",
    "Fire // Ice",
)
_SINGLE_FACED: Final = "Lightning Bolt"
#: What two real rows are known to show, whatever the join: ``(name, cost, front, back)``, the
#: last two being fragments of the front and back face's rules text.
_KNOWN: Final = (
    (
        "Legion's Landing // Adanto, the First Fort",
        "{W}",
        "transform Legion's Landing",
        "{T}: Add {W}.",
    ),
    (
        "Bonecrusher Giant // Stomp",
        "{2}{R} // {1}{R}",
        "becomes the target of a spell",
        "Stomp deals 2 damage to any target",
    ),
)


def _copy_real_database(target: Path) -> None:
    """Copy the real ``cards.db`` into ``target`` through the backup API, opened immutable."""
    path = quote(REAL_DATABASE_FILE.as_posix(), safe="/:")
    source = sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)
    destination = sqlite3.connect(target)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()


def _face_join(faces: list[dict[str, Any]], key: str) -> str:
    """Every face's non-empty value, repeats dropped, in face order, joined with `` // ``."""
    values: list[str] = []
    for face in faces:
        value = face.get(key) or ""
        if value and value not in values:
            values.append(value)
    return " // ".join(values)


async def test_load_deck_shows_every_real_face(tmp_path: Path) -> None:
    if not REAL_DATABASE_FILE.is_file():
        pytest.skip("no cards.db — run initialize_database (fresh checkout has no DB)")
    db_path = tmp_path / "cards.db"
    _copy_real_database(db_path)

    engine = create_engine(f"sqlite+aiosqlite:///{db_path.as_posix()}")
    try:
        session_factory = create_session_factory(engine)
        async with session_factory() as session:
            if not await is_database_initialized(session):
                pytest.skip("cards.db not initialized — run initialize_database")
            rows: dict[str, CardModel] = {}
            for name in (*_MULTI_FACED, _SINGLE_FACED):
                found = await session.execute(
                    select(CardModel).where(CardModel.name == name).order_by(CardModel.id).limit(1)
                )
                card = found.scalars().first()
                if card is None:
                    pytest.skip(f"{name} is not in this cards.db snapshot")
                rows[name] = card
            stored = {
                name: (card.id, card.mana_cost, card.oracle_text, card.card_faces or [])
                for name, card in rows.items()
            }

            repo = DeckRepository(session)
            deck = await repo.create_deck(name="Faces", format="modern")
            for card_id, *_ in stored.values():
                await repo.add_card_to_deck(deck.id, card_id, 1)

        async with session_factory() as session:
            result = await load_deck(session, deck_id=deck.id)
    finally:
        await engine.dispose()

    assert result.status == "ok" and result.deck is not None
    shown = {dc.card.name: (dc.card.mana_cost, dc.card.oracle_text) for dc in result.deck.cards}

    for name in _MULTI_FACED:
        faces = stored[name][3]
        assert len(faces) == 2, name
        expected = (_face_join(faces, "mana_cost"), _face_join(faces, "oracle_text"))
        assert expected[0] and expected[1], name
        assert shown[name] == expected, name

    for name, cost, front, back in _KNOWN:
        shown_cost, shown_text = shown[name]
        assert shown_cost == cost, name
        front_text, back_text = shown_text.split(" // ")
        assert front in front_text and back in back_text, name

    _, mana_cost, oracle_text, faces = stored[_SINGLE_FACED]
    assert faces == []
    assert shown[_SINGLE_FACED] == (mana_cost, oracle_text)
