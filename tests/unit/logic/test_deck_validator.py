"""Unit tests for deck validation business logic.

Tests validate deck construction rule enforcement including:
- 4-copy limit for non-basic lands
- Unlimited basic lands
- Clear error messages
- Type safety
"""

from datetime import UTC, datetime

import pytest

from src.data.schemas.card import Card
from src.data.schemas.deck import Deck, DeckCard
from src.logic.deck_validator import (
    DeckValidationReport,
    DeckViolation,
    ValidationResult,
    get_current_card_count,
    is_basic_land,
    validate_card_addition,
    validate_deck,
)


# Test fixtures - sample cards
@pytest.fixture
def lightning_bolt() -> Card:
    """Create a Lightning Bolt card (instant, not basic land)."""
    return Card(
        id="bolt-id",
        name="Lightning Bolt",
        oracle_id="bolt-oracle",
        mana_cost="{R}",
        cmc=1.0,
        type_line="Instant",
        oracle_text="Lightning Bolt deals 3 damage to any target.",
        rarity="uncommon",
        set_code="M11",
        set_name="Magic 2011",
        collector_number="146",
        colors=["R"],
        color_identity=["R"],
        keywords=[],
        legalities={"standard": "legal"},
    )


@pytest.fixture
def mountain() -> Card:
    """Create a Mountain card (basic land)."""
    return Card(
        id="mountain-id",
        name="Mountain",
        oracle_id="mountain-oracle",
        mana_cost="",
        cmc=0.0,
        type_line="Basic Land — Mountain",
        oracle_text="{T}: Add {R}.",
        rarity="common",
        set_code="M21",
        set_name="Core Set 2021",
        collector_number="274",
        colors=[],
        color_identity=["R"],
        keywords=[],
        legalities={"standard": "legal"},
    )


@pytest.fixture
def shock_land() -> Card:
    """Create a Shock Land card (non-basic land)."""
    return Card(
        id="shock-id",
        name="Steam Vents",
        oracle_id="shock-oracle",
        mana_cost="",
        cmc=0.0,
        type_line="Land — Island Mountain",
        oracle_text="As Steam Vents enters, you may pay 2 life. If you don't, it enters tapped.",
        rarity="rare",
        set_code="GRN",
        set_name="Guilds of Ravnica",
        collector_number="257",
        colors=[],
        color_identity=["U", "R"],
        keywords=[],
        legalities={"standard": "legal"},
    )


@pytest.fixture
def empty_deck() -> Deck:
    """Create an empty deck with no cards."""
    return Deck(
        id="deck-empty",
        name="Empty Deck",
        format="standard",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
        deck_cards=[],
    )


class TestIsBasicLand:
    """Test is_basic_land() helper function."""

    def test_basic_land_mountain(self, mountain: Card) -> None:
        """Test that Mountain is identified as a basic land."""
        assert is_basic_land(mountain) is True

    def test_basic_land_forest(self) -> None:
        """Test that Forest is identified as a basic land."""
        forest = Card(
            id="forest-id",
            name="Forest",
            oracle_id="forest-oracle",
            mana_cost="",
            cmc=0.0,
            type_line="Basic Land — Forest",
            oracle_text="{T}: Add {G}.",
            rarity="common",
            set_code="M21",
            set_name="Core Set 2021",
            collector_number="277",
            colors=[],
            color_identity=["G"],
            keywords=[],
            legalities={"standard": "legal"},
        )
        assert is_basic_land(forest) is True

    def test_non_basic_land(self, shock_land: Card) -> None:
        """Test that non-basic lands are identified correctly."""
        assert is_basic_land(shock_land) is False

    def test_creature_not_basic_land(self) -> None:
        """Test that creature cards are not identified as basic lands."""
        goblin = Card(
            id="goblin-id",
            name="Goblin Warrior",
            oracle_id="goblin-oracle",
            mana_cost="{R}",
            cmc=1.0,
            type_line="Creature — Goblin Warrior",
            oracle_text="",
            rarity="common",
            set_code="M21",
            set_name="Core Set 2021",
            collector_number="148",
            colors=["R"],
            color_identity=["R"],
            keywords=[],
            legalities={"standard": "legal"},
        )
        assert is_basic_land(goblin) is False

    def test_instant_not_basic_land(self, lightning_bolt: Card) -> None:
        """Test that instant cards are not identified as basic lands."""
        assert is_basic_land(lightning_bolt) is False

    def test_case_insensitive_detection(self) -> None:
        """Test that basic land detection is case-insensitive."""
        uppercase_basic = Card(
            id="basic-id",
            name="Plains",
            oracle_id="plains-oracle",
            mana_cost="",
            cmc=0.0,
            type_line="BASIC LAND — Plains",
            oracle_text="{T}: Add {W}.",
            rarity="common",
            set_code="M21",
            set_name="Core Set 2021",
            collector_number="261",
            colors=[],
            color_identity=["W"],
            keywords=[],
            legalities={"standard": "legal"},
        )
        assert is_basic_land(uppercase_basic) is True

    @pytest.mark.parametrize(
        ("name", "type_line"),
        [
            ("Snow-Covered Forest", "Basic Snow Land — Forest"),
            ("Snow-Covered Wastes", "Basic Snow Land"),
            ("Wastes", "Basic Land"),
        ],
        ids=["snow-basic", "snow-basic-without-subtype", "basic-without-subtype"],
    )
    def test_every_basic_land_spelling_is_basic(self, name: str, type_line: str) -> None:
        """Scryfall's real type lines for the basics a substring test missed (``M2``).

        ``Snow`` sits between ``Basic`` and ``Land``, so ``"basic land" in type_line`` was false
        for every snow basic; Wastes has no subtype and therefore no dash at all.
        """
        assert is_basic_land(_vd_card(name.lower(), name, type_line=type_line, cmc=0.0)) is True

    @pytest.mark.parametrize(
        ("name", "type_line"),
        [
            ("Omnipresent Impostor", "Basic Creature — Shapeshifter"),
            ("Snow-Covered Elk", "Snow Creature — Elk"),
            ("Subtype Trick", "Sorcery — Basic Land"),
        ],
        ids=["basic-non-land", "snow-non-basic", "basic-land-only-after-the-dash"],
    )
    def test_basic_and_land_must_both_be_supertypes(self, name: str, type_line: str) -> None:
        """The non-vacuity pair: ``Basic`` without ``Land`` (or the words only after the dash,
        a constructed line) is not a basic land and stays under the copy limit."""
        assert is_basic_land(_vd_card(name.lower(), name, type_line=type_line)) is False


