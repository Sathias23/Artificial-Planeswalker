"""Story c3-3: the format-check row projection, and the ``banned_card`` split beneath it.

Two things live here, and they are separable on purpose.

**The projection** (Q1, Brad 2026-07-31) turns ``validate_deck``'s violations-and-silence into one
row per UX-DR21 check, including the checks that *passed* — which the validator has no way to
report, because ``DeckValidationReport`` carries ``violations`` and nothing else. It lives in
``src/logic`` beside the rules it summarises, so ``src/companion`` holds nothing rule-shaped
(AD-1), and it is tested here rather than through the route because it is pure.

**The split** (Q2) teaches ``validate_deck`` that ``banned`` is not the same as "not in this
format". Measured across the shipped 38,261-card corpus: 1,275 ``banned`` legality entries and 89
``restricted`` ones, against 516,401 ``not_legal`` — so the data supports three outcomes where the
code had one. Measured across the 40 real saved decks: **zero** banned and **zero** restricted
cards, which is why every fixture below is synthetic. A test seeded from real data would pass by
finding nothing.

``restricted`` was left unchanged by the split and fixed later (quality story 7.1, ``B4-D1``): a
restricted card in a known format is legal at one copy, counted across both boards, and a second
copy is a ``restricted_card`` violation on the **copy-limit** row, never the legality or banned
row. ``_KNOWN_FORMATS`` is pinned by equality to the keys of real Scryfall legality dicts held in
``tests/fixtures/scryfall_legalities.json``, so a Scryfall key rename fails by name.
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import get_args

import pytest

from src.data.importers.transformers import transform_scryfall_card
from src.data.schemas.card import Card
from src.data.schemas.deck import Deck, DeckCard
from src.logic.deck_validator import (
    _KNOWN_FORMATS,
    _SINGLETON_FORMATS,
    CHECK_FOR_RULE,
    CHECK_ORDER,
    UNCHECKED_ORDER,
    UNCHECKED_PHRASES,
    UNCHECKED_RULES,
    DeckViolationRule,
    FormatCheckReport,
    UncheckedRuleName,
    format_check,
    validate_deck,
)


def _card(card_id: str, name: str, *, legalities: dict[str, str], basic: bool = False) -> Card:
    """Build a card whose legalities are the point of the fixture.

    Every field that any assertion reads is derived from *card_id*, so two cards in one deck are
    never interchangeable (c3-1 review R3: identical fixtures cannot catch a mis-paired
    projection).
    """
    return Card(
        id=card_id,
        name=name,
        oracle_id=f"oracle-{card_id}",
        mana_cost="{R}",
        cmc=0.0 if basic else 1.0,
        type_line="Basic Land — Mountain" if basic else f"Instant — {card_id}",
        oracle_text=f"{name} does something.",
        rarity="common",
        set_code="TST",
        set_name="Test Set",
        collector_number="1",
        colors=["R"],
        color_identity=["R"],
        keywords=[],
        legalities=legalities,
        games=["paper", "arena", "mtgo"],
    )


def _entry(card: Card, quantity: int, *, sideboard: bool = False) -> DeckCard:
    return DeckCard(
        deck_id="deck-fc",
        card_id=card.id,
        quantity=quantity,
        sideboard=sideboard,
        card=card,
    )


def _deck(entries: list[DeckCard], *, format: str | None = "standard") -> Deck:
    return Deck(
        id="deck-fc",
        name="Format Check Deck",
        format=format,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
        deck_cards=entries,
    )


def _mountain(count: int, *, sideboard: bool = False) -> DeckCard:
    """A copy-limit-exempt filler entry, so a deck can reach 60 without tripping other rules."""
    return _entry(
        _card("mountain", "Mountain", legalities={"standard": "legal"}, basic=True),
        count,
        sideboard=sideboard,
    )


def _rows(report: FormatCheckReport) -> dict[str, str]:
    """The report as ``{check: status}``, for assertions that read the whole panel at once."""
    return {row.check: row.status for row in report.rows}


def _detail(report: FormatCheckReport, check: str) -> str:
    return next(row.detail for row in report.rows if row.check == check)


# ------------------------------------------------------------------------------------------
# The shape and the order (AC 2)
# ------------------------------------------------------------------------------------------


class TestRowShape:
    """One row per UX-DR21 check, in a declared order, with a closed three-member status."""

    def test_the_rows_are_exactly_the_six_checks_in_the_declared_order(self) -> None:
        report = format_check(_deck([_mountain(60)]))

        assert [row.check for row in report.rows] == list(CHECK_ORDER)
        # The order is EXPERIENCE.md:37's own listing, quoted there as
        # "Legality, size, copy limit, sideboard, banned, rotation exposure".
        assert CHECK_ORDER == ("legality", "size", "copy_limit", "sideboard", "banned", "rotation")

    def test_every_row_carries_a_status_and_a_non_empty_detail(self) -> None:
        report = format_check(_deck([_mountain(60)]))

        for row in report.rows:
            assert row.status in {"pass", "advisory", "violation"}, row
            assert row.detail.strip(), row

    def test_the_order_is_stable_across_two_calls_on_the_same_deck(self) -> None:
        """c4-10 renders a panel, not a set: a reshuffle between refetches is a defect."""
        deck = _deck([_mountain(60)])

        assert [row.check for row in format_check(deck).rows] == [
            row.check for row in format_check(deck).rows
        ]

    def test_the_counts_mirror_the_validator(self) -> None:
        deck = _deck([_mountain(60), _mountain(4, sideboard=True)])

        report = format_check(deck)
        underlying = validate_deck(deck, format="standard")

        assert report.mainboard_count == underlying.mainboard_count == 60
        assert report.sideboard_count == underlying.sideboard_count == 4
        assert report.is_legal == underlying.is_legal


class TestRuleCoverage:
    """Every validator rule is either mapped to a row or explicitly declared unrepresented."""

    def test_every_rule_in_the_literal_has_an_entry(self) -> None:
        """The exhaustiveness pin: a rule added to the vocabulary without a row goes red here.

        Keyed on the ``Literal``'s own members rather than on a remembered list, so it cannot
        drift — which is the whole reason ``DeckViolationRule`` is a named alias.
        """
        assert set(CHECK_FOR_RULE) == set(get_args(DeckViolationRule))

    def test_every_mapped_row_is_a_real_check(self) -> None:
        mapped = {check for check in CHECK_FOR_RULE.values() if check is not None}

        assert mapped <= set(CHECK_ORDER)
        # Non-vacuity: the mapping genuinely reaches rows, so the subset above is not empty-set
        # trivia.
        assert mapped

    def test_game_availability_is_deliberately_unrepresented(self) -> None:
        """UX-DR21 names six checks and platform availability is not one of them (AC 9)."""
        assert CHECK_FOR_RULE["game_availability"] is None

    def test_rotation_is_fed_by_no_rule_at_all(self) -> None:
        """Q3: rotation has no local data source, so nothing in src/logic can produce it."""
        assert "rotation" not in set(CHECK_FOR_RULE.values())

    @pytest.mark.parametrize("check", CHECK_ORDER)
    def test_every_check_in_the_order_has_a_sentence(self, check) -> None:
        """The projection's totality pin (round-2 review, 2026-08-01).

        ``passed`` and ``unanswerable`` are per-report locals interpolating live counts, so no
        set-equality over them can be asserted from outside. Instead: a fully-passing deck must
        yield a non-empty sentence for every name in ``CHECK_ORDER``. A check name added to the
        order without a ``passed``/``unanswerable``/rotation arm currently raises ``KeyError``
        inside ``format_check`` — this test exists so that failure lands on an assertion named
        for the gap rather than as a 500 in whichever route calls it first.
        """
        report = format_check(_deck([_mountain(60)]))

        assert _detail(report, check)


# ------------------------------------------------------------------------------------------
# The happy path, and its non-vacuity pair (AC 25)
# ------------------------------------------------------------------------------------------


class TestLegalDeck:
    """A deck that breaks nothing: five passes and the one permanent advisory."""

    def test_a_legal_standard_deck_passes_every_answerable_check(self) -> None:
        report = format_check(_deck([_mountain(60)]))

        assert _rows(report) == {
            "legality": "pass",
            "size": "pass",
            "copy_limit": "pass",
            "sideboard": "pass",
            "banned": "pass",
            "rotation": "advisory",
        }
        assert report.is_legal is True
        assert report.format_recognized is True

    def test_the_all_pass_claim_is_not_vacuous(self) -> None:
        """The pair for the above: the same shape reports violations when there are some.

        Without this, "every row is pass" could be satisfied by a projection that emitted no
        rows at all, or that hard-coded ``pass``.
        """
        undersized = format_check(_deck([_mountain(10)]))

        assert _rows(undersized)["size"] == "violation"
        assert undersized.is_legal is False
        # ...and the checks that genuinely still hold are still reported as passing, so the
        # violation above is discriminating rather than a blanket downgrade.
        assert _rows(undersized)["copy_limit"] == "pass"
        assert _rows(undersized)["sideboard"] == "pass"


class TestEachViolationFamilyReachesItsRow:
    """One deck per family, each proving the row it lands in and the rows it does not."""

    def test_min_deck_size_lands_on_size(self) -> None:
        report = format_check(_deck([_mountain(10)]))

        assert _rows(report)["size"] == "violation"
        assert "10" in _detail(report, "size")

    def test_copy_limit_lands_on_copy_limit(self) -> None:
        greedy = _card("greedy", "Greedy Spell", legalities={"standard": "legal"})
        report = format_check(_deck([_mountain(56), _entry(greedy, 5)]))

        assert _rows(report)["copy_limit"] == "violation"
        assert "Greedy Spell" in _detail(report, "copy_limit")
        # The size check is satisfied by the same deck, so the row above is not collateral.
        assert _rows(report)["size"] == "pass"

    def test_singleton_also_lands_on_copy_limit(self) -> None:
        """A singleton format reports ``singleton``, not ``copy_limit`` — same row either way."""
        pair = _card("pair", "Doubled Spell", legalities={"brawl": "legal"})
        deck = _deck([_entry(pair, 2)], format="brawl")

        report = format_check(deck)

        assert _rows(report)["copy_limit"] == "violation"
        assert "Doubled Spell" in _detail(report, "copy_limit")
        assert any(v.rule == "singleton" for v in validate_deck(deck, format="brawl").violations)

    def test_max_sideboard_size_lands_on_sideboard(self) -> None:
        report = format_check(_deck([_mountain(60), _mountain(16, sideboard=True)]))

        assert _rows(report)["sideboard"] == "violation"
        assert "16" in _detail(report, "sideboard")

    def test_format_legality_lands_on_legality(self) -> None:
        elsewhere = _card("elsewhere", "Modern Staple", legalities={"modern": "legal"})
        report = format_check(_deck([_mountain(59), _entry(elsewhere, 1)]))

        assert _rows(report)["legality"] == "violation"
        assert "Modern Staple" in _detail(report, "legality")
        # ...and it did NOT land on the banned row, which is the whole point of Q2's split.
        assert _rows(report)["banned"] == "pass"

    def test_several_violations_of_one_family_collapse_into_one_row(self) -> None:
        """The panel has one row per check, so N violations become one detail naming the rest."""
        first = _card("first", "First Offender", legalities={"modern": "legal"})
        second = _card("second", "Second Offender", legalities={"modern": "legal"})
        report = format_check(_deck([_mountain(58), _entry(first, 1), _entry(second, 1)]))

        detail = _detail(report, "legality")
        assert "First Offender" in detail
        assert "+1 more" in detail
        # Exactly one row, not two — the shape is one row per CHECK, not per violation.
        assert len([row for row in report.rows if row.check == "legality"]) == 1


# ------------------------------------------------------------------------------------------
# Q2: banned is its own check (AC 13)
# ------------------------------------------------------------------------------------------


class TestBannedSplit:
    """Three distinguishable cards in one deck, so no assertion can pass by treating them alike."""

    @pytest.fixture
    def three_card_deck(self) -> Deck:
        """One banned, one merely not legal, one plainly legal — all in standard.

        Constructed rather than seeded: zero of the 40 real saved decks contain a banned or a
        restricted card, so a fixture built from real data would let every assertion below pass
        vacuously.
        """
        return _deck(
            [
                _mountain(57),
                _entry(_card("banned", "Banned Bomb", legalities={"standard": "banned"}), 1),
                _entry(_card("outside", "Modern Staple", legalities={"modern": "legal"}), 1),
                _entry(_card("fine", "Perfectly Fine", legalities={"standard": "legal"}), 1),
            ]
        )

    def test_the_banned_card_lands_on_the_banned_row(self, three_card_deck) -> None:
        report = format_check(three_card_deck)

        assert _rows(report)["banned"] == "violation"
        assert "Banned Bomb" in _detail(report, "banned")

    def test_the_merely_illegal_card_lands_on_the_legality_row(self, three_card_deck) -> None:
        report = format_check(three_card_deck)

        assert _rows(report)["legality"] == "violation"
        assert "Modern Staple" in _detail(report, "legality")

    def test_the_two_rows_do_not_name_each_other_s_card(self, three_card_deck) -> None:
        """The teeth: a projection that treated the three alike would fail exactly here."""
        report = format_check(three_card_deck)

        assert "Banned Bomb" not in _detail(report, "legality")
        assert "Modern Staple" not in _detail(report, "banned")

    def test_the_legal_card_produces_no_row_at_all(self, three_card_deck) -> None:
        """Non-vacuity pairing (AC 25): the third card is named by neither row."""
        report = format_check(three_card_deck)

        assert "Perfectly Fine" not in _detail(report, "legality")
        assert "Perfectly Fine" not in _detail(report, "banned")

    def test_the_underlying_violations_carry_the_new_rule(self, three_card_deck) -> None:
        """The split is in ``src/logic``, not in the projection — so the MCP tool gains it too."""
        violations = validate_deck(three_card_deck, format="standard").violations

        banned = [v for v in violations if v.rule == "banned_card"]
        legality = [v for v in violations if v.rule == "format_legality"]
        assert [v.card_name for v in banned] == ["Banned Bomb"]
        assert [v.card_name for v in legality] == ["Modern Staple"]


# ------------------------------------------------------------------------------------------
# Restricted cards: legal at one copy, over-limit on the copy-limit row (story 7.1, B4-D1)
# ------------------------------------------------------------------------------------------


class TestRestrictedCard:
    """A restricted card lands on the copy-limit row when over one copy, and nowhere otherwise."""

    @staticmethod
    def _vintage_deck(*entries: tuple[int, bool]) -> Deck:
        """60 vintage-legal basics' worth of mainboard plus Black Lotus *entries*."""
        lotus = _card(
            "lotus",
            "Black Lotus",
            legalities={"vintage": "restricted", "legacy": "banned"},
        )
        island = _card("island", "Island", legalities={"vintage": "legal"}, basic=True)
        mainboard_lotus = sum(quantity for quantity, sideboard in entries if not sideboard)
        return _deck(
            [_entry(island, 60 - mainboard_lotus)]
            + [_entry(lotus, quantity, sideboard=sideboard) for quantity, sideboard in entries],
            format="vintage",
        )

    def test_one_copy_passes_legality_banned_and_copy_limit(self) -> None:
        report = format_check(self._vintage_deck((1, False)))

        assert _rows(report) == {
            "legality": "pass",
            "size": "pass",
            "copy_limit": "pass",
            "sideboard": "pass",
            "banned": "pass",
            "rotation": "advisory",
        }
        assert report.is_legal is True

    def test_a_second_copy_in_the_sideboard_is_one_copy_limit_violation(self) -> None:
        report = format_check(self._vintage_deck((1, False), (1, True)))

        assert _rows(report)["copy_limit"] == "violation"
        assert _detail(report, "copy_limit") == (
            "2 copies of 'Black Lotus'; it is restricted in vintage (max 1 copy)."
        )
        # Not the legality row and not the banned row: the card is legal, just over its limit.
        assert _rows(report)["legality"] == "pass"
        assert _rows(report)["banned"] == "pass"
        assert report.is_legal is False

    def test_the_rule_maps_to_the_copy_limit_row(self) -> None:
        assert CHECK_FOR_RULE["restricted_card"] == "copy_limit"


