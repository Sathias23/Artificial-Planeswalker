"""One never-raising call from "where is the log" to the result an agent reads."""

import logging
import time
from pathlib import Path

from src.arena.card_database import ArenaCardDatabase
from src.arena.locate import LOG_PATH_ENV, find_card_database, find_player_log
from src.arena.log_reader import scan_log
from src.arena.models import GameStateResult
from src.arena.snapshot import DEFAULT_RECENT_EVENTS, SnapshotBuilder

logger = logging.getLogger(__name__)

_ENABLE_DETAILED_LOGS = (
    "In Arena, open Options, then Account, tick 'Detailed Logs (Plugin Support)' and restart "
    "the client."
)


def read_game_state(
    *,
    log_path: Path | None = None,
    card_database: Path | None = None,
    games_back: int = 0,
    recent_events: int = DEFAULT_RECENT_EVENTS,
    include_card_text: bool = False,
) -> GameStateResult:
    """Read one Arena game from the client's log, the latest unless an earlier one is asked for.

    Synchronous and blocking (it reads a multi-megabyte file and queries SQLite); an async caller
    runs it in a worker thread.

    Args:
        log_path: The ``Player.log`` to read; discovered when ``None``.
        card_database: The client's card database file; discovered when ``None``, using the
            install directory the log itself names.
        games_back: Which game to read, counting back from the latest: 0 (the latest), 1 (the
            one before it) and so on. A negative number reads the latest.
        recent_events: How many of the latest game events to describe.
        include_card_text: Attach rules text for every named card.

    Returns:
        A result whose ``status`` is ``ok`` (a game was found, in progress or finished),
        ``no_game``, ``game_not_in_log`` (the log holds fewer games than ``games_back`` reaches),
        ``detailed_logs_disabled``, ``log_not_found`` or ``error``. Every result from a log that
        was read carries ``games_in_log``. Never raises for a missing, unreadable or unexpected
        log.
    """
    games_back = max(0, games_back)
    path = log_path or find_player_log()
    if path is None or not path.is_file():
        return GameStateResult(
            status="log_not_found",
            message=(
                "MTG Arena's Player.log was not found. Start Arena once, or set "
                f"{LOG_PATH_ENV} to the log file."
            ),
        )

    try:
        scan = scan_log(path, games_back=games_back)
    except OSError as exc:
        logger.warning("Arena log %s could not be read: %s", path, exc)
        return GameStateResult(status="error", message=f"Arena's log could not be read: {exc}")

    if not scan.games:
        if scan.detailed_logs is False:
            return GameStateResult(
                status="detailed_logs_disabled",
                message=f"Arena is not logging game state. {_ENABLE_DETAILED_LOGS}",
                games_in_log=0,
            )
        return GameStateResult(
            status="no_game",
            message="No game has been played since Arena last started.",
            games_in_log=0,
        )
    if scan.tracker is None:
        if scan.games == 1:
            held, reach = "1 game", "only 0, the latest, is in the log"
        else:
            held = f"{scan.games} games"
            reach = f"0 is the latest and {scan.games - 1} the earliest in the log"
        return GameStateResult(
            status="game_not_in_log",
            message=(
                f"Arena's log holds {held}, so it has no game {games_back} back. games_back "
                f"counts back from the latest game: {reach}."
            ),
            games_in_log=scan.games,
        )

    cards = ArenaCardDatabase(card_database or find_card_database(scan.install_dir))
    try:
        result = SnapshotBuilder(scan.tracker, cards).build(
            recent_events=recent_events,
            include_card_text=include_card_text,
            now_ms=int(time.time() * 1000),
        )
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        # The log's format is undocumented and the snapshot reads many fields; one of an
        # unexpected shape must come back as a status, not as a failed tool call.
        logger.exception("Arena game state could not be rendered")
        return GameStateResult(
            status="error",
            message=f"The game in Arena's log could not be read ({type(exc).__name__}: {exc}).",
            games_in_log=scan.games,
        )
    finally:
        cards.close()
    result.games_in_log = scan.games
    return result
