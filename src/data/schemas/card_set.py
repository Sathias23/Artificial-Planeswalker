"""Pydantic schemas for the sets sold in booster packs and their per-rarity card tallies."""

from typing import Final

from pydantic import BaseModel, ConfigDict

#: Rarities, lowest first.
RARITY_ORDER: Final = ("common", "uncommon", "rare", "mythic", "special", "bonus")


def rarity_rank(rarity: str) -> int:
    """The rarity's place in :data:`RARITY_ORDER`; an unknown rarity sorts last."""
    return RARITY_ORDER.index(rarity) if rarity in RARITY_ORDER else len(RARITY_ORDER)


class SetPoolCard(BaseModel):
    """One card found in a set's packs.

    Attributes:
        oracle_id: The card's Oracle id.
        rarity: Its rarity in this set.
        games: The platforms this set's printing of it is on (``paper``/``arena``/``mtgo``).
    """

    model_config = ConfigDict(frozen=True)

    oracle_id: str
    rarity: str
    games: tuple[str, ...]


class SetPool(BaseModel):
    """One set sold in packs, with every card of the set its packs hold.

    Cards its packs can hold from another set (a bonus sheet, an Alchemy pack's commons) are not in
    it.

    Attributes:
        code: Scryfall's set code (``hob``).
        name: The set's name.
        set_type: Scryfall's set type (``expansion``, ``alchemy``).
        released_at: Its release date, ISO (``2026-08-14``).
        cards: The cards found in its packs, one entry per card.
    """

    model_config = ConfigDict(frozen=True)

    code: str
    name: str
    set_type: str
    released_at: str
    cards: tuple[SetPoolCard, ...]


class SetRarityTally(BaseModel):
    """How one set's cards of one rarity stand against a format, a platform and the collection.

    Attributes:
        set_code: Scryfall's set code.
        set_name: The set's name.
        set_type: Scryfall's set type.
        released_at: Its release date, ISO.
        rarity: The rarity counted.
        cards: Cards of this rarity in the set's packs.
        on_platform: Those of them on an asked platform (all of them when none was asked).
        in_format: Those on a platform that belong to the format, banned ones included.
        playable: Those in the format that are not banned in it.
        owned: The playable ones the collection holds at least one copy of.
    """

    model_config = ConfigDict(frozen=True)

    set_code: str
    set_name: str
    set_type: str
    released_at: str
    rarity: str
    cards: int
    on_platform: int
    in_format: int
    playable: int
    owned: int