class TestGetCurrentCardCount:
    """Test get_current_card_count() helper function."""

    def test_card_not_in_deck(self, empty_deck: Deck) -> None:
        """Test that count is 0 for cards not in the deck."""
        assert get_current_card_count(empty_deck, "nonexistent-id") == 0

    def test_card_in_mainboard(self, lightning_bolt: Card) -> None:
        """Test counting cards in mainboard."""
        deck = Deck(
            id="deck-1",
            name="Test Deck",
            format="standard",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
            deck_cards=[
                DeckCard(
                    deck_id="deck-1",
                    card_id="bolt-id",
                    quantity=3,
                    sideboard=False,
                    card=lightning_bolt,
                )
            ],
        )
        assert get_current_card_count(deck, "bolt-id") == 3

    def test_card_in_both_mainboard_and_sideboard(self, lightning_bolt: Card) -> None:
        """Test that only mainboard cards are counted (sideboard excluded)."""
        deck = Deck(
            id="deck-1",
            name="Test Deck",
            format="standard",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
            deck_cards=[
                DeckCard(
                    deck_id="deck-1",
                    card_id="bolt-id",
                    quantity=2,
                    sideboard=False,
                    card=lightning_bolt,
                ),
                DeckCard(
                    deck_id="deck-1",
                    card_id="bolt-id",
                    quantity=1,
                    sideboard=True,
                    card=lightning_bolt,
                ),
            ],
        )
        assert get_current_card_count(deck, "bolt-id") == 2

    def test_card_only_in_sideboard(self, lightning_bolt: Card) -> None:
        """Test that sideboard-only cards return 0."""
        deck = Deck(
            id="deck-1",
            name="Test Deck",
            format="standard",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
            deck_cards=[
                DeckCard(
                    deck_id="deck-1",
                    card_id="bolt-id",
                    quantity=2,
                    sideboard=True,
                    card=lightning_bolt,
                )
            ],
        )
        assert get_current_card_count(deck, "bolt-id") == 0

    def test_empty_deck_returns_zero(self, empty_deck: Deck) -> None:
        """Test that empty deck returns 0 for any card."""
        assert get_current_card_count(empty_deck, "any-card-id") == 0


class TestValidateCardAddition:
    """Test validate_card_addition() function."""

    def test_valid_addition_under_4_copy_limit(
        self, lightning_bolt: Card, empty_deck: Deck
    ) -> None:
        """Test valid addition when under 4-copy limit."""
        result = validate_card_addition(empty_deck, lightning_bolt, 4)
        assert result.is_valid is True
        assert result.error_message is None

    def test_valid_addition_with_existing_cards(self, lightning_bolt: Card) -> None:
        """Test valid addition when deck has existing cards but won't exceed limit."""
        deck = Deck(
            id="deck-1",
            name="Test Deck",
            format="standard",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
            deck_cards=[
                DeckCard(
                    deck_id="deck-1",
                    card_id="bolt-id",
                    quantity=2,
                    sideboard=False,
                    card=lightning_bolt,
                )
            ],
        )
        result = validate_card_addition(deck, lightning_bolt, 2)
        assert result.is_valid is True
        assert result.error_message is None

    def test_invalid_exceeding_4_copy_limit(self, lightning_bolt: Card) -> None:
        """Test that adding cards would exceed 4-copy limit."""
        deck = Deck(
            id="deck-1",
            name="Test Deck",
            format="standard",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
            deck_cards=[
                DeckCard(
                    deck_id="deck-1",
                    card_id="bolt-id",
                    quantity=3,
                    sideboard=False,
                    card=lightning_bolt,
                )
            ],
        )
        result = validate_card_addition(deck, lightning_bolt, 2)
        assert result.is_valid is False
        assert result.error_message is not None
        assert "Cannot add 2 copies" in result.error_message
        assert "Lightning Bolt" in result.error_message
        assert "5 copies" in result.error_message
        assert "max 4" in result.error_message

    def test_invalid_already_at_limit(self, lightning_bolt: Card) -> None:
        """Test adding to deck that already has 4 copies."""
        deck = Deck(
            id="deck-1",
            name="Test Deck",
            format="standard",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
            deck_cards=[
                DeckCard(
                    deck_id="deck-1",
                    card_id="bolt-id",
                    quantity=4,
                    sideboard=False,
                    card=lightning_bolt,
                )
            ],
        )
        result = validate_card_addition(deck, lightning_bolt, 1)
        assert result.is_valid is False
        assert result.error_message is not None
        assert "Cannot add 1 copy" in result.error_message
        assert "already has 4 copies" in result.error_message

    def test_valid_basic_land_exceeding_4_copies(self, mountain: Card) -> None:
        """Test that basic lands can exceed 4-copy limit."""
        deck = Deck(
            id="deck-1",
            name="Test Deck",
            format="standard",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
            deck_cards=[
                DeckCard(
                    deck_id="deck-1",
                    card_id="mountain-id",
                    quantity=15,
                    sideboard=False,
                    card=mountain,
                )
            ],
        )
        result = validate_card_addition(deck, mountain, 10)
        assert result.is_valid is True
        assert result.error_message is None

    def test_adding_to_empty_deck(self, lightning_bolt: Card, empty_deck: Deck) -> None:
        """Test adding to an empty deck."""
        result = validate_card_addition(empty_deck, lightning_bolt, 4)
        assert result.is_valid is True
        assert result.error_message is None

    def test_adding_basic_land_to_empty_deck(self, mountain: Card, empty_deck: Deck) -> None:
        """Test adding basic land to empty deck."""
        result = validate_card_addition(empty_deck, mountain, 20)
        assert result.is_valid is True
        assert result.error_message is None


