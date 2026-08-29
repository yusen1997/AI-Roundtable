import unittest
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.simulation.games.werewolf.agent import WerewolfAgent, WerewolfAgentAction
from app.simulation.games.werewolf.conversation import WerewolfConversationService
from app.simulation.games.werewolf.conversation_v5 import WerewolfConversationV5Controller
from app.simulation.games.werewolf.engine import WerewolfEngine
from app.simulation.games.werewolf.llm_agent import LLMWerewolfAgent
from app.simulation.games.werewolf.private_chat import WerewolfPrivateChatService
from app.simulation.games.werewolf.runner import WerewolfSimulationRunner
from app.simulation.games.werewolf.rules import WerewolfConfig
from app.simulation.games.werewolf.scheduling import build_speaking_order
from app.models.chat import ChatMessage
from app.providers.openai_compatible import OpenAICompatibleProvider
from app.providers.claude_provider import ClaudeProvider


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


class ScriptedSpeechAgent(WerewolfAgent):
    def __init__(self, outcomes):
        self.outcomes = {
            seat: list(values)
            for seat, values in outcomes.items()
        }
        self.inputs = []

    async def decide(self, input):
        self.inputs.append(input)
        return WerewolfAgentAction(action="speak", metadata={"content": "fallback speech"})

    async def speak(self, input, *, speech_type: str = "public"):
        self.inputs.append(input)
        values = self.outcomes.get(input.seat_number, ["ok"])
        outcome = values.pop(0) if values else "ok"
        if isinstance(outcome, BaseException):
            raise outcome
        if outcome == "timeout":
            await asyncio.sleep(0.05)
            return "late"
        return outcome


