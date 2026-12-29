"""Repository classes for data access operations."""

from src.data.repositories.base import BaseRepository
from src.data.repositories.card import CardRepository
from src.data.repositories.card_set import CardSetRepository
from src.data.repositories.collection import CollectionRepository
from src.data.repositories.combo_snapshot import ComboSnapshotRepository
from src.data.repositories.deck import DeckRepository

__all__ = [
    "BaseRepository",
    "CardRepository",
    "CardSetRepository",
    "CollectionRepository",
    "ComboSnapshotRepository",
    "DeckRepository",
]
