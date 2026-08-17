import asyncio
import unittest

from fastapi.testclient import TestClient

from app.simulation.games.werewolf.agent import WerewolfAgent, WerewolfAgentAction
from app.simulation.games.werewolf.engine import WerewolfEngine
from app.simulation.games.werewolf.private_chat import WerewolfPrivateChatService
from app.simulation.games.werewolf.rules import WerewolfGameConfig
from app.simulation.manager import simulation_manager
from main import app


class FixedWerewolfAgent(WerewolfAgent):
    def __init__(self, action: str, target: int | None = None):
        self.action = action
        self.target = target
        self.received_inputs = []

    async def decide(self, input):
        self.received_inputs.append(input)
        return WerewolfAgentAction(action=self.action, target=self.target)


class WerewolfPlayableV1Tests(unittest.TestCase):
    def setUp(self):
        simulation_manager.clear()

    def test_game_config_classic_9_converts_to_engine_config(self):
        game_config = WerewolfGameConfig.classic_9_player()
        engine_config = game_config.to_engine_config()

        self.assertEqual(engine_config.players_count, 9)
        self.assertEqual(engine_config.roles["werewolf"], 3)
        self.assertEqual(engine_config.roles["villager"], 3)
        self.assertEqual(engine_config.tie_mode, "random")

    def test_game_config_supports_non_9_player_counts(self):
        game_config = WerewolfGameConfig(
            player_count=6,
            has_witch=False,
            has_hunter=False,
        )
        engine_config = game_config.to_engine_config()

        self.assertEqual(sum(engine_config.roles.values()), 6)
        self.assertEqual(engine_config.roles["werewolf"], 2)
        self.assertEqual(engine_config.roles["witch"], 0)
        self.assertEqual(engine_config.roles["hunter"], 0)

    def test_private_chat_permission_isolation(self):
        engine = WerewolfEngine(WerewolfGameConfig.classic_9_player().to_engine_config())
        engine.initialize()
        service = WerewolfPrivateChatService(engine)
        wolf_chat = service.create_wolf_chat()

        visible_to_wolf = service.get_chat(
            wolf_chat.id,
            requester_seat=1,
        )
        self.assertEqual(visible_to_wolf.id, wolf_chat.id)

        with self.assertRaises(PermissionError):
            service.get_chat(wolf_chat.id, requester_seat=4)

        service.add_message(
            wolf_chat.id,
            speaker="Seat 1",
            speaker_seat=1,
            content="Kill seat 5.",
        )
        god_visible = service.get_chat(wolf_chat.id, god=True)
        self.assertEqual(god_visible.messages[0].content, "Kill seat 5.")

    def test_run_night_with_agents_collects_agent_actions(self):
        engine = WerewolfEngine(WerewolfGameConfig.classic_9_player().to_engine_config())
        engine.initialize()
        agents = {
            1: FixedWerewolfAgent("kill", 5),
            4: FixedWerewolfAgent("inspect", 1),
            5: FixedWerewolfAgent("save", 5),
        }

        generated = asyncio.run(engine.run_night_with_agents(agents))

        self.assertEqual([action.action_type for action in generated], ["kill", "inspect", "save"])
        self.assertEqual(len(engine.pending_actions), 3)
        self.assertEqual(agents[1].received_inputs[0].role, "werewolf")
        self.assertNotIn("Your role is", " ".join(agents[4].received_inputs[0].visible_information.public_information))

    def test_record_player_speech_creates_replay_event(self):
        engine = WerewolfEngine(WerewolfGameConfig.classic_9_player().to_engine_config())
        engine.initialize()

        event = engine.record_player_speech(seat_number=4, content="I suspect seat 1.")

        self.assertEqual(event.event_type, "PLAYER_SPEECH")
        self.assertEqual(event.payload["seat_number"], 4)


