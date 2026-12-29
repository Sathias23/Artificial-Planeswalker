"""Deck construction rule validation for Magic: The Gathering constructed formats.

This module provides business logic for validating deck construction rules:
- Maximum 4 copies of any card (except basic lands - unlimited); singleton
  formats (brawl, commander, ...) get a 1-copy limit instead, and so does a
  card that is ``restricted`` in the format
- A card's own copy exception in its rules text ("A deck can have any number of
  cards named ..." / "up to nine cards named ...") replaces both of those limits
  (:func:`copy_exception`)
- Format legality checking, with banned cards reported separately from cards
  that are merely not in the format
- Clear error messages for rule violations

It also holds the **row projection** both shells render from (:func:`format_check`):
``validate_deck`` reports only what is *wrong*, while a panel needs a
row per check including the ones that passed. The projection lives here rather than
in a shell so there is one implementation of it (AD-1) — the same reasoning that
put the deck-count projection down in ``src/data/schemas``.

Both reports also carry ``unchecked``: the format's known rules this module does not check
(:data:`UNCHECKED_RULES`), so "legal" never reads as "fully checked". It is reporting only.

All functions are pure business logic with no database or UI dependencies.
"""

import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from src.data.schemas.card import Card
from src.data.schemas.deck import Deck


@dataclass
class ValidationResult:
    """Result of a deck construction validation operation.

    Attributes:
        is_valid: True if validation passed, False otherwise
        error_message: Human-readable error message if validation failed, None otherwise
    """

    is_valid: bool
    error_message: str | None


def is_basic_land(card: Card) -> bool:
    """Determine whether a card is a basic land.

    Basic lands are exempt from the 4-copy limit and can have unlimited copies in a deck.

    Reads the supertypes and card types, the part of ``type_line`` before the first ``—``
    (the whole line when there is no dash, as for Wastes): a basic land has both ``Basic``
    and ``Land`` there. A substring test for ``"basic land"`` missed every snow basic,
    because ``Snow`` sits between the two words ("Basic Snow Land — Forest").

    Args:
        card: The card to check

    Returns:
        True if the words before the dash include both "basic" and "land"
        (case-insensitive), False otherwise

    Examples:
        >>> card = Card(type_line="Basic Land — Mountain", ...)
        >>> is_basic_land(card)
        True

        >>> card = Card(type_line="Basic Snow Land — Forest", ...)  # Snow-Covered Forest
        >>> is_basic_land(card)
        True

        >>> card = Card(type_line="Basic Land", ...)  # Wastes: no subtype, no dash
        >>> is_basic_land(card)
        True

        >>> card = Card(type_line="Land — Mountain", ...)  # Shock land, not basic
        >>> is_basic_land(card)
        False

        >>> card = Card(type_line="Basic Creature — Shapeshifter", ...)  # Omnipresent Impostor
        >>> is_basic_land(card)
        False
    """
    supertypes = card.type_line.split("—", 1)[0].lower().split()
    return "basic" in supertypes and "land" in supertypes


def get_current_card_count(deck: Deck, card_id: str) -> int:
    """Calculate how many copies of a specific card are currently in a deck's mainboard.

    Only counts mainboard cards (sideboard is excluded).

    Args:
        deck: The deck to check
        card_id: The card ID to count

    Returns:
        Total quantity of the specified card in the deck's mainboard

    Examples:
        >>> deck = Deck(deck_cards=[
        ...     DeckCard(card_id="shock-id", quantity=3, sideboard=False),
        ...     DeckCard(card_id="negate-id", quantity=2, sideboard=False),
        ...     DeckCard(card_id="shock-id", quantity=1, sideboard=True),  # Sideboard excluded
        ... ])
        >>> get_current_card_count(deck, "shock-id")
        3
    """
    return sum(dc.quantity for dc in deck.deck_cards if dc.card_id == card_id and not dc.sideboard)


