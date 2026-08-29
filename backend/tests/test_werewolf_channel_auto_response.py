import asyncio
import unittest

from app.simulation.games.werewolf.agent import WerewolfAgent, WerewolfAgentAction
from app.simulation.games.werewolf.conversation import WerewolfConversationService
from app.simulation.games.werewolf.conversation_v5 import WerewolfConversationV5Controller
from app.simulation.games.werewolf.engine import WerewolfEngine
from app.simulation.games.werewolf.private_chat import WerewolfPrivateChatService
from app.simulation.games.werewolf.rules import WerewolfConfig
from app.providers.errors import InvalidRequestError


class ChannelAgent(WerewolfAgent):
    def __init__(self, outcomes=None, delay: float = 0) -> None:
        self.outcomes = {
            seat: list(values)
            for seat, values in (outcomes or {}).items()
        }
        self.inputs = []
        self.delay = delay

    async def decide(self, input):
        self.inputs.append(input)
        return WerewolfAgentAction(action="speak", metadata={"content": f"Seat {input.seat_number} decides."})

    async def speak(self, input, *, speech_type: str = "public"):
        self.inputs.append(input)
        if self.delay:
            await asyncio.sleep(self.delay)
        values = self.outcomes.get(input.seat_number, [])
        if values:
            outcome = values.pop(0)
            if isinstance(outcome, BaseException):
                raise outcome
            return outcome
        return f"Seat {input.seat_number} replies in {speech_type}."


def channel_engine() -> WerewolfEngine:
    roles = [
        "villager",
        "werewolf",
        "villager",
        "seer",
        "werewolf",
        "witch",
        "villager",
        "werewolf",
    ]
    config = WerewolfConfig(
        players_count=8,
        roles={
            "werewolf": 3,
            "seer": 1,
            "witch": 1,
            "villager": 3,
        },
    )
    players = [
        {
            "model": "mock",
            "ai_model": "mock",
            "provider": "mock",
            "persona": "analyst",
            "role": role,
            "player_type": "AI",
        }
        for role in roles
    ]
    return WerewolfEngine(config).initialize(players=players)


class WerewolfChannelAutoResponseTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.engine = channel_engine()
        self.agent = ChannelAgent()
        self.controller = WerewolfConversationV5Controller(
            self.engine,
            agent_factory=lambda seat: self.agent,
            generation_timeout_seconds=0.02,
        )

    async def test_seer_channel_only_triggers_current_seer(self):
        chat = self.controller.ensure_role_chat("seer")

        result = await self.controller.god_private_message_with_auto_response(
            chat_id=chat.id,
            content="今晚验谁？",
        )

        self.assertEqual([item["speaker_seat"] for item in result["generated_messages"]], [4])
        self.assertEqual([message.speaker_seat for message in chat.messages], [None, 4])

    async def test_wolf_channel_triggers_wolves_in_seat_order(self):
        chat = self.controller.ensure_wolf_chat()

        result = await self.controller.god_private_message_with_auto_response(
            chat_id=chat.id,
            content="讨论今晚刀谁。",
        )

        self.assertEqual([item["speaker_seat"] for item in result["generated_messages"]], [2, 5, 8])

    async def test_wolf_channel_skips_failed_ai_and_continues(self):
        agent = ChannelAgent({5: [RuntimeError("timeout")]})
        controller = WerewolfConversationV5Controller(
            self.engine,
            agent_factory=lambda seat: agent,
            generation_timeout_seconds=0.02,
        )
        chat = controller.ensure_wolf_chat()

        result = await controller.god_private_message_with_auto_response(
            chat_id=chat.id,
            content="狼人讨论。",
        )

        self.assertEqual(result["generated_messages"][0]["speaker_seat"], 2)
        self.assertTrue(result["generated_messages"][1]["failed"])
        self.assertEqual(result["generated_messages"][1]["seat_number"], 5)
        self.assertEqual(result["generated_messages"][2]["speaker_seat"], 8)
        self.assertFalse(any(message.source == "system" for message in chat.messages))
        self.assertTrue(any(
            event.event_type == "AI_GENERATION_FAILED"
            and event.payload.get("technical_only") is True
            and event.payload.get("channel_id") == "wolves"
            for event in self.engine.game_state.event_history
        ))

    async def test_provider_error_detail_is_recorded_for_debugging(self):
        agent = ChannelAgent({4: [InvalidRequestError(
            "Provider request is invalid.",
            provider_name="Claude",
            model="claude-sonnet",
            detail="max_tokens is required",
        )]})
        controller = WerewolfConversationV5Controller(
            self.engine,
            agent_factory=lambda seat: agent,
            generation_timeout_seconds=0.02,
        )
        chat = controller.ensure_role_chat("seer")

        result = await controller.god_private_message_with_auto_response(
            chat_id=chat.id,
            content="今晚验谁？",
        )

        failure = result["generated_messages"][0]
        self.assertEqual(failure["provider"], "Claude")
        self.assertEqual(failure["model"], "claude-sonnet")
        self.assertEqual(failure["technical_detail"], "max_tokens is required")

    async def test_witch_cannot_see_wolf_chat(self):
        wolf_chat = self.controller.ensure_wolf_chat()
        await self.controller.god_private_message_with_auto_response(
            chat_id=wolf_chat.id,
            content="狼队秘密目标是7号。",
        )

        witch_input = self.controller.public_agent_input_for_seat(6)

        self.assertFalse(any("狼队秘密目标" in item for item in witch_input.private_history))

    async def test_villager_cannot_see_role_or_wolf_channels(self):
        wolf_chat = self.controller.ensure_wolf_chat()
        seer_chat = self.controller.ensure_role_chat("seer")
        witch_chat = self.controller.ensure_role_chat("witch")
        await self.controller.god_private_message_with_auto_response(chat_id=wolf_chat.id, content="狼聊秘密。")
        await self.controller.god_private_message_with_auto_response(chat_id=seer_chat.id, content="预言家秘密。")
        await self.controller.god_private_message_with_auto_response(chat_id=witch_chat.id, content="女巫秘密。")

        villager_input = self.controller.public_agent_input_for_seat(1)

        combined = "\n".join(villager_input.private_history)
        self.assertNotIn("狼聊秘密", combined)
        self.assertNotIn("预言家秘密", combined)
        self.assertNotIn("女巫秘密", combined)

    async def test_dead_player_does_not_auto_reply(self):
        chat = self.controller.ensure_role_chat("seer")
        self.controller.mark_dead(seat_number=4, reason="test")

        result = await self.controller.god_private_message_with_auto_response(
            chat_id=chat.id,
            content="死去的预言家还在吗？",
        )

        self.assertEqual(result["generated_messages"], [])
        self.assertEqual([message.source for message in chat.messages], ["human"])

    async def test_ai_reply_does_not_recursively_trigger_channel(self):
        chat = self.controller.ensure_role_chat("seer")

        await self.controller.god_private_message_with_auto_response(
            chat_id=chat.id,
            content="请回复一次。",
        )

        self.assertEqual(len([message for message in chat.messages if message.source == "ai"]), 1)
        self.assertEqual(len(chat.messages), 2)

    async def test_god_can_see_all_channels(self):
        wolf_chat = self.controller.ensure_wolf_chat()
        seer_chat = self.controller.ensure_role_chat("seer")
        witch_chat = self.controller.ensure_role_chat("witch")

        visible = WerewolfPrivateChatService(self.engine).list_visible_chats(god=True)

        self.assertTrue({wolf_chat.id, seer_chat.id, witch_chat.id}.issubset({chat.id for chat in visible}))

    async def test_private_seat_channel_only_triggers_that_seat(self):
        chat = self.controller.ensure_seat_private_chat(3)

        result = await self.controller.god_private_message_with_auto_response(
            chat_id=chat.id,
            content="你怎么看5号？",
        )

        self.assertEqual([item["speaker_seat"] for item in result["generated_messages"]], [3])

    async def test_generation_reply_keeps_original_channel_identity(self):
        seer_chat = self.controller.ensure_role_chat("seer")
        wolf_chat = self.controller.ensure_wolf_chat()

        result = await self.controller.god_private_message_with_auto_response(
            chat_id=seer_chat.id,
            content="预言家请回复。",
        )

        reply = result["generated_messages"][0]
        self.assertEqual(reply["chat_id"], seer_chat.id)
        self.assertEqual(reply["channel_id"], "seer")
        self.assertNotEqual(reply["chat_id"], wolf_chat.id)
        self.assertTrue(reply["request_id"])
        self.assertTrue(reply["turn_id"])

    async def test_generation_events_include_channel_request_and_turn(self):
        chat = self.controller.ensure_role_chat("witch")

        await self.controller.god_private_message_with_auto_response(
            chat_id=chat.id,
            content="女巫请回复。",
        )

        generation_events = [
            event for event in self.engine.game_state.event_history
            if event.event_type in {"AI_THINKING", "AI_GENERATION_COMPLETED"}
        ]
        self.assertTrue(generation_events)
        for event in generation_events:
            self.assertEqual(event.payload.get("channel_id"), "witch")
            self.assertTrue(event.payload.get("request_id"))
            self.assertTrue(event.payload.get("turn_id"))

    async def test_wolf_sequential_context_contains_previous_wolf_reply(self):
        agent = ChannelAgent({2: ["Seat2: 我倾向刀7。"], 5: ["Seat5: 我同意2号。"], 8: ["Seat8: 我补充。"]})
        controller = WerewolfConversationV5Controller(
            self.engine,
            agent_factory=lambda seat: agent,
        )
        chat = controller.ensure_wolf_chat()

        await controller.god_private_message_with_auto_response(
            chat_id=chat.id,
            content="今晚准备刀谁？",
        )

        seat5_input = next(input for input in agent.inputs if input.seat_number == 5)
        history = "\n".join(seat5_input.private_history)
        self.assertIn("今晚准备刀谁", history)
        self.assertIn("Seat2: 我倾向刀7", history)

    async def test_consecutive_god_messages_do_not_overlap_generation_chains(self):
        agent = ChannelAgent(delay=0.005)
        controller = WerewolfConversationV5Controller(
            self.engine,
            agent_factory=lambda seat: agent,
            generation_timeout_seconds=0.1,
        )
        chat = controller.ensure_seat_private_chat(3)

        await asyncio.gather(
            controller.god_private_message_with_auto_response(chat_id=chat.id, content="第一条。"),
            controller.god_private_message_with_auto_response(chat_id=chat.id, content="第二条。"),
        )

        self.assertEqual(
            [(message.source, message.speaker_seat, message.content) for message in chat.messages],
            [
                ("human", None, "第一条。"),
                ("ai", 3, "Seat 3 replies in private."),
                ("human", None, "第二条。"),
                ("ai", 3, "Seat 3 replies in private."),
            ],
        )

    async def test_public_hall_plain_god_message_does_not_auto_trigger_all_players(self):
        result = await self.controller.god_public_message("大家安静一下。")

        self.assertEqual(result["generated_messages"], [])
        self.assertEqual(len(WerewolfConversationService(self.engine).list_messages()), 1)
