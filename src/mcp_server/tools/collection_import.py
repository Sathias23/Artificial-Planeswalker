"""The ``import_collection`` MCP tool: replace the stored collection of owned cards from a CSV file.

The file is untrusted input from a path the caller names, so every check runs before anything is
stored, in this order: the card database is initialized; the path names a file; the file is at most
:data:`MAX_FILE_BYTES`; it can be read; it is UTF-8 (a byte-order mark is allowed); it parses as
CSV; its header names exactly one ``Count`` and one ``Name`` column (matched whole, ignoring case
and surrounding spaces, in either order, other columns ignored). A file that fails a check is
``rejected``: the answer names the check and quotes none of the file, and nothing is stored.

Each data row is then read for its name and count alone. A row is skipped, never fatal, for a
blank name, a count that is not a whole number of 1 or more (or too large to store), a name no
card has, or a name several cards share; the answer lists at most :data:`MAX_LISTED_SKIPS`
skipped rows (each name cut to :data:`MAX_LISTED_NAME`) and counts the rest. Names resolve
through the shared resolver with no format or games filter, and rows naming one card are summed
into one count per Oracle id.

A file with no rows, or whose every row was skipped, stores nothing and keeps the old collection
(``nothing_stored``). Otherwise the whole stored collection is replaced in one transaction; a write
that fails leaves the old collection as it was (``error``).

**Row numbers** are a record's position among every record the CSV reader yields, blank ones
included, the first record being row 1, so a file with no blank lines above its header has the
header as row 1 and its first data row as row 2, as in a spreadsheet. A wholly empty record (every
field blank) is not a row: it keeps its number, so the rows after it keep theirs, but it is never
counted in ``rows_read`` nor listed. The header is the first record that is not wholly empty.

**Counts** are ASCII digits only (leading zeros allowed), at most 2^63-1: SQLite's
INTEGER range, a storage limit rather than a cap on counts. A row whose count would push the
collection's total copies past that range is skipped as ``bad_count`` too.
"""

import asyncio
import csv
import io
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, Literal

from pydantic import BaseModel, Field
from sqlalchemy.exc import DatabaseError
from sqlalchemy.ext.asyncio import AsyncSession

from src.data.database import is_database_initialized
from src.data.repositories.card import CardRepository, NameResolution
from src.data.repositories.collection import CollectionRepository
from src.data.schemas.card import Card
from src.mcp_server.tools.failures import PROGRAMMING_ERRORS, infrastructure_error_message
from src.mcp_server.tools.messages import DATABASE_NOT_INITIALIZED_MESSAGE

logger = logging.getLogger(__name__)

type SkipReason = Literal["blank_name", "unknown_card", "several_cards", "bad_count"]
type RejectedCheck = Literal["missing", "too_large", "unreadable", "not_utf8", "bad_header"]

#: The largest file the import reads: 10 MB (decimal, as every answer and doc says it).
MAX_FILE_BYTES: Final = 10_000_000
#: The most skipped rows an answer lists; the rest are counted in ``skipped_unlisted``.
MAX_LISTED_SKIPS: Final = 50
#: A listed skipped row's name is cut to this many characters.
MAX_LISTED_NAME: Final = 100
#: SQLite's INTEGER ceiling, 2^63 - 1.
_MAX_STORED_INT: Final = 2**63 - 1
_MAX_COUNT_DIGITS: Final = len(str(_MAX_STORED_INT))
_COUNT_RE: Final = re.compile(r"[0-9]+")

_COUNT_HEADER: Final = "count"
_NAME_HEADER: Final = "name"

_STORE_UNCHANGED = "The stored collection is unchanged."

#: Fixed rejection copy. Never built from the file or from an exception's text: a
#: ``UnicodeDecodeError`` quotes the offending bytes.
_REJECTION_MESSAGES: Final[dict[RejectedCheck, str]] = {
    "missing": "No file was found at the path given. Give the file's full path and retry.",
    "too_large": "The file is larger than the 10 MB the import reads.",
    "unreadable": "The file could not be read as a CSV file.",
    "not_utf8": "The file is not UTF-8 text. Save it as UTF-8 CSV and retry.",
    "bad_header": (
        "The file must be comma-separated, and its first row must name one `Count` column and "
        "one `Name` column (in any order, any letter case); other columns are ignored."
    ),
}


class SkippedRow(BaseModel):
    """One data row the import skipped.

    Attributes:
        row: The row's number, the header being row 1.
        name: The row's name as written (surrounding spaces removed), cut to 100 characters.
        reason: ``blank_name``, ``unknown_card`` (no card has the name), ``several_cards`` (the
            name matches more than one card; write it in full) or ``bad_count`` (not a whole
            number of 1 or more, or too large to store).
    """

    row: int
    name: str
    reason: SkipReason