# ------------------------------------------------------------------------------------------
# Q3: rotation (AC 14)
# ------------------------------------------------------------------------------------------


class TestRotationRow:
    """One row, permanently advisory, because the local card data carries no release dates."""

    @pytest.mark.parametrize(
        "deck_factory",
        [
            lambda: _deck([_mountain(60)]),
            lambda: _deck([_mountain(1)]),
            lambda: _deck([_mountain(60)], format="potato"),
            lambda: _deck([_mountain(60)], format=None),
        ],
        ids=["legal", "illegal", "unknown-format", "no-format"],
    )
    def test_rotation_is_advisory_whatever_the_deck(self, deck_factory) -> None:
        report = format_check(deck_factory())

        rotation = next(row for row in report.rows if row.check == "rotation")
        assert rotation.status == "advisory"
        assert rotation.detail

    def test_rotation_is_never_pass_and_never_violation(self) -> None:
        """The honest half: this project cannot answer rotation, so it must not claim to.

        Paired with the parametrised test above, which proves the row exists at all — together
        they say "always present, never resolved".
        """
        report = format_check(_deck([_mountain(60)]))

        rotation = next(row for row in report.rows if row.check == "rotation")
        assert rotation.status not in {"pass", "violation"}
        # Non-vacuity: some other row in the very same report IS resolved, so "advisory" here is
        # a property of rotation and not of the projection as a whole.
        assert _rows(report)["size"] == "pass"


