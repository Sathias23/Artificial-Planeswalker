"""Reading the live game from an Arena log, through the real reader and the real MCP tool."""

import json
import sys
import time
from pathlib import Path

import pytest

from src import __version__
from src.arena import locate
from src.arena.locate import CARD_DATABASE_ENV, LOG_PATH_ENV
from src.arena.reader import read_game_state
from src.arena.snapshot import SnapshotBuilder
from src.arena.tracker import GameTracker
from src.arena_server.server import build_server
from tests.fixtures import arena as a
from tests.unit.arena.conftest import opening_state


def _names(views) -> list[str]:
    return [view.name for view in views]


class TestTheBoard:
    def test_reports_both_life_totals_and_the_turn(self, read, opening):
        result = read(opening)

        assert result.status == "ok"
        assert result.in_progress is True
        assert (result.you.life, result.opponent.life) == (20, 18)
        assert result.turn.number == 5
        assert result.turn.phase == "main1"
        assert result.turn.step == "draw"
        assert result.turn.active_player == "you"
        assert result.turn.decision_player == "you"

    def test_your_hand_is_named_with_costs(self, read, opening):
        hand = read(opening).you.hand

        assert [(card.name, card.mana_cost) for card in hand] == [
            ("Giant Growth", "{G}"),
            ("Grizzly Bears", "{1}{G}"),
        ]

    def test_the_opponents_hand_and_both_libraries_are_counts_only(self, read, opening):
        result = read(opening)

        assert result.opponent.hand_count == 3
        assert result.opponent.hand == []
        assert (result.you.library_count, result.opponent.library_count) == (49, 50)

    def test_identical_permanents_collapse_and_lands_come_last(self, read, opening):
        battlefield = read(opening).you.battlefield

        assert _names(battlefield) == ["Grizzly Bears", "Bonesplitter", "Forest", "Forest"]
        tapped, untapped = battlefield[2], battlefield[3]
        assert (tapped.count, tapped.flags) == (2, ["tapped"])
        assert (untapped.count, untapped.flags) == (None, [])

    def test_counters_stats_and_attachments_are_read(self, read, opening):
        bear, equipment, *_ = read(opening).you.battlefield

        assert bear.power_toughness == "3/3"
        assert bear.counters == {"+1/+1": 1}
        assert equipment.attached_to == "Grizzly Bears"

    def test_the_commander_is_named_and_flagged(self, read, opening):
        you = read(opening).you

        assert you.commander == "Jadzia Dax"
        assert _names(you.command_zone) == ["Jadzia Dax"]
        assert you.command_zone[0].flags == ["commander"]

    def test_the_opponents_side_is_split_out(self, read, opening):
        opponent = read(opening).opponent

        assert [(c.name, c.power_toughness) for c in opponent.battlefield] == [
            ("Serra Angel", "4/4")
        ]
        assert _names(opponent.graveyard) == ["Giant Growth"]

    def test_a_stolen_permanent_is_listed_under_its_controller_with_its_owner(self, read, opening):
        steal = a.game_state(
            2,
            2,
            gameObjects=[
                a.card(310, a.ANGEL, a.BATTLEFIELD, 1, controllerSeatId=2, **a.stats(4, 4))
            ],
        )

        result = read([*opening, a.gre_line(steal)])

        assert "Serra Angel" in _names(result.you.battlefield)
        assert result.opponent.battlefield == []
        angel = next(c for c in result.you.battlefield if c.name == "Serra Angel")
        assert angel.owner == "opponent"
        assert angel.flags == []
        assert "controlled_by_other_player" not in json.dumps(result.model_dump())

    def test_combat_state_is_flagged(self, read, opening):
        combat = a.game_state(
            2,
            2,
            gameObjects=[
                a.card(
                    213,
                    a.BEAR,
                    a.BATTLEFIELD,
                    2,
                    isTapped=True,
                    attackState="AttackState_Attacking",
                    blockState="BlockState_Blocked",
                    damage=4,
                    **a.stats(3, 3),
                ),
                a.card(
                    310,
                    a.ANGEL,
                    a.BATTLEFIELD,
                    1,
                    blockState="BlockState_Declared",
                    blockInfo={"attackerIds": [213]},
                    **a.stats(4, 4),
                ),
            ],
        )

        result = read([*opening, a.gre_line(combat)])

        bear = result.you.battlefield[0]
        assert bear.flags == ["tapped", "attacking", "blocked"]
        assert bear.damage == 4
        angel = result.opponent.battlefield[0]
        assert angel.flags == ["blocking"]
        assert angel.blocking == ["Grizzly Bears"]

    def test_a_token_is_flagged_and_given_its_type(self, read, opening):
        token = a.card(
            240,
            a.TOKEN,
            a.BATTLEFIELD,
            2,
            type="GameObjectType_Token",
            cardTypes=["CardType_Creature"],
            subtypes=["SubType_Bear"],
            **a.stats(2, 2),
        )
        diff = a.game_state(
            2,
            2,
            zones=[a.zone(a.BATTLEFIELD, "Battlefield", [210, 211, 212, 213, 214, 310, 240])],
            gameObjects=[token],
        )

        view = next(
            c for c in read([*opening, a.gre_line(diff)]).you.battlefield if c.name == "Bear"
        )

        assert view.flags == ["token"]
        assert view.type_line == "Creature — Bear"

    def test_floating_mana_is_shown(self, read):
        state = opening_state(
            players=[
                a.player(1),
                a.player(2, manaPool=[{"color": "ManaColor_Green", "count": 2}]),
            ]
        )

        assert read([a.gre_line(a.connect(2)), a.gre_line(state)]).you.mana_pool == "{G}{G}"


class TestReplayingDiffs:
    def test_a_diff_changes_only_what_it_names(self, read, opening):
        diff = a.game_state(
            2,
            2,
            players=[a.player(1, life=15)],
            zones=[a.zone(a.HAND_2, "Hand", [201], owner=2)],
            diffDeletedInstanceIds=[202],
        )

        result = read([*opening, a.gre_line(diff)])

        assert (result.you.life, result.opponent.life) == (20, 15)
        assert _names(result.you.hand) == ["Giant Growth"]
        assert result.you.hand_count == 1
        assert len(result.you.battlefield) == 4

    def test_a_removed_annotation_takes_its_counter_with_it(self, read, opening):
        diff = a.game_state(2, 2, diffDeletedPersistentAnnotationIds=[1])

        assert read([*opening, a.gre_line(diff)]).you.battlefield[0].counters == {}

    def test_a_later_full_state_replaces_the_board(self, read, opening):
        zones = a.empty_zones()
        replacement = a.game_state(
            9,
            2,
            full=True,
            players=[a.player(1, life=7), a.player(2, life=3)],
            turnInfo=a.turn(9, active=1),
            zones=zones,
        )

        result = read([*opening, a.gre_line(replacement)])

        assert (result.you.life, result.opponent.life) == (3, 7)
        assert result.you.battlefield == []
        assert result.you.hand_count == 0

    def test_a_complete_turn_update_drops_a_step_it_no_longer_names(self, read, opening):
        diff = a.game_state(2, 2, turnInfo=a.turn(5, active=2, phase="Main1"))

        turn = read([*opening, a.gre_line(diff)]).turn

        assert turn.step is None
        assert turn.decision_player is None

    def test_a_partial_turn_update_keeps_the_rest(self, read, opening):
        diff = a.game_state(2, 2, turnInfo={"decisionPlayer": 1})

        turn = read([*opening, a.gre_line(diff)]).turn

        assert turn.number == 5
        assert turn.phase == "main1"
        assert turn.decision_player == "opponent"

    def test_a_new_game_starts_from_nothing(self, read, opening):
        second = opening_state(
            seat=1,
            gameInfo={"matchID": "match-2", "gameNumber": 1, "stage": "GameStage_Play"},
            zones=a.empty_zones(),
            gameObjects=[],
            persistentAnnotations=[],
        )

        result = read([*opening, a.gre_line(a.connect(1)), a.gre_line(second)])

        # Seat 1 this time, so the life totals swap sides and nothing of game one remains.
        assert (result.you.life, result.opponent.life) == (18, 20)
        assert result.you.battlefield == []
        assert result.you.commander is None
        assert result.recent_events == []

    def test_a_log_that_starts_mid_game_takes_the_seat_from_the_state_message(self, read):
        result = read([a.gre_line(opening_state())])

        assert result.you.life == 20
        assert _names(result.you.hand) == ["Giant Growth", "Grizzly Bears"]

    def test_a_half_written_last_line_is_skipped(self, read, opening):
        partial = a.gre_line(a.game_state(2, 2, players=[a.player(2, life=1)]))[:-40]

        assert read([*opening, partial]).you.life == 20


class TestTheStack:
    def _on_the_stack(self) -> str:
        spell = a.card(400, a.GIANT_GROWTH, a.STACK, 1)
        trigger = a.card(
            401,
            a.BEAR_TRIGGER,
            a.STACK,
            2,
            type="GameObjectType_Ability",
            objectSourceGrpId=a.BEAR,
        )
        diff = a.game_state(
            2,
            2,
            zones=[a.zone(a.STACK, "Stack", [401, 400])],
            gameObjects=[spell, trigger],
            persistentAnnotations=[a.annotation(9, ["TargetSpec"], affector=400, affected=[310])],
        )
        return a.gre_line(diff)

    def test_lists_the_top_first_with_text_cost_and_targets(self, read, opening):
        top, bottom = read([*opening, self._on_the_stack()]).stack

        assert (top.name, top.kind, top.controller) == (
            "ability of Grizzly Bears",
            "ability",
            "you",
        )
        assert top.text == "When Grizzly Bears enters, you gain 1 life."
        assert (bottom.name, bottom.kind, bottom.controller) == (
            "Giant Growth",
            "spell",
            "opponent",
        )
        assert bottom.mana_cost == "{G}"
        assert bottom.targets == ["Serra Angel"]


class TestPendingDecisions:
    def _priority(self, game_state_id: int = 1) -> dict:
        return a.request(
            "ActionsAvailableReq",
            game_state_id,
            2,
            actionsAvailableReq={
                "actions": [
                    {
                        "actionType": "ActionType_Cast",
                        "grpId": a.BEAR,
                        "instanceId": 202,
                        "manaCost": [
                            {"color": ["ManaColor_Generic"], "count": 1},
                            {"color": ["ManaColor_Green"], "count": 1},
                        ],
                    },
                    {
                        "actionType": "ActionType_Cast",
                        "grpId": a.GIANT_GROWTH,
                        "instanceId": 201,
                        "manaCost": [{"color": ["ManaColor_Green"], "count": 1}],
                        "autoTapSolution": {"autoTapActions": [{}]},
                    },
                    {
                        "actionType": "ActionType_Activate",
                        "grpId": a.EQUIPMENT,
                        "instanceId": 214,
                        "abilityGrpId": a.EQUIP_ABILITY,
                        "manaCost": [{"color": ["ManaColor_Generic"], "count": 1}],
                        "autoTapSolution": {"autoTapActions": [{}]},
                    },
                    {
                        "actionType": "ActionType_Activate_Mana",
                        "grpId": a.FOREST,
                        "instanceId": 212,
                    },
                    {"actionType": "ActionType_Pass"},
                ]
            },
        )

    def test_priority_lists_the_plays_on_offer_without_the_routine_ones(self, read, opening):
        decision = read([*opening, a.gre_line(self._priority())]).pending_decision

        assert decision.kind == "actions_available"
        assert [(x.action, x.card, x.mana_cost, x.affordable) for x in decision.actions] == [
            ("cast", "Grizzly Bears", "{1}{G}", None),
            ("cast", "Giant Growth", "{G}", True),
            ("activate", "Bonesplitter", "{1}", True),
        ]
        assert decision.actions[2].ability == "Equip {1}"

    def test_a_loyalty_activation_names_its_cost(self, read, opening):
        priority = a.request(
            "ActionsAvailableReq",
            1,
            2,
            actionsAvailableReq={
                "actions": [
                    {
                        "actionType": "ActionType_Activate",
                        "grpId": a.PLANESWALKER,
                        "instanceId": 230,
                        "abilityGrpId": a.WALKER_MINUS,
                    },
                    {"actionType": "ActionType_Pass"},
                ]
            },
        )

        decision = read([*opening, a.gre_line(priority)]).pending_decision

        assert [(x.action, x.card, x.ability) for x in decision.actions] == [
            ("activate", "Sorin Markov", "−3: Target opponent's life total becomes 10."),
        ]

    def test_a_decision_is_dropped_once_the_game_moves_on(self, read, opening):
        moved_on = a.game_state(2, 2, players=[a.player(2, life=20)])

        result = read([*opening, a.gre_line(self._priority()), a.gre_line(moved_on)])

        assert result.pending_decision is None

    def test_target_selection_names_the_source_the_prompt_and_the_options(self, read, opening):
        choose = a.request(
            "SelectTargetsReq",
            1,
            2,
            prompt={"promptId": 2},
            selectTargetsReq={
                "sourceId": 201,
                "targets": [
                    {
                        "prompt": {"promptId": 10},
                        "targets": [
                            {"targetInstanceId": 213},
                            {"targetInstanceId": 310},
                            {"targetInstanceId": 1},
                        ],
                    }
                ],
            },
        )

        decision = read([*opening, a.gre_line(choose)]).pending_decision

        assert decision.kind == "select_targets"
        assert decision.source == "Giant Growth"
        assert decision.prompt == "Choose targets."
        assert decision.options == ["Grizzly Bears", "Serra Angel", "opponent"]

    def test_attackers_are_named(self, read, opening):
        attack = a.request(
            "DeclareAttackersReq",
            1,
            2,
            declareAttackersReq={"qualifiedAttackers": [{"attackerInstanceId": 213}]},
        )

        decision = read([*opening, a.gre_line(attack)]).pending_decision

        assert (decision.kind, decision.options) == ("declare_attackers", ["Grizzly Bears"])

    def test_a_mulligan_prompt_is_worded_as_the_client_words_it(self, read, opening):
        mulligan = a.request(
            "MulliganReq",
            1,
            2,
            prompt={
                "promptId": 34,
                "parameters": [{"parameterName": "NumberOfCards", "numberValue": 6}],
            },
        )

        decision = read([*opening, a.gre_line(mulligan)]).pending_decision

        assert decision.kind == "mulligan"
        assert decision.prompt == "Would you like to mulligan to 6 card(s)?"

    def test_an_unfamiliar_request_is_still_reported_with_its_candidates(self, read, opening):
        pick = a.request("SelectNReq", 1, 2, selectNReq={"ids": [213, 310]})

        decision = read([*opening, a.gre_line(pick)]).pending_decision

        assert (decision.kind, decision.options) == ("select_n", ["Grizzly Bears", "Serra Angel"])

    def test_a_request_addressed_to_the_other_seat_is_ignored(self, read, opening):
        theirs = a.request("SelectNReq", 1, 1, selectNReq={"ids": [310]})

        assert read([*opening, a.gre_line(theirs)]).pending_decision is None


