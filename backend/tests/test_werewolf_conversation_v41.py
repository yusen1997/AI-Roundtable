import unittest
from unittest.mock import patch

from app.simulation.games.werewolf.agent import (
    WerewolfAgent,
    WerewolfAgentAction,
    WerewolfAgentInput,
)
from app.simulation.games.werewolf.conversation import WerewolfConversationService
from app.simulation.games.werewolf.conversation_first import (
    ConversationFirstWerewolfController,
)
from app.simulation.games.werewolf.engine import WerewolfEngine
from app.simulation.games.werewolf.phase_status import (
    build_phase_status,
    get_next_phase_preview,
)
from app.simulation.games.werewolf.private_chat import WerewolfPrivateChatService
from app.simulation.games.werewolf.rules import WerewolfConfig


def players():
    roles = [
        "werewolf", "werewolf", "werewolf",
        "seer", "witch", "hunter",
        "villager", "villager", "villager",
    ]
    return [
        {
            "model": "mock",
            "persona": "analyst",
            "role": role,
            "player_type": "AI",
        }
        for role in roles
    ]


def engine():
    return WerewolfEngine(WerewolfConfig.classic_9_player()).initialize(
        players=players(),
    )


class ScriptedAgent(WerewolfAgent):
    def __init__(self, seat, recorder, *, kill_targets=None, fail=False):
        self.seat = seat
        self.recorder = recorder
        self.kill_targets = kill_targets or {}
        self.fail = fail

    async def speak(
        self,
        input: WerewolfAgentInput,
        *,
        speech_type: str = "public",
    ) -> str:
        self.recorder.append(("speak", self.seat.seat_number, speech_type, input))
        if self.fail:
            raise RuntimeError("mock llm failure")
        if speech_type == "wolf":
            return f"S{self.seat.seat_number}: I want to discuss target {self.kill_targets.get(self.seat.seat_number, 7)}."
        if speech_type == "private":
            return f"S{self.seat.seat_number}: I will make a careful private decision."
        return f"S{self.seat.seat_number}: I react to the public hall."

    async def decide(self, input: WerewolfAgentInput) -> WerewolfAgentAction:
        self.recorder.append(("decide", self.seat.seat_number, tuple(input.available_actions), input))
        if self.fail:
            raise RuntimeError("mock llm failure")
        if "kill" in input.available_actions:
            return WerewolfAgentAction(
                action="kill",
                target=self.kill_targets.get(self.seat.seat_number, 7),
            )
        if "inspect" in input.available_actions:
            return WerewolfAgentAction(action="inspect", target=1)
        if "vote" in input.available_actions:
            return WerewolfAgentAction(
                action="vote",
                target=1 if self.seat.seat_number != 1 else 7,
            )
        if "save" in input.available_actions:
            return WerewolfAgentAction(action="skip")
        return WerewolfAgentAction(action="skip")