# ------------------------------------------------------------------------------------------
# Q4: no format to check against (AC 7)
# ------------------------------------------------------------------------------------------


class TestNoFormatToCheckAgainst:
    """Keyed on the validator's existing ``unknown_format`` outcome — no schema change, no union."""

    @pytest.mark.parametrize(
        "format", ["potato", "", "   ", None], ids=["unknown", "blank", "whitespace", "null"]
    )
    def test_the_unanswerable_rows_are_advisory_not_violations(self, format) -> None:
        report = format_check(_deck([_mountain(60)], format=format))

        assert _rows(report)["legality"] == "advisory"
        assert _rows(report)["banned"] == "advisory"
        assert report.format_recognized is False

    def test_the_structural_rules_are_still_evaluated(self) -> None:
        """Size and copy limits are format-independent, so they keep answering."""
        report = format_check(_deck([_mountain(10)], format="potato"))

        assert _rows(report)["size"] == "violation"
        assert _rows(report)["copy_limit"] == "pass"
        assert _rows(report)["sideboard"] == "pass"

    def test_a_recognised_format_is_the_non_vacuity_pair(self) -> None:
        report = format_check(_deck([_mountain(60)], format="standard"))

        assert report.format_recognized is True
        assert _rows(report)["legality"] == "pass"
        assert _rows(report)["banned"] == "pass"

    def test_an_unrecognised_format_name_is_quoted_back(self) -> None:
        report = format_check(_deck([_mountain(60)], format="potato"))

        assert "potato" in _detail(report, "legality")

    def test_a_missing_format_says_so_rather_than_quoting_an_empty_string(self) -> None:
        """``'' is not a recognized format`` is true but reads as a bug; the panel gets prose."""
        report = format_check(_deck([_mountain(60)], format=None))

        detail = _detail(report, "legality")
        assert "''" not in detail
        assert "no format" in detail.lower()

    def test_an_unknown_format_never_produces_a_per_card_legality_storm(self) -> None:
        """``validate_deck`` skips the per-card check deliberately; the row must reflect that."""
        elsewhere = _card("elsewhere", "Modern Staple", legalities={"modern": "legal"})
        report = format_check(_deck([_mountain(59), _entry(elsewhere, 1)], format="potato"))

        assert "Modern Staple" not in _detail(report, "legality")