class TestRecentEvents:
    def _a_turn_of_play(self) -> str:
        opponent_draw = a.game_state(
            2,
            2,
            turnInfo=a.turn(6, active=1),
            zones=[a.zone(a.HAND_1, "Hand", [301, 302, 303, 304], owner=1)],
            annotations=[
                a.annotation(50, ["NewTurnStarted"], affector=1, affected=[1]),
                a.annotation(
                    51,
                    ["ZoneTransfer"],
                    affector=1,
                    affected=[304],
                    zone_src=a.LIBRARY_1,
                    zone_dest=a.HAND_1,
                    category="Draw",
                ),
            ],
        )
        cast_and_hit = a.game_state(
            3,
            2,
            gameObjects=[a.card(400, a.GIANT_GROWTH, a.STACK, 1)],
            annotations=[
                a.annotation(
                    52,
                    ["ZoneTransfer"],
                    affector=1,
                    affected=[400],
                    zone_src=a.HAND_1,
                    zone_dest=a.STACK,
                    category="CastSpell",
                ),
                a.annotation(53, ["DamageDealt"], affector=310, affected=[2], damage=7),
                a.annotation(54, ["ModifiedLife"], affector=310, affected=[2], life=-7),
                a.annotation(
                    55,
                    ["CounterAdded"],
                    affector=400,
                    affected=[310],
                    counter_type=1,
                    transaction_amount=2,
                ),
                a.annotation(
                    56,
                    ["ZoneTransfer"],
                    affector=1,
                    affected=[213],
                    zone_src=a.BATTLEFIELD,
                    zone_dest=a.EXILE,
                    category="Blink",
                ),
            ],
        )
        return "\n".join([a.gre_line(opponent_draw), a.gre_line(cast_and_hit)])

    def test_events_are_described_in_order_with_hidden_cards_left_hidden(self, read, opening):
        events = read([*opening, self._a_turn_of_play()]).recent_events

        assert events == [
            "T6 turn begins (opponent)",
            "T6 opponent drew a card",
            "T6 opponent cast Giant Growth",
            "T6 Serra Angel dealt 7 damage to you",
            "T6 you lost 7 life",
            "T6 Serra Angel got 2 +1/+1 counter(s)",
            "T6 Grizzly Bears moved battlefield -> exile (Blink)",
        ]

    def test_the_caller_chooses_how_many(self, read, opening):
        lines = [*opening, self._a_turn_of_play()]

        assert len(read(lines, recent_events=2).recent_events) == 2
        assert read(lines, recent_events=0).recent_events == []
        assert len(read(lines, recent_events=10_000).recent_events) == 7

    def _life_ticks(self, count: int) -> str:
        """One message in which you lose 1, then 2, then 3 life: ``count`` events in all."""
        ticks = [
            a.annotation(100 + n, ["ModifiedLife"], affector=310, affected=[2], life=-n)
            for n in range(1, count + 1)
        ]
        return a.gre_line(a.game_state(2, 2, annotations=ticks))

    def test_the_latest_fifty_are_listed_unless_more_are_asked_for(self, read, opening):
        lines = [*opening, self._life_ticks(60)]

        latest = read(lines)
        whole_game = read(lines, recent_events=60)

        assert len(latest.recent_events) == 50
        assert latest.recent_events[0] == "T5 you lost 11 life"
        assert latest.recent_events[-1] == "T5 you lost 60 life"
        assert latest.earlier_events == 10
        assert len(whole_game.recent_events) == 60
        assert whole_game.recent_events[0] == "T5 you lost 1 life"
        assert whole_game.earlier_events is None

    def test_events_left_out_are_counted(self, read, opening):
        lines = [*opening, self._a_turn_of_play()]

        assert read(lines, recent_events=2).earlier_events == 5
        assert read(lines, recent_events=0).earlier_events == 7
        assert read(lines, recent_events=7).earlier_events is None

    def test_one_call_lists_five_hundred_at_most(self, read, opening):
        result = read([*opening, self._life_ticks(510)], recent_events=10_000)

        assert len(result.recent_events) == 500
        assert result.recent_events[0] == "T5 you lost 11 life"
        assert result.earlier_events == 10

    def test_a_triggered_ability_is_reported_with_its_text_and_a_mana_ability_is_not(
        self, read, opening
    ):
        trigger = a.card(
            401, a.BEAR_TRIGGER, a.STACK, 2, type="GameObjectType_Ability", objectSourceGrpId=a.BEAR
        )
        diff = a.game_state(
            2,
            2,
            gameObjects=[trigger],
            annotations=[
                a.annotation(60, ["AbilityInstanceCreated"], affector=213, affected=[401]),
                # A mana ability is announced the same way but never becomes an object.
                a.annotation(61, ["AbilityInstanceCreated"], affector=212, affected=[402]),
            ],
        )

        assert read([*opening, a.gre_line(diff)]).recent_events == [
            "T5 Grizzly Bears ability (you): When Grizzly Bears enters, you gain 1 life."
        ]

    def test_a_long_ability_reads_whole_on_its_event_line(self, read, opening):
        # Longer than the 160 characters an event line used to cut ability text at.
        assert len(a.LONG_TRIGGER_TEXT) > 160
        trigger = a.card(
            401,
            a.LONG_TRIGGER,
            a.STACK,
            2,
            type="GameObjectType_Ability",
            objectSourceGrpId=a.EQUIPMENT,
        )
        diff = a.game_state(
            2,
            2,
            gameObjects=[trigger],
            annotations=[
                a.annotation(60, ["AbilityInstanceCreated"], affector=214, affected=[401])
            ],
        )

        assert read([*opening, a.gre_line(diff)]).recent_events == [
            f"T5 Bonesplitter ability (you): {a.LONG_TRIGGER_TEXT}"
        ]


