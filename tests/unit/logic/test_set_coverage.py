"""Which sets belong to a format, and how they rank by the share owned."""

import pytest

from src.data.schemas.card_set import SetRarityTally
from src.logic.set_coverage import rank_set_coverage


def _tally(code: str, rarity: str = "common", cards: int = 100, **extra: object) -> SetRarityTally:
    """A rarity wholly on the platform and playable in the format, none owned, unless told."""
    values: dict[str, object] = {
        "set_code": code,
        "set_name": f"Set {code}",
        "set_type": "expansion",
        "released_at": "2025-01-10",
        "rarity": rarity,
        "cards": cards,
        "on_platform": cards,
        "in_format": cards,
        "playable": cards,
        "owned": 0,
    }
    return SetRarityTally.model_validate(values | extra)


def _codes(*tallies: SetRarityTally, **kwargs: object) -> list[str]:
    return [coverage.set_code for coverage in rank_set_coverage(tallies, **kwargs)]  # type: ignore[arg-type]


def test_sets_rank_by_owned_share_not_by_owned_count() -> None:
    small = _tally("small", cards=50, owned=40)  # 80%
    large = _tally("large", cards=300, owned=90)  # 30%, though more cards

    assert _codes(small, large) == ["large", "small"]
    assert _codes(small, large, order="most_owned") == ["small", "large"]


@pytest.mark.parametrize("order", ["least_owned", "most_owned"])
def test_equal_shares_go_newest_first_in_either_order(order: str) -> None:
    old = _tally("old", released_at="2023-01-01")
    new = _tally("new", released_at="2026-01-01")

    assert _codes(old, new, order=order) == ["new", "old"]


def test_coverage_sums_the_rarities_and_lists_them_commons_first() -> None:
    (coverage,) = rank_set_coverage(
        [
            _tally("aaa", "mythic", 20, owned=5),
            _tally("aaa", "common", 80, owned=60),
            _tally("aaa", "rare", 60, owned=15),
        ]
    )

    assert (coverage.cards, coverage.owned, coverage.missing) == (160, 80, 80)
    assert coverage.owned_share == 0.5
    assert [(line.rarity, line.cards, line.owned) for line in coverage.by_rarity] == [
        ("common", 80, 60),
        ("rare", 60, 15),
        ("mythic", 20, 5),
    ]


def test_an_old_set_with_a_few_legal_reprints_is_not_in_the_format() -> None:
    old = _tally("old", in_format=22, playable=22)

    assert _codes(old, _tally("current")) == ["current"]


def test_a_banned_card_keeps_its_set_in_the_format_but_is_not_counted() -> None:
    (coverage,) = rank_set_coverage([_tally("aaa", cards=100, in_format=100, playable=98)])

    assert coverage.cards == 98


def test_a_commons_only_format_is_judged_by_the_commons() -> None:
    """Pauper: the uncommons and rares are not legal, and the set still belongs."""
    (coverage,) = rank_set_coverage(
        [
            _tally("aaa", "common", 90, owned=9),
            _tally("aaa", "uncommon", 100, in_format=0, playable=0),
            _tally("aaa", "rare", 60, in_format=2, playable=2),
        ]
    )

    assert coverage.cards == 92


def test_a_stray_common_does_not_decide_the_format() -> None:
    """An Alchemy set with one reprinted common: the common is Modern-legal, the set is not, and
    in Alchemy the common is not legal and the set is."""
    in_modern = [
        _tally("ysos", "common", 1),
        _tally("ysos", "uncommon", 10, in_format=0, playable=0),
        _tally("ysos", "rare", 20, in_format=0, playable=0),
    ]
    in_alchemy = [
        _tally("ysos", "common", 1, in_format=0, playable=0),
        _tally("ysos", "uncommon", 10),
        _tally("ysos", "rare", 20),
    ]

    assert _codes(*in_modern) == []
    assert _codes(*in_alchemy) == ["ysos"]


def test_a_paper_set_with_a_few_platform_printings_is_left_out() -> None:
    """Double Masters 2022 has one card on Arena, and once read as a 100% owned Arena set."""
    stray = _tally("2x2", cards=300, on_platform=1, in_format=1, playable=1, owned=1)
    split = _tally("half", cards=300, on_platform=150, in_format=150, playable=150)

    assert _codes(stray, split) == ["half"]


@pytest.mark.parametrize(
    ("tally", "listed"),
    [
        ({"in_format": 90, "playable": 90}, True),
        ({"in_format": 89, "playable": 89}, False),
        ({"on_platform": 50, "in_format": 50, "playable": 50}, True),
        ({"on_platform": 49, "in_format": 49, "playable": 49}, False),
    ],
)
def test_a_set_qualifies_at_nine_tenths_in_the_format_and_half_on_the_platform(
    tally: dict[str, int], listed: bool
) -> None:
    assert _codes(_tally("aaa", cards=100, **tally)) == (["aaa"] if listed else [])


@pytest.mark.parametrize(("commons", "listed"), [(10, False), (9, True)])
def test_a_rarity_decides_the_format_from_a_tenth_of_the_set(commons: int, listed: bool) -> None:
    """The commons are out of the format; under a tenth of the set, the rares decide instead."""
    tallies = [
        _tally("aaa", "common", commons, in_format=0, playable=0),
        _tally("aaa", "rare", 100 - commons),
    ]

    assert _codes(*tallies) == (["aaa"] if listed else [])


def test_a_set_wholly_off_the_platform_is_left_out() -> None:
    assert _codes(_tally("paper", on_platform=0, in_format=0, playable=0)) == []


def test_a_set_whose_every_format_card_is_banned_is_left_out() -> None:
    assert _codes(_tally("aaa", playable=0)) == []
