"""How much of each booster set in a format the operator's collection covers.

Pure logic over the per-rarity tallies the data layer counts
(:class:`~src.data.schemas.card_set.SetRarityTally`): decide which sets belong to the format and the
platform, then rank them by the share of their cards that is owned.

**A set is in the format** when at least :data:`MIN_FORMAT_SHARE` of its lowest-rarity cards are.
A reprint stays legal wherever its card was first printed, so nearly every old set holds a few
Standard-legal cards without being a Standard set. The lowest rarity is the one judged because
Pauper takes a set's commons and nothing else. A rarity holding under :data:`MIN_RARITY_SHARE` of
the set's cards is passed over for the next one up: some Alchemy sets hold one or two reprinted
commons, which say nothing about where the set belongs.

**A set is on the platform** when at least :data:`MIN_PLATFORM_SHARE` of its cards are, so a paper
set with a handful of Arena printings is not reported as an Arena pack.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Final, Literal

from src.data.schemas.card_set import SetRarityTally, rarity_rank

type CoverageOrder = Literal["least_owned", "most_owned"]

#: The share of a set's lowest-rarity cards that must be in the format. Not 1.0: a set in the
#: format can hold the odd card that never was legal in it.
MIN_FORMAT_SHARE: Final = 0.9
#: The share of a set's cards a rarity must hold to be the one the format is judged by.
MIN_RARITY_SHARE: Final = 0.1
#: The share of a set's cards that must be on an asked platform.
MIN_PLATFORM_SHARE: Final = 0.5


@dataclass(frozen=True, slots=True)
class RarityCoverage:
    """How many of a set's cards of one rarity are playable in the format, and owned."""

    rarity: str
    cards: int
    owned: int


@dataclass(frozen=True, slots=True)
class SetCoverage:
    """How much of one set the collection covers, counting only cards playable in the format."""

    set_code: str
    set_name: str
    released_at: str
    cards: int
    owned: int
    by_rarity: tuple[RarityCoverage, ...]

    @property
    def missing(self) -> int:
        """Playable cards in the set's packs that the collection holds no copy of."""
        return self.cards - self.owned

    @property
    def owned_share(self) -> float:
        """The owned share of the set's playable cards, 0.0 to 1.0."""
        return self.owned / self.cards


def _cover(tallies: Sequence[SetRarityTally]) -> SetCoverage | None:
    """One set's coverage from its tallies, or ``None`` when the set does not qualify."""
    ordered = sorted(tallies, key=lambda tally: rarity_rank(tally.rarity))
    on_platform = sum(tally.on_platform for tally in ordered)
    if on_platform == 0 or on_platform < MIN_PLATFORM_SHARE * sum(t.cards for t in ordered):
        return None
    judged = next(tally for tally in ordered if tally.on_platform >= MIN_RARITY_SHARE * on_platform)
    if judged.in_format < MIN_FORMAT_SHARE * judged.on_platform:
        return None
    by_rarity = tuple(
        RarityCoverage(rarity=tally.rarity, cards=tally.playable, owned=tally.owned)
        for tally in ordered
        if tally.playable
    )
    if not by_rarity:
        return None
    return SetCoverage(
        set_code=judged.set_code,
        set_name=judged.set_name,
        released_at=judged.released_at,
        cards=sum(rarity.cards for rarity in by_rarity),
        owned=sum(rarity.owned for rarity in by_rarity),
        by_rarity=by_rarity,
    )


def rank_set_coverage(
    tallies: Iterable[SetRarityTally], order: CoverageOrder = "least_owned"
) -> list[SetCoverage]:
    """Rank the format's sets by how much of each the collection covers.

    Args:
        tallies: One row per set and rarity, in any order.
        order: ``least_owned`` puts the smallest owned share first (the packs likeliest to hold a
            new card); ``most_owned`` the largest.

    Returns:
        The qualifying sets. Sets with equal shares go newest first in either order.
    """
    by_set: dict[str, list[SetRarityTally]] = {}
    for tally in tallies:
        by_set.setdefault(tally.set_code, []).append(tally)
    covered = [coverage for rows in by_set.values() if (coverage := _cover(rows)) is not None]
    covered.sort(key=lambda coverage: coverage.set_code)
    covered.sort(key=lambda coverage: coverage.released_at, reverse=True)
    covered.sort(key=lambda coverage: coverage.owned_share, reverse=order == "most_owned")
    return covered
