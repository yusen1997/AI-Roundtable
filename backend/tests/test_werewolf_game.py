import unittest
from collections import Counter

from app.simulation.games.werewolf.actions import WerewolfAction
from app.simulation.games.werewolf.engine import WerewolfEngine
from app.simulation.games.werewolf.resolver import WerewolfRuleResolver
from app.simulation.games.werewolf.rules import WerewolfConfig


class WerewolfGameV1Tests(unittest.TestCase):
    def test_classic_9_initialization_role_counts(self):
        engine = WerewolfEngine.classic_9_player()
        engine.initialize()

        role_counts = Counter(seat.role for seat in engine.seats)

        self.assertEqual(len(engine.seats), 9)
        self.assertEqual(role_counts["werewolf"], 3)
        self.assertEqual(role_counts["villager"], 3)
        self.assertEqual(role_counts["seer"], 1)
        self.assertEqual(role_counts["witch"], 1)
        self.assertEqual(role_counts["hunter"], 1)
        self.assertEqual(engine.game_state.alive_players, list(range(1, 10)))
        self.assertEqual(engine.game_state.phase, "wolf_action")

    def test_information_isolation_wolf_cannot_see_god_roles(self):
        engine = WerewolfEngine.classic_9_player()
        engine.initialize()

        wolf_input = engine.agent_input_for_seat("seat-1")
        seer_input = engine.agent_input_for_seat("seat-4")
        wolf_private = "\n".join(wolf_input.private_information)
        seer_private = "\n".join(seer_input.private_information)

        self.assertIn("Your role is Werewolf", wolf_private)
        self.assertIn("Wolf team seats", wolf_private)
        self.assertNotIn("Seer", wolf_private)
        self.assertNotIn("Witch", wolf_private)
        self.assertIn("Your role is Seer", seer_private)
        self.assertNotIn("Wolf team seats", seer_private)

    def test_mock_actions_run_night_day_and_second_night(self):
        engine = WerewolfEngine.classic_9_player()
        engine.initialize()

        night_one_deaths = engine.run_night([
            {"actor_seat": 1, "type": "kill", "target": 5},
            {"actor_seat": 2, "type": "kill", "target": 5},
            {"actor_seat": 3, "type": "kill", "target": 6},
            {"actor_seat": 4, "type": "inspect", "target": 1},
            {"actor_seat": 5, "type": "skip"},
        ])
        executed = engine.run_day([
            {"actor_seat": 1, "type": "vote", "target": 4},
            {"actor_seat": 2, "type": "vote", "target": 4},
            {"actor_seat": 3, "type": "vote", "target": 4},
            {"actor_seat": 4, "type": "vote", "target": 1},
            {"actor_seat": 6, "type": "vote", "target": 1},
        ], discussion_events=["Day 1 discussion completed"])
        night_two_deaths = engine.run_night([
            WerewolfAction(actor_seat=1, action_type="kill", target_seat=6),
            WerewolfAction(actor_seat=2, action_type="kill", target_seat=6),
            WerewolfAction(actor_seat=3, action_type="kill", target_seat=6),
        ])

        self.assertEqual(night_one_deaths, [5])
        self.assertEqual(executed, 4)
        self.assertEqual(night_two_deaths, [6])
        self.assertIn(5, engine.game_state.dead_players)
        self.assertIn(4, engine.game_state.executed_players)
        self.assertEqual(engine.game_state.day_number, 3)
        self.assertIn(
            "NIGHT_RESOLVED",
            [event.event_type for event in engine.game_state.event_history],
        )
        self.assertIn(
            "PLAYER_EXECUTED",
            [event.event_type for event in engine.game_state.event_history],
        )

    def test_win_condition_villagers_when_all_wolves_dead(self):
        config = WerewolfConfig(
            players_count=3,
            roles={"werewolf": 1, "seer": 1, "villager": 1},
        )
        engine = WerewolfEngine(config)
        engine.initialize()

        engine.execute_player(1)
        result = engine.check_win()

        self.assertEqual(result, {"winner": "villager"})
        self.assertTrue(engine.game_state.game_over)
        self.assertEqual(engine.game_state.winner, "villager")

    def test_win_condition_wolves_when_equal_or_more_than_villagers(self):
        config = WerewolfConfig(
            players_count=3,
            roles={"werewolf": 1, "seer": 1, "villager": 1},
        )
        engine = WerewolfEngine(config)
        engine.initialize()

        engine.kill_player(2)
        result = engine.check_win()

        self.assertEqual(result, {"winner": "wolf"})
        self.assertTrue(engine.game_state.game_over)
        self.assertEqual(engine.game_state.winner, "wolf")

    def test_vote_tie_no_execute(self):
        resolver = WerewolfRuleResolver(tie_mode="no_execute")
        result = resolver.resolve_votes([
            WerewolfAction(actor_seat=1, action_type="vote", target_seat=2),
            WerewolfAction(actor_seat=2, action_type="vote", target_seat=1),
        ])

        self.assertIsNone(result.executed_player)
        self.assertEqual(result.tied_targets, [1, 2])

    def test_witch_save_prevents_wolf_kill_and_poison_adds_death(self):
        resolver = WerewolfRuleResolver()
        result = resolver.resolve_night([
            WerewolfAction(actor_seat=1, action_type="kill", target_seat=5),
            WerewolfAction(actor_seat=7, action_type="save", target_seat=5),
            WerewolfAction(actor_seat=7, action_type="poison", target_seat=2),
        ])

        self.assertEqual(result.killed_players, [2])
        self.assertEqual(result.saved_player, 5)
        self.assertEqual(result.poisoned_player, 2)

    def test_event_log_contains_full_replay_events(self):
        engine = WerewolfEngine.classic_9_player()
        engine.initialize()
        engine.run_night([
            {"actor_seat": 1, "type": "kill", "target": 5},
            {"actor_seat": 4, "type": "inspect", "target": 1},
        ])
        engine.run_day([
            {"actor_seat": 1, "type": "vote", "target": 4},
            {"actor_seat": 2, "type": "vote", "target": 4},
            {"actor_seat": 3, "type": "vote", "target": 4},
        ])

        event_types = [event.event_type for event in engine.game_state.event_history]

        self.assertIn("GAME_STARTED", event_types)
        self.assertIn("ROLE_ASSIGNED", event_types)
        self.assertIn("NIGHT_STARTED", event_types)
        self.assertIn("wolf_kill", event_types)
        self.assertIn("seer_inspect", event_types)
        self.assertIn("player_dead", event_types)
        self.assertIn("vote", event_types)
        self.assertIn("PLAYER_EXECUTED", event_types)


if __name__ == "__main__":
    unittest.main()
