"""Pydantic schema for the state of the operator's imported collection of owned cards."""

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, field_validator


class CollectionState(BaseModel):
    """When the stored collection was imported, and how many cards and copies it holds.

    Attributes:
        imported_at: The import time, aware UTC. SQLite stores it naive; a naive value read back
            is UTC and is given the UTC offset.
        cards: How many distinct cards (Oracle ids) the collection holds.
        copies: The sum of their owned counts.
    """

    model_config = ConfigDict(frozen=True, from_attributes=True)

    imported_at: datetime
    cards: int
    copies: int

    @field_validator("imported_at")
    @classmethod
    def _aware_utc(cls, value: datetime) -> datetime:
        """Treat a naive time as UTC and convert an aware one to UTC."""
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)