class TestCombatEvents:
    """Every attack and block, and the attackers and blockers left unused, read as event lines.

    On top of :func:`opening_state`, you (seat 2) also control a Serra Angel (215), a second
    Grizzly Bears (216) and a Sorin Markov (240); the opponent (seat 1) also controls a Grizzly
    Bears (311) and a Sorin Markov (330).
    """

    _YOUR_ANGEL, _YOUR_SECOND_BEAR, _YOUR_WALKER = 215, 216, 240
    _THEIR_BEAR, _THEIR_WALKER = 311, 330

    def _combat(self, number: int, active: int, step: str, phase: str = "Combat") -> dict:
        return a.turn(number, active=active, phase=phase, step=f"Step_{step}")

    def _board(self, number: int, active: int) -> str:
        """State 2: the extra creatures and planeswalkers, at the start of declare attackers."""
        diff = a.game_state(
            2,
            2,
            turnInfo=self._combat(number, active, "DeclareAttack"),
            zones=[
                a.zone(
                    a.BATTLEFIELD,
                    "Battlefield",
                    [210, 211, 212, 213, 214, 215, 216, 240, 310, 311, 330],
                )
            ],
            gameObjects=[
                a.card(215, a.ANGEL, a.BATTLEFIELD, 2, **a.stats(4, 4)),
                a.card(216, a.BEAR, a.BATTLEFIELD, 2, **a.stats(2, 2)),
                a.card(240, a.PLANESWALKER, a.BATTLEFIELD, 2),
                a.card(311, a.BEAR, a.BATTLEFIELD, 1, **a.stats(2, 2)),
                a.card(330, a.PLANESWALKER, a.BATTLEFIELD, 1),
            ],
        )
        return a.gre_line(diff)

    def _creature(self, instance_id: int, **state) -> dict:
        grp_id, owner = {
            213: (a.BEAR, 2),
            215: (a.ANGEL, 2),
            216: (a.BEAR, 2),
            310: (a.ANGEL, 1),
            311: (a.BEAR, 1),
        }[instance_id]
        return a.card(instance_id, grp_id, a.BATTLEFIELD, owner, **state)

    def _attacking(self, instance_id: int, target: object, **extra) -> dict:
        return self._creature(
            instance_id,
            attackState="AttackState_Attacking",
            attackInfo={"targetId": target},
            **extra,
        )

    def _blocking(self, instance_id: int, *attackers: int) -> dict:
        return self._creature(
            instance_id,
            blockState="BlockState_Blocking",
            blockInfo={"attackerIds": list(attackers)},
        )

    def _state(self, game_state_id: int, *objects: dict, turn_info: dict | None = None) -> str:
        fields: dict = {"gameObjects": list(objects)}
        if turn_info is not None:
            fields["turnInfo"] = turn_info
        return a.gre_line(a.game_state(game_state_id, 2, **fields))

    def _offer_attackers(self, game_state_id: int, *instance_ids: int) -> str:
        attackers = [{"attackerInstanceId": i, "legalDamageRecipients": []} for i in instance_ids]
        return a.gre_line(
            a.request(
                "DeclareAttackersReq",
                game_state_id,
                2,
                declareAttackersReq={"attackers": attackers, "qualifiedAttackers": attackers},
            )
        )

    def _offer_blockers(self, game_state_id: int, *instance_ids: int) -> str:
        blockers = [{"blockerInstanceId": i, "attackerInstanceIds": [310]} for i in instance_ids]
        return a.gre_line(
            a.request(
                "DeclareBlockersReq", game_state_id, 2, declareBlockersReq={"blockers": blockers}
            )
        )

    def _opponent_attacks_with_the_angel(self) -> list[str]:
        """Turn 10: the opponent's Serra Angel attacks you, and you are asked to block it."""
        return [
            self._board(10, active=1),
            self._state(3, self._attacking(310, 2)),
            self._state(4, turn_info=self._combat(10, 1, "DeclareBlock")),
            self._offer_blockers(4, 213, self._YOUR_ANGEL),
        ]

    def test_your_attacks_name_the_opponent_and_the_planeswalker_once_each(self, read, opening):
        attacks = [self._attacking(213, 1), self._attacking(self._YOUR_ANGEL, self._THEIR_WALKER)]
        unblocked = [
            {**attack, "blockState": "BlockState_Unblocked"} for attack in attacks
        ]  # the declare-blockers state repeats both attackers
        lines = [
            *opening,
            self._board(9, active=2),
            self._state(3, *attacks),
            self._state(4, *unblocked, turn_info=self._combat(9, 2, "DeclareBlock")),
        ]

        assert read(lines).recent_events == [
            "T9 Grizzly Bears (you) attacked opponent",
            "T9 Serra Angel (you) attacked Sorin Markov",
        ]

    def test_the_opponents_attacks_name_you_and_your_planeswalker(self, read, opening):
        lines = [
            *opening,
            self._board(10, active=1),
            self._state(
                3,
                self._attacking(310, 2),
                self._attacking(self._THEIR_BEAR, self._YOUR_WALKER),
            ),
        ]

        assert read(lines).recent_events == [
            "T10 Serra Angel (opponent) attacked you",
            "T10 Grizzly Bears (opponent) attacked Sorin Markov",
        ]

    def test_the_attackers_offered_and_not_used_stayed_home(self, read, opening):
        offered = (213, self._YOUR_ANGEL, self._YOUR_SECOND_BEAR)
        lines = [
            *opening,
            self._board(9, active=2),
            self._offer_attackers(2, *offered),
            # The pick is tentative until submitted, and Arena asks again after it.
            self._state(3, self._creature(213, attackState="AttackState_Declared")),
            self._offer_attackers(3, *offered),
            self._state(4, self._attacking(213, 1)),
        ]

        assert read(lines).recent_events == [
            "T9 Grizzly Bears (you) attacked opponent",
            "T9 stayed home (you): Serra Angel; Grizzly Bears",
        ]

    def test_declaring_no_attack_says_so_and_names_what_could_have(self, read, opening):
        lines = [
            *opening,
            self._board(9, active=2),
            self._offer_attackers(2, 213, self._YOUR_ANGEL),
            self._state(3, turn_info=a.turn(9, active=2, phase="Main2")),
        ]

        assert read(lines).recent_events == [
            "T9 no creature attacked (you); could attack: Grizzly Bears; Serra Angel"
        ]

    def test_all_attack_names_every_attacker_and_leaves_no_one_home(self, read, opening):
        offered = (213, self._YOUR_ANGEL, self._YOUR_SECOND_BEAR)
        lines = [
            *opening,
            self._board(9, active=2),
            self._offer_attackers(2, *offered),
            self._state(3, *(self._attacking(i, 1) for i in offered)),
        ]

        assert read(lines).recent_events == [
            "T9 Grizzly Bears (you) attacked opponent",
            "T9 Serra Angel (you) attacked opponent",
            "T9 Grizzly Bears (you) attacked opponent",
        ]

    def test_your_block_is_named_with_every_creature_that_could_block(self, read, opening):
        lines = [
            *opening,
            *self._opponent_attacks_with_the_angel(),
            self._state(5, self._blocking(213, 310)),
        ]

        assert read(lines).recent_events == [
            "T10 Serra Angel (opponent) attacked you",
            "T10 Grizzly Bears (you) blocked Serra Angel",
            "T10 could block (you): Grizzly Bears; Serra Angel",
        ]

    def test_declaring_no_block_says_so_and_names_what_could_have(self, read, opening):
        lines = [
            *opening,
            *self._opponent_attacks_with_the_angel(),
            self._state(5, turn_info=self._combat(10, 1, "CombatDamage")),
        ]

        assert read(lines).recent_events == [
            "T10 Serra Angel (opponent) attacked you",
            "T10 no creature blocked (you); could block: Grizzly Bears; Serra Angel",
        ]

    def test_a_block_request_sent_again_lists_each_block_once(self, read, opening):
        lines = [
            *opening,
            *self._opponent_attacks_with_the_angel(),
            self._state(5, self._creature(213, blockState="BlockState_Declared")),
            self._offer_blockers(5, 213, self._YOUR_ANGEL),
            self._state(6, self._blocking(213, 310)),
            self._offer_blockers(6, 213, self._YOUR_ANGEL),
            self._state(
                7,
                self._blocking(213, 310),
                {**self._attacking(310, 2), "blockState": "BlockState_Blocked"},
                turn_info=self._combat(10, 1, "CombatDamage"),
            ),
        ]

        assert read(lines).recent_events == [
            "T10 Serra Angel (opponent) attacked you",
            "T10 Grizzly Bears (you) blocked Serra Angel",
            "T10 could block (you): Grizzly Bears; Serra Angel",
        ]

    @pytest.mark.parametrize(
        "update",
        ["GameStateUpdate_Undo", "GameStateUpdate_SendAndRecord"],
        ids=["undo", "reconnect"],
    )
    def test_a_full_board_sent_mid_combat_lists_each_attack_and_block_once(
        self, read, opening, update
    ):
        # Arena sends the whole board again, with the attack and the block still standing.
        board = opening_state(
            game_state_id=6,
            update=update,
            prevGameStateId=5,
            turnInfo=self._combat(10, 1, "DeclareBlock"),
        )
        standing = {213: self._blocking(213, 310), 310: self._attacking(310, 2)}
        state = board["gameStateMessage"]
        state["gameObjects"] = [standing.get(o["instanceId"], o) for o in state["gameObjects"]]
        lines = [
            *opening,
            *self._opponent_attacks_with_the_angel(),
            self._state(5, self._blocking(213, 310)),
            a.gre_line(board),
        ]

        assert read(lines).recent_events == [
            "T10 Serra Angel (opponent) attacked you",
            "T10 Grizzly Bears (you) blocked Serra Angel",
            "T10 could block (you): Grizzly Bears; Serra Angel",
        ]

    def test_a_creature_attacking_again_in_a_later_combat_is_listed_each_time(self, read, opening):
        lines = [
            *opening,
            self._board(9, active=2),
            self._state(3, self._attacking(213, 1)),
            # Combat ends: the creature is sent again, out of combat.
            self._state(4, self._creature(213), turn_info=a.turn(9, active=2, phase="Main2")),
            self._state(5, turn_info=self._combat(11, 2, "DeclareAttack")),
            self._state(6, self._attacking(213, 1)),
        ]

        assert read(lines).recent_events == [
            "T9 Grizzly Bears (you) attacked opponent",
            "T11 Grizzly Bears (you) attacked opponent",
        ]

    @pytest.mark.parametrize(
        ("hidden", "blocker"),
        [({}, "Serra Angel"), ({"isFacedown": True}, "a face-down creature")],
        ids=["face up", "face down with card number"],
    )
    def test_the_opponents_block_names_the_blocker_and_your_attacker(
        self, read, opening, hidden, blocker
    ):
        lines = [
            *opening,
            self._board(9, active=2),
            self._state(3, self._attacking(213, 1)),
            self._state(
                4,
                {**self._blocking(310, 213), **hidden},
                turn_info=self._combat(9, 2, "DeclareBlock"),
            ),
        ]

        assert read(lines).recent_events == [
            "T9 Grizzly Bears (you) attacked opponent",
            f"T9 {blocker} (opponent) blocked Grizzly Bears",
        ]

    def test_one_blocker_on_several_attackers_names_each_attacker(self, read, opening):
        lines = [
            *opening,
            self._board(10, active=1),
            self._state(3, self._attacking(310, 2), self._attacking(self._THEIR_BEAR, 2)),
            self._state(4, turn_info=self._combat(10, 1, "DeclareBlock")),
            self._offer_blockers(4, 213),
            self._state(5, self._blocking(213, 310, self._THEIR_BEAR)),
        ]

        assert read(lines).recent_events == [
            "T10 Serra Angel (opponent) attacked you",
            "T10 Grizzly Bears (opponent) attacked you",
            "T10 Grizzly Bears (you) blocked Serra Angel; Grizzly Bears",
            "T10 could block (you): Grizzly Bears",
        ]

    def test_an_attack_on_a_battle_names_the_battle(self, read, opening):
        battle = a.card(331, a.BATTLE, a.BATTLEFIELD, 1)
        lines = [
            *opening,
            self._board(9, active=2),
            self._state(3, battle),
            self._state(4, self._attacking(213, 331)),
        ]

        assert read(lines).recent_events == ["T9 Grizzly Bears (you) attacked Invasion of Testing"]

    def _face_down(self, card_number: dict) -> dict:
        """The opponent's face-down creature (312), attacking you."""
        return {
            "instanceId": 312,
            "type": "GameObjectType_Card",
            "zoneId": a.BATTLEFIELD,
            "ownerSeatId": 1,
            "controllerSeatId": 1,
            "isFacedown": True,
            "attackState": "AttackState_Attacking",
            "attackInfo": {"targetId": 2},
            **card_number,
        }

    @pytest.mark.parametrize(
        "card_number",
        [{}, {"grpId": a.ANGEL}],
        ids=["no card number", "card number sent"],
    )
    def test_the_opponents_face_down_attacker_stays_unnamed(self, read, opening, card_number):
        lines = [*opening, self._board(10, active=1), self._state(3, self._face_down(card_number))]

        assert read(lines).recent_events == ["T10 a face-down creature (opponent) attacked you"]

    @pytest.mark.parametrize(
        "card_number",
        [{}, {"grpId": a.ANGEL}],
        ids=["no card number", "card number sent"],
    )
    def test_your_block_of_a_face_down_attacker_leaves_it_unnamed(self, read, opening, card_number):
        lines = [
            *opening,
            self._board(10, active=1),
            self._state(3, self._face_down(card_number)),
            self._state(4, turn_info=self._combat(10, 1, "DeclareBlock")),
            self._offer_blockers(4, 213),
            self._state(5, self._blocking(213, 312)),
        ]

        assert read(lines).recent_events == [
            "T10 a face-down creature (opponent) attacked you",
            "T10 Grizzly Bears (you) blocked a face-down creature",
            "T10 could block (you): Grizzly Bears",
        ]

    def test_a_block_of_an_unknown_shape_costs_only_its_own_line(self, read, opening):
        def block(attacker_ids: object) -> list[str]:
            blocker = self._creature(
                213, blockState="BlockState_Blocking", blockInfo={"attackerIds": attacker_ids}
            )
            return [
                *opening,
                *self._opponent_attacks_with_the_angel(),
                self._state(5, blocker),
                self._state(6, turn_info=self._combat(10, 1, "CombatDamage")),
            ]

        # The misshapen blocker still blocked, so the offer is not read as declined.
        assert read(block("310")).recent_events == [
            "T10 Serra Angel (opponent) attacked you",
            "T10 could block (you): Grizzly Bears; Serra Angel",
        ]
        assert read(block([310])).recent_events == [
            "T10 Serra Angel (opponent) attacked you",
            "T10 Grizzly Bears (you) blocked Serra Angel",
            "T10 could block (you): Grizzly Bears; Serra Angel",
        ]

    def test_an_attack_of_an_unknown_shape_costs_only_its_own_line(self, read, opening):
        def attack(bears_target: object) -> list[str]:
            return [
                *opening,
                self._board(9, active=2),
                self._offer_attackers(2, 213, self._YOUR_ANGEL),
                self._state(
                    3,
                    self._attacking(213, bears_target),
                    self._attacking(self._YOUR_ANGEL, 1),
                ),
            ]

        result = read(attack("opponent"))
        well_formed = read(attack(1))

        # The misshapen attacker still attacked, so it is not listed as having stayed home.
        assert result.recent_events == ["T9 Serra Angel (you) attacked opponent"]
        assert well_formed.recent_events == [
            "T9 Grizzly Bears (you) attacked opponent",
            "T9 Serra Angel (you) attacked opponent",
        ]
        assert result.status == "ok"
        assert (result.you, result.opponent, result.turn) == (
            well_formed.you,
            well_formed.opponent,
            well_formed.turn,
        )
        creatures = [
            (view.name, view.flags)
            for view in result.you.battlefield
            if view.name in ("Grizzly Bears", "Serra Angel")
        ]
        assert creatures == [
            ("Grizzly Bears", ["attacking"]),
            ("Serra Angel", ["attacking"]),
            ("Grizzly Bears", []),
        ]

    @pytest.mark.parametrize(
        "body",
        [None, "attack", {"attackers": None}, {"attackers": {"attackerInstanceId": 213}}],
    )
    def test_a_declare_attackers_request_of_an_unknown_shape_costs_only_the_stay_home_line(
        self, read, opening, body
    ):
        def attack(request_body: object) -> list[str]:
            request = a.request("DeclareAttackersReq", 2, 2, declareAttackersReq=request_body)
            return [
                *opening,
                self._board(9, active=2),
                a.gre_line(request),
                self._state(3, self._attacking(213, 1)),
                self._state(4, turn_info=a.turn(9, active=2, phase="Main2")),
            ]

        offered = [{"attackerInstanceId": i} for i in (213, self._YOUR_ANGEL)]
        well_formed = read(attack({"attackers": offered}))
        result = read(attack(body))

        # The well-formed request shows the line a misshapen one costs.
        assert well_formed.recent_events == [
            "T9 Grizzly Bears (you) attacked opponent",
            "T9 stayed home (you): Serra Angel",
        ]
        assert result.recent_events == ["T9 Grizzly Bears (you) attacked opponent"]
        assert result.status == "ok"
        assert result.you.life == 20