# ------------------------------------------------------------------------------------------
# The format the report carries
# ------------------------------------------------------------------------------------------


class TestReportedFormat:
    """The report names the format that was actually checked — normalised, not as stored."""

    def test_the_format_is_normalised(self) -> None:
        report = format_check(_deck([_mountain(60)], format="  StAnDaRd "))

        assert report.format == "standard"
        assert report.format_recognized is True

    def test_the_deck_s_own_format_is_checked(self) -> None:
        assert format_check(_deck([_mountain(60)], format="brawl")).format == "brawl"

    def test_a_null_format_is_reported_as_the_empty_string(self) -> None:
        report = format_check(_deck([_mountain(60)], format=None))

        assert report.format == ""
        assert report.format_recognized is False


class TestStructuralRowsNeverNameAFormat:
    """The size and copy-limit *pass* sentences must not attribute their limits to a format.

    Scoped to the pass sentences deliberately (round-2 review): a singleton **violation** lands
    on the copy_limit row saying "``{format}`` is a singleton format", and there the attribution
    is true and was consulted — the probe below keeps that exception honest rather than letting
    this class's name imply a blanket ban.

    Three separate review findings, one root cause. ``_MIN_MAINBOARD`` is applied **regardless of
    format** (D-1.6b), so a sentence of the shape "``{format}`` requires
    at least 60" asserts something the validator never checked. It was:

    * **a gap** when there was no format — ``"Mainboard has 60 cards;  requires at least 60."``;
    * **a contradiction** for an unrecognised one — the legality row says ``potato`` is not a
      format, the size row quotes ``potato``'s requirement;
    * **simply false** for Commander, which wants 100 — stated affirmatively, on a panel a person
      reads, beside ``is_legal: true``.

    Stating the limit without attributing it is true in every format. These tests pin the
    *absence* of the format name, which is the property that makes all three go away.
    """

    @pytest.mark.parametrize(
        "format",
        [None, "", "   ", "potato", "standard", "commander", "brawl"],
        ids=["null", "blank", "whitespace", "unknown", "standard", "commander", "brawl"],
    )
    @pytest.mark.parametrize("count", [60, 10], ids=["passing", "violating"])
    def test_the_size_row_names_the_limit_and_never_the_format(self, format, count) -> None:
        report = format_check(_deck([_mountain(count)], format=format))

        assert _detail(report, "size") == f"Mainboard has {count} cards; the minimum is 60."

    @pytest.mark.parametrize(
        "format",
        ["commander", "brawl", "standard", None],
        ids=["commander", "brawl", "std", "none"],
    )
    def test_the_copy_limit_row_never_claims_a_format_s_rule(self, format) -> None:
        report = format_check(_deck([_mountain(60)], format=format))

        detail = _detail(report, "copy_limit")
        assert detail == "No card exceeds the copy limit; basic lands are exempt."
        assert "singleton" not in detail

    @pytest.mark.parametrize("format", [None, "", "   "], ids=["null", "blank", "whitespace"])
    @pytest.mark.parametrize("count", [60, 10], ids=["passing", "violating"])
    def test_no_row_renders_a_gap_where_a_format_should_be(self, format, count) -> None:
        report = format_check(_deck([_mountain(count)], format=format))

        for row in report.rows:
            assert "  " not in row.detail, row
            assert "''" not in row.detail, row
            assert not row.detail.startswith(" "), row

    def test_the_format_specific_rows_do_still_name_the_format(self) -> None:
        """The non-vacuity pair: this is a rule about *structural* rows, not a blanket ban.

        Legality and banned are genuinely format-specific — they read the format's own legality
        key — so naming it there is correct and must survive.
        """
        report = format_check(_deck([_mountain(60)], format="standard"))

        assert _detail(report, "legality") == "Every card is legal in standard."
        assert _detail(report, "banned") == "No card is banned in standard."

    def test_the_underlying_violation_detail_is_repaired_too(self) -> None:
        """The same false attribution lived in ``validate_deck``'s own message, which the MCP
        tool serves to an agent. Fixed at the source, so both surfaces say the true thing."""
        for format in ("", "commander", "standard"):
            violations = validate_deck(_deck([_mountain(10)], format=format), format=format)
            detail = next(v.detail for v in violations.violations if v.rule == "min_deck_size")
            assert detail == "Mainboard has 10 cards; the minimum is 60.", format

    def test_a_singleton_violation_does_name_the_format_and_that_is_sanctioned(self) -> None:
        """The exception this class's name must not erase (round-2 review, 2026-08-01).

        A singleton violation lands on the copy_limit row saying "{format} is a singleton
        format" — a true, consulted attribution, unlike the pass sentences above. Probed so the
        no-format rule stays scoped to pass sentences instead of quietly becoming a blanket ban
        someone "fixes" the violation wording to satisfy.
        """
        bolt = _card("bolt", "Brawl Bolt", legalities={"brawl": "legal"})
        report = format_check(_deck([_mountain(58), _entry(bolt, 2)], format="brawl"))

        row = next(r for r in report.rows if r.check == "copy_limit")
        assert row.status == "violation"
        assert "brawl is a singleton format" in row.detail


