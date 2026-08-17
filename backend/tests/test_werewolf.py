import unittest
from collections import Counter

from app.simulation.games.werewolf.engine import WerewolfEngine
from app.simulation.games.werewolf.phases import PhaseManager
from app.simulation.games.werewolf.prompts import WerewolfAgentAction
from app.simulation.games.werewolf.roles import standard_werewolf_roles
from app.simulation.games.werewolf.rules import WerewolfConfig


class WerewolfPluginTests(unittest.TestCase):
    def test_standard_roles_use_generic_role_system(self):
        roles = standard_werewolf_roles()

        self.assertEqual(roles["werewolf"].team, "wolf")
        self.assertEqual(roles["villager"].team, "village")
        self.assertEqual(roles["seer"].abilities, ["check_alignment"])
        self.assertEqual(roles["witch"].information_visibility, "private")
        self.assertEqual(roles["hunter"].visibility, "private")

    def test_create_classic_9_player_game_and_assign_roles(self):
        engine = WerewolfEngine.classic_9_player()
        engine.initialize_game()

        role_counts = Counter(seat.role for seat in engine.seats)

        self.assertEqual(engine.config.players_count, 9)
        self.assertEqual(len(engine.seats), 9)
        self.assertEqual(role_counts["werewolf"], 3)
        self.assertEqual(role_counts["seer"], 1)
        self.assertEqual(role_counts["witch"], 1)
        self.assertEqual(role_counts["hunter"], 1)
        self.assertEqual(role_counts["villager"], 3)
        self.assertEqual(engine.simulation.status, "running")
        self.assertEqual(engine.state.current_phase, "wolf_action")
        self.assertIn(
            "GAME_STARTED",
            [event.event_type for event in engine.events],
        )

    def test_config_rejects_mismatched_role_count(self):
        with self.assertRaisesRegex(ValueError, "players_count"):
            WerewolfConfig(
                players_count=9,
                roles={"werewolf": 3, "villager": 3},
            )

    def test_private_information_is_isolated_by_seat(self):
        engine = WerewolfEngine.classic_9_player()
        engine.initialize_game()

        seat_one = engine.visible_information_for_seat("seat-1")
        seat_two = engine.visible_information_for_seat("seat-2")

        self.assertEqual(seat_one.visible_to, ["seat-1"])
        self.assertEqual(seat_two.visible_to, ["seat-2"])
        self.assertIn("seat-1", seat_one.private_information)
        self.assertNotIn("seat-2", seat_one.private_information)
        self.assertIn("seat-2", seat_two.private_information)
        self.assertNotIn("seat-1", seat_two.private_information)
        self.assertTrue(
            seat_one.public_information[0].startswith("Current phase:")
        )

    def test_phase_transition_and_events(self):
        engine = WerewolfEngine.classic_9_player()
        engine.initialize_game()

        self.assertEqual(engine.state.current_phase, "wolf_action")
        engine.advance_phase()
        self.assertEqual(engine.state.current_phase, "seer_action")
        engine.advance_phase()
        self.assertEqual(engine.state.current_phase, "witch_action")
        engine.advance_phase()
        self.assertEqual(engine.state.current_phase, "announce_death")
        engine.advance_phase()
        self.assertEqual(engine.state.current_phase, "discussion")
        engine.advance_phase()
        self.assertEqual(engine.state.current_phase, "voting")

        self.assertIn(
            "VOTE_STARTED",
            [event.event_type for event in engine.events],
        )

    def test_agent_input_and_action_contract(self):
        engine = WerewolfEngine.classic_9_player()
        engine.initialize_game()

        agent_input = engine.agent_input_for_seat("seat-1")
        action = WerewolfAgentAction(action="kill", target=3)

        self.assertEqual(agent_input.current_phase, "wolf_action")
        self.assertEqual(agent_input.available_actions, ["kill"])
        self.assertEqual(action.model_dump(), {
            "action": "kill",
            "target": 3,
            "metadata": {},
        })

    def test_phase_manager_rejects_unknown_phase(self):
        manager = PhaseManager()

        with self.assertRaisesRegex(ValueError, "Unknown Werewolf phase"):
            manager.set_phase("unknown")


if __name__ == "__main__":
    unittest.main()
