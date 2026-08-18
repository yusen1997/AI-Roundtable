import unittest

from app.simulation.games.werewolf.agent import WerewolfAgent, WerewolfAgentAction
from app.simulation.games.werewolf.conversation import WerewolfConversationService
from app.simulation.games.werewolf.conversation_v5 import WerewolfConversationV5Controller
from app.simulation.games.werewolf.engine import WerewolfEngine
from app.simulation.games.werewolf.private_chat import WerewolfPrivateChatService
from app.simulation.games.werewolf.runner import WerewolfSimulationRunner
from app.simulation.games.werewolf.rules import WerewolfConfig


class ConversationAgent(WerewolfAgent):
    def __init__(self) -> None:
        self.inputs = []

    async def decide(self, input):
        self.inputs.append(input)
        targets = [
            number for number in [1, 2, 3, 4, 5]
            if number != input.seat_number
        ]
        return WerewolfAgentAction(
            action="vote" if "vote" in input.available_actions else "speak",
            target=targets[0] if "vote" in input.available_actions else None,
            metadata={"content": f"Seat {input.seat_number} final natural speech."},
        )

    async def speak(self, input, *, speech_type: str = "public"):
        self.inputs.append(input)
        latest = input.conversation_history[-1] if input.conversation_history else "no public context"
        if speech_type == "wolf":
            return f"Seat {input.seat_number}: I suggest discussing targets naturally."
        if speech_type == "private":
            return f"Seat {input.seat_number}: I answer God privately in natural language."
        return f"Seat {input.seat_number}: I respond naturally to {latest}."


def five_player_engine() -> WerewolfEngine:
    config = WerewolfConfig(
        players_count=5,
        roles={
            "werewolf": 1,
            "seer": 1,
            "witch": 1,
            "villager": 2,
        },
    )
    return WerewolfEngine(config).initialize()


