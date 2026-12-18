"""Scan ``Player.log`` and feed its game messages to a :class:`~src.arena.tracker.GameHistory`.

The whole file is read on every call rather than tailed. The log restarts with the client, a game's
state only exists as the sum of its diffs, and a scan costs well under a second, so there is no
offset to keep and nothing to go stale between calls.

Only two kinds of line are parsed: the engine-to-client game events and the match-room
announcements, each one a single JSON document on its own line. The one other game line read is
the client's note that it summarized a batch of game events instead of logging them, which is
counted. Everything else (the client's own outgoing messages, which are pretty-printed across many
lines, and the rest of the Unity log) is skipped by a substring test before any JSON work is done.
"""

import json
import logging
from dataclasses import dataclass
from pathlib import Path

from src.arena.tracker import GameHistory, GameTracker

logger = logging.getLogger(__name__)

_GRE_KEY = '"greToClientEvent"'
_ROOM_KEY = '"matchGameRoomStateChangedEvent"'
# What the client logs in place of a batch of game messages when a state in it is over its
# 50-object or 50-annotation limit; the lines after it give only each message's type and counts.
_SUMMARIZED = "[Message summarized"
_DETAILED_LOGS = "DETAILED LOGS:"
_MONO_PATH = "Mono path[0] = '"
_MANAGED_SUFFIX = "/MTGA_Data/Managed"


@dataclass
class LogScan:
    """What one pass over the log found.

    Attributes:
        tracker: The state of the game asked for, or ``None`` when the log does not hold it.
        games: How many games the log holds, each with at least one state.
        detailed_logs: Whether the client reports detailed logging as on, or ``None`` when the log
            does not say.
        install_dir: The client's install directory as the log's first line names it.
    """

    tracker: GameTracker | None = None
    games: int = 0
    detailed_logs: bool | None = None
    install_dir: Path | None = None


def scan_log(path: Path, *, games_back: int = 0) -> LogScan:
    """Read the log and return the state of one game in it, and how many games it holds.

    Args:
        path: The ``Player.log`` to read. The client holds it open for writing; a final line caught
            half-written fails to parse and is skipped, to be picked up by the next call.
        games_back: Which game to return, counting back from the latest (0).

    Returns:
        The scan.

    Raises:
        OSError: The file cannot be opened or read.
    """
    games_back = max(0, games_back)
    scan = LogScan()
    history = GameHistory(keep=games_back + 1)
    with path.open(encoding="utf-8", errors="replace") as log:
        for line in log:
            is_game = _GRE_KEY in line
            if is_game or _ROOM_KEY in line:
                start = line.find("{")
                if start < 0:
                    continue
                try:
                    document = json.loads(line[start:])
                except json.JSONDecodeError:
                    continue
                if not isinstance(document, dict):
                    continue
                try:
                    if is_game:
                        history.feed_gre(document)
                    else:
                        history.feed_room(document)
                except (AttributeError, KeyError, TypeError, ValueError) as exc:
                    # The tracker checks the shapes it knows can vary; this is for the one it
                    # does not. Every call replays the whole log, so an event that cannot be
                    # applied must cost that event, never every message after it.
                    logger.warning("Skipped an Arena log event of an unexpected shape: %r", exc)
            elif line.startswith(_SUMMARIZED):
                history.note_summarized()
            elif _DETAILED_LOGS in line:
                scan.detailed_logs = "ENABLED" in line
            elif scan.install_dir is None and line.startswith(_MONO_PATH):
                managed = line[len(_MONO_PATH) :].strip().rstrip("'")
                if managed.endswith(_MANAGED_SUFFIX):
                    scan.install_dir = Path(managed[: -len(_MANAGED_SUFFIX)])
    scan.games = history.count
    scan.tracker = history.game(games_back)
    return scan