def validate_card_addition(deck: Deck, card: Card, quantity: int) -> ValidationResult:
    """Validate whether adding a specified quantity of a card complies with deck construction rules.

    Validates:
    - Maximum 4 copies of any non-basic land card
    - Basic lands (unlimited copies allowed)

    Args:
        deck: The deck to add cards to
        card: The card to add
        quantity: The number of copies to add

    Returns:
        ValidationResult with is_valid=True if addition is allowed, or is_valid=False with an
        error message explaining the rule violation

    Examples:
        >>> # Valid addition under 4-copy limit
        >>> deck = Deck(deck_cards=[DeckCard(card_id="bolt-id", quantity=2, sideboard=False)])
        >>> card = Card(id="bolt-id", name="Lightning Bolt", type_line="Instant", ...)
        >>> result = validate_card_addition(deck, card, 2)
        >>> result.is_valid
        True

        >>> # Invalid: exceeds 4-copy limit
        >>> deck = Deck(deck_cards=[DeckCard(card_id="bolt-id", quantity=3, sideboard=False)])
        >>> result = validate_card_addition(deck, card, 2)
        >>> result.is_valid
        False
        >>> result.error_message
        "Cannot add 2 copies of 'Lightning Bolt'. Deck would have 5 copies
        (max 4 for non-basic lands)."

        >>> # Valid: basic lands are unlimited
        >>> deck = Deck(deck_cards=[DeckCard(card_id="mountain-id", quantity=20, sideboard=False)])
        >>> card = Card(id="mountain-id", name="Mountain", type_line="Basic Land — Mountain", ...)
        >>> result = validate_card_addition(deck, card, 10)
        >>> result.is_valid
        True
    """
    # Basic lands are exempt from the 4-copy limit
    if is_basic_land(card):
        return ValidationResult(is_valid=True, error_message=None)

    # Get current count in mainboard
    current_count = get_current_card_count(deck, card.id)

    # Check if adding would exceed 4-copy limit
    total_after_addition = current_count + quantity
    max_copies = 4

    if total_after_addition > max_copies:
        if current_count >= max_copies:
            # Already at limit
            error = (
                f"Cannot add {quantity} {'copy' if quantity == 1 else 'copies'} "
                f"of '{card.name}'. Deck already has {current_count} copies "
                f"(max {max_copies} for non-basic lands)."
            )
        else:
            # Would exceed limit
            error = (
                f"Cannot add {quantity} {'copy' if quantity == 1 else 'copies'} "
                f"of '{card.name}'. Deck would have {total_after_addition} copies "
                f"(max {max_copies} for non-basic lands)."
            )
        return ValidationResult(is_valid=False, error_message=error)

    return ValidationResult(is_valid=True, error_message=None)


# --- Whole-deck validation ---

# Constructed-format (Standard) construction limits (D-1.6b).
# The size limits apply regardless of the ``format`` string; the per-card
# legality check and the copy limit are format-aware (singleton formats get a
# 1-copy limit), and a card's own copy exception overrides the copy limit
# (:func:`copy_exception`). Commander/Brawl 100-card minima remain out of scope (a
# documented limitation), and the size check is shown on a panel a person
# looks at, so its wording must stay true in every format.
#
# The known gap: Brawl (Historic) is 100 EXACT and Standard Brawl is 60
# (plugin/skills/format-legality/SKILL.md), and they are different formats.
# A 61-card Brawl deck is told `pass`, and a 99-card one is told the minimum
# is 60. This is deliberately NOT fixed here: a per-format minimum is a rule
# change in this module with MCP blast radius (`validate_deck` serves the agent
# tools too), and it needs its own vocabulary decision for EXACT-vs-MINIMUM
# formats before a sentence can be written for either.
_MIN_MAINBOARD = 60
_MAX_SIDEBOARD = 15
_MAX_COPIES = 4

#: The two wordings a card uses to set its own copy limit, one per line of its oracle text:
#: "A deck can have any number of cards named Relentless Rats." and "A deck can have up to nine
#: cards named Nazgûl." They are the only two in the Scryfall corpus (measured 2026-12-18: 13 cards,
#: each on its own line, each naming itself). Lookalikes stay outside on purpose: "only one card
#: named" (a DCI ruling line), "Your deck can have only one copy" (Megalegendary), "your deck may
#: have any number of cards named <other cards>" (a commander-conditional exception for other
#: cards) and Arena's "conjure ... cards named" all keep the format's limit.
_COPY_EXCEPTION = re.compile(
    r"^A deck can have (?:(any number) of|up to (\w+)) cards named (.+)\.$",
    re.IGNORECASE | re.MULTILINE,
)

#: Number words an "up to <word>" exception may use. The corpus uses seven (Seven Dwarves) and nine
#: (Nazgûl); a word outside this map is not read, so the card keeps the format's limit.
_NUMBER_WORDS: dict[str, int] = {
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}


def copy_exception(card: Card) -> int | Literal["any"] | None:
    """The copy limit the card's own text sets; None when it sets none.

    Reads ``oracle_text`` line by line for one of the two exception wordings
    (:data:`_COPY_EXCEPTION`), counting a line only when the name it gives is the card's own
    (compared case-insensitively). Only ``oracle_text`` is read: no exception card in the corpus
    is multi-faced (checked 2026-12-18), so faces are left out rather than guessed at.

    Every misread falls back to ``None``, which keeps the format's limit: a line naming another
    card, an unknown number word, or any other wording. Every exception in the corpus allows
    more copies than any format's limit, so a wrong ``None`` is stricter than the card: it reports
    a violation the text would have lifted, never passes an illegal deck. A card whose own limit
    were below the format's would be the exception to that.

    Args:
        card: The card whose text to read.

    Returns:
        ``"any"`` for "A deck can have any number of cards named <its name>.", the number for
        "A deck can have up to <number word> cards named <its name>.", and ``None`` otherwise.

    Examples:
        >>> copy_exception(relentless_rats)  # "A deck can have any number of cards named ..."
        'any'
        >>> copy_exception(nazgul)  # "A deck can have up to nine cards named Nazgûl."
        9
        >>> copy_exception(lightning_bolt) is None
        True
    """
    own_name = card.name.casefold()
    for match in _COPY_EXCEPTION.finditer(card.oracle_text):
        any_number, word, named = match.groups()
        if named.strip().casefold() != own_name:
            continue
        if any_number:
            return "any"
        limit = _NUMBER_WORDS.get(word.casefold())
        if limit is not None:
            return limit
    return None