class ReasoningLeakAgent(WerewolfAgent):
    async def decide(self, input):
        return WerewolfAgentAction(action="speak", metadata={
            "reasoning": "hidden chain of thought",
        })

    async def speak(self, input, *, speech_type: str = "public"):
        return "<think>secret plan</think><analysis>hidden analysis</analysis>Final visible speech."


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

    async def test_visible_context_filters_wolf_chat_from_non_wolves(self):
        chat = self.controller.ensure_wolf_chat()
        self.controller.god_private_message(chat_id=chat.id, content="Wolf secret target is Seat 5.")
        await self.controller.god_public_message("天亮了。")

        wolf_input = self.controller.public_agent_input_for_seat(1)
        witch_input = self.controller.public_agent_input_for_seat(3)
        villager_input = self.controller.public_agent_input_for_seat(4)

        self.assertTrue(any("Wolf secret target" in item for item in wolf_input.private_history))
        self.assertFalse(any("Wolf secret target" in item for item in witch_input.private_history))
        self.assertFalse(any("Wolf secret target" in item for item in villager_input.private_history))
        self.assertFalse(any("Wolf secret target" in str(event) for event in villager_input.memory.get("public_events", [])))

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

    async def test_god_to_seat_private_chat_isolated(self):
        seat3_chat = self.controller.ensure_seat_private_chat(3)
        self.controller.god_private_message(chat_id=seat3_chat.id, content="Only Seat 3 should know this.")

        seat3_input = self.controller.public_agent_input_for_seat(3)
        seat4_input = self.controller.public_agent_input_for_seat(4)

        self.assertTrue(any("Only Seat 3" in item for item in seat3_input.private_history))
        self.assertFalse(any("Only Seat 3" in item for item in seat4_input.private_history))

    async def test_context_inspector_reports_visibility_without_role_leak(self):
        wolf_chat = self.controller.ensure_wolf_chat()
        self.controller.god_private_message(chat_id=wolf_chat.id, content="Wolf-only message.")

        inspector = self.controller.context_inspector(4, include_messages=True)

        self.assertEqual(inspector["role"], "villager")
        self.assertFalse(inspector["visible_sources"]["Wolf Chat"]["visible"])
        self.assertFalse(any("Wolf-only message" in item for item in inspector["messages"]["private"]))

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

    async def test_queue_auto_continues_after_generation_failure(self):
        agent = ScriptedSpeechAgent({
            1: [RuntimeError("provider exploded")],
            2: ["Seat 2 succeeds."],
        })
        controller = WerewolfConversationV5Controller(
            self.engine,
            agent_factory=lambda seat: agent,
        )
        controller.state.temporary_queue.order = [1, 2]
        controller.state.temporary_queue.active = True

        result = await controller.queue_next_speaker()

        self.assertEqual(result["message"]["seat_number"], 2)
        self.assertEqual(result["failures"][0]["seat_number"], 1)
        self.assertIn(1, self.engine.game_state.alive_players)
        self.assertEqual(
            [message.seat_number for message in WerewolfConversationService(self.engine).list_messages()],
            [2],
        )
        event_types = [event.event_type for event in self.engine.game_state.event_history]
        self.assertIn("AI_GENERATION_FAILED", event_types)
        self.assertIn("AI_GENERATION_COMPLETED", event_types)

    async def test_failed_seat_can_speak_again_later(self):
        agent = ScriptedSpeechAgent({
            1: [RuntimeError("first fail"), "Seat 1 recovered."],
        })
        controller = WerewolfConversationV5Controller(
            self.engine,
            agent_factory=lambda seat: agent,
        )

        failed = await controller.generate_public_speech(1)
        recovered = await controller.generate_public_speech(1)

        self.assertTrue(failed["failed"])
        self.assertEqual(recovered["seat_number"], 1)
        self.assertIn("recovered", recovered["content"])
        self.assertIn(1, self.engine.game_state.alive_players)

    async def test_manual_dead_speech_allowed_but_queue_skips_dead(self):
        self.controller.mark_dead(seat_number=4, reason="test")

        manual = await self.controller.generate_public_speech(4, allow_dead=True)
        self.assertEqual(manual["seat_number"], 4)

        controller = WerewolfConversationV5Controller(
            self.engine,
            agent_factory=lambda seat: ScriptedSpeechAgent({5: ["Seat 5 alive speech."]}),
        )
        controller.state.temporary_queue.order = [4, 5]
        controller.state.temporary_queue.active = True

        result = await controller.queue_next_speaker()

        self.assertEqual(result["skipped_dead"], [4])
        self.assertEqual(result["message"]["seat_number"], 5)

    async def test_dead_seat_is_skipped_and_all_failed_stops_queue(self):
        self.controller.mark_dead(seat_number=1, reason="test")
        agent = ScriptedSpeechAgent({
            2: [RuntimeError("provider down")],
            3: [ValueError("empty response")],
        })
        controller = WerewolfConversationV5Controller(
            self.engine,
            agent_factory=lambda seat: agent,
        )
        controller.state.temporary_queue.order = [1, 2, 3]
        controller.state.temporary_queue.active = True

        result = await controller.queue_next_speaker()

        self.assertTrue(result["all_failed"])
        self.assertEqual(result["skipped_dead"], [1])
        self.assertFalse(result["v5"]["temporary_queue"]["active"])
        self.assertEqual(len(WerewolfConversationService(self.engine).list_messages()), 0)

    async def test_generation_timeout_records_failure_and_clears_context(self):
        agent = ScriptedSpeechAgent({1: ["timeout"]})
        controller = WerewolfConversationV5Controller(
            self.engine,
            agent_factory=lambda seat: agent,
            generation_timeout_seconds=0.01,
        )

        result = await controller.generate_public_speech(1)

        self.assertTrue(result["failed"])
        self.assertEqual(result["error_type"], "GENERATION_TIMEOUT")
        self.assertIn(1, self.engine.game_state.alive_players)

    async def test_generation_failure_is_not_visible_game_context(self):
        agent = ScriptedSpeechAgent({1: [RuntimeError("HTTP 400 provider error")]})
        controller = WerewolfConversationV5Controller(
            self.engine,
            agent_factory=lambda seat: agent,
        )

        await controller.generate_public_speech(1)
        input_for_seat_2 = controller.public_agent_input_for_seat(2)

        self.assertFalse(any("provider error" in item.lower() for item in input_for_seat_2.conversation_history))
        self.assertFalse(any(
            event.get("event_type") == "AI_GENERATION_FAILED"
            for event in input_for_seat_2.memory.get("public_events", [])
        ))

    async def test_reasoning_blocks_are_sanitized_before_public_save(self):
        controller = WerewolfConversationV5Controller(
            self.engine,
            agent_factory=lambda seat: ReasoningLeakAgent(),
        )

        result = await controller.generate_public_speech(1)

        self.assertEqual(result["content"], "Final visible speech.")
        stored = WerewolfConversationService(self.engine).list_messages()[-1]
        self.assertNotIn("secret plan", stored.content)
        self.assertNotIn("<think>", stored.content)

    async def test_reasoning_only_action_is_treated_as_generation_failure(self):
        agent = ReasoningLeakAgent()
        controller = WerewolfConversationV5Controller(
            self.engine,
            agent_factory=lambda seat: agent,
        )

        result = await controller._generate_natural_speech(
            self.engine.get_seat_by_number(1),
            speech_type="public",
            current_phase="discussion",
        ) if False else await controller.generate_public_speech(1)

        self.assertEqual(result["content"], "Final visible speech.")

        class DecideOnlyReasoning(WerewolfAgent):
            async def decide(self, input):
                return WerewolfAgentAction(action="speak", metadata={"reasoning": "hidden only"})

        failing_controller = WerewolfConversationV5Controller(
            self.engine,
            agent_factory=lambda seat: DecideOnlyReasoning(),
        )
        failed = await failing_controller.generate_public_speech(2)
        self.assertTrue(failed["failed"])

    async def test_plain_god_announcement_does_not_trigger_all_players(self):
        result = await self.controller.god_public_message("天黑请闭眼。")

        self.assertEqual(result["generated_messages"], [])
        self.assertEqual(result["v5"]["detected_instruction"]["type"], "none")

    async def test_god_instruction_can_trigger_vote_for_selected_alive_seats(self):
        result = await self.controller.god_public_message("@2号 @4号 开始投票")

        self.assertEqual(result["v5"]["detected_instruction"]["type"], "vote")
        self.assertEqual(result["v5"]["vote_voters"], [2, 4])
        self.assertTrue(result["generated_messages"][0]["vote_result"]["votes"])

    async def test_private_and_wolf_generation_failures_do_not_create_fake_messages(self):
        agent = ScriptedSpeechAgent({1: [RuntimeError("wolf fail")]})
        controller = WerewolfConversationV5Controller(
            self.engine,
            agent_factory=lambda seat: agent,
        )
        chat = controller.ensure_wolf_chat()

        result = await controller.generate_private_reply(chat_id=chat.id, seat_number=1)

        self.assertTrue(result["failed"])
        self.assertEqual(WerewolfPrivateChatService(self.engine).get_chat(chat.id, god=True).messages, [])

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

    async def test_dead_public_speech_is_skipped_without_provider_call(self):
        self.controller.mark_dead(seat_number=4, reason="test")
        before_inputs = len(self.agent.inputs)

        result = await self.controller.generate_public_speech(4)

        self.assertTrue(result["skipped"])
        self.assertEqual(result["status"], "SKIPPED")
        self.assertEqual(before_inputs, len(self.agent.inputs))

    async def test_speaking_order_skips_dead_start_by_direction(self):
        self.controller.mark_dead(seat_number=3, reason="test")
        alive = self.engine.game_state.alive_players

        self.assertEqual(
            build_speaking_order(alive, start_seat=3, direction="clockwise"),
            [4, 5, 1, 2],
        )
        self.assertEqual(
            build_speaking_order(alive, start_seat=3, direction="counter_clockwise"),
            [2, 1, 5, 4],
        )

    async def test_vote_session_does_not_accumulate_repeated_ai_vote(self):
        self.controller.start_vote_collection()
        first = await self.controller.collect_ai_votes()
        inputs_after_first = len(self.agent.inputs)
        second = await self.controller.collect_ai_votes()

        self.assertEqual(first["vote_session_id"], second["vote_session_id"])
        self.assertEqual(sum(second["vote_counts"].values()), len(self.engine.game_state.alive_players))
        self.assertEqual(inputs_after_first, len(self.agent.inputs))

    async def test_new_vote_session_clears_previous_counts(self):
        self.controller.start_vote_collection(voters=[1, 2])
        first = await self.controller.collect_ai_votes(voters=[1, 2])
        self.controller.start_vote_collection(voters=[3])
        second = await self.controller.collect_ai_votes(voters=[3])

        self.assertNotEqual(first["vote_session_id"], second["vote_session_id"])
        self.assertLessEqual(sum(second["vote_counts"].values()), 1)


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

    def test_v5_api_private_chat_context_and_vote_voters(self):
        from fastapi.testclient import TestClient
        from main import app

        client = TestClient(app)
        created = client.post("/api/werewolf/create", json={"player_count": 5, "config": {
            "roles": {"werewolf": 1, "seer": 1, "witch": 1, "villager": 2}
        }})
        simulation_id = created.json()["simulation_id"]

        private_chat = client.post(
            f"/api/werewolf/{simulation_id}/conversation-v5/private-chat/seat/3",
        )
        self.assertEqual(private_chat.status_code, 200)
        self.assertEqual(private_chat.json()["chat_type"], "private:seat3")

        hunter_chat = client.post(
            f"/api/werewolf/{simulation_id}/conversation-v5/role-chat/hunter",
        )
        self.assertEqual(hunter_chat.status_code, 400)

        inspector = client.get(
            f"/api/werewolf/{simulation_id}/conversation-v5/context-inspector/3",
        )
        self.assertEqual(inspector.status_code, 200)
        self.assertEqual(inspector.json()["seat_number"], 3)
        self.assertIn("visible_sources", inspector.json())

        vote_start = client.post(
            f"/api/werewolf/{simulation_id}/conversation-v5/vote/start",
            json={"voters": [2, 4]},
        )
        self.assertEqual(vote_start.status_code, 200)
        self.assertEqual(vote_start.json()["vote_voters"], [2, 4])