class CollectionImportResult(BaseModel):
    """Structured result of importing a collection file.

    Attributes:
        status: ``ok`` (the file's cards replaced the stored collection), ``nothing_stored`` (the
            file has no rows, or every row was skipped; the stored collection is unchanged),
            ``rejected`` (the file failed a check named in ``rejected_check``; nothing stored),
            ``database_not_initialized`` (no card data yet — run ``initialize_database``) or
            ``error`` (the database could not be read or written; the stored collection is
            unchanged).
        rows_read: Data rows read below the header.
        cards_stored: Distinct cards stored (rows naming one card count once).
        copies_stored: The sum of the stored counts.
        rows_skipped: Rows skipped, listed or not.
        skipped: The first ``skipped_limit`` skipped rows, in file order.
        skipped_limit: The most skipped rows ``skipped`` lists.
        skipped_unlisted: Skipped rows beyond that limit, counted but not listed.
        imported_at: With ``ok``, the import time (UTC); otherwise ``None``.
        rejected_check: With ``rejected``, the check the file failed: ``missing``,
            ``too_large``, ``unreadable``, ``not_utf8`` or ``bad_header``.
        message: Human-facing summary.
    """

    status: Literal["ok", "nothing_stored", "rejected", "database_not_initialized", "error"]
    rows_read: int = 0
    cards_stored: int = 0
    copies_stored: int = 0
    rows_skipped: int = 0
    skipped: list[SkippedRow] = Field(default_factory=list)
    skipped_limit: int = MAX_LISTED_SKIPS
    skipped_unlisted: int = 0
    imported_at: datetime | None = None
    rejected_check: RejectedCheck | None = None
    message: str


@dataclass(frozen=True, slots=True)
class _Rejection:
    """A file check that failed, kept apart from file text so no text can pass for one."""

    check: RejectedCheck


@dataclass(frozen=True, slots=True)
class _Row:
    """One non-empty data record: its number and its raw ``Name`` and ``Count`` cells."""

    number: int
    name: str
    count: str


def _rejected(check: RejectedCheck) -> CollectionImportResult:
    """The ``rejected`` answer for ``check``: fixed copy, no file content."""
    return CollectionImportResult(
        status="rejected",
        rejected_check=check,
        message=f"{_REJECTION_MESSAGES[check]} Nothing was stored. {_STORE_UNCHANGED}",
    )


def _read_text(path: str) -> str | _Rejection:
    """Read the file at ``path`` as UTF-8 text, or name the check it failed."""
    path = path.strip()
    if not path:
        return _Rejection("missing")
    try:
        file_path = Path(path).expanduser()
        if not file_path.exists():
            return _Rejection("missing")
        # A directory, FIFO or device (``/dev/stdin`` is the stdio JSON-RPC pipe) would fail or
        # block in ``read``; only a regular file is read.
        if not file_path.is_file():
            return _Rejection("unreadable")
        if file_path.stat().st_size > MAX_FILE_BYTES:
            return _Rejection("too_large")
        with file_path.open("rb") as handle:
            # One byte past the cap: a file that grew after the size check still fails it.
            raw = handle.read(MAX_FILE_BYTES + 1)
    except RuntimeError:
        # ``expanduser`` found no home folder for a ``~`` path.
        return _Rejection("missing")
    except (OSError, ValueError):
        return _Rejection("unreadable")
    if len(raw) > MAX_FILE_BYTES:
        return _Rejection("too_large")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return _Rejection("not_utf8")


def _header_columns(header: Sequence[str]) -> tuple[int, int] | None:
    """The ``Count`` and ``Name`` column positions, or ``None`` unless each appears exactly once."""
    cells = [cell.strip().casefold() for cell in header]
    if cells.count(_COUNT_HEADER) != 1 or cells.count(_NAME_HEADER) != 1:
        return None
    return cells.index(_COUNT_HEADER), cells.index(_NAME_HEADER)


def _cell(record: Sequence[str], index: int) -> str:
    """The record's cell at ``index``, or ``""`` for a short record."""
    return record[index] if index < len(record) else ""


def _parse(text: str) -> list[_Row] | _Rejection:
    """Parse the CSV text into its data rows, or name the check it failed."""
    try:
        # Numbered among all records, blank ones included, so a blank line shifts no row number.
        # Strict, so an unclosed quote is rejected instead of swallowing every row after it.
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        records = [
            (number, record)
            for number, record in enumerate(reader, start=1)
            if any(cell.strip() for cell in record)
        ]
    except csv.Error:
        return _Rejection("unreadable")
    if not records:
        return _Rejection("bad_header")
    columns = _header_columns(records[0][1])
    if columns is None:
        return _Rejection("bad_header")
    count_at, name_at = columns
    return [
        _Row(number=number, name=_cell(record, name_at), count=_cell(record, count_at))
        for number, record in records[1:]
    ]