#: Formats whose copy limit is 1 (basics exempt). Matched against the lowercase
#: Scryfall legality key (``validate_deck`` lowercases ``format`` defensively).
_SINGLETON_FORMATS = frozenset(
    {
        "brawl",
        "commander",
        "competitivebrawl",
        "duel",
        "gladiator",
        "oathbreaker",
        "paupercommander",
        "predh",
        "standardbrawl",
    }
)

#: Recognized Scryfall legality keys (the format names ``validate_deck`` can
#: meaningfully check); a superset of ``_SINGLETON_FORMATS``. Pinned by equality
#: to the keys of real Scryfall ``legalities`` dicts in
#: ``tests/fixtures/scryfall_legalities.json``
#: (``test_format_check.py::TestKnownFormatsMatchScryfall``), so a key Scryfall
#: renames or adds fails by name once the fixture is refreshed. An unrecognized
#: format is reported as an ``unknown_format`` violation rather than silently
#: flagging every card illegal (``legalities.get("potato")`` → ``None`` for all cards).
_KNOWN_FORMATS = frozenset(
    {
        "alchemy",
        "brawl",
        "commander",
        "competitivebrawl",
        "duel",
        "future",
        "gladiator",
        "historic",
        "legacy",
        "modern",
        "oathbreaker",
        "oldschool",
        "pauper",
        "paupercommander",
        "penny",
        "pioneer",
        "predh",
        "premodern",
        "standard",
        "standardbrawl",
        "timeless",
        "tlr",
        "vintage",
    }
)

#: The same formats for other modules that must check a format name before using it.
KNOWN_FORMATS = _KNOWN_FORMATS


DeckViolationRule = Literal[
    "min_deck_size",
    "max_sideboard_size",
    "copy_limit",
    "singleton",
    "restricted_card",
    "format_legality",
    "banned_card",
    "game_availability",
    "unknown_format",
]
"""The closed vocabulary of construction rules ``validate_deck`` can report.

A named alias rather than an inline ``Literal`` so :data:`CHECK_FOR_RULE` can be pinned against
its members: a rule added here without a row assignment fails
``test_format_check.py::TestRuleCoverage`` by name, instead of silently vanishing from the panel.

``banned_card`` splits out what used to be one violation: a banned card and a card
simply not printed into the format were one ``format_legality`` violation, which UX-DR21 lists as
two separate checks. ``restricted_card`` is the copy-count rule for a card whose legality is
``restricted``: such a card is legal at one copy, counted across both boards, and more than one is
a ``restricted_card`` violation. It mirrors ``banned_card`` so a consumer can name the restricted
rule from this vocabulary alone, and :data:`CHECK_FOR_RULE` puts it on the ``copy_limit`` row
because what it breaks is a copy limit, not the card's legality.
"""


class DeckViolation(BaseModel):
    """A single deck-construction rule violation.

    Attributes:
        rule: The construction rule that was broken.
        card_name: The offending card's name when the violation is card-specific
            (``copy_limit`` / ``singleton`` / ``restricted_card`` / ``format_legality`` /
            ``banned_card`` / ``game_availability``); ``None`` for whole-deck rules
            (``min_deck_size`` / ``max_sideboard_size`` / ``unknown_format``).
        detail: Human-readable explanation of the violation.
    """

    rule: DeckViolationRule
    card_name: str | None = None
    detail: str


# --- What is NOT checked ---

UncheckedRuleName = Literal[
    "deck_size",
    "sideboard_size",
    "commander_eligibility",
    "color_identity",
    "rotation",
]
"""The closed vocabulary of a format's known rules this module does **not** check.

Reporting only: naming a rule here enforces nothing and changes no verdict. A rule leaves this
vocabulary when a check for it is written, in the same change that writes the check.
"""

UNCHECKED_ORDER: tuple[UncheckedRuleName, ...] = (
    "deck_size",
    "sideboard_size",
    "commander_eligibility",
    "color_identity",
    "rotation",
)
"""The order unchecked rules are listed in, declared like :data:`CHECK_ORDER`.

Whole-deck construction rules first, then rotation.
"""

_COMMANDER_STYLE: tuple[UncheckedRuleName, ...] = (
    "deck_size",
    "sideboard_size",
    "commander_eligibility",
    "color_identity",
)

