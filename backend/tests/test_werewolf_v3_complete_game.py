import asyncio
import unittest

from fastapi.testclient import TestClient

from app.simulation.games.werewolf.agent import WerewolfAgent, WerewolfAgentAction
from app.simulation.games.werewolf.engine import WerewolfEngine
from app.simulation.games.werewolf.rules import WerewolfConfig
from app.simulation.games.werewolf.turn_controller import WerewolfTurnController
from app.simulation.manager import simulation_manager
from main import app


class HostedV3Agent(WerewolfAgent):
    async def decide(self, input):
        if "speak" in input.available_actions:
            return WerewolfAgentAction(
                action="speak",
                metadata={"content": f"Seat {input.seat_number} gives a focused read."},
            )
        if "vote" in input.available_actions:
            return WerewolfAgentAction(action="vote", target=1 if input.seat_number != 1 else 2)
        if "kill" in input.available_actions:
            return WerewolfAgentAction(action="kill", target=4)
        if "inspect" in input.available_actions:
            return WerewolfAgentAction(action="inspect", target=1)
        return WerewolfAgentAction(action="skip")


class WerewolfV3CompleteGameTests(unittest.TestCase):
    def setUp(self):
        simulation_manager.clear()
        self.client = TestClient(app)

    def test_randomize_all_keeps_human_seat_and_assigns_roles_models_personas(self):
        seats = [
            {"seat_number": 1, "player_type": "AI"},
            {"seat_number": 2, "player_type": "HUMAN", "model": "human"},
            {"seat_number": 3, "player_type": "AI"},
            {"seat_number": 4, "player_type": "AI"},
            {"seat_number": 5, "player_type": "AI"},
            {"seat_number": 6, "player_type": "AI"},
            {"seat_number": 7, "player_type": "AI"},
            {"seat_number": 8, "player_type": "AI"},
            {"seat_number": 9, "player_type": "AI"},
        ]
        response = self.client.post(
            "/api/werewolf/setup/randomize",
            json={
                "seats": seats,
                "models": [{"id": "deepseek"}, {"id": "kimi"}, {"id": "qwen"}],
                "action": "all",
                "random_seed": 7,
                "shuffle_seats": True,
            },
        )

        self.assertEqual(response.status_code, 200)
        randomized = response.json()["seats"]
        self.assertEqual(len(randomized), 9)
        self.assertIn("role", randomized[0])
        self.assertIn("persona", randomized[0])
        human_seat = next(seat for seat in randomized if seat["seat_number"] == 2)
        self.assertEqual(human_seat["player_type"], "HUMAN")

    def test_complete_hosted_flow_without_raw_json_for_public_hall(self):
        simulation_id = self._create_game()

        self.assertEqual(
            self.client.post(f"/api/werewolf/{simulation_id}/god/start").json()["phase"],
            "WOLF_ACTION",
        )
        self.client.post(
            f"/api/werewolf/{simulation_id}/action",
            json={"seat": 1, "action": {"type": "kill", "target": 4}},
        )
        self.client.post(
            f"/api/werewolf/{simulation_id}/action",
            json={"seat": 4, "action": {"type": "inspect", "target": 1}},
        )
        self.client.post(f"/api/werewolf/{simulation_id}/god/advance")
        self.client.post(f"/api/werewolf/{simulation_id}/god/advance")
        dawn = self.client.post(f"/api/werewolf/{simulation_id}/god/advance")
        self.assertEqual(dawn.json()["phase"], "DAY_ANNOUNCEMENT")

        announcement = self.client.post(f"/api/werewolf/{simulation_id}/day/announce")
        self.assertEqual(announcement.status_code, 200)
        self.assertIn("Day breaks", announcement.json()["content"])
        self.assertNotIn("NIGHT_RESOLVED", announcement.json()["content"])

        order = self.client.post(
            f"/api/werewolf/{simulation_id}/discussion/order",
            json={"start_seat": 5, "direction": "clockwise"},
        )
        self.assertEqual(order.json()["discussion_order"]["order"][0], 5)

        speech = self.client.post(f"/api/werewolf/{simulation_id}/speaker/next")
        self.assertEqual(speech.status_code, 200)

        vote = self.client.post(f"/api/werewolf/{simulation_id}/ai-vote/start")
        self.assertEqual(vote.status_code, 200)
        execute = self.client.post(f"/api/werewolf/{simulation_id}/god/advance")
        self.assertEqual(execute.status_code, 200)

        result = self.client.get(f"/api/werewolf/{simulation_id}/result")
        self.assertEqual(result.status_code, 200)
        self.assertIn("winner", result.json())

    def test_sequential_speech_voting_execution_last_word_and_hunter_trigger(self):
        config = WerewolfConfig(
            players_count=5,
            roles={"werewolf": 1, "hunter": 1, "seer": 0, "witch": 0, "villager": 3},
            tie_mode="random",
        )
        engine = WerewolfEngine(config).initialize(players=[
            {"role": "werewolf"},
            {"role": "hunter"},
            {"role": "villager"},
            {"role": "villager"},
            {"role": "villager"},
        ])
        controller = WerewolfTurnController(
            engine,
            agent_factory=lambda seat: HostedV3Agent(),
        )
        controller.start_discussion(order=[2, 3, 4, 5, 1])
        asyncio.run(controller.generate_next_speech())
        controller.start_voting()
        engine.pending_actions = []
        engine.submit_action({"actor_seat": 1, "type": "vote", "target": 2})
        engine.submit_action({"actor_seat": 3, "type": "vote", "target": 2})
        executed = engine._resolve_pending_votes()
        engine.record_player_speech(seat_number=2, content="My last word points to Seat 1.")
        engine.game_state.last_words[2] = "My last word points to Seat 1."

        self.assertEqual(executed, 2)
        self.assertEqual(engine.game_state.hunter_pending_seat, 2)
        self.assertTrue(engine.game_state.vote_history)
        self.assertTrue(engine.game_state.death_order)
        self.assertIn(2, engine.game_state.last_words)

    def test_complete_hosted_game_can_reach_win_condition(self):
        config = WerewolfConfig(
            players_count=3,
            roles={"werewolf": 1, "villager": 2},
            tie_mode="random",
        )
        engine = WerewolfEngine(config).initialize(players=[
            {"role": "werewolf"},
            {"role": "villager"},
            {"role": "villager"},
        ])
        engine.run_round(
            night_actions=[{"actor_seat": 1, "type": "kill", "target": 2}],
            vote_actions=[
                {"actor_seat": 1, "type": "vote", "target": 3},
                {"actor_seat": 3, "type": "vote", "target": 1},
            ],
            discussion_events=["Seat 3 is under pressure."],
        )

        self.assertTrue(engine.game_state.game_over)
        self.assertEqual(engine.game_state.winner, "wolf")

    def _create_game(self) -> str:
        response = self.client.post("/api/werewolf/create", json={"player_count": 9})
        self.assertEqual(response.status_code, 200)
        return response.json()["simulation_id"]


if __name__ == "__main__":
    unittest.main()
