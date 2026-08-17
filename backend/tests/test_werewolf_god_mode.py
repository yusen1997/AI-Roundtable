import unittest

from fastapi.testclient import TestClient

from app.simulation.games.werewolf.god_mode import WerewolfGodMode
from app.simulation.games.werewolf.private_chat import WerewolfPrivateChatService
from app.simulation.games.werewolf.rules import WerewolfConfig
from app.simulation.games.werewolf.voting import VotingController, build_discussion_order
from app.simulation.manager import simulation_manager
from main import app


class WerewolfGodModeTests(unittest.TestCase):
    def setUp(self):
        simulation_manager.clear()
        self.client = TestClient(app)

    def test_god_phase_transition_api(self):
        simulation_id = self._create_game()

        started = self.client.post(f"/api/werewolf/{simulation_id}/god/start")
        self.assertEqual(started.status_code, 200)
        self.assertEqual(started.json()["phase"], "WOLF_ACTION")

        advanced = self.client.post(f"/api/werewolf/{simulation_id}/god/advance")
        self.assertEqual(advanced.status_code, 200)
        self.assertEqual(advanced.json()["phase"], "SEER_ACTION")

    def test_private_chat_isolation_and_wolf_chat(self):
        simulation_id = self._create_game()

        wolf_chat = self.client.post(
            f"/api/werewolf/{simulation_id}/private-chat",
            json={"chat_type": "wolf"},
        )
        self.assertEqual(wolf_chat.status_code, 200)
        chat_id = wolf_chat.json()["id"]

        wolf_view = self.client.get(
            f"/api/werewolf/{simulation_id}/private-chat/{chat_id}?requester_seat=1"
        )
        villager_view = self.client.get(
            f"/api/werewolf/{simulation_id}/private-chat/{chat_id}?requester_seat=4"
        )

        self.assertEqual(wolf_view.status_code, 200)
        self.assertEqual(villager_view.status_code, 403)

    def test_discussion_order_clockwise_and_counter_clockwise(self):
        clockwise = build_discussion_order(
            [1, 2, 3, 4, 5],
            start_seat=3,
            direction="clockwise",
        )
        counter = build_discussion_order(
            [1, 2, 3, 4, 5],
            start_seat=3,
            direction="counter_clockwise",
        )

        self.assertEqual(clockwise.order, [3, 4, 5, 1, 2])
        self.assertEqual(counter.order, [3, 2, 1, 5, 4])

    def test_vote_start_api_and_vote_resolve(self):
        simulation_id = self._create_game()
        vote = self.client.post(
            f"/api/werewolf/{simulation_id}/vote/start",
            json={"start_seat": 5, "direction": "clockwise"},
        )
        self.assertEqual(vote.status_code, 200)
        self.assertEqual(vote.json()["order"][0], 5)

        instance = simulation_manager.get_simulation(simulation_id)
        controller = VotingController(instance.engine)
        controller.submit_vote(seat_number=4, target_seat=1)
        controller.submit_vote(seat_number=5, target_seat=1)
        executed = controller.resolve()

        self.assertEqual(executed, 1)

    def test_last_word_phase_and_event(self):
        simulation_id = self._create_game()
        engine = simulation_manager.get_simulation(simulation_id).engine
        god_mode = WerewolfGodMode(engine)
        god_mode.start()
        engine.god_phase = "VOTING"
        engine.submit_action({"actor_seat": 4, "type": "vote", "target": 1})
        engine.submit_action({"actor_seat": 5, "type": "vote", "target": 1})

        god_mode.advance()
        transition = god_mode.advance()

        self.assertEqual(transition.current_phase, "LAST_WORD")
        message = self.client.post(
            f"/api/werewolf/{simulation_id}/last-word",
            json={"seat": 1, "content": "Remember my vote trail."},
        )
        self.assertEqual(message.status_code, 200)
        self.assertEqual(message.json()["message_type"], "LAST_WORD")

    def test_conversation_api(self):
        simulation_id = self._create_game()
        created = self.client.post(
            f"/api/werewolf/{simulation_id}/conversation/message",
            json={
                "message_type": "ANNOUNCEMENT",
                "speaker": "God",
                "content": "Day breaks.",
            },
        )
        self.assertEqual(created.status_code, 200)

        messages = self.client.get(f"/api/werewolf/{simulation_id}/conversation")
        self.assertEqual(messages.status_code, 200)
        self.assertEqual(messages.json()[0]["content"], "Day breaks.")

    def _create_game(self):
        response = self.client.post("/api/werewolf/create", json={"player_count": 9})
        self.assertEqual(response.status_code, 200)
        return response.json()["simulation_id"]


if __name__ == "__main__":
    unittest.main()