UNCHECKED_RULES: dict[str, tuple[UncheckedRuleName, ...]] = {
    "alchemy": ("rotation",),
    "brawl": _COMMANDER_STYLE,
    "commander": _COMMANDER_STYLE,
    "competitivebrawl": _COMMANDER_STYLE,
    "duel": _COMMANDER_STYLE,
    "future": ("rotation",),
    # Singleton with no commander: its own deck and sideboard size, but no commander or
    # color-identity rule.
    "gladiator": ("deck_size", "sideboard_size"),
    "historic": (),
    "legacy": (),
    "modern": (),
    "oathbreaker": _COMMANDER_STYLE,
    "oldschool": (),
    "pauper": (),
    "paupercommander": _COMMANDER_STYLE,
    "penny": ("rotation",),
    "pioneer": (),
    "predh": _COMMANDER_STYLE,
    "premodern": (),
    "standard": ("rotation",),
    "standardbrawl": (*_COMMANDER_STYLE, "rotation"),
    "timeless": (),
    "tlr": (),
    "vintage": (),
}
"""Which of a format's known rules go unchecked, for **every** member of ``_KNOWN_FORMATS``.

Hand-maintained, and pinned total by ``test_format_check.py::TestUncheckedRules``: a Scryfall key
added to ``_KNOWN_FORMATS`` without an entry here fails by name. Each value follows
:data:`UNCHECKED_ORDER`. An unrecognised or empty format has no entry and gets an empty list,
because its ``unknown_format`` violation and the advisory rows already say what was skipped.
A format with ``()`` leaves none of its known rules unchecked.

Copy exceptions (Relentless Rats, Seven Dwarves) are absent because :func:`validate_deck` reads
them from the card's text (:func:`copy_exception`), and restricted cards are absent because
``restricted_card`` checks them.
"""

_UNCHECKED_DETAIL: dict[UncheckedRuleName, str] = {
    # No size is named: the real sizes of competitivebrawl, tlr and gladiator are not verified
    # here, and a sentence naming one would be a claim this module never checked.
    "deck_size": (
        "Deck size was not checked against {format}'s own rule; "
        "only the {minimum}-card minimum was applied."
    ),
    "sideboard_size": (
        "Sideboard size was not checked against {format}'s own rule; "
        "only the general {sideboard_maximum}-card maximum was applied."
    ),
    "commander_eligibility": (
        "Commander eligibility was not checked for {format}; nothing confirmed the deck has an "
        "eligible commander."
    ),
    "color_identity": (
        "Color identity was not checked for {format}; no card was compared with a commander's "
        "color identity."
    ),
    "rotation": (
        "Rotation exposure in {format} was not checked: the local card data carries no set "
        "release dates."
    ),
}
"""One sentence per unchecked rule, naming the format. Data on the wire, like a row's detail."""

UNCHECKED_PHRASES: dict[UncheckedRuleName, str] = {
    "deck_size": "deck size",
    "sideboard_size": "sideboard size",
    "commander_eligibility": "commander eligibility",
    "color_identity": "color identity",
    "rotation": "rotation exposure",
}
"""A short noun phrase per unchecked rule, for the ``validate_deck`` tool's one-line message."""


class UncheckedRule(BaseModel):
    """One of a format's known rules that was **not** checked.

    Attributes:
        rule: Which rule went unchecked.
        detail: A human-readable sentence saying what was not checked, naming the format.
    """

    rule: UncheckedRuleName
    detail: str


def _unchecked_for(format: str) -> list[UncheckedRule]:
    """The unchecked rules for a normalised *format*; empty when the format is not recognised."""
    return [
        UncheckedRule(
            rule=rule,
            detail=_UNCHECKED_DETAIL[rule].format(
                format=format, minimum=_MIN_MAINBOARD, sideboard_maximum=_MAX_SIDEBOARD
            ),
        )
        for rule in UNCHECKED_RULES.get(format, ())
    ]


class DeckValidationReport(BaseModel):
    """Whole-deck construction-legality report.

    ``is_legal`` is ``True`` if and only if ``violations`` is empty. ``unchecked`` does not
    affect it: it names the format's known rules that were not examined, so a reader knows what
    ``is_legal`` does not cover.

    Attributes:
        is_legal: Whether the deck passed every checked rule.
        format: The format the deck was validated against.
        mainboard_count: Total mainboard cards (summed by quantity).
        sideboard_count: Total sideboard cards (summed by quantity).
        violations: Every rule violation found (empty when ``is_legal`` is True).
        unchecked: The format's known rules that were not checked, in
            :data:`UNCHECKED_ORDER`; empty for an unrecognised or empty format.
    """

    is_legal: bool
    format: str
    mainboard_count: int
    sideboard_count: int
    violations: list[DeckViolation] = []
    unchecked: list[UncheckedRule]