class WerewolfConversationV5Tests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.engine = five_player_engine()
        self.agent = ConversationAgent()
        self.controller = WerewolfConversationV5Controller(
            self.engine,
            agent_factory=lambda seat: self.agent,
        )

    async def test_god_public_message_stored_and_visible_to_public_ai(self):
        result = await self.controller.god_public_message("天黑请闭眼。")

        self.assertEqual(result["message"]["message_type"], "GOD_MESSAGE")
        self.assertIn("天黑", WerewolfConversationService(self.engine).list_messages()[0].content)

        await self.controller.generate_public_speech(4)
        self.assertIn("天黑请闭眼", self.agent.inputs[-1].conversation_history[0])

    async def test_ai_public_speech_is_natural_language_and_sees_previous_speech(self):
        await self.controller.god_public_message("@Seat4 你先发言。")
        first = WerewolfConversationService(self.engine).list_messages()[-1]
        self.assertEqual(first.message_type, "PLAYER_SPEECH")
        self.assertNotIn("{", first.content)

        await self.controller.god_public_message("@Seat5 你接着说。")
        second_input = self.agent.inputs[-1]
        self.assertTrue(any("Seat 4" in item for item in second_input.conversation_history))

    async def test_wolf_chat_is_real_chat_and_invisible_to_villager(self):
        chat = self.controller.ensure_wolf_chat()
        self.controller.god_private_message(chat_id=chat.id, content="狼人请商量今晚杀谁。")
        messages = await self.controller.generate_wolf_chat_round()

        self.assertTrue(messages)
        self.assertIn("naturally", messages[0]["content"])
        with self.assertRaises(PermissionError):
            WerewolfPrivateChatService(self.engine).get_chat(chat.id, requester_seat=4)

    async def test_seer_and_witch_private_chat_are_isolated(self):
        seer_chat = self.controller.ensure_role_chat("seer")
        witch_chat = self.controller.ensure_role_chat("witch")
        self.assertEqual(seer_chat.participants, [2])
        self.assertEqual(witch_chat.participants, [3])

        self.controller.god_private_message(chat_id=seer_chat.id, content="今晚你想验谁？")
        await self.controller.generate_private_reply(chat_id=seer_chat.id, seat_number=2)
        with self.assertRaises(PermissionError):
            WerewolfPrivateChatService(self.engine).get_chat(seer_chat.id, requester_seat=3)
        with self.assertRaises(PermissionError):
            WerewolfPrivateChatService(self.engine).get_chat(witch_chat.id, requester_seat=2)

    async def test_soft_phase_does_not_block_god_interrupting_voting_with_speech(self):
        self.controller.set_soft_phase("voting")
        result = await self.controller.generate_public_speech(3)

        self.assertEqual(result["message_type"], "PLAYER_SPEECH")
        self.assertEqual(self.controller.snapshot()["soft_phase"], "voting")

    async def test_temporary_ordered_speaking_queue_can_next_skip_and_stop(self):
        snapshot = self.controller.start_queue(start_seat=4, direction="counter_clockwise")
        self.assertTrue(snapshot["temporary_queue"]["active"])
        self.assertEqual(snapshot["temporary_queue"]["current"], 4)

        next_result = await self.controller.queue_next_speaker()
        self.assertEqual(next_result["message"]["seat_number"], 4)

        skipped = self.controller.queue_skip()
        self.assertGreaterEqual(skipped["temporary_queue"]["current_index"], 2)

        stopped = self.controller.queue_stop()
        self.assertFalse(stopped["temporary_queue"]["active"])

    async def test_god_public_announcement_controls_public_knowledge(self):
        self.controller.record_wolf_kill(actor_seat=1, target=4)
        hidden_input = self.controller.public_agent_input_for_seat(5)
        self.assertNotIn(4, hidden_input.memory["publicly_announced_deaths"])
        self.assertFalse(any("4 died" in item for item in hidden_input.conversation_history))

        await self.controller.god_public_message("天亮了，昨晚4号死亡。")
        public_input = self.controller.public_agent_input_for_seat(5)
        self.assertIn(4, public_input.memory["publicly_announced_deaths"])
        self.assertTrue(any("4号死亡" in item for item in public_input.conversation_history))

    async def test_voting_only_records_votes_and_god_manually_marks_dead(self):
        await self.controller.collect_ai_votes()

        self.assertTrue(self.controller.snapshot()["vote_counts"])
        self.assertIn(4, self.engine.game_state.alive_players)

        self.controller.mark_dead(seat_number=4, reason="voted_out")
        self.assertIn(4, self.engine.game_state.dead_players)

    async def test_winner_detection_only_suggests_until_god_confirms(self):
        self.controller.mark_dead(seat_number=1, reason="manual")

        snapshot = self.controller.suggest_winner()
        self.assertEqual(snapshot["possible_winner"], "villager")
        self.assertFalse(self.engine.game_state.game_over)

        confirmed = self.controller.confirm_game_end()
        self.assertTrue(confirmed["game_end_confirmed"])
        self.assertTrue(self.engine.game_state.game_over)

    async def test_existing_auto_runner_still_constructs(self):
        runner = WerewolfSimulationRunner(self.engine, agent_factory=lambda seat: self.agent)

        self.assertEqual(runner.status, "idle")


class WerewolfConversationV5ApiTests(unittest.TestCase):
    def test_v5_api_god_message_and_snapshot(self):
        from fastapi.testclient import TestClient
        from main import app

        client = TestClient(app)
        created = client.post("/api/werewolf/create", json={"player_count": 5, "config": {
            "roles": {"werewolf": 1, "seer": 1, "witch": 1, "villager": 2}
        }})
        self.assertEqual(created.status_code, 200)
        simulation_id = created.json()["simulation_id"]

        message = client.post(
            f"/api/werewolf/{simulation_id}/conversation-v5/god-message",
            json={"content": "天黑请闭眼。"},
        )
        self.assertEqual(message.status_code, 200)

        state = client.get(f"/api/werewolf/{simulation_id}/state").json()
        self.assertIn("conversation_v5", state)
        self.assertEqual(state["conversation_v5"]["soft_phase"], "night")