class TestIsLegalVersusTheRows:
    """``is_legal`` is not a summary of the rows, and the report must be honest about that.

    The adversarial layer's headline (2026-08-01): a formatless deck comes back
    ``is_legal: false`` with **no row saying violation** — every row is a pass or an advisory. A
    panel rendering ``is_legal`` as its verdict would show "Not legal" above six rows none of
    which is a fault. The behaviour is deliberate (it mirrors the validator, so the panel and the
    agent cannot disagree) and the *documentation* was the defect: the explanation lived in an
    ``Attributes:`` block, which the schema builder truncates before the wire. It is now a
    ``Warning:``, one of the two headers that deliberately survive into the generated types.
    """

    def test_an_unchecked_format_is_not_legal_and_has_no_violation_row(self) -> None:
        report = format_check(_deck([_mountain(60)], format=None))

        assert report.is_legal is False
        assert report.format_recognized is False
        assert not [row for row in report.rows if row.status == "violation"]

    def test_a_deck_that_really_breaks_a_rule_does_have_a_violation_row(self) -> None:
        """The pair: ``is_legal: false`` means two different things, and they are separable."""
        report = format_check(_deck([_mountain(10)], format="standard"))

        assert report.is_legal is False
        assert report.format_recognized is True
        assert [row.check for row in report.rows if row.status == "violation"] == ["size"]

    def test_the_two_cases_are_told_apart_by_format_recognized(self) -> None:
        unchecked = format_check(_deck([_mountain(60)], format=None))
        broken = format_check(_deck([_mountain(10)], format="standard"))

        assert unchecked.is_legal == broken.is_legal is False
        assert unchecked.format_recognized != broken.format_recognized