def validate_deck(
    deck: Deck, *, format: str = "standard", games: list[str] | None = None
) -> DeckValidationReport:
    """Validate a deck against constructed deck-construction rules.

    Pure business logic (no database or UI). Checks:

    - **Mainboard size:** at least 60 cards (``min_deck_size``).
    - **Sideboard size:** at most 15 cards (``max_sideboard_size``).
    - **Copy limit:** at most 4 copies of any non-basic card, counted across
      mainboard and sideboard combined; basic lands (snow basics and Wastes
      included, see :func:`is_basic_land`) are exempt (``copy_limit``).
      In singleton formats (``_SINGLETON_FORMATS`` — brawl, standardbrawl,
      commander, gladiator, etc.) the limit is 1 instead, reported as
      ``singleton``. A card whose legality in a known ``format`` is
      ``restricted`` is also limited to 1, reported as ``restricted_card``
      (``singleton`` when the format is singleton too). A card gets at most one
      copy-count violation: the tightest applicable limit wins.
    - **Copy exceptions:** a card whose own text sets a copy limit
      (:func:`copy_exception`) uses that limit instead of both the 4-copy and the
      singleton limit: "any number" cards are never over it, and an "up to N"
      card over N is a ``copy_limit`` violation naming its own limit, in every
      format, singleton included. A restricted card stays at one copy and a
      banned card stays banned whatever its text.
    - **Format legality:** each distinct card must be ``legal`` or ``restricted``
      in ``format``. A card whose legality is exactly ``banned`` is reported as
      ``banned_card``; anything else (``not_legal``, a missing key) is reported
      as ``format_legality``. The two are separate because UX-DR21 asks for them
      as separate checks.
    - **Game availability:** when ``games`` is provided, each distinct card must
      be available on at least one requested platform (``game_availability``).

    The 60-card / 15-sideboard limits apply regardless of ``format`` (Phase-1
    scope, D-1.6b); the per-card legality check and the copy limit are
    format-aware. Commander/Brawl 100-card minima remain out of scope.

    Because those size limits are **not** format-aware, the ``min_deck_size``
    violation deliberately does not attribute its minimum to ``format``: it
    reports "the minimum is 60", not "commander requires at least 60", which
    would be a false statement about a format this function never consulted.
    :func:`format_check` renders that sentence on a panel a person reads, which is why
    the wording was made true in every format rather than usually true.

    Args:
        deck: The deck to validate (mainboard and sideboard via ``deck_cards``).
        format: The MTG format to check legality against (default ``"standard"``).
            Lowercased and stripped defensively here (Scryfall legality keys and
            the singleton-format set are lowercase), so direct callers get the
            same behavior as the MCP tool layer.
        games: Optional platforms (``paper``/``arena``/``mtgo``) the deck must be
            playable on; ``None`` skips the availability check.

    Returns:
        A ``DeckValidationReport`` whose ``is_legal`` is ``True`` iff there are no
        violations, and whose ``unchecked`` names the format's known rules left unexamined
        (from :data:`UNCHECKED_RULES`) — the gaps above, reported rather than enforced.
    """
    # Defensive normalization: Scryfall legality keys and _SINGLETON_FORMATS are
    # lowercase, and direct library callers bypass the tool layer's lowercasing.
    format = format.strip().lower()
    mainboard_count = sum(dc.quantity for dc in deck.deck_cards if not dc.sideboard)
    sideboard_count = sum(dc.quantity for dc in deck.deck_cards if dc.sideboard)
    violations: list[DeckViolation] = []

    # Valid-key guard: an unrecognized format has no key in any card's
    # ``legalities`` dict, so the per-card legality check below would flag every
    # card illegal with no hint the format *name* was the problem. Report the bad
    # format once and skip that check; structural rules (size, copy limits) still
    # apply since they are format-independent.
    known_format = format in _KNOWN_FORMATS
    if not known_format:
        violations.append(
            DeckViolation(
                rule="unknown_format",
                detail=(
                    f"'{format}' is not a recognized format; per-card legality was not checked."
                ),
            )
        )

    if mainboard_count < _MIN_MAINBOARD:
        violations.append(
            DeckViolation(
                rule="min_deck_size",
                detail=(
                    # Deliberately does NOT attribute the minimum to `format`. It used to read
                    # "{format} requires at least 60", which is false for Commander — the limit
                    # is applied regardless of format (D-1.6b) — and rendered a gap when there
                    # was no format at all. `format_check` puts this sentence in front of a
                    # person, so it was made true in every format rather than usually true.
                    f"Mainboard has {mainboard_count} cards; the minimum is {_MIN_MAINBOARD}."
                ),
            )
        )
    if sideboard_count > _MAX_SIDEBOARD:
        violations.append(
            DeckViolation(
                rule="max_sideboard_size",
                detail=f"Sideboard has {sideboard_count} cards; the maximum is {_MAX_SIDEBOARD}.",
            )
        )

    # Tally each distinct card once: combined copies (both boards) for the copy
    # limit, plus the card itself for the per-distinct-card legality/availability
    # checks. Insertion order follows first appearance, keeping output deterministic.
    combined_counts: dict[str, int] = {}
    card_by_id: dict[str, Card] = {}
    for dc in deck.deck_cards:
        if dc.card is None:
            continue
        combined_counts[dc.card_id] = combined_counts.get(dc.card_id, 0) + dc.quantity
        card_by_id[dc.card_id] = dc.card

    # Copy limit — combined across both boards, basic lands exempt. Singleton
    # formats cap non-basics at 1 copy (rule="singleton"); a card restricted in a
    # known format is capped at 1 too (rule="restricted_card"); everything else at
    # 4. One copy-count violation per card at most: the tightest limit wins, and
    # singleton names it when both apply. A card's own copy exception replaces the
    # 4-copy and singleton limits but never the restricted one: "any" exempts it
    # like a basic land, and going over "up to N" is copy_limit in every format,
    # because the card's own limit is what broke, not the singleton rule.
    singleton = format in _SINGLETON_FORMATS
    for card_id, total in combined_counts.items():
        card = card_by_id[card_id]
        if is_basic_land(card):
            continue
        restricted = known_format and card.legalities.get(format) == "restricted"
        exception = None if restricted else copy_exception(card)
        if exception == "any":
            continue
        if isinstance(exception, int):
            if total > exception:
                violations.append(
                    DeckViolation(
                        rule="copy_limit",
                        card_name=card.name,
                        detail=(
                            f"{total} copies of '{card.name}'; its own text allows up to "
                            f"{exception}."
                        ),
                    )
                )
            continue
        max_copies = 1 if singleton or restricted else _MAX_COPIES
        if total <= max_copies:
            continue
        if singleton:
            violations.append(
                DeckViolation(
                    rule="singleton",
                    card_name=card.name,
                    detail=(
                        f"{total} copies of '{card.name}'; {format} is a singleton format "
                        f"(max 1 copy of any non-basic card)."
                    ),
                )
            )
        elif restricted:
            violations.append(
                DeckViolation(
                    rule="restricted_card",
                    card_name=card.name,
                    detail=(
                        f"{total} copies of '{card.name}'; it is restricted in {format} "
                        f"(max 1 copy)."
                    ),
                )
            )
        else:
            violations.append(
                DeckViolation(
                    rule="copy_limit",
                    card_name=card.name,
                    detail=(
                        f"{total} copies of '{card.name}' (max {_MAX_COPIES} for non-basic cards)."
                    ),
                )
            )

    # Per-distinct-card format legality + optional game availability.
    for card in card_by_id.values():
        # Read the value once and branch on it. Scryfall's legality vocabulary is four values
        # (measured over the shipped corpus: not_legal 516,401 / legal 362,238 / banned 1,275 /
        # restricted 89). `banned` splits off here; `restricted` counts as legal, because its
        # one-copy limit is enforced by the copy-limit loop above.
        if known_format:
            legality = card.legalities.get(format)
            if legality == "banned":
                violations.append(
                    DeckViolation(
                        rule="banned_card",
                        card_name=card.name,
                        detail=f"'{card.name}' is banned in {format}.",
                    )
                )
            elif legality not in ("legal", "restricted"):
                violations.append(
                    DeckViolation(
                        rule="format_legality",
                        card_name=card.name,
                        detail=f"'{card.name}' is not legal in {format}.",
                    )
                )
        if games and not (set(card.games) & set(games)):
            violations.append(
                DeckViolation(
                    rule="game_availability",
                    card_name=card.name,
                    detail=f"'{card.name}' is not available on {', '.join(games)}.",
                )
            )

    return DeckValidationReport(
        is_legal=not violations,
        format=format,
        mainboard_count=mainboard_count,
        sideboard_count=sideboard_count,
        violations=violations,
        unchecked=_unchecked_for(format),
    )