class WerewolfConversationV41Tests(unittest.IsolatedAsyncioTestCase):
    async def test_wolf_discussion_context_visibility_and_final_decision(self):
        game = engine()
        recorder = []
        controller = ConversationFirstWerewolfController(
            game,
            agent_factory=lambda seat: ScriptedAgent(
                seat,
                recorder,
                kill_targets={1: 7, 2: 8, 3: 7},
            ),
        )
        service = WerewolfPrivateChatService(game)
        chat = service.create_wolf_chat()
        service.add_message(
            chat.id,
            speaker="God",
            content="God asks wolves to compare high-value targets.",
            god=True,
        )

        messages = await controller.run_wolf_discussion_rounds(rounds=1)
        self.assertEqual(len(messages), 3)
        self.assertTrue(any("target" in message["content"] for message in messages))

        wolf_b_input = next(
            item[3] for item in recorder
            if item[0] == "speak" and item[1] == 2 and item[2] == "wolf"
        )
        self.assertTrue(any("S1:" in item for item in wolf_b_input.memory["wolf_chat"]))
        self.assertTrue(any("God asks wolves" in item for item in wolf_b_input.memory["wolf_chat"]))

        with self.assertRaises(PermissionError):
            service.get_chat(chat.id, requester_seat=7)
        self.assertGreater(len(service.get_chat(chat.id, requester_seat=1).messages), 0)

        decision = await controller.decide_wolf_kill()
        self.assertEqual(decision.target, 7)
        self.assertEqual(decision.action["action_type"], "kill")
        self.assertFalse(decision.fallback_used)

    async def test_wolf_tie_and_failure_fallback_are_random_not_lowest_seat(self):
        game = engine()
        recorder = []
        controller = ConversationFirstWerewolfController(
            game,
            agent_factory=lambda seat: ScriptedAgent(
                seat,
                recorder,
                kill_targets={1: 7, 2: 8, 3: 9},
            ),
        )
        with patch(
            "app.simulation.games.werewolf.conversation_first.random.choice",
            return_value=9,
        ):
            decision = await controller.decide_wolf_kill()
        self.assertEqual(decision.target, 9)
        self.assertEqual(sorted(decision.tied_targets), [7, 8, 9])

        failing = engine()
        failing_controller = ConversationFirstWerewolfController(
            failing,
            agent_factory=lambda seat: ScriptedAgent(seat, [], fail=True),
        )
        with patch(
            "app.simulation.games.werewolf.conversation_first.random.choice",
            return_value=8,
        ):
            fallback_decision = await failing_controller.decide_wolf_kill()
        self.assertEqual(fallback_decision.target, 8)
        self.assertTrue(fallback_decision.fallback_used)
        self.assertNotEqual(fallback_decision.target, 4)

    async def test_public_hall_context_private_roles_and_thinking_not_persisted(self):
        game = engine()
        recorder = []
        controller = ConversationFirstWerewolfController(
            game,
            agent_factory=lambda seat: ScriptedAgent(seat, recorder),
        )
        public = WerewolfConversationService(game)
        public.god_message("God: please speak clockwise from Seat 7.")

        first = await controller.generate_public_speech(7)
        second = await controller.generate_public_speech(8)
        self.assertIn("S7", first["content"])
        self.assertIn("S8", second["content"])

        seat_8_input = next(
            item[3] for item in recorder
            if item[0] == "speak" and item[1] == 8 and item[2] == "public"
        )
        self.assertTrue(any("Seat 7" in item or "S7" in item for item in seat_8_input.conversation_history))
        self.assertTrue(any("please speak" in item for item in seat_8_input.conversation_history))

        messages = public.list_messages()
        self.assertFalse(any(message.message_type == "THINKING" for message in messages))
        self.assertFalse(any("Your role is" in message.content for message in messages))

    async def test_seer_witch_vote_last_word_phase_status_and_complete_flow(self):
        game = engine()
        recorder = []
        controller = ConversationFirstWerewolfController(
            game,
            agent_factory=lambda seat: ScriptedAgent(
                seat,
                recorder,
                kill_targets={1: 7, 2: 7, 3: 7},
            ),
        )

        await controller.run_wolf_discussion_rounds(rounds=1)
        decision = await controller.decide_wolf_kill()
        self.assertEqual(decision.target, 7)

        seer_result = await controller.run_seer_private_interaction(seat_number=4)
        self.assertEqual(seer_result["action"]["action_type"], "inspect")
        self.assertIn("Inspection result", seer_result["result_message"]["content"])

        witch_result = await controller.run_witch_private_interaction(seat_number=5)
        self.assertIn(witch_result["action"]["action_type"], {"skip", "save", "poison"})

        killed = game._resolve_pending_night()
        self.assertIn(7, killed)

        public = WerewolfConversationService(game)
        public.announcement("Day breaks. Seat 7 died last night.")
        speech = await controller.generate_last_word(7)
        self.assertIn("S7", speech["content"])

        votes = await controller.generate_vote_actions()
        self.assertGreaterEqual(len(votes), 1)

        status = build_phase_status(game)
        self.assertEqual(status.day_number, 1)
        self.assertTrue(status.phase_display_name)
        next_phase, next_label = get_next_phase_preview(game)
        self.assertIsNotNone(next_phase)
        self.assertIsNotNone(next_label)


if __name__ == "__main__":
    unittest.main()