class TestValidationResult:
    """Test ValidationResult dataclass."""

    def test_valid_result_creation(self) -> None:
        """Test creating a valid ValidationResult."""
        result = ValidationResult(is_valid=True, error_message=None)
        assert result.is_valid is True
        assert result.error_message is None

    def test_invalid_result_creation(self) -> None:
        """Test creating an invalid ValidationResult with error message."""
        result = ValidationResult(is_valid=False, error_message="Exceeds 4-copy limit")
        assert result.is_valid is False
        assert result.error_message == "Exceeds 4-copy limit"

    def test_result_is_dataclass(self) -> None:
        """Test that ValidationResult is a dataclass."""
        from dataclasses import is_dataclass

        assert is_dataclass(ValidationResult)

    def test_result_has_type_hints(self) -> None:
        """Test that ValidationResult has type hints."""
        import typing

        # Get type hints for ValidationResult
        hints = typing.get_type_hints(ValidationResult)
        assert "is_valid" in hints
        assert "error_message" in hints
        assert hints["is_valid"] is bool
        # Check error_message is a union type of str and None
        assert hints["error_message"] == (str | None)


class TestErrorMessageClarity:
    """Test error message formatting and clarity."""

    def test_error_message_for_exceeding_limit(self, lightning_bolt: Card) -> None:
        """Test error message format when exceeding limit."""
        deck = Deck(
            id="deck-1",
            name="Test Deck",
            format="standard",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
            deck_cards=[
                DeckCard(
                    deck_id="deck-1",
                    card_id="bolt-id",
                    quantity=3,
                    sideboard=False,
                    card=lightning_bolt,
                )
            ],
        )
        result = validate_card_addition(deck, lightning_bolt, 2)

        assert result.error_message is not None
        # Error message should include:
        # - Quantity being added (2)
        # - Card name (Lightning Bolt)
        # - Total after addition (5)
        # - Maximum allowed (4)
        assert "2 copies" in result.error_message
        assert "Lightning Bolt" in result.error_message
        assert "5 copies" in result.error_message
        assert "max 4 for non-basic lands" in result.error_message

    def test_error_message_when_already_at_limit(self, lightning_bolt: Card) -> None:
        """Test error message when deck already has 4 copies."""
        deck = Deck(
            id="deck-1",
            name="Test Deck",
            format="standard",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
            deck_cards=[
                DeckCard(
                    deck_id="deck-1",
                    card_id="bolt-id",
                    quantity=4,
                    sideboard=False,
                    card=lightning_bolt,
                )
            ],
        )
        result = validate_card_addition(deck, lightning_bolt, 1)

        assert result.error_message is not None
        # Error message should clearly state deck already has maximum
        assert "already has 4 copies" in result.error_message
        assert "Lightning Bolt" in result.error_message
        assert "max 4 for non-basic lands" in result.error_message

    def test_singular_copy_in_error_message(self, lightning_bolt: Card) -> None:
        """Test that error message uses 'copy' (singular) when quantity is 1."""
        deck = Deck(
            id="deck-1",
            name="Test Deck",
            format="standard",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
            deck_cards=[
                DeckCard(
                    deck_id="deck-1",
                    card_id="bolt-id",
                    quantity=4,
                    sideboard=False,
                    card=lightning_bolt,
                )
            ],
        )
        result = validate_card_addition(deck, lightning_bolt, 1)

        assert result.error_message is not None
        assert "1 copy" in result.error_message
        # Should NOT contain "1 copies"
        assert "1 copies" not in result.error_message


# --- validate_deck (whole-deck legality, Story 1.6) ---


def _vd_card(
    card_id: str,
    name: str,
    *,
    type_line: str = "Creature — Goblin",
    legalities: dict[str, str] | None = None,
    games: list[str] | None = None,
    cmc: float = 1.0,
    oracle_text: str = "",
) -> Card:
    """Build a Card for validate_deck tests (standard-legal, all platforms by default)."""
    return Card(
        id=card_id,
        name=name,
        oracle_id=f"oracle-{card_id}",
        mana_cost="{R}",
        cmc=cmc,
        type_line=type_line,
        oracle_text=oracle_text,
        rarity="common",
        set_code="TST",
        set_name="Test Set",
        collector_number="1",
        colors=["R"],
        color_identity=["R"],
        keywords=[],
        legalities=legalities if legalities is not None else {"standard": "legal"},
        games=games if games is not None else ["paper", "arena", "mtgo"],
    )


def _vd_deck_card(card: Card, quantity: int, *, sideboard: bool = False) -> DeckCard:
    """Build a DeckCard wrapping ``card`` (card_id mirrors card.id for combined counting)."""
    return DeckCard(
        deck_id="deck-vd",
        card_id=card.id,
        quantity=quantity,
        sideboard=sideboard,
        card=card,
    )