def _load(path: str) -> list[_Row] | _Rejection:
    """Read and parse the file (blocking; run off the event loop)."""
    text = _read_text(path)
    if isinstance(text, _Rejection):
        return text
    return _parse(text)


def _parse_count(text: str) -> int | None:
    """The count as an int of at least 1 that SQLite can store, or ``None``."""
    digits = text.strip()
    if _COUNT_RE.fullmatch(digits) is None:
        return None
    # Leading zeros go before both the length check and ``int``: ``int`` counts them toward
    # Python's 4,300-digit limit for converting a string, and raises past it.
    digits = digits.lstrip("0") or "0"
    if len(digits) > _MAX_COUNT_DIGITS:
        return None
    count = int(digits)
    if count < 1 or count > _MAX_STORED_INT:
        return None
    return count


async def import_collection(session: AsyncSession, path: str) -> CollectionImportResult:
    """Replace the stored collection of owned cards with the cards in the CSV file at ``path``.

    See the module docstring for the checks, the skip rules and the replace rule.

    Args:
        session: Async database session.
        path: Path to the CSV file on this machine.

    Returns:
        A :class:`CollectionImportResult`.
    """
    if not await is_database_initialized(session):
        return CollectionImportResult(
            status="database_not_initialized", message=DATABASE_NOT_INITIALIZED_MESSAGE
        )

    loaded = await asyncio.to_thread(_load, path)
    if isinstance(loaded, _Rejection):
        return _rejected(loaded.check)
    rows = loaded

    card_repo = CardRepository(session)
    resolved: dict[str, NameResolution[Card]] = {}
    counts: dict[str, int] = {}
    copies = 0
    skips: list[tuple[_Row, SkipReason]] = []

    for row in rows:
        name = row.name.strip()
        if not name:
            skips.append((row, "blank_name"))
            continue
        count = _parse_count(row.count)
        if count is None:
            skips.append((row, "bad_count"))
            continue
        resolution = resolved.get(name)
        if resolution is None:
            resolution = await card_repo.resolve_name(name)
            resolved[name] = resolution
        if resolution.card is None:
            skips.append((row, "several_cards" if resolution.matches else "unknown_card"))
            continue
        if copies + count > _MAX_STORED_INT:
            skips.append((row, "bad_count"))
            continue
        oracle_id = resolution.card.oracle_id
        counts[oracle_id] = counts.get(oracle_id, 0) + count
        copies += count

    listed = [
        SkippedRow(row=row.number, name=row.name.strip()[:MAX_LISTED_NAME], reason=reason)
        for row, reason in skips[:MAX_LISTED_SKIPS]
    ]

    def answer(
        status: Literal["ok", "nothing_stored", "error"],
        message: str,
        cards: int = 0,
        stored_copies: int = 0,
        imported_at: datetime | None = None,
    ) -> CollectionImportResult:
        return CollectionImportResult(
            status=status,
            rows_read=len(rows),
            cards_stored=cards,
            copies_stored=stored_copies,
            rows_skipped=len(skips),
            skipped=listed,
            skipped_unlisted=len(skips) - len(listed),
            imported_at=imported_at,
            message=message,
        )

    if not rows:
        return answer(
            "nothing_stored",
            f"The file has a header but no rows below it. Nothing was stored. {_STORE_UNCHANGED}",
        )
    if not counts:
        return answer(
            "nothing_stored",
            f"Every one of the file's {len(rows)} row(s) was skipped (see `skipped`). "
            f"Nothing was stored. {_STORE_UNCHANGED}",
        )

    try:
        state = await CollectionRepository(session).replace_collection(counts, datetime.now(UTC))
    except PROGRAMMING_ERRORS:
        raise
    except DatabaseError as exc:
        # The repository rolled back: the old collection, if any, is as it was.
        logger.exception("import_collection failed to store %d card(s)", len(counts))
        return answer(
            "error",
            f"{infrastructure_error_message(exc)} Nothing was stored. {_STORE_UNCHANGED}",
        )

    skipped_note = (
        f" {len(skips)} row(s) were skipped (see `skipped`, which lists up to {MAX_LISTED_SKIPS})."
        if skips
        else ""
    )
    return answer(
        "ok",
        f"Imported {state.cards} card(s), {state.copies} copies in all, from {len(rows)} "
        f"row(s); they replace the stored collection.{skipped_note}",
        cards=state.cards,
        stored_copies=state.copies,
        imported_at=state.imported_at,
    )
