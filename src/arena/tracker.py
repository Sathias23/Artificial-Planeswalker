"""Replay the Arena client's game-state messages into the current raw state of one game.

The game engine sends one full state when a game starts (and again after an undo or a reconnect)
and diffs from then on, some of them held back and logged late as queued messages. A diff carries
only the zones, objects and players that changed, plus the ids of objects and annotations that
ceased to exist, so the current state exists nowhere in the log and has to be accumulated.
:class:`GameTracker` does that and nothing else: it holds the engine's own dictionaries, unnamed
and uninterpreted, and :mod:`src.arena.snapshot` reads them.

The one thing it interprets is the transient annotations on each message (a spell cast, damage
dealt), because the objects they refer to can be gone by the next message. Those become
:class:`GameEvent` records, kept as ids so that naming stays the snapshot's job, and tagged with
the state they came from so that an undo can take back the events of the states it rolls back.
Each annotation is recorded once: an undo resends the annotations of the state it restores, under
the ids they already had.

A log holds every game played since the client started, so :class:`GameHistory` replays it into
one tracker per game, starting a new one at each game's connect message. Nothing carries from one
game to the next but the match room, which is announced before the game it belongs to connects.
No captured log holds a mid-game reconnect yet; if one sends a connect message, the game is split
in two there.

The log format is undocumented, so every container is checked before it is walked: a field that
is ``null`` or the wrong type where a list or an object was expected is treated as absent.
"""

import logging
import sys
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

_FULL_STATE = "GameStateType_Full"
_CONNECT = "GREMessageType_ConnectResp"
# A queued state is one the engine held back and the client logged late; its body is an ordinary
# state's, and its id is never sent again, so skipping it loses what it carries for good.
_GAME_STATES = {"GREMessageType_GameStateMessage", "GREMessageType_QueuedGameStateMessage"}
_UNDO = "GameStateUpdate_Undo"
_STACK = "ZoneType_Stack"


@dataclass(frozen=True)
class GameEvent:
    """One thing that happened, recorded as ids at the moment the log reported it.

    Attributes:
        turn: The turn number the event happened in, when known.
        kind: ``turn``, ``zone``, ``damage``, ``life``, ``counter``, ``token`` or ``ability``.
        seat: The player the event belongs to (who cast, drew or lost life), when known.
        grp_id: The card or token involved, when its identity is visible to this player.
        category: The engine's own zone-transfer category (``CastSpell``, ``Draw``, ``Destroy``).
        source_zone: The zone type a card left (``ZoneType_Hand``).
        destination_zone: The zone type a card arrived in.
        amount: Damage dealt, life changed (signed) or counters changed (signed).
        target_seat: The player damaged.
        target_grp_id: The permanent damaged.
        ability_id: The ability that triggered or was activated.
        counter_type: The engine's counter-kind number.
        game_state_id: The game state whose message reported it.
    """

    turn: int | None
    kind: str
    seat: int | None = None
    grp_id: int | None = None
    category: str | None = None
    source_zone: str | None = None
    destination_zone: str | None = None
    amount: int | None = None
    target_seat: int | None = None
    target_grp_id: int | None = None
    ability_id: int | None = None
    counter_type: int | None = None
    game_state_id: int | None = None


@dataclass(frozen=True)
class PendingRequest:
    """A decision the engine is waiting on this player for."""

    message_type: str
    game_state_id: int
    message: dict[str, Any]


def _dicts(value: Any) -> Iterator[dict[str, Any]]:
    """Yield the objects in ``value`` if it is a list, and nothing otherwise."""
    if isinstance(value, list):
        for item in value:
            if isinstance(item, dict):
                yield item


def _ints(value: Any) -> list[int]:
    """Return the integers in ``value`` if it is a list, and nothing otherwise."""
    return [item for item in value if isinstance(item, int)] if isinstance(value, list) else []


def _int(value: Any) -> int:
    return value if isinstance(value, int) else 0


def annotation_details(annotation: dict[str, Any]) -> dict[str, Any]:
    """Flatten an annotation's key/value detail list to ``{key: first value}``."""
    details: dict[str, Any] = {}
    for detail in _dicts(annotation.get("details")):
        values = (
            detail.get("valueInt32")
            or detail.get("valueString")
            or detail.get("valueUint32")
            or detail.get("valueInt64")
        )
        if isinstance(values, list) and values:
            details[str(detail.get("key", ""))] = values[0]
    return details