def _vd_deck(deck_cards: list[DeckCard]) -> Deck:
    """Build a Deck from a list of DeckCards for validate_deck tests."""
    return Deck(
        id="deck-vd",
        name="VD Deck",
        format="standard",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
        deck_cards=deck_cards,
    )


class TestValidateDeck:
    """Test validate_deck() whole-deck legality logic (D-1.6a/b/c)."""

    def test_legal_60_card_standard_deck(self) -> None:
        """A 60-card mainboard of standard-legal basics has no violations."""
        mountain = _vd_card("mountain", "Mountain", type_line="Basic Land — Mountain", cmc=0.0)
        deck = _vd_deck([_vd_deck_card(mountain, 60)])

        report = validate_deck(deck)

        assert isinstance(report, DeckValidationReport)
        assert report.is_legal is True
        assert report.violations == []
        assert report.format == "standard"
        assert report.mainboard_count == 60
        assert report.sideboard_count == 0

    def test_under_60_mainboard_flags_min_deck_size(self) -> None:
        """A mainboard under 60 cards yields a min_deck_size violation."""
        goblin = _vd_card("goblin", "Goblin Guide")
        deck = _vd_deck([_vd_deck_card(goblin, 4)])

        report = validate_deck(deck)

        assert report.is_legal is False
        assert any(v.rule == "min_deck_size" for v in report.violations)
        assert report.mainboard_count == 4

    def test_oversized_sideboard_flags_max_sideboard_size(self) -> None:
        """A sideboard over 15 cards yields a max_sideboard_size violation."""
        mountain = _vd_card("mountain", "Mountain", type_line="Basic Land — Mountain", cmc=0.0)
        side_basic = _vd_card("forest", "Forest", type_line="Basic Land — Forest", cmc=0.0)
        deck = _vd_deck(
            [
                _vd_deck_card(mountain, 60),
                _vd_deck_card(side_basic, 16, sideboard=True),
            ]
        )

        report = validate_deck(deck)

        assert report.sideboard_count == 16
        assert any(v.rule == "max_sideboard_size" for v in report.violations)
        # Mainboard size is fine; basics are copy-limit exempt.
        assert not any(v.rule == "min_deck_size" for v in report.violations)
        assert not any(v.rule == "copy_limit" for v in report.violations)

    def test_five_copies_non_basic_flags_copy_limit(self) -> None:
        """More than 4 copies of a non-basic card yields a copy_limit violation."""
        goblin = _vd_card("goblin", "Goblin Guide")
        deck = _vd_deck([_vd_deck_card(goblin, 5)])

        report = validate_deck(deck)

        copy_violations = [v for v in report.violations if v.rule == "copy_limit"]
        assert len(copy_violations) == 1
        assert copy_violations[0].card_name == "Goblin Guide"

    def test_twenty_basic_lands_no_copy_limit(self) -> None:
        """Basic lands are exempt from the 4-copy limit."""
        mountain = _vd_card("mountain", "Mountain", type_line="Basic Land — Mountain", cmc=0.0)
        deck = _vd_deck([_vd_deck_card(mountain, 20)])

        report = validate_deck(deck)

        assert not any(v.rule == "copy_limit" for v in report.violations)

    def test_non_standard_legal_card_flags_format_legality(self) -> None:
        """A card not legal in the target format yields a format_legality violation."""
        modern_only = _vd_card("modern-card", "Modern Staple", legalities={"modern": "legal"})
        deck = _vd_deck([_vd_deck_card(modern_only, 4)])

        report = validate_deck(deck)

        legality_violations = [v for v in report.violations if v.rule == "format_legality"]
        assert len(legality_violations) == 1
        assert legality_violations[0].card_name == "Modern Staple"

    def test_banned_card_is_its_own_rule_not_format_legality(self) -> None:
        """A banned card reports ``banned_card``; a merely-not-legal one still reports
        ``format_legality`` (c3-3, Q2). Both cards sit in the same deck so the two rules are
        proven to *discriminate* rather than merely to exist."""
        banned = _vd_card("banned", "Banned Bomb", legalities={"standard": "banned"})
        elsewhere = _vd_card("elsewhere", "Modern Staple", legalities={"modern": "legal"})
        deck = _vd_deck([_vd_deck_card(banned, 1), _vd_deck_card(elsewhere, 1)])

        report = validate_deck(deck)

        assert [v.card_name for v in report.violations if v.rule == "banned_card"] == [
            "Banned Bomb"
        ]
        assert [v.card_name for v in report.violations if v.rule == "format_legality"] == [
            "Modern Staple"
        ]

    def test_ten_snow_basics_are_copy_limit_exempt(self) -> None:
        """Snow basics are basics (``M2`` / ``B4-P1``): ten Snow-Covered Forests in a 60-card
        deck break no copy limit, and the deck is legal."""
        mountain = _vd_card("mountain", "Mountain", type_line="Basic Land — Mountain", cmc=0.0)
        snow = _vd_card(
            "snow-forest", "Snow-Covered Forest", type_line="Basic Snow Land — Forest", cmc=0.0
        )
        deck = _vd_deck([_vd_deck_card(mountain, 50), _vd_deck_card(snow, 10)])

        report = validate_deck(deck)

        assert report.violations == []
        assert report.is_legal is True

    def test_five_basic_non_lands_still_flag_copy_limit(self) -> None:
        """The pair: ``Basic`` alone is not the exemption. Omnipresent Impostor is a Basic
        Creature, so five copies are a copy_limit violation."""
        impostor = _vd_card(
            "impostor", "Omnipresent Impostor", type_line="Basic Creature — Shapeshifter"
        )
        deck = _vd_deck([_vd_deck_card(impostor, 5)])

        report = validate_deck(deck)

        assert [v.card_name for v in report.violations if v.rule == "copy_limit"] == [
            "Omnipresent Impostor"
        ]

    def test_null_legalities_and_games_coerce_without_raising(self) -> None:
        """A card whose DB ``legalities``/``games`` were NULL coerces to ``{}``/``[]`` at
        construction, so validate_deck never raises AttributeError/TypeError on
        ``card.legalities.get(...)`` / ``set(card.games)`` and still flags both checks
        (nullability-audit regression — closes the 1-4/1-6 deferred items)."""
        null_card = Card(
            id="null-card",
            name="Null Fields",
            oracle_id="oracle-null-card",
            mana_cost="{R}",
            cmc=1.0,
            type_line="Creature — Goblin",
            oracle_text="",
            rarity="common",
            set_code="TST",
            set_name="Test Set",
            collector_number="1",
            colors=["R"],
            color_identity=["R"],
            keywords=[],
            legalities=None,
            games=None,
        )
        # The schema validators coerced the NULLs at construction time.
        assert null_card.legalities == {}
        assert null_card.games == []

        deck = _vd_deck([_vd_deck_card(null_card, 4)])

        # legalities={} -> not legal in standard; games=[] -> unavailable on arena. Neither raises.
        report = validate_deck(deck, games=["arena"])

        assert any(v.rule == "format_legality" for v in report.violations)
        assert any(v.rule == "game_availability" for v in report.violations)

    def test_format_parameter_changes_legality_check(self) -> None:
        """``format`` is a parameter: a modern-only card is legal when format='modern'."""
        modern_only = _vd_card("modern-card", "Modern Staple", legalities={"modern": "legal"})
        deck = _vd_deck([_vd_deck_card(modern_only, 4)])

        report = validate_deck(deck, format="modern")

        assert report.format == "modern"
        assert not any(v.rule == "format_legality" for v in report.violations)

    def test_unknown_format_flags_unknown_format_once(self) -> None:
        """An unrecognized format yields a single ``unknown_format`` violation.

        Regression for the G-SD2a valid-key guard: previously an unknown format
        key made ``legalities.get(format)`` return ``None`` for every card, so
        each card was silently flagged ``format_legality``-illegal.
        """
        goblin = _vd_card("g", "Goblin", legalities={"standard": "legal"})
        deck = _vd_deck([_vd_deck_card(goblin, 4)])

        report = validate_deck(deck, format="potato")

        unknown = [v for v in report.violations if v.rule == "unknown_format"]
        assert len(unknown) == 1
        assert unknown[0].card_name is None
        assert "potato" in unknown[0].detail

    def test_unknown_format_skips_per_card_legality(self) -> None:
        """An unknown format does not produce per-card ``format_legality`` noise."""
        goblin = _vd_card("g", "Goblin", legalities={"standard": "legal"})
        deck = _vd_deck([_vd_deck_card(goblin, 4)])

        report = validate_deck(deck, format="potato")

        assert not any(v.rule == "format_legality" for v in report.violations)

    def test_combined_mainboard_sideboard_copies_flag_copy_limit(self) -> None:
        """3 mainboard + 2 sideboard copies of one non-basic = 5 combined -> copy_limit."""
        goblin = _vd_card("goblin", "Goblin Guide")
        deck = _vd_deck(
            [
                _vd_deck_card(goblin, 3),
                _vd_deck_card(goblin, 2, sideboard=True),
            ]
        )

        report = validate_deck(deck)

        copy_violations = [v for v in report.violations if v.rule == "copy_limit"]
        assert len(copy_violations) == 1
        assert copy_violations[0].card_name == "Goblin Guide"

    def test_games_filter_flags_unavailable_card(self) -> None:
        """``games=['arena']`` flags a paper-only card with a game_availability violation."""
        paper_only = _vd_card("paper-card", "Paper Promo", games=["paper"])
        deck = _vd_deck([_vd_deck_card(paper_only, 4)])

        report = validate_deck(deck, games=["arena"])

        availability_violations = [v for v in report.violations if v.rule == "game_availability"]
        assert len(availability_violations) == 1
        assert availability_violations[0].card_name == "Paper Promo"

    def test_games_none_skips_availability_check(self) -> None:
        """``games=None`` (default) performs no availability check."""
        paper_only = _vd_card("paper-card", "Paper Promo", games=["paper"])
        deck = _vd_deck([_vd_deck_card(paper_only, 4)])

        report = validate_deck(deck, games=None)

        assert not any(v.rule == "game_availability" for v in report.violations)

    def test_empty_deck_is_illegal_with_min_deck_size(self) -> None:
        """An empty deck is illegal (0/60) with a min_deck_size violation (D-1.6f)."""
        deck = _vd_deck([])

        report = validate_deck(deck)

        assert report.is_legal is False
        assert report.mainboard_count == 0
        assert any(v.rule == "min_deck_size" for v in report.violations)

    def test_violation_is_pydantic_model(self) -> None:
        """DeckViolation is a Pydantic model carrying rule/card_name/detail."""
        violation = DeckViolation(rule="copy_limit", card_name="X", detail="too many")
        assert violation.rule == "copy_limit"
        assert violation.card_name == "X"
        assert violation.detail == "too many"