class TestControlChanges:
    """Who owns and who controls a permanent, and each change of control, on top of the opening.

    In :func:`opening_state` you (seat 2) control your own Grizzly Bears (213) and the opponent
    (seat 1) controls their own Serra Angel (310), both on the battlefield, at turn 5.
    """

    def _resend(self, game_state_id: int, *objects: dict, **fields) -> str:
        return a.gre_line(a.game_state(game_state_id, 2, gameObjects=list(objects), **fields))

    def _angel(self, controller: int, **extra) -> dict:
        return a.card(
            310, a.ANGEL, a.BATTLEFIELD, 1, controllerSeatId=controller, **a.stats(4, 4), **extra
        )

    def _bear(self, controller: int) -> dict:
        return a.card(213, a.BEAR, a.BATTLEFIELD, 2, controllerSeatId=controller, **a.stats(3, 3))

    def test_a_permanent_its_owner_controls_names_no_owner(self, read, opening):
        result = read(opening)

        battlefields = [*result.you.battlefield, *result.opponent.battlefield]
        assert battlefields
        assert all(card.owner is None for card in battlefields)
        assert "owner" not in json.dumps(result.model_dump())
        assert result.recent_events == []

    @pytest.mark.parametrize(
        ("permanent", "line"),
        [
            ("angel", "T5 you gained control of Serra Angel"),
            ("bear", "T5 opponent gained control of Grizzly Bears"),
        ],
        ids=["you gain control", "the opponent gains control"],
    )
    def test_gaining_control_of_a_permanent_is_recorded(self, read, opening, permanent, line):
        stolen = self._angel(2) if permanent == "angel" else self._bear(1)

        result = read([*opening, self._resend(2, stolen)])

        assert result.recent_events == [line]

    def test_control_returning_to_the_owner_is_recorded(self, read, opening):
        lines = [*opening, self._resend(2, self._angel(2)), self._resend(3, self._angel(1))]

        result = read(lines)

        assert result.recent_events == [
            "T5 you gained control of Serra Angel",
            "T5 opponent regained control of Serra Angel",
        ]
        assert [(card.name, card.owner) for card in result.opponent.battlefield] == [
            ("Serra Angel", None)
        ]

    def test_a_permanent_moved_while_its_controller_changes_is_not_a_steal(self, read, opening):
        # The same id in a new zone under a new controller: the zone guard, not the controller
        # change, decides it. (A real move gives the card a new id, and its ZoneTransfer line.)
        moved = {**self._angel(2), "zoneId": a.EXILE}

        result = read([*opening, self._resend(2, moved, zones=[a.zone(a.EXILE, "Exile", [310])])])

        assert result.recent_events == []

    def _put_from_your_library(self, controller: int, owner: object = 2) -> str:
        """Your library's top card (2048) enters the battlefield as 250 under ``controller``."""
        put = a.game_state(
            2,
            2,
            zones=[
                a.zone(a.BATTLEFIELD, "Battlefield", [210, 211, 212, 213, 214, 250, 310]),
                a.zone(a.LIBRARY_2, "Library", list(range(2000, 2048)), owner=2),
            ],
            gameObjects=[
                a.card(
                    250,
                    a.BEAR,
                    a.BATTLEFIELD,
                    2,
                    controllerSeatId=controller,
                    ownerSeatId=owner,
                    **a.stats(2, 2),
                )
            ],
            annotations=[
                a.annotation(60, ["ObjectIdChanged"], affected=[2048], orig_id=2048, new_id=250),
                a.annotation(
                    61,
                    ["ZoneTransfer"],
                    affector=1,
                    affected=[250],
                    zone_src=a.LIBRARY_2,
                    zone_dest=a.BATTLEFIELD,
                    category="Put",
                ),
            ],
        )
        return a.gre_line(put)

    def test_a_card_put_onto_the_battlefield_under_the_other_player_names_its_side(
        self, read, opening
    ):
        result = read([*opening, self._put_from_your_library(controller=1)])

        assert result.recent_events == [
            "T5 Grizzly Bears moved library -> battlefield (Put) under opponent's control"
        ]
        bears = [card for card in result.opponent.battlefield if card.name == "Grizzly Bears"]
        assert [card.owner for card in bears] == ["you"]

    def test_a_card_entering_under_its_owner_reads_as_before(self, read, opening):
        result = read([*opening, self._put_from_your_library(controller=2)])

        assert result.recent_events == ["T5 Grizzly Bears moved library -> battlefield (Put)"]

    def test_a_spell_entering_under_the_other_player_names_the_side_it_entered_on(
        self, read, opening
    ):
        # The spell on the stack is yours; the permanent it becomes is the opponent's to control.
        cast = self._resend(
            2, a.card(410, a.BEAR, a.STACK, 2), zones=[a.zone(a.STACK, "Stack", [410])]
        )
        resolve = a.game_state(
            3,
            2,
            zones=[
                a.zone(a.STACK, "Stack", []),
                a.zone(a.BATTLEFIELD, "Battlefield", [210, 211, 212, 213, 214, 250, 310]),
            ],
            gameObjects=[a.card(250, a.BEAR, a.BATTLEFIELD, 2, controllerSeatId=1)],
            diffDeletedInstanceIds=[410],
            annotations=[
                a.annotation(62, ["ObjectIdChanged"], affected=[410], orig_id=410, new_id=250),
                a.annotation(
                    63,
                    ["ZoneTransfer"],
                    affector=2,
                    affected=[250],
                    zone_src=a.STACK,
                    zone_dest=a.BATTLEFIELD,
                    category="Resolve",
                ),
            ],
        )

        result = read([*opening, cast, a.gre_line(resolve)])

        assert result.recent_events == ["T5 Grizzly Bears resolved under opponent's control"]

    def test_the_opponent_taking_your_face_down_creature_leaves_it_unnamed(self, read, opening):
        def face_down(controller: int) -> dict:
            return a.card(
                215, a.ANGEL, a.BATTLEFIELD, 2, controllerSeatId=controller, isFacedown=True
            )

        lines = [
            *opening,
            self._resend(
                2,
                face_down(2),
                zones=[a.zone(a.BATTLEFIELD, "Battlefield", [210, 211, 212, 213, 214, 215, 310])],
            ),
            self._resend(3, face_down(1)),
        ]

        assert read(lines).recent_events == ["T5 opponent gained control of a face-down creature"]

    def test_a_steal_taken_back_by_an_undo_leaves_no_event(self, read, opening):
        # The engine resends the whole board as it stood before the steal.
        undo = opening_state(game_state_id=3, update="GameStateUpdate_Undo", prevGameStateId=1)

        result = read([*opening, self._resend(2, self._angel(2)), a.gre_line(undo)])

        assert result.recent_events == []
        assert [(card.name, card.owner) for card in result.opponent.battlefield] == [
            ("Serra Angel", None)
        ]

    @pytest.mark.parametrize(
        "seats",
        [
            {"controllerSeatId": None},
            {"controllerSeatId": "2"},
            {"controllerSeatId": 2, "ownerSeatId": "1"},
        ],
        ids=["controller missing", "controller not a number", "owner not a number"],
    )
    def test_a_seat_of_an_unknown_shape_records_no_control_change(self, read, opening, seats):
        angel = self._angel(2)
        angel.update(seats)
        if angel["controllerSeatId"] is None:
            del angel["controllerSeatId"]

        result = read([*opening, self._resend(2, angel)])

        assert result.status == "ok"
        assert result.recent_events == []
        assert (result.you.life, result.opponent.life) == (20, 18)
        assert "Grizzly Bears" in _names(result.you.battlefield)
        assert all(card.owner is None for card in result.you.battlefield)

    def test_an_earlier_copy_with_a_seat_of_an_unknown_shape_records_no_control_change(
        self, read, opening
    ):
        # Nothing to compare with: the copy before the change had no usable controller.
        lines = [*opening, self._resend(2, self._angel("1")), self._resend(3, self._angel(2))]

        result = read(lines)

        assert result.status == "ok"
        assert result.recent_events == []
        angels = [card for card in result.you.battlefield if card.name == "Serra Angel"]
        assert [card.owner for card in angels] == ["opponent"]

    def test_an_arrival_whose_owner_has_an_unknown_shape_reads_as_before(self, read, opening):
        put = self._put_from_your_library(controller=1, owner="2")

        result = read([*opening, put])

        assert result.status == "ok"
        assert result.recent_events == ["T5 Grizzly Bears moved library -> battlefield (Put)"]

    def test_an_opponents_card_entering_under_your_control_names_your_side(self, read, opening):
        # The opponent's library's top card (1049) enters your side as 350.
        put = a.game_state(
            2,
            2,
            zones=[
                a.zone(a.BATTLEFIELD, "Battlefield", [210, 211, 212, 213, 214, 310, 350]),
                a.zone(a.LIBRARY_1, "Library", list(range(1000, 1049)), owner=1),
            ],
            gameObjects=[
                a.card(350, a.ANGEL, a.BATTLEFIELD, 1, controllerSeatId=2, **a.stats(4, 4))
            ],
            annotations=[
                a.annotation(64, ["ObjectIdChanged"], affected=[1049], orig_id=1049, new_id=350),
                a.annotation(
                    65,
                    ["ZoneTransfer"],
                    affector=2,
                    affected=[350],
                    zone_src=a.LIBRARY_1,
                    zone_dest=a.BATTLEFIELD,
                    category="Put",
                ),
            ],
        )

        result = read([*opening, a.gre_line(put)])

        assert result.recent_events == [
            "T5 Serra Angel moved library -> battlefield (Put) under your control"
        ]
        angels = [card for card in result.you.battlefield if card.name == "Serra Angel"]
        assert [card.owner for card in angels] == ["opponent"]

    def test_a_change_of_control_is_listed_after_the_events_of_its_message(self, read, opening):
        # The spell that took the Angel resolves in the message that moves it.
        steal = self._resend(
            2,
            self._angel(2),
            annotations=[a.annotation(80, ["ModifiedLife"], affector=213, affected=[2], life=1)],
        )

        assert read([*opening, steal]).recent_events == [
            "T5 you gained 1 life",
            "T5 you gained control of Serra Angel",
        ]

    def test_control_returning_at_cleanup_is_labelled_with_the_turn_it_ended(self, read, opening):
        # "Until end of turn" control comes back in the message that starts the next turn.
        cleanup = self._resend(
            3,
            self._angel(1),
            a.card(420, a.BEAR, a.GRAVEYARD_2, 2),
            turnInfo=a.turn(6, active=1),
            zones=[
                a.zone(a.HAND_2, "Hand", [201], owner=2),
                a.zone(a.GRAVEYARD_2, "Graveyard", [420], owner=2),
            ],
            diffDeletedInstanceIds=[202],
            annotations=[
                a.annotation(89, ["ObjectIdChanged"], affected=[202], orig_id=202, new_id=420),
                a.annotation(
                    90,
                    ["ZoneTransfer"],
                    affector=2,
                    affected=[420],
                    zone_src=a.HAND_2,
                    zone_dest=a.GRAVEYARD_2,
                    category="Discard",
                ),
                a.annotation(91, ["NewTurnStarted"], affector=1, affected=[1]),
            ],
        )
        lines = [*opening, self._resend(2, self._angel(2)), cleanup]

        assert read(lines).recent_events == [
            "T5 you gained control of Serra Angel",
            "T5 you discarded Grizzly Bears",
            "T5 opponent regained control of Serra Angel",
            "T6 turn begins (opponent)",
        ]

    def test_a_steal_first_seen_in_a_reconnects_full_state_is_recorded(self, read, opening):
        # A reconnect resends the whole board; it takes nothing back.
        objects = [
            self._angel(2) if game_object["instanceId"] == 310 else game_object
            for game_object in opening_state()["gameStateMessage"]["gameObjects"]
        ]
        resend = opening_state(
            game_state_id=2, update="GameStateUpdate_SendAndRecord", gameObjects=objects
        )

        assert read([*opening, a.gre_line(resend)]).recent_events == [
            "T5 you gained control of Serra Angel"
        ]

    def test_a_stolen_copy_stays_apart_from_your_own_copy_of_the_card(self, read, opening):
        yours = a.card(215, a.ANGEL, a.BATTLEFIELD, 2, **a.stats(4, 4))
        lines = [
            *opening,
            self._resend(
                2,
                yours,
                self._angel(2),
                zones=[a.zone(a.BATTLEFIELD, "Battlefield", [210, 211, 212, 213, 214, 215, 310])],
            ),
        ]

        angels = [card for card in read(lines).you.battlefield if card.name == "Serra Angel"]

        assert [(card.count, card.owner) for card in angels] == [(None, None), (None, "opponent")]