def _room(document: dict[str, Any]) -> dict[str, Any] | None:
    """Return the room a match-room announcement describes, or ``None`` when it has none."""
    event = document.get("matchGameRoomStateChangedEvent")
    room = event.get("gameRoomInfo") if isinstance(event, dict) else None
    return room if isinstance(room, dict) else None


def _room_match_id(room: dict[str, Any]) -> str | None:
    """Return the match a room names, from its config or else its final result."""
    for part in (room.get("gameRoomConfig"), room.get("finalMatchResult")):
        match_id = part.get("matchId") if isinstance(part, dict) else None
        if isinstance(match_id, str) and match_id:
            return match_id
    return None


def _starts_turn(annotation: dict[str, Any]) -> bool:
    types = annotation.get("type")
    return isinstance(types, list) and "AnnotationType_NewTurnStarted" in types


def _renames(annotations: list[dict[str, Any]]) -> dict[int, int]:
    """Map each id the engine gave an object in one message to the id it had before.

    A card changes id when it changes zone, and the new object is not always one this player is
    shown (a sacrificed token, a card returned to the opponent's hand) while the old one was.
    """
    renames: dict[int, int] = {}
    for annotation in annotations:
        types = annotation.get("type")
        if isinstance(types, list) and "AnnotationType_ObjectIdChanged" in types:
            details = annotation_details(annotation)
            original, new = details.get("orig_id"), details.get("new_id")
            if isinstance(original, int) and isinstance(new, int):
                renames[new] = original
    return renames


