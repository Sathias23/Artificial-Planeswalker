"""Collect, during the import's first pass, which cards each set's booster packs hold.

The import stores one printing per card, so which *other* sets print it is lost unless it is kept
here. :class:`SetPoolCollector` sees every printing the first pass streams and answers one
:class:`~src.data.schemas.card_set.SetPool` per set sold in packs.

**Which cards count as in the packs.** Scryfall marks a printing found in boosters with
``booster: true``, and a set with any such printing uses exactly those. But Scryfall has not set
the flag on sets released since early 2026 (every card of *The Hobbit* carries ``false``), nor on
some Arena-only sets, so a set with no flagged printing counts every printing except those sold
only some other way (:data:`_NOT_IN_PACKS`). Measured on 2026-12-29 over the Standard sets that do
carry the flag, that fallback misses nothing and adds at most 15 cards, but for *Foundations*,
where it misses 91 of 271 and adds 27: that set's packs and its starter collection share cards.

A meld result (*Brisela, Voice of Nightmares*) is the back of two cards rather than a card in a
pack, so it is never counted, flagged or not. Neither are the bonus-sheet cards Scryfall files
under a set of their own (*Special Guests*), though packs can hold one.

**Which sets count.** Only the set types sold in packs (:data:`_PACK_SET_TYPES`), less the bonus
sheets Scryfall files under those types (:data:`_BONUS_SHEETS`) and any set whose pool has nothing
below rare, which is a bonus sheet too (*The Big Score*) or a set still being previewed.

Basic lands are never counted: every player has them.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Final

from src.data.importers.aggregate import resolve_oracle_id
from src.data.schemas.card_set import SetPool, SetPoolCard, rarity_rank

#: Scryfall ``set_type`` values sold in booster packs. Commander decks, masterpieces, promos,
#: tokens and the ``eternal`` companion sets are not.
_PACK_SET_TYPES: Final = frozenset({"core", "expansion", "masters", "draft_innovation", "alchemy"})

#: Sets of a pack type that are only ever a bonus sheet inside another set's packs: The List,
#: Shadows of the Past, and the two Modern Horizons timeshift sheets.
_BONUS_SHEETS: Final = frozenset({"plst", "sis", "h1r", "h2r"})

#: ``promo_types`` of a printing that comes some other way than a pack.
_NOT_IN_PACKS: Final = frozenset(
    {"beginnerbox", "bundle", "buyabox", "promopack", "startercollection", "starterdeck"}
)


def _is_meld_result(card_json: Mapping[str, Any]) -> bool:
    """Whether the printing is the joined back of a meld pair, listed in its own related cards."""
    return card_json.get("layout") == "meld" and any(
        part.get("component") == "meld_result" and part.get("name") == card_json.get("name")
        for part in card_json.get("all_parts") or ()
    )


@dataclass
class _PoolCard:
    """One card in a pool being collected."""

    rarity: str
    games: set[str]


@dataclass
class _SetDraft:
    """One set being collected: its flagged printings, and the fallback for an unflagged set."""

    name: str
    set_type: str
    released_at: str
    flagged: dict[str, _PoolCard] = field(default_factory=dict)
    fallback: dict[str, _PoolCard] = field(default_factory=dict)


def _add_printing(
    pool: dict[str, _PoolCard], oracle_id: str, rarity: str, games: list[str]
) -> None:
    """Merge one printing into a pool: the union of its games, the lower of its rarities."""
    card = pool.get(oracle_id)
    if card is None:
        pool[oracle_id] = _PoolCard(rarity=rarity, games=set(games))
        return
    card.games.update(games)
    if rarity_rank(rarity) < rarity_rank(card.rarity):
        card.rarity = rarity


class SetPoolCollector:
    """Gathers each pack set's cards, one printing at a time (see the module docstring)."""

    def __init__(self) -> None:
        self._drafts: dict[str, _SetDraft] = {}

    def add(self, card_json: Mapping[str, Any]) -> None:
        """Take one raw Scryfall printing into account.

        Args:
            card_json: A raw Scryfall card object from the bulk file.
        """
        code = str(card_json.get("set") or "")
        set_type = card_json.get("set_type")
        if (
            not code
            or code in _BONUS_SHEETS
            or set_type not in _PACK_SET_TYPES
            or str(card_json.get("type_line") or "").startswith("Basic ")
            or _is_meld_result(card_json)
        ):
            return
        oracle_id = resolve_oracle_id(dict(card_json))
        released_at = str(card_json.get("released_at") or "")
        if oracle_id is None or not released_at:
            return
        draft = self._drafts.get(code)
        if draft is None:
            draft = self._drafts[code] = _SetDraft(
                name=str(card_json.get("set_name") or code),
                set_type=str(set_type),
                released_at=released_at,
            )
        # A later reissue under the same code must not move the set's release date.
        draft.released_at = min(draft.released_at, released_at)
        rarity = str(card_json.get("rarity") or "")
        games: list[str] = card_json.get("games") or []
        if card_json.get("booster"):
            _add_printing(draft.flagged, oracle_id, rarity, games)
        if _NOT_IN_PACKS.isdisjoint(card_json.get("promo_types") or ()):
            _add_printing(draft.fallback, oracle_id, rarity, games)

    def pools(self) -> list[SetPool]:
        """The collected sets, each with its cards, in set-code order."""
        pools: list[SetPool] = []
        for code, draft in sorted(self._drafts.items()):
            cards = draft.flagged or draft.fallback
            if not any(card.rarity in ("common", "uncommon") for card in cards.values()):
                continue
            pools.append(
                SetPool(
                    code=code,
                    name=draft.name,
                    set_type=draft.set_type,
                    released_at=draft.released_at,
                    cards=tuple(
                        SetPoolCard(
                            oracle_id=oracle_id,
                            rarity=card.rarity,
                            games=tuple(sorted(card.games)),
                        )
                        for oracle_id, card in cards.items()
                    ),
                )
            )
        return pools