class TestEveryStateArenaSends:
    """Arena delivers some states late, as queued messages, and an undo takes a cast back."""

    def _opponent_casts(self, game_state_id: int, *, queued: bool = False) -> str:
        cast = a.game_state(
            game_state_id,
            2,
            queued=queued,
            zones=[
                a.zone(a.STACK, "Stack", [400]),
                a.zone(a.HAND_1, "Hand", [301, 302], owner=1),
            ],
            gameObjects=[a.card(400, a.GIANT_GROWTH, a.STACK, 1)],
            annotations=[
                a.annotation(
                    70,
                    ["ZoneTransfer"],
                    affector=1,
                    affected=[400],
                    zone_src=a.HAND_1,
                    zone_dest=a.STACK,
                    category="CastSpell",
                )
            ],
        )
        return a.gre_line(cast)

    def _your_trigger(self, game_state_id: int, *, queued: bool = False) -> str:
        trigger = a.card(
            401, a.BEAR_TRIGGER, a.STACK, 2, type="GameObjectType_Ability", objectSourceGrpId=a.BEAR
        )
        state = a.game_state(
            game_state_id,
            2,
            queued=queued,
            zones=[a.zone(a.STACK, "Stack", [401, 400])],
            gameObjects=[trigger],
            annotations=[
                a.annotation(71, ["AbilityInstanceCreated"], affector=213, affected=[401])
            ],
        )
        return a.gre_line(state)

    def test_a_queued_cast_and_ability_are_reviewed_like_any_other(self, read, opening):
        resolve = a.game_state(
            4,
            2,
            zones=[
                a.zone(a.STACK, "Stack", [401]),
                a.zone(a.GRAVEYARD_1, "Graveyard", [320, 400], owner=1),
            ],
            gameObjects=[a.card(400, a.GIANT_GROWTH, a.GRAVEYARD_1, 1)],
            annotations=[
                a.annotation(
                    72,
                    ["ZoneTransfer"],
                    affector=1,
                    affected=[400],
                    zone_src=a.STACK,
                    zone_dest=a.GRAVEYARD_1,
                    category="Resolve",
                )
            ],
        )
        lines = [
            *opening,
            self._opponent_casts(2, queued=True),
            self._your_trigger(3, queued=True),
            a.gre_line(resolve),
        ]

        assert read(lines).recent_events == [
            "T5 opponent cast Giant Growth",
            "T5 Grizzly Bears ability (you): When Grizzly Bears enters, you gain 1 life.",
            "T5 Giant Growth resolved",
        ]

    def test_a_queued_state_changes_the_board(self, read, opening):
        lines = [*opening, self._opponent_casts(2, queued=True), self._your_trigger(3, queued=True)]

        result = read(lines)

        assert [(item.name, item.controller) for item in result.stack] == [
            ("ability of Grizzly Bears", "you"),
            ("Giant Growth", "opponent"),
        ]
        assert result.opponent.hand_count == 2

    def test_a_player_at_zero_life_reads_as_zero(self, read, opening):
        # The client leaves out a field whose value is zero, so the player arrives with no life.
        dead = a.game_state(2, 2, players=[{"systemSeatNumber": 1, "teamId": 1}])

        opponent = read([*opening, a.gre_line(dead)]).opponent

        assert opponent.life == 0
        assert opponent.model_dump()["life"] == 0

    def _undo_to(self, game_state_id: int, prev_game_state_id: int) -> str:
        # The engine resends the whole board as it stood before the cast.
        state = opening_state(
            game_state_id=game_state_id,
            update="GameStateUpdate_Undo",
            prevGameStateId=prev_game_state_id,
        )
        return a.gre_line(state)

    def _you_gain_one_life(self, game_state_id: int) -> str:
        gain = a.game_state(
            game_state_id,
            2,
            players=[a.player(2, life=21)],
            annotations=[a.annotation(80, ["ModifiedLife"], affector=213, affected=[2], life=1)],
        )
        return a.gre_line(gain)

    _BEAR_CAST_ANNOTATION = 81

    def _you_cast_a_bear(self, game_state_id: int) -> str:
        cast = a.game_state(
            game_state_id,
            2,
            zones=[a.zone(a.STACK, "Stack", [410]), a.zone(a.HAND_2, "Hand", [201], owner=2)],
            gameObjects=[a.card(410, a.BEAR, a.STACK, 2)],
            diffDeletedInstanceIds=[202],
            annotations=[
                a.annotation(
                    self._BEAR_CAST_ANNOTATION,
                    ["ZoneTransfer"],
                    affector=2,
                    affected=[410],
                    zone_src=a.HAND_2,
                    zone_dest=a.STACK,
                    category="CastSpell",
                )
            ],
        )
        return a.gre_line(cast)

    def test_a_cast_taken_back_by_an_undo_leaves_no_event(self, read, opening):
        play_land = a.game_state(
            5,
            2,
            annotations=[
                a.annotation(
                    82,
                    ["ZoneTransfer"],
                    affector=2,
                    affected=[212],
                    zone_src=a.HAND_2,
                    zone_dest=a.BATTLEFIELD,
                    category="PlayLand",
                )
            ],
        )
        lines = [
            *opening,
            self._you_gain_one_life(2),
            self._you_cast_a_bear(3),
            self._undo_to(4, prev_game_state_id=2),
            a.gre_line(play_land),
        ]

        result = read(lines)

        assert result.recent_events == ["T5 you gained 1 life", "T5 you played Forest"]
        assert [card.name for card in result.you.hand] == ["Giant Growth", "Grizzly Bears"]
        assert result.stack == []

    def _your_bear_resolves_with_a_counter(self) -> list[dict]:
        """A creature spell resolving and entering with a counter: one state's annotations."""
        return [
            a.annotation(
                83,
                ["ZoneTransfer"],
                affector=2,
                affected=[213],
                zone_src=a.STACK,
                zone_dest=a.BATTLEFIELD,
                category="Resolve",
            ),
            a.annotation(
                84,
                ["CounterAdded"],
                affector=213,
                affected=[213],
                counter_type=1,
                transaction_amount=1,
            ),
        ]

    def test_an_undo_resending_the_restored_states_events_lists_them_once(self, read, opening):
        # The engine's undo state carries the annotations of the state it restores, with the
        # same ids (seen in a real log: undo state 188 resent all of state 186's annotations).
        resolve = a.game_state(2, 2, annotations=self._your_bear_resolves_with_a_counter())
        undo = opening_state(
            game_state_id=4,
            update="GameStateUpdate_Undo",
            prevGameStateId=2,
            annotations=self._your_bear_resolves_with_a_counter(),
        )
        lines = [*opening, a.gre_line(resolve), self._you_cast_a_bear(3), a.gre_line(undo)]

        assert read(lines).recent_events == [
            "T5 Grizzly Bears resolved",
            "T5 Grizzly Bears got 1 +1/+1 counter(s)",
        ]

    def test_an_annotation_id_freed_by_an_undo_is_recorded_when_reused(self, read, opening):
        # The cast at state 3 used this annotation id and the undo took it back, so a later
        # annotation under the same id is news, not a repeat.
        play_land = a.game_state(
            5,
            2,
            annotations=[
                a.annotation(
                    self._BEAR_CAST_ANNOTATION,
                    ["ZoneTransfer"],
                    affector=2,
                    affected=[212],
                    zone_src=a.HAND_2,
                    zone_dest=a.BATTLEFIELD,
                    category="PlayLand",
                )
            ],
        )
        lines = [
            *opening,
            self._you_cast_a_bear(3),
            self._undo_to(4, prev_game_state_id=2),
            a.gre_line(play_land),
        ]

        assert read(lines).recent_events == ["T5 you played Forest"]

    def test_a_trigger_that_fires_twice_lists_twice(self, read, opening):
        # Two firings are two annotations, under two ids, so both are kept.
        def fires(game_state_id: int, annotation_id: int, instance_id: int) -> str:
            trigger = a.card(
                instance_id,
                a.BEAR_TRIGGER,
                a.STACK,
                2,
                type="GameObjectType_Ability",
                objectSourceGrpId=a.BEAR,
            )
            state = a.game_state(
                game_state_id,
                2,
                gameObjects=[trigger],
                annotations=[
                    a.annotation(
                        annotation_id,
                        ["AbilityInstanceCreated"],
                        affector=213,
                        affected=[instance_id],
                    )
                ],
            )
            return a.gre_line(state)

        events = read([*opening, fires(2, 85, 401), fires(3, 86, 402)]).recent_events

        assert (
            events
            == ["T5 Grizzly Bears ability (you): When Grizzly Bears enters, you gain 1 life."] * 2
        )

    def test_a_full_state_that_is_not_an_undo_keeps_every_event(self, read, opening):
        # A reconnect resends the whole board too, but takes nothing back.
        resend = opening_state(game_state_id=4, update="GameStateUpdate_SendAndRecord")

        lines = [*opening, self._you_gain_one_life(2), self._you_cast_a_bear(3), a.gre_line(resend)]

        assert read(lines).recent_events == ["T5 you gained 1 life", "T5 you cast Grizzly Bears"]

    def test_a_full_state_that_resends_an_annotation_lists_its_event_once(self, read, opening):
        # Any state that sends an annotation id again repeats an event already recorded.
        resend = opening_state(
            game_state_id=3,
            update="GameStateUpdate_SendAndRecord",
            annotations=[a.annotation(80, ["ModifiedLife"], affector=213, affected=[2], life=1)],
        )

        lines = [*opening, self._you_gain_one_life(2), a.gre_line(resend)]

        assert read(lines).recent_events == ["T5 you gained 1 life"]

    def test_a_new_game_records_an_annotation_id_the_last_game_used(self, read, opening):
        # Each game numbers its annotations afresh, so game one's ids are no repeats in game two.
        lines = [*opening, self._you_cast_a_bear(3), *opening, self._you_cast_a_bear(3)]

        assert read(lines).recent_events == ["T5 you cast Grizzly Bears"]


class TestEventsCarryTheRightTurnAndName:
    """A turn's last events keep its number; a card that changes id on the move keeps its name."""

    def _opponent_draws(self, annotation_id: int, instance_id: int) -> dict:
        return a.annotation(
            annotation_id,
            ["ZoneTransfer"],
            affector=1,
            affected=[instance_id],
            zone_src=a.LIBRARY_1,
            zone_dest=a.HAND_1,
            category="Draw",
        )

    def _you_discard_then_the_turn_passes(self, discarded: int) -> list[dict]:
        """Your cleanup discard, then the opponent's turn starts and they draw: one message."""
        return [
            a.annotation(
                90,
                ["ZoneTransfer"],
                affector=2,
                affected=[discarded],
                zone_src=a.HAND_2,
                zone_dest=a.GRAVEYARD_2,
                category="Discard",
            ),
            a.annotation(91, ["NewTurnStarted"], affector=1, affected=[1]),
            self._opponent_draws(92, 304),
        ]

    def test_a_cleanup_discard_is_labelled_with_the_turn_it_ended(self, read, opening):
        cleanup = a.game_state(
            2,
            2,
            turnInfo=a.turn(6, active=1),
            zones=[
                a.zone(a.HAND_2, "Hand", [201], owner=2),
                a.zone(a.GRAVEYARD_2, "Graveyard", [420], owner=2),
                a.zone(a.HAND_1, "Hand", [301, 302, 303, 304], owner=1),
            ],
            gameObjects=[a.card(420, a.BEAR, a.GRAVEYARD_2, 2)],
            diffDeletedInstanceIds=[202],
            annotations=[
                a.annotation(89, ["ObjectIdChanged"], affected=[202], orig_id=202, new_id=420),
                *self._you_discard_then_the_turn_passes(420),
            ],
        )

        assert read([*opening, a.gre_line(cleanup)]).recent_events == [
            "T5 you discarded Grizzly Bears",
            "T6 turn begins (opponent)",
            "T6 opponent drew a card",
        ]

    def test_a_turn_start_in_the_first_state_seen_takes_that_states_turn(self, read):
        first = opening_state(
            turnInfo=a.turn(6, active=1),
            annotations=self._you_discard_then_the_turn_passes(202),
        )

        assert read([a.gre_line(a.connect(2)), a.gre_line(first)]).recent_events == [
            "T6 you discarded Grizzly Bears",
            "T6 turn begins (opponent)",
            "T6 opponent drew a card",
        ]

    @pytest.mark.parametrize(
        ("original", "controller", "category", "source", "destination", "expected"),
        [
            (330, 1, "Sacrifice", a.BATTLEFIELD, a.GRAVEYARD_1, "T5 opponent sacrificed Bear"),
            # The seat is the token's controller, not the owner of the graveyard it goes to.
            (330, 2, "Sacrifice", a.BATTLEFIELD, a.GRAVEYARD_1, "T5 you sacrificed Bear"),
            (330, 1, "SBA_Damage", a.BATTLEFIELD, a.GRAVEYARD_1, "T5 Bear died from damage"),
            (
                320,
                1,
                "Return",
                a.GRAVEYARD_1,
                a.HAND_1,
                "T5 Giant Growth moved graveyard -> hand (Return)",
            ),
        ],
        ids=[
            "sacrificed-token",
            "stolen-token-sacrificed",
            "token-dies-from-damage",
            "return-to-hidden-hand",
        ],
    )
    def test_a_move_to_an_unseen_object_is_named_from_the_original(
        self, read, opening, original, controller, category, source, destination, expected
    ):
        # The opponent's Bear token, on the battlefield since an earlier state.
        bear_token = a.card(
            330, a.TOKEN, a.BATTLEFIELD, 1, type="GameObjectType_Token", controllerSeatId=controller
        )
        token = a.game_state(
            2,
            2,
            zones=[a.zone(a.BATTLEFIELD, "Battlefield", [210, 211, 212, 213, 214, 310, 330])],
            gameObjects=[bear_token],
        )
        # The card moves under a new id that this player is never shown.
        move = a.game_state(
            3,
            2,
            diffDeletedInstanceIds=[original, 430],
            annotations=[
                a.annotation(
                    93, ["ObjectIdChanged"], affected=[original], orig_id=original, new_id=430
                ),
                a.annotation(
                    94,
                    ["ZoneTransfer"],
                    affector=310,
                    affected=[430],
                    zone_src=source,
                    zone_dest=destination,
                    category=category,
                ),
            ],
        )

        assert read([*opening, a.gre_line(token), a.gre_line(move)]).recent_events == [expected]

    def test_a_card_hidden_before_the_move_stays_hidden(self, read, opening):
        # A library card is only an id: the engine never described it to this player.
        draw = a.game_state(
            2,
            2,
            zones=[a.zone(a.HAND_1, "Hand", [301, 302, 303, 422], owner=1)],
            annotations=[
                a.annotation(95, ["ObjectIdChanged"], affected=[1000], orig_id=1000, new_id=422),
                self._opponent_draws(96, 422),
            ],
        )

        assert read([*opening, a.gre_line(draw)]).recent_events == ["T5 opponent drew a card"]


class TestASpellLeavesTheStackUnderTheNameItWasCast:
    """A spell that resolves or is countered is named as it was cast, not as the card it lands as.

    The case that differs is an adventure: the half is cast, and the card that leaves the stack
    takes a new id in exile that carries the creature's own number.
    """

    _ON_STACK, _LANDED = 250, 251

    def _cast_then_leave_the_stack(
        self,
        *,
        card: int,
        held_in: dict,
        spell: int,
        lands_as: int,
        category: str,
        destination: dict,
    ) -> list[str]:
        """Seat 2 casts ``card`` (instance 240, held in zone ``held_in``) as ``spell``; it then
        leaves the stack for ``destination`` as ``lands_as``.

        The shapes are the client's: each move gives the card a new id, announced by an
        ``ObjectIdChanged`` in the same message as the transfer, and the message that takes the
        card off the stack re-sends the stack object, parked in Limbo, before the transfer is read.
        """
        held_zone = held_in["zoneId"]
        held = a.game_state(
            2,
            2,
            zones=[{**held_in, "objectInstanceIds": [*held_in["objectInstanceIds"], 240]}],
            gameObjects=[a.card(240, card, held_zone, 2)],
        )
        cast = a.game_state(
            3,
            2,
            zones=[held_in, a.zone(a.STACK, "Stack", [self._ON_STACK])],
            gameObjects=[a.card(self._ON_STACK, spell, a.STACK, 2)],
            diffDeletedInstanceIds=[240],
            annotations=[
                a.annotation(
                    97, ["ObjectIdChanged"], affected=[240], orig_id=240, new_id=self._ON_STACK
                ),
                a.annotation(
                    98,
                    ["ZoneTransfer"],
                    affected=[self._ON_STACK],
                    zone_src=held_zone,
                    zone_dest=a.STACK,
                    category="CastSpell",
                ),
            ],
        )
        resolution = (
            [
                a.annotation(
                    99,
                    ["ResolutionComplete"],
                    affector=self._ON_STACK,
                    affected=[self._ON_STACK],
                    grpid=spell,
                )
            ]
            if category == "Resolve"
            else []
        )
        leave = a.game_state(
            4,
            2,
            zones=[
                a.zone(a.STACK, "Stack", []),
                {**destination, "objectInstanceIds": [self._LANDED]},
            ],
            gameObjects=[
                a.card(self._ON_STACK, spell, a.LIMBO, 2),
                a.card(self._LANDED, lands_as, destination["zoneId"], 2),
            ],
            annotations=[
                *resolution,
                a.annotation(
                    100,
                    ["ObjectIdChanged"],
                    affector=2,
                    affected=[self._ON_STACK],
                    orig_id=self._ON_STACK,
                    new_id=self._LANDED,
                ),
                a.annotation(
                    101,
                    ["ZoneTransfer"],
                    affector=2,
                    affected=[self._LANDED],
                    zone_src=a.STACK,
                    zone_dest=destination["zoneId"],
                    category=category,
                ),
            ],
        )
        return [a.gre_line(held), a.gre_line(cast), a.gre_line(leave)]

    @pytest.mark.parametrize(
        ("category", "destination", "expected"),
        [
            ("Resolve", a.zone(a.EXILE, "Exile", []), "T5 Stomp resolved"),
            (
                "Countered",
                a.zone(a.GRAVEYARD_2, "Graveyard", [], owner=2),
                "T5 Stomp was countered",
            ),
        ],
        ids=["resolved-into-exile", "countered-into-the-graveyard"],
    )
    def test_an_adventure_is_named_as_the_half_that_was_cast(
        self, read, opening, category, destination, expected
    ):
        lines = self._cast_then_leave_the_stack(
            card=a.ADVENTURER,
            held_in=a.zone(a.HAND_2, "Hand", [201, 202], owner=2),
            spell=a.ADVENTURE,
            lands_as=a.ADVENTURER,
            category=category,
            destination=destination,
        )

        assert read([*opening, *lines]).recent_events == ["T5 you cast Stomp", expected]

    def test_an_ordinary_spell_reads_as_before(self, read, opening):
        lines = self._cast_then_leave_the_stack(
            card=a.GIANT_GROWTH,
            held_in=a.zone(a.HAND_2, "Hand", [201, 202], owner=2),
            spell=a.GIANT_GROWTH,
            lands_as=a.GIANT_GROWTH,
            category="Resolve",
            destination=a.zone(a.GRAVEYARD_2, "Graveyard", [], owner=2),
        )

        assert read([*opening, *lines]).recent_events == [
            "T5 you cast Giant Growth",
            "T5 Giant Growth resolved",
        ]

    def test_the_creature_cast_from_exile_after_its_adventure_reads_as_before(self, read, opening):
        lines = self._cast_then_leave_the_stack(
            card=a.ADVENTURER,
            held_in=a.zone(a.EXILE, "Exile", []),
            spell=a.ADVENTURER,
            lands_as=a.ADVENTURER,
            category="Resolve",
            destination=a.zone(a.BATTLEFIELD, "Battlefield", [210, 211, 212, 213, 214, 310]),
        )

        assert read([*opening, *lines]).recent_events == [
            "T5 you cast Bonecrusher Giant",
            "T5 Bonecrusher Giant resolved",
        ]

    def test_a_spell_hidden_on_the_stack_is_named_as_it_lands(self, read, opening):
        # A face-down spell: the stack object has no number this player is shown, so the name
        # comes from where it lands, as it did before.
        lines = self._cast_then_leave_the_stack(
            card=a.BEAR,
            held_in=a.zone(a.HAND_2, "Hand", [201, 202], owner=2),
            spell=0,
            lands_as=a.BEAR,
            category="Resolve",
            destination=a.zone(a.BATTLEFIELD, "Battlefield", [210, 211, 212, 213, 214, 310]),
        )

        assert read([*opening, *lines]).recent_events == [
            "T5 you cast Grizzly Bears",
            "T5 Grizzly Bears resolved",
        ]