class GameTracker:
    """The accumulated state of one game, fed that game's messages in log order.

    ``events`` is every event of the game, oldest first. It is not capped: a game runs to a few
    hundred events, and how many of them an agent is shown is the snapshot's decision.

    ``summarized`` counts the batches of the game the client logged as a summary instead of their
    messages. ``room`` is the latest match-room announcement the game has seen: while the game is
    the latest, that can be the next match's, announced before the next game connects, so once a
    later game starts it is pinned back to the last room that named this game's own match.
    """

    def __init__(self, room: dict[str, Any] | None = None) -> None:
        """Start a game, given the latest match room announced before it connected."""
        self.room: dict[str, Any] = {}
        self.last_timestamp_ms: int | None = None
        self.seat: int | None = None
        self.game_info: dict[str, Any] = {}
        self.turn_info: dict[str, Any] = {}
        self.players: dict[int, dict[str, Any]] = {}
        self.pending: PendingRequest | None = None
        self.game_state_id: int | None = None
        self.summarized = 0
        # Set once a later game has connected: this game has ended, whether or not its end was
        # logged.
        self.superseded = False
        self.events: list[GameEvent] = []
        # Each annotation read for events, by id, with the game state it was read in, so that
        # one sent again is not recorded twice.
        self._recorded: dict[int, int] = {}
        # The latest room naming each match, for pinning the room to this game's own match.
        self._rooms_by_match: dict[str, dict[str, Any]] = {}
        self._reset_board()
        if room is not None:
            self._take_room(room)

    def _reset_board(self) -> None:
        """Forget what a full state message replaces."""
        self.zones: dict[int, dict[str, Any]] = {}
        self.objects: dict[int, dict[str, Any]] = {}
        self.annotations: dict[int, dict[str, Any]] = {}

    @property
    def has_game(self) -> bool:
        """Whether any game state has been seen."""
        return self.game_state_id is not None

    @property
    def match_id(self) -> str | None:
        """The match this game belongs to, once a state has named it."""
        match_id = self.game_info.get("matchID")
        return match_id if isinstance(match_id, str) and match_id else None

    def feed_room(self, document: dict[str, Any]) -> None:
        """Record a match-room announcement (players, event name, final result)."""
        room = _room(document)
        if room is not None:
            self._take_room(room)

    def _take_room(self, room: dict[str, Any]) -> None:
        self.room = room
        match_id = _room_match_id(room)
        if match_id is not None:
            self._rooms_by_match[match_id] = room

    def pin_room(self) -> None:
        """Keep only the last room that named this game's match, now that a later game started.

        The next match's room is announced before its game connects, so the latest room this game
        saw can be another match's. With no room naming its match, it keeps none.
        """
        match_id = self.match_id
        self.room = self._rooms_by_match.get(match_id, {}) if match_id is not None else {}

    def note_summarized(self) -> None:
        """Record that the client logged one batch of this game's messages as a summary.

        The client does this instead of logging the batch's JSON when a state in it is too large,
        so whatever the batch held (the board's changes, its events, the end of the game) is not
        in the log at all.
        """
        self.summarized += 1

    def apply(self, message: dict[str, Any]) -> None:
        """Apply one engine-to-client message of this game."""
        message_type = str(message.get("type", ""))
        seats = _ints(message.get("systemSeatIds"))

        if message_type == _CONNECT:
            if seats:
                self.seat = seats[0]
            return

        if message_type in _GAME_STATES:
            state = message.get("gameStateMessage")
            if isinstance(state, dict):
                if self.seat is None and seats:
                    # A log that starts mid-game has no connect message; every game-state message
                    # in this player's log is addressed to this player's seat.
                    self.seat = seats[0]
                self._apply_game_state(state)
            return

        if message_type.endswith("Req") and (self.seat is None or self.seat in seats):
            self.pending = PendingRequest(
                message_type=message_type,
                game_state_id=_int(message.get("gameStateId")),
                message=message,
            )

    def _apply_game_state(self, state: dict[str, Any]) -> None:
        game_state_id = _int(state.get("gameStateId"))
        if state.get("type") == _FULL_STATE:
            self._reset_board()
            self.players = {}
            self.pending = None
            rolled_back_to = state.get("prevGameStateId")
            if state.get("update") == _UNDO and isinstance(rolled_back_to, int):
                # An undo resends the board as it stood at prevGameStateId, skipping the states
                # in between, so what happened in those states did not happen.
                self.events[:] = [
                    event
                    for event in self.events
                    if event.game_state_id is None or event.game_state_id <= rolled_back_to
                ]
                # Forget the rolled-back annotations too, in case the engine reuses their ids.
                self._recorded = {
                    annotation_id: recorded_in
                    for annotation_id, recorded_in in self._recorded.items()
                    if recorded_in <= rolled_back_to
                }
        elif self.pending is not None and game_state_id > self.pending.game_state_id:
            # The engine only moves on once the decision has been answered.
            self.pending = None
        self.game_state_id = game_state_id

        if isinstance(state.get("gameInfo"), dict):
            self.game_info.update(state["gameInfo"])
        ending_turn = self.turn_info.get("turnNumber")
        turn_info = state.get("turnInfo")
        if isinstance(turn_info, dict):
            if "phase" in turn_info:
                # A complete turn description: a field it omits (no step in a main phase, nobody
                # to decide) is genuinely absent, so merging would keep a stale one.
                self.turn_info = dict(turn_info)
            else:
                # A partial update, e.g. only who decides next.
                self.turn_info.update(turn_info)
        for player in _dicts(state.get("players")):
            seat = player.get("systemSeatNumber")
            if isinstance(seat, int):
                # A diff sends the whole player, so replace: a merged dict would keep a mana pool
                # that has since emptied.
                self.players[seat] = player
        for zone in _dicts(state.get("zones")):
            if isinstance(zone.get("zoneId"), int):
                self.zones[zone["zoneId"]] = zone
        for game_object in _dicts(state.get("gameObjects")):
            if isinstance(game_object.get("instanceId"), int):
                self.objects[game_object["instanceId"]] = game_object
        for annotation in _dicts(state.get("persistentAnnotations")):
            if isinstance(annotation.get("id"), int):
                self.annotations[annotation["id"]] = annotation
        for annotation_id in _ints(state.get("diffDeletedPersistentAnnotationIds")):
            self.annotations.pop(annotation_id, None)

        # Events are read before deletions are applied: an annotation may name an object this
        # same message removes.
        annotations = list(_dicts(state.get("annotations")))
        new_turn = self.turn_info.get("turnNumber")
        # A message that starts a turn also carries the end of the last one (a cleanup discard),
        # listed before the turn start, and its turnInfo already holds the new number.
        turn = (
            ending_turn
            if ending_turn is not None and any(map(_starts_turn, annotations))
            else new_turn
        )
        renames = _renames(annotations)
        for annotation in annotations:
            if _starts_turn(annotation):
                turn = new_turn
            event_source = annotation.get("id")
            if isinstance(event_source, int):
                if event_source in self._recorded:
                    # An undo's full state resends the restored state's annotations, ids and
                    # all; their events are already recorded.
                    continue
                self._recorded[event_source] = game_state_id
            self._record_events(annotation, turn, renames)
        for instance_id in _ints(state.get("diffDeletedInstanceIds")):
            self.objects.pop(instance_id, None)

    # -- events -------------------------------------------------------------------------------

    def _zone(self, zone_id: Any) -> dict[str, Any]:
        zone = self.zones.get(zone_id) if isinstance(zone_id, int) else None
        return zone or {}

    def _grp_id(self, instance_id: Any) -> int | None:
        game_object = self.objects.get(instance_id) if isinstance(instance_id, int) else None
        grp_id = game_object.get("grpId") if game_object else None
        return grp_id if isinstance(grp_id, int) and grp_id > 0 else None

    def _event(self, turn: int | None, kind: str, **fields: Any) -> None:
        """Record an event of ``turn`` in the current game state."""
        self.events.append(
            GameEvent(turn=turn, kind=kind, game_state_id=self.game_state_id, **fields)
        )

    def _record_events(
        self, annotation: dict[str, Any], turn: int | None, renames: dict[int, int]
    ) -> None:
        """Record the events one annotation reports, as happening in ``turn``.

        ``renames`` maps an id this message gave an object to the id it had before.
        """
        types = annotation.get("type")
        if not isinstance(types, list):
            return
        details = annotation_details(annotation)
        affector = annotation.get("affectorId")
        affected = _ints(annotation.get("affectedIds"))

        if "AnnotationType_NewTurnStarted" in types:
            self._event(turn, "turn", seat=self.turn_info.get("activePlayer"))

        if "AnnotationType_ZoneTransfer" in types:
            source = self._zone(details.get("zone_src"))
            destination = self._zone(details.get("zone_dest"))
            leaves_stack = source.get("type") == _STACK
            for instance_id in affected:
                named_by = instance_id
                original = renames.get(instance_id)
                if (
                    original is not None
                    and self._grp_id(original)
                    and (leaves_stack or self._grp_id(instance_id) is None)
                ):
                    # A card leaving the stack (resolved, countered, exiled) is named as the
                    # spell it was: an adventure lands in exile under the creature's own number,
                    # not the half's. Otherwise, the card moved under a new id this player is not
                    # shown (a sacrificed token, a card returned to a hidden hand); the id it
                    # left has its name.
                    named_by = original
                game_object = self.objects.get(named_by, {})
                seat = (
                    game_object.get("controllerSeatId")
                    or destination.get("ownerSeatId")
                    or source.get("ownerSeatId")
                )
                self._event(
                    turn,
                    "zone",
                    seat=seat,
                    grp_id=self._grp_id(named_by),
                    category=str(details.get("category") or "") or None,
                    source_zone=source.get("type"),
                    destination_zone=destination.get("type"),
                )

        if "AnnotationType_DamageDealt" in types:
            for target in affected:
                is_player = target in self.players
                self._event(
                    turn,
                    "damage",
                    grp_id=self._grp_id(affector),
                    amount=details.get("damage"),
                    target_seat=target if is_player else None,
                    target_grp_id=None if is_player else self._grp_id(target),
                )

        if "AnnotationType_ModifiedLife" in types:
            for target in affected:
                self._event(turn, "life", seat=target, amount=details.get("life"))

        for counter_type, sign in (
            ("AnnotationType_CounterAdded", 1),
            ("AnnotationType_CounterRemoved", -1),
        ):
            if counter_type in types:
                amount = details.get("transaction_amount")
                for target in affected:
                    self._event(
                        turn,
                        "counter",
                        grp_id=self._grp_id(target),
                        target_seat=target if target in self.players else None,
                        amount=sign * amount if isinstance(amount, int) else None,
                        counter_type=details.get("counter_type"),
                    )

        if "AnnotationType_TokenCreated" in types:
            for instance_id in affected:
                token = self.objects.get(instance_id, {})
                self._event(
                    turn,
                    "token",
                    seat=token.get("controllerSeatId"),
                    grp_id=self._grp_id(instance_id),
                )

        if "AnnotationType_AbilityInstanceCreated" in types:
            for instance_id in affected:
                ability = self.objects.get(instance_id)
                if not ability:
                    # A mana ability never becomes an object, and tapping a land is not news.
                    continue
                self._event(
                    turn,
                    "ability",
                    seat=ability.get("controllerSeatId"),
                    grp_id=self._grp_id(affector) or ability.get("objectSourceGrpId"),
                    ability_id=ability.get("grpId"),
                )