class WerewolfTokenPolicyTests(unittest.IsolatedAsyncioTestCase):
    def make_provider(self, *, name="ChatGPT", model="gpt-5"):
        provider = object.__new__(OpenAICompatibleProvider)
        provider.name = name
        provider.system_prompt = "Werewolf test prompt."
        provider.model = model
        provider.temperature = 0.7
        provider.api_key_configured = True
        provider.omit_output_token_parameter = True
        calls = []

        async def create(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content="OK"),
                        finish_reason="stop",
                    )
                ],
                usage=SimpleNamespace(
                    prompt_tokens=1,
                    completion_tokens=1,
                    total_tokens=2,
                ),
            )

        provider.client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=create),
            ),
        )
        return provider, calls

    async def test_werewolf_openai_compatible_omits_token_parameter(self):
        provider, calls = self.make_provider(name="DeepSeek", model="deepseek-chat")

        await provider.generate([ChatMessage(role="user", content="Speak.")])

        self.assertNotIn("max_tokens", calls[0])
        self.assertNotIn("max_completion_tokens", calls[0])

    async def test_werewolf_chatgpt_omits_max_completion_tokens(self):
        provider, calls = self.make_provider(name="ChatGPT", model="gpt-5")

        await provider.generate([ChatMessage(role="user", content="Speak.")])

        self.assertNotIn("max_tokens", calls[0])
        self.assertNotIn("max_completion_tokens", calls[0])

    async def test_llm_werewolf_agent_marks_provider_to_omit_token_budget(self):
        provider = SimpleNamespace(generate=AsyncMock(return_value=ChatMessage(
            role="assistant",
            speaker="ChatGPT",
            content="natural speech",
        )))
        with patch(
            "app.simulation.games.werewolf.llm_agent.create_provider",
            return_value=provider,
        ):
            agent = LLMWerewolfAgent(model_id="openai", request_timeout_seconds=1)
            await agent.speak(self._agent_input())

        self.assertTrue(provider.omit_output_token_parameter)
        self.assertTrue(provider.werewolf_mode)

    async def test_werewolf_claude_uses_required_max_tokens(self):
        provider = object.__new__(ClaudeProvider)
        provider.name = "Claude"
        provider.system_prompt = "Werewolf test prompt."
        provider.model = "claude-sonnet"
        provider.temperature = 0.7
        provider.max_tokens = None
        provider.omit_output_token_parameter = True
        provider.werewolf_mode = True

        self.assertEqual(provider._configured_max_tokens(), 8000)

    @staticmethod
    def _agent_input():
        from app.simulation.models import InformationContext
        from app.simulation.games.werewolf.agent import WerewolfAgentInput

        return WerewolfAgentInput(
            seat_id="seat-1",
            seat_number=1,
            role="werewolf",
            visible_information=InformationContext(public_information=[], private_information={}, visible_to=["seat-1"]),
            public_history=[],
            conversation_history=[],
            private_information=[],
            private_history=[],
            memory={},
            available_actions=["speak"],
            current_phase="discussion",
        )