def _restricted_deck(*entries: tuple[int, bool], format_legality: str = "vintage") -> Deck:
    """A 60-card mainboard (vintage-legal basics as filler) plus Black Lotus *entries*.

    Each entry is ``(quantity, sideboard)``. The Lotus is ``restricted`` in *format_legality*
    and ``banned`` in legacy, as on the real card, so a rule that read the wrong key would show.
    """
    lotus = _vd_card(
        "black-lotus",
        "Black Lotus",
        type_line="Artifact",
        cmc=0.0,
        legalities={format_legality: "restricted", "legacy": "banned"},
    )
    island = _vd_card(
        "island",
        "Island",
        type_line="Basic Land — Island",
        cmc=0.0,
        legalities={format_legality: "legal"},
    )
    mainboard_lotus = sum(quantity for quantity, sideboard in entries if not sideboard)
    return _vd_deck(
        [_vd_deck_card(island, 60 - mainboard_lotus)]
        + [_vd_deck_card(lotus, quantity, sideboard=sideboard) for quantity, sideboard in entries]
    )


class TestValidateDeckRestricted:
    """A ``restricted`` card in a known format is legal at one copy across both boards (B4-D1)."""

    def test_one_restricted_copy_is_legal(self) -> None:
        report = validate_deck(_restricted_deck((1, False)), format="vintage")

        assert report.violations == []
        assert report.is_legal is True

    def test_two_copies_across_boards_are_one_restricted_violation(self) -> None:
        report = validate_deck(_restricted_deck((1, False), (1, True)), format="vintage")

        assert [(v.rule, v.card_name, v.detail) for v in report.violations] == [
            (
                "restricted_card",
                "Black Lotus",
                "2 copies of 'Black Lotus'; it is restricted in vintage (max 1 copy).",
            )
        ]

    def test_five_copies_report_the_restricted_rule_only(self) -> None:
        """The tightest limit wins: five copies break the 4-copy limit too, but a card gets one
        copy-count violation at most."""
        report = validate_deck(_restricted_deck((5, False)), format="vintage")

        assert [v.rule for v in report.violations] == ["restricted_card"]
        assert "5 copies of 'Black Lotus'" in report.violations[0].detail

    def test_restricted_in_a_singleton_format_is_the_singleton_rule(self) -> None:
        """competitivebrawl restricts cards and is singleton; the same 1-copy limit is reported
        once, as singleton, and the restricted card is not a legality violation there."""
        deck = _restricted_deck((2, False), format_legality="competitivebrawl")

        report = validate_deck(deck, format="competitivebrawl")

        assert [(v.rule, v.card_name) for v in report.violations] == [("singleton", "Black Lotus")]

    def test_an_unknown_format_runs_no_restricted_check(self) -> None:
        """``potato`` is not a format: the deck gets unknown_format and nothing card-specific."""
        report = validate_deck(_restricted_deck((2, False)), format="potato")

        assert [v.rule for v in report.violations] == ["unknown_format"]

    def test_a_restricted_card_elsewhere_is_still_checked_by_its_own_key(self) -> None:
        """The same Lotus is ``banned`` in legacy, so there it is banned_card, not restricted."""
        report = validate_deck(_restricted_deck((1, False)), format="legacy")

        assert ("banned_card", "Black Lotus") in [(v.rule, v.card_name) for v in report.violations]
        assert not any(v.rule == "restricted_card" for v in report.violations)


