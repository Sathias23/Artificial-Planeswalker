"""Repository over the sets sold in booster packs and the cards each one's packs hold.

Every full card import replaces the stored sets (:meth:`CardSetRepository.replace_sets`). A database
last imported before the tables existed has neither; :meth:`CardSetRepository.has_sets` answers
``False`` for it, by the ``sqlite_master`` probe the collection repository uses.
"""

from collections.abc import Sequence
from datetime import date
from itertools import batched
from typing import Final

from sqlalchemy import ColumnElement, String, case, cast, delete, func, insert, or_, select, text
from sqlalchemy.exc import DatabaseError, IntegrityError

from src.data.models.base import Base
from src.data.models.card import CardModel
from src.data.models.card_set import CARD_SET_TABLES, CardSetModel, SetCardModel
from src.data.models.collection import OwnedCardModel
from src.data.repositories.base import BaseRepository
from src.data.schemas.card_set import SetPool, SetRarityTally

_SETS_TABLE_EXISTS = text("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'card_sets'")

#: Rows per insert, so a full replace (about 50,000 rows) yields the event loop as it goes.
_INSERT_CHUNK_SIZE: Final = 5_000

#: A card's standing in a format, as a number: 0 is not in it, and :data:`_BANNED` outranks the
#: rest, so the highest of a card's rows is the one that must hold.
_LEGAL, _RESTRICTED, _BANNED = 1, 2, 3


def _count_if(condition: ColumnElement[bool]) -> ColumnElement[int]:
    """How many of a group's rows meet ``condition`` (0, never NULL)."""
    return func.sum(case((condition, 1), else_=0))


class CardSetRepository(BaseRepository):
    """Replace the stored pack sets, and tally them against a format and the collection."""

    async def replace_sets(self, pools: Sequence[SetPool]) -> None:
        """Replace every stored set and its cards with ``pools``, in one transaction.

        Creates the tables first when the database predates them (on SQLite that DDL commits on
        its own; empty tables read as "no set data").

        Args:
            pools: The sets sold in packs, each with its cards.

        Raises:
            IntegrityError: Re-raised after rollback on a constraint failure.
            DatabaseError: Re-raised after rollback on any other database failure.
        """
        sets = [
            {
                "code": pool.code,
                "name": pool.name,
                "set_type": pool.set_type,
                "released_at": pool.released_at,
            }
            for pool in pools
        ]
        cards = (
            {
                "set_code": pool.code,
                "oracle_id": card.oracle_id,
                "rarity": card.rarity,
                "games": list(card.games),
            }
            for pool in pools
            for card in pool.cards
        )
        try:
            connection = await self.session.connection()
            await connection.run_sync(
                lambda sync_connection: Base.metadata.create_all(
                    sync_connection, tables=list(CARD_SET_TABLES), checkfirst=True
                )
            )
            await self.session.execute(delete(SetCardModel))
            await self.session.execute(delete(CardSetModel))
            if sets:
                await self.session.execute(insert(CardSetModel), sets)
            for chunk in batched(cards, _INSERT_CHUNK_SIZE):
                await self.session.execute(insert(SetCardModel), list(chunk))
            await self.session.commit()
        except (IntegrityError, DatabaseError):
            await self.session.rollback()
            raise

    async def has_sets(self) -> bool:
        """Whether any set is stored (``False`` on a database without the tables)."""
        if (await self.session.execute(_SETS_TABLE_EXISTS)).first() is None:
            return False
        return (await self.session.execute(select(CardSetModel.code).limit(1))).first() is not None

    async def get_set_tallies(
        self, *, format: str, games: Sequence[str] | None, released_by: date
    ) -> list[SetRarityTally]:
        """Tally each released set's cards, by rarity, against a format and the collection.

        Call after :meth:`has_sets` and
        :meth:`~src.data.repositories.collection.CollectionRepository.get_collection_state` have
        both answered: without the tables this raises the driver's "no such table".

        Args:
            format: A known format key (``"standard"``). It becomes part of a JSON path, so the
                caller validates it first.
            games: Platforms to count, any of ``paper``/``arena``/``mtgo``; ``None`` or empty
                counts every platform.
            released_by: Leave out sets released after this date.

        Returns:
            One row per set and rarity, in no particular order.
        """
        # One row per card even if a skipped reconcile left two printings of it in ``cards``.
        standing = case(
            {"legal": _LEGAL, "restricted": _RESTRICTED, "banned": _BANNED},
            value=func.json_extract(CardModel.legalities, f"$.{format}"),
            else_=0,
        )
        legality = (
            select(CardModel.oracle_id, func.max(standing).label("standing"))
            .group_by(CardModel.oracle_id)
            .subquery()
        )
        on_platform: ColumnElement[bool] = (
            or_(*(cast(SetCardModel.games, String).contains(f'"{game}"') for game in games))
            if games
            else SetCardModel.oracle_id.is_not(None)
        )
        in_format = on_platform & (legality.c.standing > 0)
        playable = in_format & (legality.c.standing < _BANNED)
        rows = await self.session.execute(
            select(
                CardSetModel.code.label("set_code"),
                CardSetModel.name.label("set_name"),
                CardSetModel.set_type,
                CardSetModel.released_at,
                SetCardModel.rarity,
                func.count().label("cards"),
                _count_if(on_platform).label("on_platform"),
                _count_if(in_format).label("in_format"),
                _count_if(playable).label("playable"),
                _count_if(playable & OwnedCardModel.oracle_id.is_not(None)).label("owned"),
            )
            .join(SetCardModel, SetCardModel.set_code == CardSetModel.code)
            .join(legality, legality.c.oracle_id == SetCardModel.oracle_id)
            .outerjoin(OwnedCardModel, OwnedCardModel.oracle_id == SetCardModel.oracle_id)
            .where(CardSetModel.released_at <= released_by.isoformat())
            .group_by(CardSetModel.code, SetCardModel.rarity)
        )
        return [SetRarityTally.model_validate(dict(row)) for row in rows.mappings()]
