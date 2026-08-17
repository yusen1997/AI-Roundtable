import asyncio
import unittest

from fastapi.testclient import TestClient

from app.simulation.games.werewolf.agent import WerewolfAgent, WerewolfAgentAction
from app.simulation.games.werewolf.rules import WerewolfConfig
from app.simulation.games.werewolf.engine import WerewolfEngine
from app.simulation.games.werewolf.turn_controller import WerewolfTurnController
from app.simulation.manager import simulation_manager
from main import app


class ScriptedPlayerAgent(WerewolfAgent):
    async def decide(self, input):
        if "speak" in input.available_actions:
            return WerewolfAgentAction(
                action="speak",
                metadata={
                    "content": (
                        f"Seat {input.seat_number} speaks with "
                        f"{len(input.conversation_history)} prior messages."
                    )
                },
            )
        if "vote" in input.available_actions:
            return WerewolfAgentAction(action="vote", target=1 if input.seat_number != 1 else 4)
        if "kill" in input.available_actions:
            return WerewolfAgentAction(action="kill", target=4)
        if "inspect" in input.available_actions:
            return WerewolfAgentAction(action="inspect", target=1)
        if "save" in input.available_actions:
            return WerewolfAgentAction(action="skip")
        return WerewolfAgentAction(action="skip")


def classic_engine():
    return WerewolfEngine(WerewolfConfig.classic_9_player()).initialize()


class WerewolfAIPlayerTests(unittest.TestCase):
    def setUp(self):
        simulation_manager.clear()

    def test_ai_speech_generation_creates_conversation_message(self):
        engine = classic_engine()
        controller = WerewolfTurnController(
            engine,
            agent_factory=lambda seat: ScriptedPlayerAgent(),
        )

        state = asyncio.run(controller.generate_next_speech())

        self.assertEqual(state.status, "COMPLETED")
        self.assertTrue(engine.conversation_messages)
        self.assertEqual(engine.conversation_messages[0].message_type, "PLAYER_SPEECH")
        self.assertEqual(engine.conversation_messages[0].seat_number, 1)

    def test_memory_isolation_in_agent_input(self):
        engine = classic_engine()
        seer_input = engine.agent_input_for_seat("seat-4")

        self.assertEqual(seer_input.role, "seer")
        self.assertEqual(seer_input.memory["role"], "seer")
        self.assertEqual(seer_input.memory["teammates"], [])
        self.assertNotIn("hidden_state", seer_input.memory)
        self.assertNotIn("God View", " ".join(seer_input.public_history))

    def test_ai_vote_generates_vote_cast_events(self):
        engine = classic_engine()
        controller = WerewolfTurnController(
            engine,
            agent_factory=lambda seat: ScriptedPlayerAgent(),
        )

        state = asyncio.run(controller.generate_votes())

        self.assertEqual(state.status, "COMPLETED")
        event_types = [event.event_type for event in engine.game_state.event_history]
        self.assertIn("VOTE_CAST", event_types)
        self.assertIn("ACTION_SUBMITTED", event_types)

    def test_night_action_goes_through_resolver(self):
        engine = classic_engine()
        controller = WerewolfTurnController(
            engine,
            agent_factory=lambda seat: ScriptedPlayerAgent(),
        )

        state = asyncio.run(controller.generate_night_actions())

        self.assertEqual(state.status, "COMPLETED")
        self.assertIn(4, state.last_result["killed_players"])
        event_types = [event.event_type for event in engine.game_state.event_history]
        self.assertIn("NIGHT_RESOLVED", event_types)

    def test_wolf_chat_shared_only_with_wolves(self):
        engine = classic_engine()
        controller = WerewolfTurnController(
            engine,
            agent_factory=lambda seat: ScriptedPlayerAgent(),
        )

        asyncio.run(controller.generate_night_actions())

        wolf_memory = engine.memory_store.visible_for_seat(2)
        villager_memory = engine.memory_store.visible_for_seat(7)
        self.assertTrue(wolf_memory.wolf_chat)
        self.assertEqual(villager_memory.wolf_chat, [])

    def test_thinking_event_and_human_seat_fallback(self):
        engine = classic_engine()
        controller = WerewolfTurnController(
            engine,
            agent_factory=lambda seat: ScriptedPlayerAgent(),
        )
        controller.set_player_type(seat_number=1, player_type="HUMAN")

        state = asyncio.run(controller.generate_next_speech())

        self.assertEqual(state.status, "WAITING")
        event_types = [event.event_type for event in engine.game_state.event_history]
        self.assertIn("HUMAN_TURN_WAITING", event_types)

        controller.set_player_type(seat_number=1, player_type="AI")
        asyncio.run(controller.generate_next_speech())
        event_types = [event.event_type for event in engine.game_state.event_history]
        self.assertIn("AI_THINKING", event_types)

    def test_ai_player_api_endpoints(self):
        client = TestClient(app)
        create = client.post("/api/werewolf/create", json={"player_count": 9})
        self.assertEqual(create.status_code, 200)
        simulation_id = create.json()["simulation_id"]

        discussion = client.post(f"/api/werewolf/{simulation_id}/discussion/start", json={})
        self.assertEqual(discussion.status_code, 200)

        speech = client.post(f"/api/werewolf/{simulation_id}/speaker/next")
        self.assertEqual(speech.status_code, 200)

        vote = client.post(f"/api/werewolf/{simulation_id}/ai-vote/start")
        self.assertEqual(vote.status_code, 200)

        night = client.post(f"/api/werewolf/{simulation_id}/night-action/start")
        self.assertEqual(night.status_code, 200)

        status = client.get(f"/api/werewolf/{simulation_id}/turn/status")
        self.assertEqual(status.status_code, 200)
        self.assertIn("status", status.json())


if __name__ == "__main__":
    unittest.main()