class TestTheEndOfTheGame:
    def _conceded(self, winner: int) -> str:
        over = a.game_state(
            2,
            2,
            gameInfo={
                "matchID": "match-1",
                "stage": "GameStage_GameOver",
                "results": [
                    {
                        "scope": "MatchScope_Game",
                        "result": "ResultType_WinLoss",
                        "winningTeamId": winner,
                        "reason": "ResultReason_Concede",
                    }
                ],
            },
        )
        return a.gre_line(over)

    @pytest.mark.parametrize(
        ("winner", "expected"), [(1, "you lost (concede)"), (2, "you won (concede)")]
    )
    def test_the_result_is_reported_from_this_players_side(self, read, opening, winner, expected):
        result = read([*opening, self._conceded(winner)])

        assert result.status == "ok"
        assert result.in_progress is False
        assert result.result == expected

    def test_the_final_board_is_still_there_to_review(self, read, opening):
        result = read([*opening, self._conceded(1)])

        assert _names(result.you.hand) == ["Giant Growth", "Grizzly Bears"]

    def test_no_decision_is_pending_once_the_game_is_over(self, read, opening):
        intermission = a.request("IntermissionReq", 2, 2)
        stale = a.request("SelectNReq", 2, 2, selectNReq={"ids": [213]})

        result = read([*opening, self._conceded(1), a.gre_line(intermission, stale)])

        assert result.pending_decision is None


class TestASummarizedGame:
    """Arena logs a batch whose state is over its size limit as a summary, not as JSON.

    When that batch held the end of the game, the match room's final result is all that is left.
    """

    _SUMMARY_WARNING = "summarized"
    _ROOM_WARNING = "never logged this game's final state"

    @staticmethod
    def _priority() -> str:
        cast_bears = {"actionType": "ActionType_Cast", "grpId": a.BEAR, "instanceId": 202}
        return a.gre_line(
            a.request("ActionsAvailableReq", 1, 2, actionsAvailableReq={"actions": [cast_bears]})
        )

    @staticmethod
    def _completed(match_id: str | None, final_match_result) -> str:
        return a.room_line(
            match_id,
            2,
            "Brawl_Ladder",
            state_type="MatchCompleted",
            final_match_result=final_match_result,
        )

    def _summarized_end(self, opening: list[str], winner: int, reason: str) -> list[str]:
        """The shape of tool-issues #20: the game ends inside a summarized batch."""
        return [
            *opening,
            self._priority(),
            a.summary_lines((86, 256), (0, 0), (0, 6), requests=("IntermissionReq",)),
            self._completed("match-1", a.match_result("match-1", winner, reason)),
        ]

    @staticmethod
    def _with(result, text: str) -> list[str]:
        return [warning for warning in result.warnings if text in warning]

    @pytest.mark.parametrize(
        ("winner", "reason", "expected"),
        [(1, "Game", "you lost"), (2, "Concede", "you won (concede)")],
    )
    def test_the_match_rooms_result_ends_the_game(self, read, opening, winner, reason, expected):
        result = read(self._summarized_end(opening, winner, reason))

        assert result.status == "ok"
        assert result.in_progress is False
        assert result.result == expected
        assert result.pending_decision is None
        assert len(self._with(result, self._SUMMARY_WARNING)) == 1
        assert "1 batch " in self._with(result, self._SUMMARY_WARNING)[0]
        assert len(self._with(result, self._ROOM_WARNING)) == 1
        # The last state that was logged is still there to review.
        assert _names(result.you.hand) == ["Giant Growth", "Grizzly Bears"]

    def test_a_game_that_ended_in_the_log_keeps_its_own_result_and_warns_of_nothing(
        self, read, opening
    ):
        over = a.game_state(
            2,
            2,
            gameInfo={
                "matchID": "match-1",
                "stage": "GameStage_GameOver",
                "results": [
                    {
                        "scope": "MatchScope_Game",
                        "result": "ResultType_WinLoss",
                        "winningTeamId": 1,
                        "reason": "ResultReason_Concede",
                    }
                ],
            },
        )
        room = self._completed("match-1", a.match_result("match-1", 1, "Game"))

        result = read([*opening, a.gre_line(over), room])

        assert result.in_progress is False
        assert result.result == "you lost (concede)"
        assert result.warnings == []

    def test_a_summary_mid_game_warns_that_events_are_missing(self, read, opening):
        later = a.game_state(3, 2, players=[a.player(2, life=11)])

        result = read(
            [*opening, a.summary_lines((60, 3)), a.summary_lines((51, 0)), a.gre_line(later)]
        )

        assert result.in_progress is True
        assert result.result is None
        assert result.you.life == 11
        assert len(result.warnings) == 1
        assert "2 batches" in result.warnings[0]

    @pytest.mark.parametrize(
        ("game_match", "room_match"),
        [("match-1", "match-0"), ("match-1", None), (None, "match-1")],
        ids=["another-match", "room-without-id", "game-without-id"],
    )
    def test_a_room_not_known_to_be_this_games_match_is_not_used(
        self, read, game_match, room_match
    ):
        info = {"gameNumber": 1, "stage": "GameStage_Play"}
        if game_match is not None:
            info["matchID"] = game_match
        lines = [a.gre_line(a.connect(2)), a.gre_line(opening_state(gameInfo=info))]

        result = read([*lines, self._completed(room_match, a.match_result(room_match, 1))])

        assert result.in_progress is True
        assert result.result is None
        assert self._with(result, self._ROOM_WARNING) == []

    def test_a_summary_from_an_earlier_game_is_not_counted(self, read, opening):
        result = read(
            [
                *opening,
                a.summary_lines((70, 70)),
                a.gre_line(a.connect(2)),
                a.gre_line(opening_state()),
            ]
        )

        assert result.in_progress is True
        assert result.warnings == []

    @pytest.mark.parametrize(
        "final_match_result",
        [
            None,
            "complete",
            {"matchId": "match-1", "resultList": None},
            {"matchId": "match-1", "resultList": {"scope": "MatchScope_Game"}},
            {"matchId": "match-1", "resultList": [None, 5, "MatchScope_Game"]},
            {
                "matchId": "match-1",
                "resultList": [
                    {"scope": "MatchScope_Match", "winningTeamId": 1, "reason": "ResultReason_Game"}
                ],
            },
        ],
        ids=["null", "not-an-object", "null-list", "not-a-list", "no-objects", "no-game-scope"],
    )
    def test_a_misshapen_room_is_treated_as_absent(self, read, opening, final_match_result, caplog):
        result = read(
            [*opening, a.summary_lines((86, 256)), self._completed("match-1", final_match_result)]
        )

        assert result.status == "ok"
        assert result.in_progress is True
        assert result.result is None
        assert self._with(result, self._ROOM_WARNING) == []
        assert "unexpected shape" not in caplog.text


class TestMatchDetails:
    def test_the_event_name_comes_from_the_match_room(self, read, opening):
        assert read([a.room_line("match-1", 2, "Brawl_Ladder"), *opening]).event == "Brawl_Ladder"

    def test_a_room_from_an_earlier_match_is_not_used(self, read, opening):
        assert read([a.room_line("match-0", 2, "Old_Event"), *opening]).event is None

    def test_staleness_is_measured_from_the_newest_game_message(self, read):
        five_minutes_ago = int(time.time() * 1000) - 300_000
        lines = [a.gre_line(opening_state(), timestamp_ms=five_minutes_ago)]

        assert 299 <= read(lines).seconds_since_last_update <= 310


_HOUR_MS = 3_600_000


def _ended(game_state_id: int, seat: int, info: dict, winner: int) -> dict:
    """A state ending the game ``info`` describes, conceded by whoever is not ``winner``."""
    over = {
        **info,
        "stage": "GameStage_GameOver",
        "results": [
            {
                "scope": "MatchScope_Game",
                "result": "ResultType_WinLoss",
                "winningTeamId": winner,
                "reason": "ResultReason_Concede",
            }
        ],
    }
    return a.game_state(game_state_id, seat, gameInfo=over)


def _game(
    *,
    seat: int,
    match_id: str,
    event_id: str,
    your_life: int,
    gained: int,
    hours_ago: int,
    winner: int | None,
) -> list[str]:
    """One best-of-one game, its match room announced before the connect.

    The connect and the first state arrive in one batch, as in a real log. Every game reports
    its life gain under annotation id 80, as each game numbers its annotations afresh. A game
    with a ``winner`` ends in the log and its match room completes.
    """
    stamp = int(time.time() * 1000) - hours_ago * _HOUR_MS
    info = {"matchID": match_id, "gameNumber": 1, "stage": "GameStage_Play"}
    other = 1 if seat == 2 else 2
    players = [a.player(seat, life=your_life), a.player(other, life=20 - seat)]
    gain = a.game_state(
        2,
        seat,
        annotations=[a.annotation(80, ["ModifiedLife"], affected=[seat], life=gained)],
    )
    lines = [
        a.room_line(match_id, seat, event_id, state_type="Playing"),
        a.gre_line(
            a.connect(seat),
            opening_state(seat=seat, gameInfo=info, players=players),
            timestamp_ms=stamp,
        ),
        a.gre_line(gain, timestamp_ms=stamp),
    ]
    if winner is not None:
        lines += [
            a.gre_line(_ended(3, seat, info, winner), timestamp_ms=stamp),
            a.room_line(
                match_id,
                seat,
                event_id,
                state_type="MatchCompleted",
                final_match_result=a.match_result(match_id, winner, "Concede"),
            ),
        ]
    return lines


# Seat 2 won game one; seat 1 lost game two; game three, seat 2 again, is still going.
_GAME_1 = {
    "seat": 2,
    "match_id": "match-1",
    "event_id": "Standard_Ladder",
    "your_life": 11,
    "gained": 1,
    "hours_ago": 3,
    "winner": 2,
}
_GAME_2 = {
    "seat": 1,
    "match_id": "match-2",
    "event_id": "Historic_Play",
    "your_life": 12,
    "gained": 2,
    "hours_ago": 2,
    "winner": 2,
}
_GAME_3 = {
    "seat": 2,
    "match_id": "match-3",
    "event_id": "Brawl_Ladder",
    "your_life": 13,
    "gained": 3,
    "hours_ago": 1,
    "winner": None,
}


def _three_games() -> list[str]:
    return [*_game(**_GAME_1), *_game(**_GAME_2), *_game(**_GAME_3)]


