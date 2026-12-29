"""Which cards the import counts as found in each set's booster packs."""

from typing import Any

import pytest

from src.data.importers.set_pools import SetPoolCollector
from src.data.schemas.card_set import SetPool


def _printing(oracle_id: str, **extra: Any) -> dict[str, Any]:
    """A raw printing in a flagged expansion's packs, unless ``extra`` says otherwise."""
    return {
        "oracle_id": oracle_id,
        "set": "aaa",
        "set_name": "Set A",
        "set_type": "expansion",
        "released_at": "2025-01-10",
        "type_line": "Creature — Elf",
        "rarity": "common",
        "games": ["paper", "arena"],
        "booster": True,
        **extra,
    }


def _pools(*printings: dict[str, Any]) -> dict[str, SetPool]:
    collector = SetPoolCollector()
    for printing in printings:
        collector.add(printing)
    return {pool.code: pool for pool in collector.pools()}


def _ids(pool: SetPool) -> set[str]:
    return {card.oracle_id for card in pool.cards}


def test_a_set_with_booster_flags_counts_exactly_the_flagged_cards() -> None:
    pools = _pools(_printing("in-packs"), _printing("starter-deck-only", booster=False))

    assert _ids(pools["aaa"]) == {"in-packs"}


@pytest.mark.parametrize(
    "promo_type",
    ["beginnerbox", "bundle", "buyabox", "promopack", "startercollection", "starterdeck"],
)
def test_a_set_with_no_booster_flag_counts_all_but_the_cards_sold_another_way(
    promo_type: str,
) -> None:
    """Scryfall flags nothing in the sets released since early 2026; they must still be reported."""
    pools = _pools(
        _printing("main", booster=False, promo_types=["universesbeyond"]),
        _printing("no-promo-types", booster=False),
        _printing("other-product", booster=False, promo_types=["universesbeyond", promo_type]),
    )

    assert _ids(pools["aaa"]) == {"main", "no-promo-types"}


def test_each_card_counts_once_at_its_lowest_rarity_with_every_platform() -> None:
    pools = _pools(
        _printing("twice", rarity="rare", games=["paper"], released_at="2025-03-01"),
        _printing("twice", rarity="uncommon", games=["arena"]),
    )

    (card,) = pools["aaa"].cards
    assert (card.rarity, card.games) == ("uncommon", ("arena", "paper"))
    assert pools["aaa"].released_at == "2025-01-10", "a later reissue keeps the first date"


@pytest.mark.parametrize("type_line", ["Basic Land — Forest", "Basic Snow Land — Island"])
def test_basic_lands_are_never_counted(type_line: str) -> None:
    pools = _pools(_printing("spell"), _printing("basic", type_line=type_line))

    assert _ids(pools["aaa"]) == {"spell"}


@pytest.mark.parametrize("booster", [True, False])
def test_a_meld_result_is_not_a_card_in_the_packs(booster: bool) -> None:
    """The joined back of two cards has a printing of its own, which Scryfall may flag."""
    parts = [
        {"component": "meld_part", "name": "Front A"},
        {"component": "meld_part", "name": "Front B"},
        {"component": "meld_result", "name": "Joined Back"},
    ]
    pools = _pools(
        *(
            _printing(name, name=name, layout="meld", all_parts=parts, booster=booster)
            for name in ("Front A", "Front B", "Joined Back")
        )
    )

    assert _ids(pools["aaa"]) == {"Front A", "Front B"}


@pytest.mark.parametrize(
    "set_type", ["core", "expansion", "masters", "draft_innovation", "alchemy"]
)
def test_every_set_type_sold_in_packs_is_kept_with_its_type(set_type: str) -> None:
    pools = _pools(_printing("card", rarity="uncommon", set_type=set_type))

    assert pools["aaa"].set_type == set_type


@pytest.mark.parametrize("set_type", ["commander", "masterpiece", "promo", "token", "eternal"])
def test_set_types_not_sold_in_packs_are_left_out(set_type: str) -> None:
    assert _pools(_printing("card", set_type=set_type)) == {}


@pytest.mark.parametrize("code", ["plst", "sis", "h1r", "h2r"])
def test_named_bonus_sheets_are_left_out(code: str) -> None:
    assert _pools(_printing("card", set=code, set_type="masters")) == {}


def test_a_set_with_nothing_below_rare_is_left_out() -> None:
    """The Big Score: an ``expansion`` of 30 mythics that came inside another set's packs."""
    assert _pools(_printing("a", rarity="mythic"), _printing("b", rarity="rare")) == {}


def test_a_faces_only_card_is_counted_under_its_front_faces_identity() -> None:
    printing = _printing("unused", card_faces=[{"oracle_id": "front"}, {"oracle_id": "back"}])
    del printing["oracle_id"]

    assert _ids(_pools(printing)["aaa"]) == {"front"}


@pytest.mark.parametrize("missing", ["oracle_id", "released_at", "set"])
def test_a_printing_missing_what_the_report_needs_is_skipped(missing: str) -> None:
    printing = _printing("broken")
    del printing[missing]

    assert _ids(_pools(_printing("whole"), printing)["aaa"]) == {"whole"}
