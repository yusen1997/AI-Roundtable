import asyncio
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.models.chat import ChatMessage
from app.simulation.games.werewolf.agent import WerewolfAgent, WerewolfAgentAction
from app.simulation.games.werewolf.engine import WerewolfEngine
from app.simulation.games.werewolf.llm_agent import LLMWerewolfAgent
from app.simulation.games.werewolf.memory import WerewolfMemoryStore
from app.simulation.games.werewolf.result import build_werewolf_result
from app.simulation.games.werewolf.role_persona import get_werewolf_role_persona
from app.simulation.games.werewolf.rules import WerewolfConfig
from app.simulation.games.werewolf.runner import WerewolfSimulationRunner
from app.simulation.manager import simulation_manager
from main import app


class FakeProvider:
    async def generate(self, messages, discussion_style="meeting"):
        self.messages = messages
        self.discussion_style = discussion_style
        return ChatMessage(
            role="assistant",
            speaker="Fake",
            content='{"action":"kill","target":2,"reason":"best target"}',
        )


class SpeechVoteAgent(WerewolfAgent):
    async def decide(self, input):
        if "speak" in input.available_actions:
            return WerewolfAgentAction(
                action="speak",
                metadata={"content": f"Seat {input.seat_number} gives public analysis."},
            )
        if "kill" in input.available_actions:
            return WerewolfAgentAction(action="kill", target=2)
        if "vote" in input.available_actions:
            target = 1 if input.seat_number != 1 else 3
            return WerewolfAgentAction(action="vote", target=target)
        return WerewolfAgentAction(action="skip")


def three_player_config():
    return WerewolfConfig(
        players_count=3,
        roles={"werewolf": 1, "villager": 2},
        tie_mode="random",
    )


class WerewolfAIV15Tests(unittest.TestCase):
    def setUp(self):
        simulation_manager.clear()

    def test_llm_agent_uses_provider_factory_and_parses_json_action(self):
        provider = FakeProvider()
        with patch(
            "app.simulation.games.werewolf.llm_agent.create_provider",
            return_value=provider,
        ) as create_provider:
            engine = WerewolfEngine(three_player_config()).initialize()
            agent_input = engine.agent_input_for_seat("seat-1")
            agent = LLMWerewolfAgent(model_id="deepseek")

            action = asyncio.run(agent.decide(agent_input))

        create_provider.assert_called_once()
        self.assertEqual(action.action, "kill")
        self.assertEqual(action.target, 2)
        self.assertIn("seat_number", provider.messages[0].content)

    def test_memory_isolation_does_not_expose_other_hidden_roles(self):
        engine = WerewolfEngine(WerewolfConfig.classic_9_player()).initialize()
        memory = engine.memory_store.visible_for_seat(4)

        self.assertEqual(memory.role, "seer")
        self.assertEqual(memory.teammates, [])
        serialized = memory.model_dump(mode="json")
        self.assertNotIn("roles", serialized)
        self.assertNotIn(1, memory.teammates)

    def test_role_persona_is_short_and_role_specific(self):
        wolf_persona = get_werewolf_role_persona("werewolf")
        seer_persona = get_werewolf_role_persona("seer")

        self.assertIn("Hide your identity", wolf_persona)
        self.assertIn("Find werewolves", seer_persona)
        self.assertLess(len(wolf_persona.split()), 40)

    def test_runner_night_action_and_winner_detection(self):
        engine = WerewolfEngine(three_player_config()).initialize()
        runner = WerewolfSimulationRunner(
            engine,
            agent_factory=lambda seat: SpeechVoteAgent(),
        )

        result = asyncio.run(runner.run())

        self.assertEqual(result.winner, "wolf")
        self.assertTrue(engine.game_state.game_over)
        event_types = [event.event_type for event in engine.game_state.event_history]
        self.assertIn("AUTO_NIGHT_ACTIONS_STARTED", event_types)
        self.assertIn("GAME_RESULT", event_types)

    def test_runner_discussion_event_and_vote_resolver(self):
        config = WerewolfConfig(
            players_count=5,
            roles={"werewolf": 1, "villager": 4},
            tie_mode="random",
        )
        engine = WerewolfEngine(config).initialize()
        runner = WerewolfSimulationRunner(
            engine,
            agent_factory=lambda seat: SpeechVoteAgent(),
        )

        asyncio.run(runner.run_night_cycle())
        asyncio.run(runner.run_day_cycle())

        event_types = [event.event_type for event in engine.game_state.event_history]
        self.assertIn("PLAYER_SPEECH", event_types)
        self.assertIn("VOTE_RESOLVED", event_types)

    def test_result_summary_contains_mvp_fields(self):
        engine = WerewolfEngine(three_player_config()).initialize()
        engine.end_game("wolf")

        result = build_werewolf_result(engine)

        self.assertEqual(result.winner, "wolf")
        self.assertIsNotNone(result.mvp_seat)
        self.assertIn("wolf", result.reason)

    def test_ai_game_api_start_and_status(self):
        client = TestClient(app)
        response = client.post(
            "/api/werewolf/create",
            json={
                "player_count": 3,
                "config": {"roles": {"werewolf": 1, "villager": 2}},
            },
        )
        self.assertEqual(response.status_code, 200)
        simulation_id = response.json()["simulation_id"]

        start = client.post(f"/api/werewolf/{simulation_id}/ai-game/start")
        self.assertEqual(start.status_code, 200)

        status = client.get(f"/api/werewolf/{simulation_id}/ai-game/status")
        self.assertEqual(status.status_code, 200)
        self.assertIn(status.json()["runner_status"], {"running", "completed", "failed"})

        events = client.get(f"/api/werewolf/{simulation_id}/events").json()
        event_types = [event["event_type"] for event in events]
        self.assertIn("AUTO_RUN_STARTED", event_types)


if __name__ == "__main__":
    unittest.main()