class TestAnEarlierGame:
    """A review can ask for a game before the latest one in the log, counting back from it."""

    def test_the_latest_game_is_read_by_default_and_the_games_are_counted(self, read):
        result = read(_three_games())

        assert result.status == "ok"
        assert result.games_in_log == 3
        assert result.in_progress is True
        assert (result.you.life, result.opponent.life) == (13, 18)
        assert result.recent_events == ["T5 you gained 3 life"]
        assert result.event == "Brawl_Ladder"

    def test_the_game_before_the_latest_is_read_alone(self, read):
        result = read(_three_games(), games_back=1)

        assert result.status == "ok"
        assert result.games_in_log == 3
        # Seat 1 in this game: the Serra Angel is yours, the Grizzly Bears are theirs.
        assert (result.you.life, result.opponent.life) == (12, 19)
        assert _names(result.you.battlefield) == ["Serra Angel"]
        assert result.you.hand_count == 3
        assert result.recent_events == ["T5 you gained 2 life"]
        assert result.in_progress is False
        assert result.result == "you lost (concede)"
        assert result.warnings == []
        # Its age is its own last message's, not the next game's first.
        assert 7199 <= result.seconds_since_last_update <= 7210

    def test_each_game_lists_its_own_events_when_annotation_ids_repeat(self, read):
        lines = _three_games()

        events = [read(lines, games_back=back).recent_events for back in (0, 1, 2)]

        assert events == [
            ["T5 you gained 3 life"],
            ["T5 you gained 2 life"],
            ["T5 you gained 1 life"],
        ]

    def test_an_earlier_game_reads_its_own_match_room(self, read):
        # The next match's room is announced before that game connects, while this game is
        # still the latest.
        assert read(_three_games(), games_back=1).event == "Historic_Play"
        assert read(_three_games(), games_back=2).event == "Standard_Ladder"

    def test_an_earlier_game_of_three_ended_in_a_summary_takes_its_own_result_from_the_room(
        self, read
    ):
        def started(number: int) -> str:
            info = {"matchID": "bo3", "gameNumber": number, "stage": "GameStage_Play"}
            return a.gre_line(a.connect(2), opening_state(gameInfo=info))

        def ended(number: int, winner: int) -> str:
            info = {"matchID": "bo3", "gameNumber": number}
            return a.gre_line(_ended(2, 2, info, winner))

        def game_result(winner: int, reason: str) -> dict:
            return {
                "scope": "MatchScope_Game",
                "result": "ResultType_WinLoss",
                "winningTeamId": winner,
                "reason": f"ResultReason_{reason}",
            }

        final = {
            "matchId": "bo3",
            "resultList": [
                game_result(2, "Concede"),
                game_result(1, "Game"),
                game_result(1, "Game"),
                {**game_result(1, "Game"), "scope": "MatchScope_Match"},
            ],
        }
        lines = [
            a.room_line("bo3", 2, "Traditional_Ladder", state_type="Playing"),
            started(1),
            a.summary_lines((86, 256), (0, 0), requests=("IntermissionReq",)),
            started(2),
            ended(2, winner=1),
            started(3),
            ended(3, winner=1),
            a.room_line(
                "bo3",
                2,
                "Traditional_Ladder",
                state_type="MatchCompleted",
                final_match_result=final,
            ),
        ]

        result = read(lines, games_back=2)

        assert result.games_in_log == 3
        assert result.game_number == 1
        assert result.in_progress is False
        assert result.result == "you won (concede)"
        assert result.event == "Traditional_Ladder"
        assert len([w for w in result.warnings if "never logged" in w]) == 1
        assert len([w for w in result.warnings if "summarized 1 batch " in w]) == 1

    @pytest.mark.parametrize(
        ("games", "games_back"),
        [
            ((_GAME_1, _GAME_2), 2),
            ((_GAME_1, _GAME_2, _GAME_3), 3),
            ((_GAME_1, _GAME_2), sys.maxsize),
        ],
        ids=["two-games-two-back", "three-games-three-back", "past-the-largest-int"],
    )
    def test_a_game_the_log_does_not_hold_is_reported(self, read, games, games_back):
        lines = [line for game in games for line in _game(**game)]

        result = read(lines, games_back=games_back)

        assert result.status == "game_not_in_log"
        assert result.games_in_log == len(games)
        assert f"{len(games)} games" in result.message
        assert result.you is None

    @pytest.mark.parametrize(
        "lines", [[], [a.gre_line(a.connect(2))]], ids=["nothing", "a-connect-and-no-state"]
    )
    def test_a_log_with_no_game_counts_none(self, read, lines):
        result = read(lines)

        assert result.status == "no_game"
        assert result.games_in_log == 0

    def test_a_game_that_has_connected_but_sent_no_state_is_not_yet_the_latest(self, read, opening):
        result = read([*opening, a.gre_line(a.connect(1))])

        assert result.status == "ok"
        assert result.games_in_log == 1
        assert result.you.life == 20
        assert _names(result.you.hand) == ["Giant Growth", "Grizzly Bears"]

    def test_the_game_before_the_latest_reads_while_a_new_game_has_only_connected(self, read):
        lines = [*_game(**_GAME_1), *_game(**_GAME_2), a.gre_line(a.connect(1))]

        result = read(lines, games_back=1)

        assert result.status == "ok"
        assert result.games_in_log == 2
        assert result.recent_events == ["T5 you gained 1 life"]

    def test_an_earlier_game_whose_end_was_never_logged_is_over_with_no_result(self, read):
        # Game one of a best-of-three ended in a summarized batch; game two is under way, so the
        # match room has not completed and nothing says how game one ended.
        def started(number: int) -> str:
            info = {"matchID": "bo3", "gameNumber": number, "stage": "GameStage_Play"}
            return a.gre_line(a.connect(2), opening_state(gameInfo=info))

        lines = [
            a.room_line("bo3", 2, "Traditional_Ladder", state_type="Playing"),
            started(1),
            a.summary_lines((86, 256), (0, 0), requests=("IntermissionReq",)),
            started(2),
        ]

        earlier, latest = read(lines, games_back=1), read(lines)

        assert earlier.game_number == 1
        assert earlier.in_progress is False
        assert earlier.result is None
        assert earlier.pending_decision is None
        assert len([w for w in earlier.warnings if "never logged how this game ended" in w]) == 1
        assert latest.in_progress is True
        assert not [w for w in latest.warnings if "never logged" in w]

    def test_a_bad_message_ahead_of_a_connect_still_starts_the_next_game(
        self, read, opening, monkeypatch
    ):
        apply = GameTracker.apply

        def apply_or_break(self, message):
            if message.get("type") == "GREMessageType_Unseen":
                raise TypeError("a shape nobody has seen yet")
            apply(self, message)

        monkeypatch.setattr(GameTracker, "apply", apply_or_break)
        second = opening_state(
            seat=1, gameInfo={"matchID": "match-2", "gameNumber": 1, "stage": "GameStage_Play"}
        )
        lines = [*opening, a.gre_line({"type": "GREMessageType_Unseen"}, a.connect(1), second)]

        latest, earlier = read(lines), read(lines, games_back=1)

        assert (latest.games_in_log, latest.game_number) == (2, 1)
        # The first game is read whole and alone: seat 2, its hand untouched by the second.
        assert earlier.you.life == 20
        assert _names(earlier.you.hand) == ["Giant Growth", "Grizzly Bears"]

    def test_a_log_that_opens_mid_game_counts_that_game(self, read):
        second = opening_state(
            seat=1, gameInfo={"matchID": "match-2", "gameNumber": 1, "stage": "GameStage_Play"}
        )
        lines = [a.gre_line(opening_state()), a.gre_line(a.connect(1), second)]

        latest, earlier = read(lines), read(lines, games_back=1)

        assert (latest.games_in_log, earlier.games_in_log) == (2, 2)
        assert (latest.you.life, earlier.you.life) == (18, 20)


class TestCardText:
    def test_is_off_unless_asked_for(self, read, opening):
        assert read(opening).card_text == {}

    def test_covers_every_named_card_but_basic_lands(self, read, opening):
        card_text = read(opening, include_card_text=True).card_text

        assert sorted(card_text) == [
            "Bonesplitter",
            "Giant Growth",
            "Grizzly Bears",
            "Jadzia Dax",
            "Serra Angel",
        ]
        assert card_text["Serra Angel"] == "{3}{W}{W} | Creature — Angel | 4/4 | Flying / Vigilance"


class TestWhenTheGameCannotBeRead:
    def test_no_log(self, tmp_path: Path):
        result = read_game_state(log_path=tmp_path / "absent" / "Player.log")

        assert result.status == "log_not_found"
        assert LOG_PATH_ENV in result.message

    def test_logging_switched_off_says_how_to_switch_it_on(self, read):
        result = read([], detailed_logs=False)

        assert result.status == "detailed_logs_disabled"
        assert "Detailed Logs" in result.message

    def test_logging_on_but_no_game_played(self, read):
        assert read([]).status == "no_game"

    def test_a_game_in_the_log_wins_over_a_disabled_notice(self, read, opening):
        assert read(opening, detailed_logs=False).status == "ok"

    def test_without_a_card_database_cards_are_numbered_and_the_result_says_why(
        self, read, opening, tmp_path: Path
    ):
        result = read(opening, card_database=tmp_path / "absent.mtga")

        assert result.status == "ok"
        assert result.you.life == 20
        assert _names(result.you.hand) == [
            f"unknown card #{a.GIANT_GROWTH}",
            f"unknown card #{a.BEAR}",
        ]
        assert len(result.warnings) == 1
        assert "MTGA_INSTALL_DIR" in result.warnings[0]

    def test_a_card_the_database_does_not_know_is_numbered_and_flagged(self, read):
        state = opening_state()
        state["gameStateMessage"]["gameObjects"].append(a.card(202, a.UNKNOWN_CARD, a.HAND_2, 2))

        result = read([a.gre_line(a.connect(2)), a.gre_line(state)])

        assert _names(result.you.hand) == ["Giant Growth", f"unknown card #{a.UNKNOWN_CARD}"]
        assert result.warnings == [
            "Some cards are not in Arena's card database and are shown by number."
        ]


class TestTheServerVersion:
    """Every result says which build produced it, so a report of a wrong review can be placed."""

    def test_a_game_names_it(self, read, opening):
        assert read(opening).server_version == __version__

    @pytest.mark.parametrize(
        ("lines", "detailed_logs", "status"),
        [([], True, "no_game"), ([], False, "detailed_logs_disabled")],
    )
    def test_a_result_without_a_game_names_it(self, read, lines, detailed_logs, status):
        result = read(lines, detailed_logs=detailed_logs)

        assert result.status == status
        assert result.server_version == __version__
        assert result.games_in_log == 0

    def test_a_missing_log_names_it(self, tmp_path: Path):
        result = read_game_state(log_path=tmp_path / "absent" / "Player.log")

        assert (result.status, result.server_version) == ("log_not_found", __version__)

    def test_an_error_names_it(self, read, opening, monkeypatch):
        def broken(self, **_):
            raise TypeError("a shape nobody has seen yet")

        monkeypatch.setattr(SnapshotBuilder, "build", broken)

        result = read(opening)

        assert (result.status, result.server_version) == ("error", __version__)

    async def test_the_tool_sends_it_with_no_game(self, tmp_path: Path, card_database: Path):
        log = a.write_log(tmp_path / "Player.log", [])
        server = build_server(log_path=log, card_database=card_database)

        _, structured = await server.call_tool("read_game_state", {})

        assert structured["status"] == "no_game"
        assert structured["server_version"] == __version__


class TestFindingTheFiles:
    def test_the_log_override_is_used_alone(self, monkeypatch, tmp_path: Path):
        monkeypatch.setenv(LOG_PATH_ENV, str(tmp_path / "elsewhere.log"))

        assert locate.player_log_candidates() == [tmp_path / "elsewhere.log"]
        assert locate.find_player_log() is None

    def test_the_default_log_is_found_under_the_home_directory(self, monkeypatch, tmp_path: Path):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        default = locate.player_log_candidates()[0]
        assert default.is_relative_to(tmp_path)
        assert default.parts[-3:] == ("Wizards Of The Coast", "MTGA", "Player.log")
        default.parent.mkdir(parents=True)
        default.write_text("", encoding="utf-8")

        assert locate.find_player_log() == default

    def test_the_card_database_is_found_from_the_install_directory_the_log_names(
        self, opening, tmp_path: Path
    ):
        install = tmp_path / "Games" / "MTGA"
        raw = install / "MTGA_Data" / "Downloads" / "Raw"
        raw.mkdir(parents=True)
        a.build_card_database(raw / "Raw_CardDatabase_abc.mtga")
        log = a.write_log(tmp_path / "Player.log", opening, install_dir=install.as_posix())

        result = read_game_state(log_path=log)

        assert _names(result.you.hand) == ["Giant Growth", "Grizzly Bears"]
        assert result.warnings == []

    def test_the_card_database_override_naming_a_missing_file_finds_nothing(
        self, monkeypatch, tmp_path: Path
    ):
        monkeypatch.setenv(CARD_DATABASE_ENV, str(tmp_path / "absent.mtga"))

        assert locate.find_card_database(tmp_path) is None