class TestSummaryIsDeterministic:
    """``(+N more)`` must headline a card a reader could predict, not a load-order accident.

    ``deck.deck_cards`` documents its own order as not meaningful (effectively Scryfall UUID
    order), so "the first offender" named an arbitrary card. Sorting on card name is arbitrary
    too, but stable and explicable — and, unlike insertion order, it does not change when the
    relationship happens to load differently.
    """

    @pytest.fixture
    def three_offenders(self) -> list[DeckCard]:
        return [
            _mountain(57),
            _entry(_card("z", "Zenith Spell", legalities={"modern": "legal"}), 1),
            _entry(_card("a", "Aether Spell", legalities={"modern": "legal"}), 1),
            _entry(_card("m", "Middle Spell", legalities={"modern": "legal"}), 1),
        ]

    def test_the_headlined_card_is_the_alphabetically_first(self, three_offenders) -> None:
        report = format_check(_deck(three_offenders))

        detail = _detail(report, "legality")
        assert "Aether Spell" in detail
        assert "(+2 more)" in detail

    def test_the_same_cards_in_a_different_order_headline_the_same_card(
        self, three_offenders
    ) -> None:
        """The teeth: reverse the entries and the sentence must not change.

        Under the previous ``violations[0]`` this assertion fails — which is the whole point.
        """
        forward = format_check(_deck(three_offenders))
        reversed_ = format_check(_deck(list(reversed(three_offenders))))

        assert _detail(forward, "legality") == _detail(reversed_, "legality")

    def test_a_single_violation_carries_the_detail_verbatim(self, three_offenders) -> None:
        """Non-vacuity: the ``(+N more)`` suffix is added, not always present."""
        report = format_check(_deck(three_offenders[:2]))

        assert _detail(report, "legality") == "'Zenith Spell' is not legal in standard."


