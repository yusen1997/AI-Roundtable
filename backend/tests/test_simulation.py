import unittest

from app.models.chat import ChatMessage
from app.providers.fake import FakeProvider
from app.simulation.engine import SimulationEngine
from app.simulation.models import Role, SimulationParticipant, SimulationSeat
from app.simulation.registry import list_simulation_types


class SimulationFrameworkTests(unittest.IsolatedAsyncioTestCase):
    def test_simulation_registry_exposes_enabled_and_future_modes(self):
        modes = {mode["id"]: mode for mode in list_simulation_types()}

        self.assertTrue(modes["structured_discussion"]["enabled"])
        self.assertFalse(modes["werewolf"]["enabled"])
        self.assertFalse(modes["role_playing"]["enabled"])

    def test_engine_starts_updates_phase_and_records_events(self):
        engine = SimulationEngine.create(
            simulation_type="structured_discussion",
            name="Architecture Simulation",
        )

        engine.start()
        engine.set_phase("roundtable")
        engine.advance_round()
        engine.update_global_state({"topic": "Simulation framework"})

        self.assertEqual(engine.simulation.status, "running")
        self.assertEqual(engine.state.current_phase, "roundtable")
        self.assertEqual(engine.state.round_number, 1)
        self.assertEqual(engine.state.global_state["topic"], "Simulation framework")
        self.assertEqual(
            [event.event_type for event in engine.events],
            [
                "simulation_started",
                "phase_changed",
                "round_advanced",
                "state_updated",
            ],
        )

    def test_engine_adds_ordered_participants(self):
        engine = SimulationEngine.create(
            simulation_type="custom",
            name="Custom Agent Simulation",
        )
        first = SimulationParticipant(
            id="participant-1",
            simulation_id=engine.simulation.id,
            seat_number=2,
            ai_model="deepseek",
            provider="openai-compatible",
            persona="analyst",
        )
        second = SimulationParticipant(
            id="participant-2",
            simulation_id=engine.simulation.id,
            seat_number=1,
            ai_model="kimi",
            provider="openai-compatible",
            persona="debater",
            role="challenger",
        )

        engine.add_participant(first)
        engine.add_participant(second)

        self.assertEqual(
            [participant.ai_model_id for participant in engine.participants],
            ["kimi", "deepseek"],
        )
        self.assertTrue(engine.participants[0].alive)
        self.assertEqual(engine.participants[0].private_memory, [])

    def test_rejects_participant_for_another_simulation(self):
        engine = SimulationEngine.create(
            simulation_type="werewolf",
            name="Werewolf Setup",
        )
        participant = SimulationParticipant(
            id="participant-1",
            simulation_id="different-simulation",
            seat_number=1,
            ai_model="qwen",
            provider="aliyun",
            persona="moderator",
        )

        with self.assertRaisesRegex(ValueError, "different simulation"):
            engine.add_participant(participant)

    def test_assign_agents_roles_and_isolate_private_information(self):
        engine = SimulationEngine.create(
            simulation_type="custom",
            name="Seat System",
        )
        seat_one = engine.add_seat(SimulationSeat(
            id="seat-1",
            simulation_id=engine.simulation.id,
            seat_number=1,
        ))
        seat_two = engine.add_seat(SimulationSeat(
            id="seat-2",
            simulation_id=engine.simulation.id,
            seat_number=2,
        ))
        role = Role(
            role_id="hidden",
            name="Hidden Role",
            team="unknown",
            description="Generic hidden role for future simulations.",
            abilities=["observe"],
            visibility="private",
        )

        engine.assign_agent(
            seat_one.id,
            ai_model="claude",
            provider="anthropic",
            persona="aggressive debater",
        )
        engine.assign_agent(
            seat_two.id,
            ai_model="deepseek",
            provider="openai-compatible",
            persona="logical analyst",
        )
        engine.assign_role(seat_one.id, role)
        engine.assign_role(seat_two.id, "hidden")
        engine.add_public_information("Day 1 begins")
        engine.add_private_information(seat_one.id, "Your role is unknown")
        engine.add_private_information(seat_two.id, "You know player 3 is suspicious")

        self.assertEqual(seat_one.status, "assigned")
        self.assertEqual(seat_one.ai_model, "claude")
        self.assertEqual(seat_one.provider, "anthropic")
        self.assertEqual(seat_one.persona, "aggressive debater")
        self.assertEqual(seat_one.role, "hidden")
        self.assertEqual(engine.roles["hidden"].abilities, ["observe"])

        seat_one_info = engine.information_for_seat(seat_one.id)
        seat_two_info = engine.information_for_seat(seat_two.id)

        self.assertEqual(seat_one_info.public_information, ["Day 1 begins"])
        self.assertEqual(
            seat_one_info.private_information,
            {"seat-1": ["Your role is unknown"]},
        )
        self.assertEqual(
            seat_two_info.private_information,
            {"seat-2": ["You know player 3 is suspicious"]},
        )
        self.assertNotIn("seat-2", seat_one_info.private_information)
        self.assertNotIn("seat-1", seat_two_info.private_information)

    async def test_engine_can_call_ai_provider_through_common_interface(self):
        engine = SimulationEngine.create(
            simulation_type="custom",
            name="Agent Call",
        )
        provider = FakeProvider(
            name="DeepSeek",
            role="participant",
            personality="balanced",
            system_prompt="Respond clearly.",
            delay_seconds=0,
        )

        response = await engine.call_agent(
            provider,
            [ChatMessage(role="user", content="Start simulation.")],
        )

        self.assertEqual(response.speaker, "DeepSeek")
        self.assertTrue(response.content.strip())
        self.assertEqual(
            [event.event_type for event in engine.events],
            ["agent_call_started", "agent_call_completed"],
        )


if __name__ == "__main__":
    unittest.main()
