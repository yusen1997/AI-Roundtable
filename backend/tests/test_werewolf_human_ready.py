import asyncio
import unittest

from app.simulation.games.werewolf.agent import WerewolfAgent, WerewolfAgentAction
from app.simulation.games.werewolf.engine import WerewolfEngine
from app.simulation.games.werewolf.rules import WerewolfConfig
from app.simulation.games.werewolf.runner import WerewolfSimulationRunner


class FailingAgent(WerewolfAgent):
    async def decide(self, input):
        raise ValueError("invalid json")


class HostedAgent(WerewolfAgent):
    async def decide(self, input):
        if "speak" in input.available_actions:
            return WerewolfAgentAction(
                action="speak",
                metadata={"content": f"Seat {input.seat_number} speaks from visible info."},
            )
        if "kill" in input.available_actions:
            return WerewolfAgentAction(action="kill", target=2)
        if "inspect" in input.available_actions:
            return WerewolfAgentAction(action="inspect", target=1)
        if "vote" in input.available_actions:
            return WerewolfAgentAction(action="vote", target=1 if input.seat_number != 1 else 3)
        return WerewolfAgentAction(action="skip")


def five_player_config():
    return WerewolfConfig(
        players_count=5,
        roles={"werewolf": 1, "seer": 1, "villager": 3},
        tie_mode="random",
    )


class WerewolfHumanReadyTests(unittest.TestCase):
    def test_ai_speech_vote_and_night_action(self):
        engine = WerewolfEngine(five_player_config()).initialize()
        runner = WerewolfSimulationRunner(
            engine,
            agent_factory=lambda seat: HostedAgent(),
        )

        asyncio.run(runner.run_night_cycle())
        asyncio.run(runner.run_day_cycle())

        event_types = [event.event_type for event in engine.game_state.event_history]
        self.assertIn("ACTION_SUBMITTED", event_types)
        self.assertIn("PLAYER_SPEECH", event_types)
        self.assertIn("VOTE_RESOLVED", event_types)

    def test_ai_failure_fallback_generates_legal_action(self):
        engine = WerewolfEngine(five_player_config()).initialize()
        runner = WerewolfSimulationRunner(
            engine,
            agent_factory=lambda seat: FailingAgent(),
        )

        asyncio.run(runner.run_night_cycle())

        event_types = [event.event_type for event in engine.game_state.event_history]
        self.assertIn("AI_ERROR", event_types)
        self.assertIn("ACTION_SUBMITTED", event_types)

    def test_memory_isolation_for_future_human_player_slots(self):
        engine = WerewolfEngine(five_player_config()).initialize()
        seer_input = engine.agent_input_for_seat("seat-2")

        self.assertEqual(seer_input.role, "seer")
        self.assertNotIn("seat-1", seer_input.private_information)
        self.assertNotIn("God View", " ".join(seer_input.public_history))

    def test_complete_hosted_game_runner_result(self):
        config = WerewolfConfig(
            players_count=3,
            roles={"werewolf": 1, "villager": 2},
            tie_mode="random",
        )
        engine = WerewolfEngine(config).initialize()
        runner = WerewolfSimulationRunner(
            engine,
            agent_factory=lambda seat: HostedAgent(),
        )

        result = asyncio.run(runner.run())

        self.assertTrue(engine.game_state.game_over)
        self.assertIsNotNone(result.winner)
        self.assertIsNotNone(result.reason)


if __name__ == "__main__":
    unittest.main()