class TestFormatSetInvariant:
    """Every singleton format must also be a *known* one — pinned, not left to coincidence.

    ``validate_deck`` applies the singleton cap on ``format in _SINGLETON_FORMATS`` alone — the
    branch is **not** gated on ``known_format`` — and its violation detail says "``{format}`` is
    a singleton format" (the sentence this invariant protects; round-2 review corrected this
    docstring, which previously attributed that sentence to a copy-limit *pass* row that names no
    format). If a singleton format were ever added without being added to ``_KNOWN_FORMATS``, a
    deck in it would carry that violation naming the format on the copy_limit row directly beside
    a legality row disclaiming the same format as unrecognised — a self-contradicting panel. The
    nesting also backs ``format_check``'s comment that an unrecognised format always falls back
    to the 4-copy rule. Safe today purely because the two frozensets nest, so it is asserted.
    """

    def test_every_singleton_format_is_a_known_format(self) -> None:
        assert _SINGLETON_FORMATS <= _KNOWN_FORMATS

    def test_the_two_sets_are_both_populated(self) -> None:
        """Non-vacuity: an empty subset satisfies ``<=`` against anything."""
        assert len(_SINGLETON_FORMATS) >= 9
        assert len(_KNOWN_FORMATS) > len(_SINGLETON_FORMATS)


_LEGALITIES_FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "scryfall_legalities.json"


def _fixture_cards() -> list[dict[str, object]]:
    cards: list[dict[str, object]] = json.loads(_LEGALITIES_FIXTURE.read_text(encoding="utf-8"))[
        "cards"
    ]
    return cards


class TestKnownFormatsMatchScryfall:
    """``_KNOWN_FORMATS`` equals the legality keys Scryfall really publishes (``B4-P12``).

    The fixture holds real ``legalities`` dicts, read read-only from a built ``cards.db`` (every
    one of its 39,503 cards carried the same 23 keys), wrapped as raw Scryfall objects and run
    through the importer's own transform. A key Scryfall adds or renames, refreshed into the
    fixture, fails here naming the difference; so does a format dropped from or misspelled in
    ``_KNOWN_FORMATS``, which would otherwise make that format silently unvalidatable.
    """

    @pytest.mark.parametrize("raw", _fixture_cards(), ids=lambda raw: str(raw["name"]))
    def test_known_formats_equal_the_scryfall_keys(self, raw: dict[str, object]) -> None:
        model = transform_scryfall_card(raw)
        assert model is not None

        keys = set(model.legalities)
        missing = sorted(keys - _KNOWN_FORMATS)
        stale = sorted(_KNOWN_FORMATS - keys)
        assert not missing and not stale, (
            f"Scryfall keys missing from _KNOWN_FORMATS: {missing}; "
            f"_KNOWN_FORMATS entries Scryfall does not publish: {stale}"
        )

    def test_the_fixture_is_not_vacuous(self) -> None:
        """Two real cards with a non-empty legality dict each, so the equality above has teeth."""
        cards = _fixture_cards()

        assert [card["name"] for card in cards] == ["Black Lotus", "Snow-Covered Forest"]
        assert all(card["legalities"] for card in cards)