class WerewolfPlayableV1APITests(unittest.TestCase):
    def setUp(self):
        simulation_manager.clear()
        self.client = TestClient(app)

    def test_create_game_with_v1_config_and_players(self):
        response = self.client.post(
            "/api/werewolf/create",
            json={
                "player_count": 6,
                "config": {
                    "has_witch": False,
                    "has_hunter": False,
                    "tie_mode": "random",
                },
                "players": [
                    {"model": "deepseek", "provider": "deepseek", "persona": "analyst"}
                    for _ in range(6)
                ],
            },
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["config"]["player_count"], 6)
        self.assertEqual(len(payload["seats"]), 6)
        self.assertEqual(payload["seats"][0]["ai_model"], "deepseek")

    def test_private_chat_api_permissions(self):
        simulation_id = self._create_game()
        created = self.client.post(
            f"/api/werewolf/{simulation_id}/private-chat/create",
            json={"chat_type": "wolf"},
        )
        self.assertEqual(created.status_code, 200)
        chat_id = created.json()["id"]

        allowed = self.client.get(
            f"/api/werewolf/{simulation_id}/private-chat/{chat_id}?requester_seat=1"
        )
        self.assertEqual(allowed.status_code, 200)

        forbidden = self.client.get(
            f"/api/werewolf/{simulation_id}/private-chat/{chat_id}?requester_seat=4"
        )
        self.assertEqual(forbidden.status_code, 403)

        message = self.client.post(
            f"/api/werewolf/{simulation_id}/private-chat/{chat_id}/message",
            json={
                "speaker": "Seat 1",
                "speaker_seat": 1,
                "content": "Target seat 5.",
            },
        )
        self.assertEqual(message.status_code, 200)

        god_view = self.client.get(f"/api/werewolf/{simulation_id}/god-view")
        self.assertEqual(
            god_view.json()["private_chats"][0]["messages"][0]["content"],
            "Target seat 5.",
        )

    def test_speech_and_event_stream_api(self):
        simulation_id = self._create_game()
        speech = self.client.post(
            f"/api/werewolf/{simulation_id}/speech",
            json={"seat": 4, "content": "Seat 1 is suspicious."},
        )
        self.assertEqual(speech.status_code, 200)
        self.assertEqual(speech.json()["event_type"], "PLAYER_SPEECH")

        streamed = self.client.get(f"/api/werewolf/{simulation_id}/events/stream")
        self.assertEqual(streamed.status_code, 200)
        self.assertIn("PLAYER_SPEECH", streamed.text)
        self.assertIn("REPLAY_COMPLETE", streamed.text)

    def test_complete_public_loop_until_win(self):
        simulation_id = self._create_game()

        night = self.client.post(
            f"/api/werewolf/{simulation_id}/run-night",
            json={
                "actions": [
                    {"actor_seat": 1, "type": "kill", "target": 4},
                    {"actor_seat": 2, "type": "kill", "target": 4},
                    {"actor_seat": 3, "type": "kill", "target": 4},
                ]
            },
        )
        self.assertEqual(night.status_code, 200)
        self.assertIn(4, night.json()["killed_players"])

        day = self.client.post(
            f"/api/werewolf/{simulation_id}/run-day",
            json={
                "actions": [
                    {"actor_seat": 5, "type": "vote", "target": 1},
                    {"actor_seat": 6, "type": "vote", "target": 1},
                    {"actor_seat": 7, "type": "vote", "target": 1},
                    {"actor_seat": 8, "type": "vote", "target": 1},
                ],
                "discussion_events": ["Seat 1 feels wolf-like."],
            },
        )
        self.assertEqual(day.status_code, 200)
        self.assertEqual(day.json()["executed_player"], 1)

        events = self.client.get(f"/api/werewolf/{simulation_id}/events").json()
        event_types = [event["event_type"] for event in events]
        self.assertIn("PLAYER_SPEECH", event_types)
        self.assertIn("PLAYER_EXECUTED", event_types)

    def _create_game(self) -> str:
        response = self.client.post("/api/werewolf/create", json={"player_count": 9})
        self.assertEqual(response.status_code, 200)
        return response.json()["simulation_id"]


if __name__ == "__main__":
    unittest.main()