# --- The row projection ---

FormatCheckStatus = Literal["pass", "advisory", "violation"]
"""How one check came out. Exactly three outcomes, and no fourth.

``pass`` — the check ran and the deck satisfies it. ``violation`` — the check ran and the deck
breaks it. ``advisory`` — the check could **not** be answered from local data, so neither verdict
would be honest. Domain vocabulary, not presentation: mapping these onto a visual tone is the
consuming shell's job, not this module's.
"""

FormatCheckName = Literal["legality", "size", "copy_limit", "sideboard", "banned", "rotation"]
"""The checks a format-check report covers, one row each."""

CHECK_ORDER: tuple[FormatCheckName, ...] = (
    "legality",
    "size",
    "copy_limit",
    "sideboard",
    "banned",
    "rotation",
)
"""The order rows are emitted in, declared rather than left to a dict's insertion accident.

The sequence is UX-DR21's own listing, so a reader can lay this beside the artefact and see they
agree. A consumer renders a stable panel because of this constant; reordering it reorders every
panel, which is why it is a named constant with a test on it rather than a literal inside a loop.
"""

CHECK_FOR_RULE: dict[DeckViolationRule, FormatCheckName | None] = {
    "min_deck_size": "size",
    "max_sideboard_size": "sideboard",
    "copy_limit": "copy_limit",
    "singleton": "copy_limit",
    # A restricted card is legal; what it breaks above one copy is a copy limit, so it lands here
    # and never on the legality or banned row.
    "restricted_card": "copy_limit",
    "format_legality": "legality",
    "banned_card": "banned",
    # Not a row: UX-DR21 names six checks and platform availability is not one of them. It can
    # only be produced by passing `games` to validate_deck, which format_check never does — the
    # mapping is here so the coverage pin below is total rather than selective.
    "game_availability": None,
    # Not a row either, and for a different reason: an unrecognised format does not BREAK the
    # legality check, it makes it unanswerable. It is handled as the advisory branch of the
    # legality and banned rows rather than as a violation of anything.
    "unknown_format": None,
}
"""Which validator rule feeds which row, for **every** member of :data:`DeckViolationRule`.

Total by construction and pinned that way: ``test_format_check.py`` asserts the key set equals
the ``Literal``'s members, so a rule added to the vocabulary without a decision here fails by
name. ``None`` is a decision — *this rule is deliberately not shown* — not an omission.

Note that ``rotation`` appears in no value: nothing in this database can produce it. See
:func:`format_check`.
"""


