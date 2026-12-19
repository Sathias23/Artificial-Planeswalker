"""FastMCP server builder for the Arena game-state server.

One read-only tool over :mod:`src.arena`. The reading is synchronous file and SQLite work, so the
tool runs it in ``asyncio.to_thread`` and the card database connection is opened, used and closed
on that worker thread.
"""

import asyncio
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from src.arena.models import GameStateResult
from src.arena.reader import read_game_state as _read_game_state
from src.arena.snapshot import DEFAULT_RECENT_EVENTS


def build_server(log_path: Path | None = None, card_database: Path | None = None) -> FastMCP:
    """Build the FastMCP server with its tool registered.

    Args:
        log_path: The ``Player.log`` to read. ``None`` (production) discovers it on every call.
        card_database: The Arena client's card database file. ``None`` (production) discovers it
            on every call. Both are test seams.

    Returns:
        A configured ``FastMCP`` instance.
    """
    mcp = FastMCP("arena-game-state")

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    async def read_game_state(
        recent_events: int = DEFAULT_RECENT_EVENTS,
        include_card_text: bool = False,
        games_back: int = 0,
    ) -> GameStateResult:
        """Read an MTG Arena game, the latest by default, straight from the client's log: no
        screenshot needed.

        Use this whenever the user wants to review or understand a game they just played or are
        playing in MTG Arena ("what just happened?", "why did I lose that?", "how did that
        trigger work?", "what's on the board?"). It is for learning, game review and feeding
        real games back into deckbuilding, not for live play-by-play coaching. It returns
        what the user can see on screen, as exact card names: both life totals, the turn and
        phase, the user's hand, both battlefields (tapped, attacking and blocking state, current
        power/toughness, counters, attachments), graveyards, exile, the command zone, the stack
        with targets, and the plays the game is currently offering the user. Hidden information
        stays hidden: the opponent's hand and both libraries are counts only.

        ``recent_events`` lists combat as well as damage, for both players: each attack with what
        it attacked ("you", "opponent", or a planeswalker or battle by name), each block with the
        attacker it blocked, and for the user's own declarations the creatures Arena offered and
        what became of them: "stayed home (you): ..." for offered attackers that did not attack,
        "no creature attacked (you); could attack: ...", "could block (you): ..." after a block
        (every creature offered, the blockers included), and "no creature blocked (you); could
        block: ...". Creatures in these lists are separated with "; ", since a card name may
        hold a comma. The opponent's face-down creature reads as "a face-down creature".

        A permanent is listed on the battlefield of the player who controls it. One controlled
        by a player other than its owner (stolen, or put onto the battlefield under the other
        player) also carries ``owner`` ("you" or "opponent"), which is absent when its
        controller owns it. ``recent_events`` records each change of control of a permanent on
        the battlefield: "you gained control of Serra Angel", or "opponent regained control of
        Serra Angel" when it goes back to its owner. A card that enters the battlefield under a
        player other than its owner has its line end "under your control" or "under opponent's
        control".

        By default it reads the latest game in Arena's log, so call it again for a fresh state
        each time the user asks; nothing is remembered between calls. A finished game is still
        returned (``in_progress`` false, ``result`` set) so it can be reviewed. The log holds every
        game since Arena last started, and ``games_in_log`` says how many: to review an earlier one,
        such as the game before the one just played, set ``games_back``. Read-only: it cannot
        act in the game.

        Identical cards are merged into one entry with a ``count``, and fields with nothing to
        report are left out, so an absent ``flags`` means untapped and not in combat. Where two
        cards share a name but are not interchangeable (one on each side, one tapped, only one
        of them targeted), anything that points at one of them (a target, ``attached_to``,
        ``blocking``, an option) says which as ``Name #N``, and that card's own entry carries
        ``ref: N``. Card names
        match this plugin's card tools, so pass one (without the ``#N``) to
        ``lookup_card_by_name`` for full details, or set ``include_card_text`` for every card
        at once.

        Args:
            recent_events: How many of the latest game events to list in ``recent_events``,
                oldest first (0 to 500; default 50). When the result carries ``earlier_events``,
                that many older events of this game were left out: to review further back, or
                the whole game, call again asking for that many more.
            include_card_text: Also return ``card_text``, the cost, type and rules text of every
                card named in the result (basic lands excepted). Set it on the first call of a
                game or when unfamiliar cards appear; leave it off for quick follow-ups.
            games_back: Which game to read, counting back from the latest: 0 (default) is the
                latest game, 1 the one before it, up to ``games_in_log`` minus 1. One game per
                call.

        Returns:
            A result whose ``status`` is ``ok`` (``you``, ``opponent``, ``turn``, ``stack``,
            ``pending_decision``, ``recent_events`` and ``earlier_events`` describe the game),
            ``no_game`` (Arena has not played a game since it started), ``game_not_in_log``
            (``games_back`` is ``games_in_log`` or more; ``games_in_log`` says how many games
            the log holds), ``detailed_logs_disabled`` (``message`` says how the user turns
            logging on),
            ``log_not_found`` (Arena is not installed here or has never run) or ``error``.
            Every result read from the log carries ``games_in_log``, the number of games in it.
            ``seconds_since_last_update`` is the age of the game's newest message (for an earlier
            game, how long ago its last message was logged); ``warnings``
            lists anything that degraded the result. Two of them mark a gap in the log itself:
            Arena summarized some of the game's messages instead of logging them (their events
            are missing and the board may be out of date), and Arena never logged the final
            state (the result is from the match summary; the board is the last state logged).
            Tell the user what is missing and ask them about it rather than reconstructing the
            gap. Every result, whatever its status, carries ``server_version``, the plugin build
            that produced it: quote it when the user reports a review that looks wrong.
        """
        return await asyncio.to_thread(
            _read_game_state,
            log_path=log_path,
            card_database=card_database,
            recent_events=recent_events,
            include_card_text=include_card_text,
            games_back=games_back,
        )

    return mcp