class TestTellingLookalikesApart:
    """A reference to a card whose name is shared says which one, and that card says so too."""

    def _refs(self, views) -> list[tuple[str, int | None, int | None]]:
        return [(view.name, view.ref, view.count) for view in views if view.name == "Grizzly Bears"]

    def test_a_unique_name_is_referred_to_bare(self, read, opening):
        result = read(opening)

        bears, equipment = result.you.battlefield[0], result.you.battlefield[1]
        # The copy in hand cannot be equipped, so it does not make this one ambiguous.
        assert equipment.attached_to == "Grizzly Bears"
        assert bears.ref is None
        assert "ref" not in bears.model_dump()

    def test_a_target_names_the_right_one_of_two_same_named_creatures(self, read, opening):
        diff = a.game_state(
            2,
            2,
            zones=[
                a.zone(a.STACK, "Stack", [400]),
                a.zone(a.BATTLEFIELD, "Battlefield", [210, 211, 212, 213, 214, 310, 311]),
            ],
            gameObjects=[
                a.card(311, a.BEAR, a.BATTLEFIELD, 1, **a.stats(2, 2)),
                a.card(400, a.GIANT_GROWTH, a.STACK, 2),
            ],
            persistentAnnotations=[a.annotation(9, ["TargetSpec"], affector=400, affected=[311])],
        )

        result = read([*opening, a.gre_line(diff)])

        assert result.stack[0].targets == ["Grizzly Bears #311"]
        assert self._refs(result.opponent.battlefield) == [("Grizzly Bears", 311, None)]
        # Its own Bonesplitter points at yours, so yours is numbered as well.
        assert self._refs(result.you.battlefield) == [("Grizzly Bears", 213, None)]
        assert result.you.battlefield[1].attached_to == "Grizzly Bears #213"
        # Nothing points at the spell itself.
        assert result.stack[0].ref is None

    def test_interchangeable_copies_share_one_number_and_stay_merged(self, read, opening):
        diff = a.game_state(
            2,
            2,
            zones=[a.zone(a.BATTLEFIELD, "Battlefield", [210, 211, 212, 213, 214, 310, 311, 312])],
            gameObjects=[
                a.card(311, a.BEAR, a.BATTLEFIELD, 1, **a.stats(2, 2)),
                a.card(312, a.BEAR, a.BATTLEFIELD, 1, **a.stats(2, 2)),
            ],
        )
        choose = a.request(
            "SelectTargetsReq",
            2,
            2,
            selectTargetsReq={
                "targets": [
                    {
                        "targets": [
                            {"targetInstanceId": 213},
                            {"targetInstanceId": 311},
                            {"targetInstanceId": 312},
                        ]
                    }
                ]
            },
        )

        result = read([*opening, a.gre_line(diff, choose)])

        assert result.pending_decision.options == ["Grizzly Bears #213", "Grizzly Bears #311"]
        assert self._refs(result.opponent.battlefield) == [("Grizzly Bears", 311, 2)]

    def test_a_blocker_names_which_attacker_it_blocks(self, read, opening):
        diff = a.game_state(
            2,
            2,
            zones=[a.zone(a.BATTLEFIELD, "Battlefield", [210, 211, 212, 213, 214, 310, 311, 312])],
            gameObjects=[
                a.card(
                    311,
                    a.BEAR,
                    a.BATTLEFIELD,
                    1,
                    attackState="AttackState_Attacking",
                    **a.stats(2, 2),
                ),
                a.card(312, a.BEAR, a.BATTLEFIELD, 1, **a.stats(2, 2)),
                a.card(213, a.BEAR, a.BATTLEFIELD, 2, blockInfo={"attackerIds": [311]}),
            ],
        )

        result = read([*opening, a.gre_line(diff)])

        mine = next(view for view in result.you.battlefield if view.name == "Grizzly Bears")
        assert mine.blocking == ["Grizzly Bears #311"]
        theirs = [v for v in result.opponent.battlefield if v.name == "Grizzly Bears"]
        assert [(view.ref, view.flags) for view in theirs] == [(311, ["attacking"]), (None, [])]

    def _two_identical_opposing_bears(self, **attacker) -> dict:
        return {
            "zones": [
                a.zone(a.BATTLEFIELD, "Battlefield", [210, 211, 212, 213, 214, 310, 311, 312]),
                a.zone(a.STACK, "Stack", [400]),
            ],
            "gameObjects": [
                a.card(311, a.BEAR, a.BATTLEFIELD, 1, **attacker, **a.stats(2, 2)),
                a.card(312, a.BEAR, a.BATTLEFIELD, 1, **attacker, **a.stats(2, 2)),
                a.card(400, a.GIANT_GROWTH, a.STACK, 2),
            ],
        }

    def test_being_targeted_sets_one_of_two_identical_creatures_apart(self, read, opening):
        diff = a.game_state(
            2,
            2,
            **self._two_identical_opposing_bears(),
            persistentAnnotations=[a.annotation(9, ["TargetSpec"], affector=400, affected=[312])],
        )

        result = read([*opening, a.gre_line(diff)])

        assert result.stack[0].targets == ["Grizzly Bears #312"]
        assert self._refs(result.opponent.battlefield) == [
            ("Grizzly Bears", None, None),
            ("Grizzly Bears", 312, None),
        ]

    def test_being_blocked_sets_one_of_two_identical_attackers_apart(self, read, opening):
        fields = self._two_identical_opposing_bears(attackState="AttackState_Attacking")
        fields["gameObjects"].append(
            a.card(213, a.BEAR, a.BATTLEFIELD, 2, blockInfo={"attackerIds": [312]})
        )

        result = read([*opening, a.gre_line(a.game_state(2, 2, **fields))])

        mine = next(view for view in result.you.battlefield if view.name == "Grizzly Bears")
        assert mine.blocking == ["Grizzly Bears #312"]
        assert self._refs(result.opponent.battlefield) == [
            ("Grizzly Bears", None, None),
            ("Grizzly Bears", 312, None),
        ]

    def test_being_the_only_legal_choice_sets_one_of_two_identical_creatures_apart(
        self, read, opening
    ):
        choose = a.request(
            "SelectTargetsReq",
            2,
            2,
            selectTargetsReq={"targets": [{"targets": [{"targetInstanceId": 312}]}]},
        )
        diff = a.game_state(2, 2, **self._two_identical_opposing_bears())

        result = read([*opening, a.gre_line(diff, choose)])

        assert result.pending_decision.options == ["Grizzly Bears #312"]
        assert self._refs(result.opponent.battlefield) == [
            ("Grizzly Bears", None, None),
            ("Grizzly Bears", 312, None),
        ]

    def test_a_card_is_numbered_by_a_pointer_that_is_rendered_after_it(self, read, opening):
        # The opponent's Equipment sits on one of your two otherwise identical creatures; your
        # side is rendered before theirs.
        diff = a.game_state(
            2,
            2,
            zones=[
                a.zone(a.BATTLEFIELD, "Battlefield", [210, 211, 212, 213, 214, 215, 216, 310, 330])
            ],
            gameObjects=[
                a.card(215, a.BEAR, a.BATTLEFIELD, 2, **a.stats(2, 2)),
                a.card(216, a.BEAR, a.BATTLEFIELD, 2, **a.stats(2, 2)),
                a.card(330, a.EQUIPMENT, a.BATTLEFIELD, 1),
            ],
            persistentAnnotations=[a.annotation(9, ["Attachment"], affector=330, affected=[215])],
        )

        result = read([*opening, a.gre_line(diff)])

        theirs = next(view for view in result.opponent.battlefield if view.name == "Bonesplitter")
        assert theirs.attached_to == "Grizzly Bears #215"
        assert self._refs(result.you.battlefield) == [
            ("Grizzly Bears", 213, None),
            ("Grizzly Bears", 215, None),
            ("Grizzly Bears", None, None),
        ]


class TestAnUnexpectedLogShape:
    """Valid JSON of a shape the reader has never seen costs that field, not the game."""

    _LIFE_CHANGE = a.game_state(3, 2, players=[a.player(2, life=11)])

    @pytest.mark.parametrize(
        "line",
        [
            '{"greToClientEvent": null}',
            '{"greToClientEvent": []}',
            '{"greToClientEvent": {"greToClientMessages": null}}',
            '{"greToClientEvent": {"greToClientMessages": "none"}}',
            '{"greToClientEvent": {"greToClientMessages": [null, 5, "text"]}}',
            '{"matchGameRoomStateChangedEvent": null}',
            '{"matchGameRoomStateChangedEvent": "closed"}',
        ],
    )
    def test_an_event_with_no_usable_body_is_passed_over(self, read, opening, line, caplog):
        result = read([*opening, line, a.gre_line(self._LIFE_CHANGE)])

        assert result.status == "ok"
        assert result.you.life == 11
        assert _names(result.you.hand) == ["Giant Growth", "Grizzly Bears"]
        # Recognised as empty, not rescued by the reader's catch-all.
        assert "unexpected shape" not in caplog.text

    @pytest.mark.parametrize(
        "fields",
        [
            {"players": None, "zones": None, "gameObjects": None, "annotations": None},
            {"players": "x", "zones": 3, "gameObjects": {"a": 1}, "annotations": True},
            {"players": [None], "zones": [7], "gameObjects": ["x"], "annotations": [None]},
            {"persistentAnnotations": None, "diffDeletedPersistentAnnotationIds": None},
            {"persistentAnnotations": [5], "diffDeletedPersistentAnnotationIds": [[1], "2"]},
            {"diffDeletedInstanceIds": None},
            {"diffDeletedInstanceIds": [[213], {"id": 213}]},
            {"annotations": [{"id": 1, "type": None, "affectedIds": None, "details": None}]},
            {
                "annotations": [
                    {
                        "id": 1,
                        "type": ["AnnotationType_ZoneTransfer", "AnnotationType_DamageDealt"],
                        "affectedIds": 213,
                        "details": [None, {"key": "zone_src", "valueInt32": 31}],
                    }
                ]
            },
            {"annotations": [{"type": ["AnnotationType_ZoneTransfer"], "affectedIds": [[213]]}]},
        ],
    )
    def test_a_game_state_with_misshapen_fields_keeps_the_rest_of_the_game(
        self, read, opening, fields, caplog
    ):
        odd = a.game_state(2, 2, **fields)

        result = read([*opening, a.gre_line(odd), a.gre_line(self._LIFE_CHANGE)])

        assert "unexpected shape" not in caplog.text
        assert result.status == "ok"
        assert result.you.life == 11
        assert _names(result.you.battlefield) == [
            "Grizzly Bears",
            "Bonesplitter",
            "Forest",
            "Forest",
        ]

    @pytest.mark.parametrize(
        "overrides", [{"systemSeatIds": 2}, {"systemSeatIds": None}, {"gameStateId": "soon"}]
    )
    def test_a_message_with_a_misshapen_envelope_is_survived(self, read, opening, overrides):
        odd = {**a.game_state(2, 2), **overrides}
        request = {**a.request("ActionsAvailableReq", 2, 2), **overrides}

        result = read([*opening, a.gre_line(odd, request), a.gre_line(self._LIFE_CHANGE)])

        assert result.status == "ok"
        assert result.you.life == 11

    def test_null_where_the_board_expects_a_list_costs_only_that_detail(self, read):
        state = opening_state()
        message = state["gameStateMessage"]
        message["players"][1]["manaPool"] = None
        message["gameInfo"]["results"] = None
        message["gameObjects"][2]["cardTypes"] = None  # the first Forest
        message["persistentAnnotations"].append({"id": 8, "type": None})
        next(z for z in message["zones"] if z["zoneId"] == a.LIBRARY_1)["objectInstanceIds"] = None

        result = read([a.gre_line(a.connect(2)), a.gre_line(state)])

        assert result.status == "ok"
        assert result.opponent.library_count == 0
        assert result.you.library_count == 49
        assert "Forest" in _names(result.you.battlefield)

    def test_an_event_the_tracker_cannot_apply_costs_only_that_event(
        self, read, opening, monkeypatch
    ):
        def broken(self, document):
            raise TypeError("a shape nobody has seen yet")

        monkeypatch.setattr(GameTracker, "feed_room", broken)

        result = read([a.room_line("match-1", 2, "Brawl_Ladder"), *opening])

        assert result.status == "ok"
        assert result.event is None
        assert result.you.life == 20

    def test_a_board_that_cannot_be_rendered_is_an_error_status_not_an_exception(
        self, read, opening, monkeypatch
    ):
        def broken(self, **_):
            raise TypeError("a shape nobody has seen yet")

        monkeypatch.setattr(SnapshotBuilder, "build", broken)

        result = read(opening)

        assert result.status == "error"
        assert "a shape nobody has seen yet" in result.message
        assert result.games_in_log == 1


class TestARelativeCardDatabasePath:
    def test_the_override_may_be_relative_to_the_working_directory(
        self, monkeypatch, tmp_path: Path, opening
    ):
        a.build_card_database(tmp_path / "cards.mtga")
        log = a.write_log(tmp_path / "Player.log", opening)
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv(CARD_DATABASE_ENV, "cards.mtga")

        result = read_game_state(log_path=log)

        assert result.status == "ok"
        assert _names(result.you.hand) == ["Giant Growth", "Grizzly Bears"]
        assert result.warnings == []


class TestTheMcpTool:
    async def test_the_tool_is_registered_read_only(self, tmp_path: Path, card_database: Path):
        server = build_server(log_path=tmp_path / "Player.log", card_database=card_database)

        (tool,) = await server.list_tools()

        assert tool.name == "read_game_state"
        assert tool.annotations.readOnlyHint is True

    async def test_the_wire_result_leaves_out_everything_unset(
        self, opening, tmp_path: Path, card_database: Path
    ):
        log = a.write_log(tmp_path / "Player.log", opening)
        server = build_server(log_path=log, card_database=card_database)

        content, structured = await server.call_tool("read_game_state", {"recent_events": 0})

        assert json.loads(content[0].text) == structured
        assert structured["status"] == "ok"
        assert structured["opponent"]["hand_count"] == 3
        assert "hand" not in structured["opponent"]
        assert "stack" not in structured
        assert "null" not in content[0].text
        untapped_forest = structured["you"]["battlefield"][3]
        assert untapped_forest == {"name": "Forest"}

    async def test_the_tool_lists_fifty_events_unless_told_otherwise(
        self, opening, tmp_path: Path, card_database: Path
    ):
        ticks = [
            a.annotation(100 + n, ["ModifiedLife"], affector=310, affected=[2], life=-1)
            for n in range(60)
        ]
        lines = [*opening, a.gre_line(a.game_state(2, 2, annotations=ticks))]
        log = a.write_log(tmp_path / "Player.log", lines)
        server = build_server(log_path=log, card_database=card_database)

        _, by_default = await server.call_tool("read_game_state", {})
        _, asked = await server.call_tool("read_game_state", {"recent_events": 60})

        assert len(by_default["recent_events"]) == 50
        assert by_default["earlier_events"] == 10
        assert len(asked["recent_events"]) == 60
        assert "earlier_events" not in asked

    async def test_the_tool_reads_an_earlier_game_on_request(
        self, tmp_path: Path, card_database: Path
    ):
        log = a.write_log(tmp_path / "Player.log", [*_game(**_GAME_1), *_game(**_GAME_2)])
        server = build_server(log_path=log, card_database=card_database)

        _, structured = await server.call_tool("read_game_state", {"games_back": 1})

        assert structured["status"] == "ok"
        assert structured["games_in_log"] == 2
        assert structured["you"]["life"] == 11
        assert structured["recent_events"] == ["T5 you gained 1 life"]

    async def test_a_missing_log_is_a_status_not_an_error(self, tmp_path: Path):
        server = build_server(log_path=tmp_path / "Player.log")

        _, structured = await server.call_tool("read_game_state", {})

        assert structured["status"] == "log_not_found"