class FormatCheckRow(BaseModel):
    """One check in a deck's format report: what was checked, how it came out, and why.

    ``status`` is one of ``pass``, ``advisory`` or ``violation``. ``advisory`` means the check
    could not be answered rather than that the deck failed it — an unrecognised format, or a
    check with no local data behind it — so it should never be presented as a fault in the deck.
    A row is present for every check whether or not anything is wrong, so a panel can render a
    complete list rather than only bad news.

    Attributes:
        check: Which of the six checks this row reports.
        status: The outcome.
        detail: A human-readable sentence explaining the outcome. When several cards break the
            same check, this names the first and counts the rest.
    """

    check: FormatCheckName
    status: FormatCheckStatus
    detail: str


class FormatCheckReport(BaseModel):
    """A deck's construction legality, as one row per check rather than a list of faults.

    The same shape whatever the answer: a deck whose format cannot be checked gets this report
    with its unanswerable rows marked advisory, never a different body and never an error. Rows
    arrive in a fixed order, so a rendered panel does not reshuffle between refetches.

    Warning:
        ``is_legal`` is **not** a summary of the rows, and rendering it as the panel's headline
        will contradict them. When ``format_recognized`` is ``false`` there is nothing to check
        legality against, which the underlying validator counts as a broken rule — so
        ``is_legal`` is ``false`` while **every row is a pass or an advisory and not one is a
        violation**. Read ``is_legal`` as *"certified legal"*, not as *"something is wrong"*:
        it answers false both for a deck that breaks a rule and for a deck that could not be
        checked. To show a fault, look for a row whose ``status`` is ``violation``; to show
        "cannot be checked", branch on ``format_recognized``.

    Attributes:
        is_legal: Whether the deck was certified legal — no violation **and** nothing that
            prevented checking. Deliberately identical to the underlying validator's verdict, so
            the panel and the agent cannot disagree. See the warning above before rendering it.
        format: The format the deck was checked against, lowercased and stripped — which may
            differ in case from the format stored on the deck. Empty when the deck has none.
        format_recognized: Whether ``format`` is a format this project knows how to check.
            ``False`` means there was nothing to check legality against, which is why the
            legality and banned rows are advisory rather than passing.
        mainboard_count: Total mainboard cards, summed by quantity.
        sideboard_count: Total sideboard cards, summed by quantity.
        rows: One row per check, in a fixed order.
        unchecked: The format's known rules that were not checked, in
            :data:`UNCHECKED_ORDER`, as :func:`validate_deck` reports them **minus** ``rotation``,
            which the permanent rotation row already says. Empty for an unrecognised or empty
            format, whose advisory rows already say what was skipped.
    """

    is_legal: bool
    format: str
    format_recognized: bool
    mainboard_count: int
    sideboard_count: int
    rows: list[FormatCheckRow]
    unchecked: list[UncheckedRule]


_ROTATION_DETAIL = (
    "Rotation exposure cannot be checked: the local card data carries no set release dates."
)
"""Why the rotation row is permanently advisory.

Measured on the shipped database rather than assumed: ``cards`` has 23 columns and none of them
is a release date, there is no sets table, and the importer reads ``released_at`` only to pick a
canonical printing before discarding it. Answering rotation properly needs a schema change, an
importer change, a migration, a full re-import **and** a rotation-schedule source Scryfall's bulk
data does not provide — which is its own piece of work. Until then the honest answer is that this
cannot be determined, which is what ``advisory`` is for.
"""


def _summarise(violations: list[DeckViolation]) -> str:
    """Render *violations* as one sentence for a single row.

    The headlined violation is chosen by **sorting on card name**, not by taking the first as
    produced. Production order follows ``deck.deck_cards``, whose own schema documents that order
    as not meaningful — effectively Scryfall UUID order — so "the first offender" would have named
    an arbitrary card that no reader could predict. Alphabetical is
    arbitrary too, but it is *stable and explicable*, and it no longer depends on how the
    relationship happened to load. Whole-deck violations carry no card name and sort first.

    Args:
        violations: The violations that landed on one check; never empty.

    Returns:
        One violation's detail, followed by a count of the rest when there are any. The panel has
        one row per check, so N faults have to become one sentence somewhere; doing it here keeps
        the prose beside the rules rather than in a shell.
    """
    ordered = sorted(violations, key=lambda v: (v.card_name is not None, v.card_name or ""))
    remaining = len(ordered) - 1
    return ordered[0].detail if remaining == 0 else f"{ordered[0].detail} (+{remaining} more)"


def _unanswerable(format: str, subject: str) -> str:
    """Explain that *subject* could not be checked because *format* is not a usable format.

    Args:
        format: The normalised format string, possibly empty.
        subject: What could not be checked, as a noun phrase.

    Returns:
        A sentence naming the format when there is one to name. An empty format gets prose
        rather than a quoted empty string, which is true but reads as a bug. The empty-format
        wording blames no one: the format can be absent because the deck has none *or* because a
        caller passed a blank one, and this function cannot tell which.
    """
    if not format:
        return f"There is no format to check against, so {subject} could not be checked."
    return f"'{format}' is not a recognized format, so {subject} could not be checked."