class TestUncheckedRules:
    """``UNCHECKED_RULES`` covers every recognised format, in the declared order (ticket 4).

    The table is hand-maintained, so it is pinned total against ``_KNOWN_FORMATS`` (itself pinned
    to the real Scryfall keys above): a new key fails here by name rather than reading as "fully
    checked" with an empty list.
    """

    def test_the_table_covers_exactly_the_known_formats(self) -> None:
        missing = sorted(_KNOWN_FORMATS - set(UNCHECKED_RULES))
        stale = sorted(set(UNCHECKED_RULES) - _KNOWN_FORMATS)
        assert not missing and not stale, (
            f"formats without an UNCHECKED_RULES entry: {missing}; "
            f"UNCHECKED_RULES entries that are not known formats: {stale}"
        )

    def test_the_declared_order_is_the_vocabulary(self) -> None:
        assert len(UNCHECKED_ORDER) == len(set(UNCHECKED_ORDER))
        assert set(UNCHECKED_ORDER) == set(get_args(UncheckedRuleName))
        assert set(UNCHECKED_PHRASES) == set(get_args(UncheckedRuleName))

    @pytest.mark.parametrize("format", sorted(UNCHECKED_RULES))
    def test_every_entry_is_a_declared_order_tuple_of_real_members(self, format: str) -> None:
        entry = UNCHECKED_RULES[format]

        assert isinstance(entry, tuple)
        assert set(entry) <= set(UNCHECKED_ORDER)
        assert list(entry) == sorted(set(entry), key=UNCHECKED_ORDER.index)

    def test_only_the_non_rotating_four_copy_formats_leave_nothing_unchecked(self) -> None:
        """Copy exceptions are checked (backlog bug 13), so a format with no singleton rules
        and no rotation has nothing left to list."""
        empty = {format for format, entry in UNCHECKED_RULES.items() if not entry}

        assert empty == _KNOWN_FORMATS - _SINGLETON_FORMATS - {
            "alchemy",
            "future",
            "penny",
            "standard",
        }

    def test_own_deck_size_is_listed_for_exactly_the_singleton_formats(self) -> None:
        sized = {format for format, entry in UNCHECKED_RULES.items() if "deck_size" in entry}

        assert sized == _SINGLETON_FORMATS

    def test_own_sideboard_size_is_listed_for_exactly_the_singleton_formats(self) -> None:
        """The 100-card formats have their own sideboard rule; only the general 15 ran."""
        sided = {format for format, entry in UNCHECKED_RULES.items() if "sideboard_size" in entry}

        assert sided == _SINGLETON_FORMATS

    def test_the_sideboard_sentence_names_the_general_maximum_applied(self) -> None:
        report = validate_deck(_deck([_mountain(60)], format="commander"), format="commander")

        sideboard = next(rule for rule in report.unchecked if rule.rule == "sideboard_size")
        assert sideboard.detail == (
            "Sideboard size was not checked against commander's own rule; "
            "only the general 15-card maximum was applied."
        )

    def test_gladiator_has_no_commander(self) -> None:
        assert UNCHECKED_RULES["gladiator"] == ("deck_size", "sideboard_size")

    def test_vintage_lists_no_restricted_rule(self) -> None:
        """``restricted_card`` checks restricted cards, so nothing about them is unchecked."""
        assert UNCHECKED_RULES["vintage"] == ()

    def test_a_modern_report_lists_nothing_unchecked(self) -> None:
        assert validate_deck(_deck([_mountain(60)]), format="modern").unchecked == []

    def test_a_standard_report_lists_only_rotation(self) -> None:
        report = validate_deck(_deck([_mountain(60)]), format="standard")

        assert [rule.rule for rule in report.unchecked] == ["rotation"]
        assert all("standard" in rule.detail for rule in report.unchecked)

    @pytest.mark.parametrize("format", ["potato", "", "  "])
    def test_an_unrecognised_or_empty_format_lists_nothing(self, format: str) -> None:
        assert validate_deck(_deck([_mountain(60)]), format=format).unchecked == []

    def test_the_projection_drops_rotation_and_keeps_the_rest(self) -> None:
        deck = _deck([_mountain(60)], format="standardbrawl")

        assert [rule.rule for rule in validate_deck(deck, format="standardbrawl").unchecked] == [
            "deck_size",
            "sideboard_size",
            "commander_eligibility",
            "color_identity",
            "rotation",
        ]
        assert [rule.rule for rule in format_check(deck).unchecked] == [
            "deck_size",
            "sideboard_size",
            "commander_eligibility",
            "color_identity",
        ]

    def test_the_deck_size_sentence_names_no_size_but_the_minimum_applied(self) -> None:
        report = validate_deck(_deck([_mountain(60)], format="gladiator"), format="gladiator")

        assert report.unchecked[0].detail == (
            "Deck size was not checked against gladiator's own rule; "
            "only the 60-card minimum was applied."
        )