class TestValidateDeckSingleton:
    """Singleton-format copy limit (brawl/standardbrawl/commander/... -> max 1, basics exempt)."""

    @staticmethod
    def _doubled_deck(legalities: dict[str, str]) -> Deck:
        """A 60-card deck with one non-basic doubled ACROSS boards (1 main + 1 side)."""
        island = _vd_card(
            "island", "Island", type_line="Basic Land — Island", cmc=0.0, legalities=legalities
        )
        goblin = _vd_card("goblin", "Goblin Guide", legalities=legalities)
        return _vd_deck(
            [
                _vd_deck_card(island, 59),
                _vd_deck_card(goblin, 1),
                _vd_deck_card(goblin, 1, sideboard=True),
            ]
        )

    def test_brawl_duplicate_non_basic_flags_singleton(self) -> None:
        """format='brawl': 2 copies of a non-basic across both boards -> singleton, illegal."""
        deck = self._doubled_deck({"brawl": "legal"})

        report = validate_deck(deck, format="brawl")

        assert report.is_legal is False
        singleton_violations = [v for v in report.violations if v.rule == "singleton"]
        assert len(singleton_violations) == 1
        assert singleton_violations[0].card_name == "Goblin Guide"
        assert "Goblin Guide" in singleton_violations[0].detail
        assert "brawl" in singleton_violations[0].detail
        # The duplicate is reported as singleton, never doubly as copy_limit.
        assert not any(v.rule == "copy_limit" for v in report.violations)

    def test_brawl_basics_are_exempt(self) -> None:
        """20x Island in a brawl deck raises no singleton (or copy_limit) violation."""
        island = _vd_card(
            "island",
            "Island",
            type_line="Basic Land — Island",
            cmc=0.0,
            legalities={"brawl": "legal"},
        )
        deck = _vd_deck([_vd_deck_card(island, 60)])

        report = validate_deck(deck, format="brawl")

        assert report.is_legal is True
        assert not any(v.rule in ("singleton", "copy_limit") for v in report.violations)

    def test_same_doubled_deck_is_legal_in_standard(self) -> None:
        """The identical doubled deck under format='standard' stays legal (limit is 4)."""
        deck = self._doubled_deck({"brawl": "legal", "standard": "legal"})

        report = validate_deck(deck, format="standard")

        assert report.is_legal is True
        assert report.violations == []

    def test_standardbrawl_is_also_singleton(self) -> None:
        """format='standardbrawl' enforces the 1-copy limit too."""
        deck = self._doubled_deck({"standardbrawl": "legal"})

        report = validate_deck(deck, format="standardbrawl")

        assert report.is_legal is False
        assert any(
            v.rule == "singleton" and v.card_name == "Goblin Guide" for v in report.violations
        )

    def test_commander_is_also_singleton(self) -> None:
        """format='commander' enforces the 1-copy limit too."""
        deck = self._doubled_deck({"commander": "legal"})

        report = validate_deck(deck, format="commander")

        assert any(v.rule == "singleton" for v in report.violations)

    def test_five_copies_in_standard_still_copy_limit(self) -> None:
        """Non-singleton formats keep the 4-copy limit and the copy_limit rule name."""
        goblin = _vd_card("goblin", "Goblin Guide")
        island = _vd_card("island", "Island", type_line="Basic Land — Island", cmc=0.0)
        deck = _vd_deck([_vd_deck_card(island, 55), _vd_deck_card(goblin, 5)])

        report = validate_deck(deck, format="standard")

        copy_violations = [v for v in report.violations if v.rule == "copy_limit"]
        assert len(copy_violations) == 1
        assert copy_violations[0].card_name == "Goblin Guide"
        assert not any(v.rule == "singleton" for v in report.violations)

    def test_gladiator_is_also_singleton(self) -> None:
        """format='gladiator' (Arena 100-card singleton) enforces the 1-copy limit."""
        deck = self._doubled_deck({"gladiator": "legal"})

        report = validate_deck(deck, format="gladiator")

        assert any(v.rule == "singleton" for v in report.violations)

    def test_mainboard_only_quantity_two_flags_singleton(self) -> None:
        """A single deck_cards entry with quantity=2 (mainboard only) trips singleton."""
        island = _vd_card(
            "island",
            "Island",
            type_line="Basic Land — Island",
            cmc=0.0,
            legalities={"brawl": "legal"},
        )
        goblin = _vd_card("goblin", "Goblin Guide", legalities={"brawl": "legal"})
        deck = _vd_deck([_vd_deck_card(island, 58), _vd_deck_card(goblin, 2)])

        report = validate_deck(deck, format="brawl")

        assert any(
            v.rule == "singleton" and v.card_name == "Goblin Guide" for v in report.violations
        )

    def test_format_is_normalized_in_the_logic_layer(self) -> None:
        """Direct callers passing ' BRAWL ' get singleton + legality, not garbage."""
        deck = self._doubled_deck({"brawl": "legal"})

        report = validate_deck(deck, format=" BRAWL ")

        assert report.format == "brawl"
        assert any(v.rule == "singleton" for v in report.violations)
        # Legality resolved via the lowercased key — no all-cards format_legality storm.
        assert not any(v.rule == "format_legality" for v in report.violations)