def format_check(deck: Deck) -> FormatCheckReport:
    """Project a deck's validation onto one row per check, passes included.

    ``validate_deck`` answers "what is wrong with this deck", which is what an agent asked a
    question needs. A panel needs the other half too: a row for every check, so a reader can see
    that the copy limit was examined and satisfied rather than inferring it from silence. This
    reshapes the former into the latter and reimplements no rule doing it — every verdict below
    comes from a violation the validator produced, or from its absence.

    Five of the six checks are answerable. **Rotation is not**, at any cost short of a schema
    change, so its row is permanently advisory; see ``_ROTATION_DETAIL``. An unrecognised or
    missing format makes two more rows advisory rather than failing them, because a format that
    cannot be checked is not the same as a deck that breaks the rules.

    Args:
        deck: The deck to check. It must have been loaded with its cards eagerly attached
            (``DeckRepository.get_deck_with_cards``) — a deck whose ``deck_cards`` were never
            loaded reads as empty and produces a confident report about a 0-card deck.

    Returns:
        A ``FormatCheckReport`` carrying one row per check, in ``CHECK_ORDER``.
    """
    # The format is always the deck's own. There is no what-if `format=` override: the route
    # never needed one, and `validate_deck` already takes an explicit format for any caller
    # asking a what-if question.
    checked = deck.format
    report = validate_deck(deck, format=checked or "")
    normalised = report.format
    recognized = not any(v.rule == "unknown_format" for v in report.violations)

    by_check: dict[FormatCheckName, list[DeckViolation]] = {name: [] for name in CHECK_ORDER}
    for violation in report.violations:
        row = CHECK_FOR_RULE[violation.rule]
        if row is not None:
            by_check[row].append(violation)

    # THE STRUCTURAL *PASS* SENTENCES NEVER NAME A FORMAT, and that is a correctness rule rather
    # than a style choice. `_MIN_MAINBOARD` is applied regardless of format
    # (D-1.6b, restated above), so a sentence of the shape "{format} requires at least 60" is an
    # affirmative claim about a format the validator never consulted — and for Commander it is
    # simply false, stated on a panel a person reads. It also read as a bug when there was no
    # format at all ("Mainboard has 60 cards;  requires at least 60."), and it contradicted the
    # row above it for an unrecognised one ("'potato' is not a recognized format" / "potato
    # requires at least 60"). Stating the limit without attributing it is true in every format,
    # in all three cases, and needs no rule this module does not have. The rule is scoped to the
    # pass sentences deliberately: a singleton VIOLATION lands on the copy_limit row saying
    # "{format} is a singleton format", and there the attribution is true and was consulted.
    passed: dict[FormatCheckName, str] = {
        "legality": f"Every card is legal in {normalised}.",
        "size": (f"Mainboard has {report.mainboard_count} cards; the minimum is {_MIN_MAINBOARD}."),
        "copy_limit": "No card exceeds the copy limit; basic lands are exempt.",
        "sideboard": (
            f"Sideboard has {report.sideboard_count} cards; the maximum is {_MAX_SIDEBOARD}."
        ),
        "banned": f"No card is banned in {normalised}.",
    }
    # What each format-dependent row says when there is no format to check it against. Only these
    # two are affected. Size and sideboard are format-independent and keep answering; the copy
    # limit is format-AWARE (singleton formats cap at 1) but keeps answering too, because an
    # unrecognised format is never in `_SINGLETON_FORMATS` (a subset of `_KNOWN_FORMATS`, pinned
    # by TestFormatSetInvariant) and so falls back to the 4-copy rule.
    unanswerable: dict[FormatCheckName, str] = {
        "legality": _unanswerable(normalised, "legality"),
        "banned": _unanswerable(normalised, "banned cards"),
    }

    rows: list[FormatCheckRow] = []
    for name in CHECK_ORDER:
        if name == "rotation":
            rows.append(FormatCheckRow(check=name, status="advisory", detail=_ROTATION_DETAIL))
        # `and not by_check[name]` is defensive, and deliberately so: the advisory arm runs first,
        # so without it a violation on an unanswerable row would be silently swallowed — reported
        # as "could not be checked" while `is_legal` said False with nothing to show for it.
        # Unreachable today (validate_deck skips the per-card check when the format is unknown, so
        # no legality or banned violation can coexist with an unrecognised format), but the
        # projection was *assuming* that rather than checking it, and the assumption lives in a
        # different function.
        elif not recognized and name in unanswerable and not by_check[name]:
            rows.append(FormatCheckRow(check=name, status="advisory", detail=unanswerable[name]))
        elif by_check[name]:
            rows.append(
                FormatCheckRow(check=name, status="violation", detail=_summarise(by_check[name]))
            )
        else:
            rows.append(FormatCheckRow(check=name, status="pass", detail=passed[name]))

    return FormatCheckReport(
        is_legal=report.is_legal,
        format=normalised,
        format_recognized=recognized,
        mainboard_count=report.mainboard_count,
        sideboard_count=report.sideboard_count,
        rows=rows,
        # Rotation is dropped because the permanent rotation row already says it was not checked.
        unchecked=[rule for rule in report.unchecked if rule.rule != "rotation"],
    )