class GameHistory:
    """Every game in a stream of log messages, one :class:`GameTracker` each.

    Feed it every logged event in log order. A game starts at the connect message that opens it
    (a log that opens mid-game, with no connect, counts its first game too), and only a game that
    has sent at least one state counts: between a connect and its first state, the latest game is
    still the one before.

    Args:
        keep: How many of the latest games to keep for reading; every game is counted.
    """

    def __init__(self, keep: int = 1) -> None:
        self._current = GameTracker()
        # The latest superseded games that had a state, oldest first. deque refuses a maxlen
        # past sys.maxsize, and no log holds that many games, so a larger keep is capped.
        self._earlier: deque[GameTracker] = deque(maxlen=min(max(1, keep), sys.maxsize))
        self._superseded = 0

    @property
    def count(self) -> int:
        """How many games, each with at least one state, the log has held so far."""
        return self._superseded + (1 if self._current.has_game else 0)

    def game(self, games_back: int = 0) -> GameTracker | None:
        """Return the game ``games_back`` before the latest (0 is the latest), or ``None``.

        ``None`` means the log holds no such game, provided ``games_back`` is below ``keep``.
        """
        games = [*self._earlier, self._current] if self._current.has_game else [*self._earlier]
        if not 0 <= games_back < len(games):
            return None
        return games[-1 - games_back]

    def feed_gre(self, document: dict[str, Any]) -> None:
        """Apply one logged engine-to-client event (a batch of messages).

        A batch can hold the end of one game and the start of the next (a connect, a die roll,
        the first state), so it is split at the connect message. Its timestamp goes to each game
        a message of it reaches; a batch with no messages stamps the latest game.
        """
        timestamp = document.get("timestamp")
        stamp = int(timestamp) if isinstance(timestamp, str) and timestamp.isdigit() else None
        event = document.get("greToClientEvent")
        messages = list(_dicts(event.get("greToClientMessages"))) if isinstance(event, dict) else []
        if not messages and stamp is not None:
            self._current.last_timestamp_ms = stamp
        for message in messages:
            if message.get("type") == _CONNECT:
                self._start_game()
            if stamp is not None:
                self._current.last_timestamp_ms = stamp
            try:
                self._current.apply(message)
            except (AttributeError, KeyError, TypeError, ValueError) as exc:
                # Caught per message, not per batch: a bad message ahead of a connect in the same
                # batch must not stop the split, or two games would read as one.
                logger.warning("Skipped an Arena game message of an unexpected shape: %r", exc)

    def feed_room(self, document: dict[str, Any]) -> None:
        """Record a match-room announcement for the latest game and each earlier game it names.

        A best-of-three's room completes, with every game's result, after its last game, so an
        earlier game of that match still needs it.
        """
        self._current.feed_room(document)
        room = _room(document)
        match_id = _room_match_id(room) if room is not None else None
        if match_id is None:
            return
        for game in self._earlier:
            if game.match_id == match_id:
                game.feed_room(document)

    def note_summarized(self) -> None:
        """Record that the client logged one batch of the latest game as a summary."""
        self._current.note_summarized()

    def _start_game(self) -> None:
        """Start a new game at a connect message, inheriting the latest room.

        Every connect starts a game. A mid-game reconnect that sent one would split its game in
        two here; no captured log holds one yet, so that is unhandled.
        """
        previous = self._current
        self._current = GameTracker(room=previous.room)
        if previous.has_game:
            previous.superseded = True
            previous.pin_room()
            self._earlier.append(previous)
            self._superseded += 1