# --- Copy exceptions: a card's own text sets its copy limit (backlog bug 13) ---

#: Every format the copy-exception tests use, legal for every card unless a test says otherwise.
_EXCEPTION_FORMATS = ("standard", "modern", "vintage", "commander", "brawl")

_RATS_TEXT = (
    "Whenever Relentless Rats enters, it gets +1/+1 for each other creature named "
    "Relentless Rats you control.\nA deck can have any number of cards named Relentless Rats."
)
_NAZGUL_TEXT = (
    "Deathtouch\nWhen this creature enters, the Ring tempts you.\n"
    "A deck can have up to nine cards named Nazgûl."
)
_DWARVES_TEXT = (
    "Seven Dwarves gets +1/+1 for each other creature named Seven Dwarves you control.\n"
    "A deck can have up to seven cards named Seven Dwarves."
)


def _exception_card(
    name: str, oracle_text: str, *, legalities: dict[str, str] | None = None
) -> Card:
    """A non-basic card carrying *oracle_text*, legal in every test format by default."""
    return _vd_card(
        name.lower().replace(" ", "-"),
        name,
        oracle_text=oracle_text,
        legalities=legalities or dict.fromkeys(_EXCEPTION_FORMATS, "legal"),
    )


def _filled_deck(card: Card, copies: int, *, size: int = 60) -> Deck:
    """*copies* of *card* plus Wastes up to *size*, so only the card can break a rule."""
    wastes = _vd_card(
        "wastes",
        "Wastes",
        type_line="Basic Land",
        cmc=0.0,
        legalities=dict.fromkeys(_EXCEPTION_FORMATS, "legal"),
    )
    return _vd_deck([_vd_deck_card(card, copies), _vd_deck_card(wastes, max(size - copies, 0))])


_COPY_COUNT_RULES = ("copy_limit", "singleton", "restricted_card")


def _copy_count_violations(report: DeckValidationReport) -> list[tuple[str, str | None, str]]:
    return [
        (v.rule, v.card_name, v.detail) for v in report.violations if v.rule in _COPY_COUNT_RULES
    ]


class TestValidateDeckCopyExceptions:
    """A card whose own oracle text sets its copy limit uses that limit, in every format."""

    def test_any_number_in_a_singleton_format_is_legal(self) -> None:
        """AC1: 30 Relentless Rats + 70 Wastes is a legal Commander deck."""
        rats = _exception_card("Relentless Rats", _RATS_TEXT)

        report = validate_deck(_filled_deck(rats, 30, size=100), format="commander")

        assert report.violations == []
        assert report.is_legal is True

    def test_any_number_in_a_four_copy_format_is_legal(self) -> None:
        """AC1: 30 Relentless Rats + 30 basics breaks no copy limit in Standard."""
        rats = _exception_card("Relentless Rats", _RATS_TEXT)

        report = validate_deck(_filled_deck(rats, 30), format="standard")

        assert report.violations == []

    def test_nine_nazgul_are_a_legal_brawl_deck(self) -> None:
        """AC2, the reproduction: nine Nazgûl and 91 Wastes is a legal Brawl deck."""
        nazgul = _exception_card("Nazgûl", _NAZGUL_TEXT)

        report = validate_deck(_filled_deck(nazgul, 9, size=100), format="brawl")

        assert report.violations == []
        assert report.is_legal is True

    @pytest.mark.parametrize("format", ["brawl", "standard"])
    def test_ten_nazgul_are_one_copy_limit_violation_naming_nine(self, format: str) -> None:
        """AC2: one over the card's own limit is ``copy_limit`` in every format, singleton
        included, and its detail names the card's own limit rather than the format's."""
        nazgul = _exception_card("Nazgûl", _NAZGUL_TEXT)

        report = validate_deck(_filled_deck(nazgul, 10, size=100), format=format)

        assert _copy_count_violations(report) == [
            ("copy_limit", "Nazgûl", "10 copies of 'Nazgûl'; its own text allows up to 9.")
        ]
        assert report.is_legal is False

    def test_seven_dwarves_above_four_are_legal(self) -> None:
        """AC2: an "up to seven" limit is above the 4-copy limit, and seven copies pass."""
        dwarves = _exception_card("Seven Dwarves", _DWARVES_TEXT)

        report = validate_deck(_filled_deck(dwarves, 7), format="standard")

        assert report.violations == []

    def test_eight_seven_dwarves_name_seven(self) -> None:
        dwarves = _exception_card("Seven Dwarves", _DWARVES_TEXT)

        report = validate_deck(_filled_deck(dwarves, 8), format="standard")

        assert _copy_count_violations(report) == [
            (
                "copy_limit",
                "Seven Dwarves",
                "8 copies of 'Seven Dwarves'; its own text allows up to 7.",
            )
        ]

    @pytest.mark.parametrize(
        ("main", "side", "expected"),
        [
            (5, 2, []),
            (
                6,
                2,
                [
                    (
                        "copy_limit",
                        "Seven Dwarves",
                        "8 copies of 'Seven Dwarves'; its own text allows up to 7.",
                    )
                ],
            ),
        ],
    )
    def test_copies_are_counted_across_both_boards(
        self, main: int, side: int, expected: list[tuple[str, str | None, str]]
    ) -> None:
        """The card's own limit counts both boards: 5 + 2 is seven, 6 + 2 is one over."""
        dwarves = _exception_card("Seven Dwarves", _DWARVES_TEXT)
        deck = _filled_deck(dwarves, main)
        deck.deck_cards.append(_vd_deck_card(dwarves, side, sideboard=True))

        report = validate_deck(deck, format="standard")

        assert _copy_count_violations(report) == expected

    def test_restricted_card_stays_at_one_whatever_its_text(self) -> None:
        """AC3: a restricted card whose text allows any number is still capped at one."""
        rats = _exception_card("Relentless Rats", _RATS_TEXT, legalities={"vintage": "restricted"})

        report = validate_deck(_filled_deck(rats, 2), format="vintage")

        assert _copy_count_violations(report) == [
            (
                "restricted_card",
                "Relentless Rats",
                "2 copies of 'Relentless Rats'; it is restricted in vintage (max 1 copy).",
            )
        ]

    def test_banned_card_stays_banned_whatever_its_text(self) -> None:
        """AC3: a banned card whose text allows any number is still ``banned_card``."""
        rats = _exception_card("Relentless Rats", _RATS_TEXT, legalities={"modern": "banned"})

        report = validate_deck(_filled_deck(rats, 5), format="modern")

        assert [(v.rule, v.card_name) for v in report.violations] == [
            ("banned_card", "Relentless Rats")
        ]
        assert report.is_legal is False

    def test_the_name_in_the_line_is_matched_whatever_its_case(self) -> None:
        """The exception's name is compared case-insensitively with the card's own."""
        rats = _exception_card(
            "Relentless Rats", "A deck can have any number of cards named relentless rats."
        )

        report = validate_deck(_filled_deck(rats, 20), format="brawl")

        assert _copy_count_violations(report) == []

    @pytest.mark.parametrize(
        "oracle_text",
        [
            pytest.param(
                "DCI ruling — A deck can have only one card named Mimic.", id="dci-ruling"
            ),
            pytest.param("A deck can have only one card named Mimic.", id="only-one"),
            pytest.param(
                "A deck can have any number of cards named Relentless Rats.", id="another-name"
            ),
            pytest.param("A deck can have up to twelve cards named Mimic.", id="unknown-number"),
            pytest.param(
                "Your deck may have any number of cards named Mimic.", id="your-deck-may-have"
            ),
            pytest.param(
                "Megalegendary (Your deck can have only one copy of this card.)",
                id="megalegendary",
            ),
            pytest.param(
                "When Mimic enters, conjure four cards named Mimic into your library.",
                id="conjure",
            ),
            pytest.param(
                "Whenever Mimic attacks, a deck can have any number of cards named Mimic.",
                id="mid-line",
            ),
            pytest.param("A deck can have any number of cards named Mimi.", id="name-prefix"),
            pytest.param(
                "A deck can have any number of cards named Mimic Colony.", id="name-extension"
            ),
            pytest.param("", id="no-text"),
        ],
    )
    @pytest.mark.parametrize(
        ("format", "copies", "expected_rule", "expected_detail"),
        [
            ("standard", 5, "copy_limit", "5 copies of 'Mimic' (max 4 for non-basic cards)."),
            (
                "brawl",
                2,
                "singleton",
                "2 copies of 'Mimic'; brawl is a singleton format (max 1 copy of any non-basic "
                "card).",
            ),
        ],
    )
    def test_lookalike_texts_keep_the_format_limit(
        self,
        oracle_text: str,
        format: str,
        copies: int,
        expected_rule: str,
        expected_detail: str,
    ) -> None:
        """AC3: text that only resembles an exception falls back to the format's limit."""
        mimic = _exception_card("Mimic", oracle_text)

        report = validate_deck(_filled_deck(mimic, copies), format=format)

        assert _copy_count_violations(report) == [(expected_rule, "Mimic", expected_detail)]
