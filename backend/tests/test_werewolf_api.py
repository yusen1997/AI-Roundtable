import unittest

from fastapi.testclient import TestClient

from app.simulation.manager import simulation_manager
from main import app


class WerewolfAPITests(unittest.TestCase):
    def setUp(self):
        simulation_manager.clear()
        self.client = TestClient(app)

    def test_create_game_and_get_public_state(self):
        response = self.client.post(
            "/api/werewolf/create",
            json={
                "player_count": 9,
                "config": {
                    "wolves": 3,
                    "seer": 1,
                    "witch": 1,
                    "hunter": 1,
                },
            },
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["status"], "running")
        self.assertEqual(payload["phase"], "wolf_action")
        self.assertEqual(len(payload["seats"]), 9)

        state = self.client.get(
            f"/api/werewolf/{payload['simulation_id']}/state"
        )
        self.assertEqual(state.status_code, 200)
        self.assertEqual(state.json()["alive_players"], list(range(1, 10)))
        self.assertNotIn("roles", state.json())

    def test_god_view_includes_hidden_roles_and_history(self):
        simulation_id = self._create_game()

        response = self.client.get(f"/api/werewolf/{simulation_id}/god-view")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("roles", payload)
        self.assertIn("private_information", payload)
        self.assertTrue(payload["history"])

    def test_submit_action_and_advance_phase(self):
        simulation_id = self._create_game()

        action = self.client.post(
            f"/api/werewolf/{simulation_id}/action",
            json={"seat": 1, "action": {"type": "kill", "target": 5}},
        )
        self.assertEqual(action.status_code, 200)
        self.assertTrue(action.json()["accepted"])

        advanced = self.client.post(f"/api/werewolf/{simulation_id}/advance")
        self.assertEqual(advanced.status_code, 200)
        self.assertEqual(advanced.json()["phase"], "seer_action")
        self.assertTrue(advanced.json()["events"])

    def test_event_log_after_run_night_and_day(self):
        simulation_id = self._create_game()

        night = self.client.post(
            f"/api/werewolf/{simulation_id}/run-night",
            json={
                "actions": [
                    {"actor_seat": 1, "type": "kill", "target": 5},
                    {"actor_seat": 2, "type": "kill", "target": 5},
                    {"actor_seat": 4, "type": "inspect", "target": 1},
                ]
            },
        )
        self.assertEqual(night.status_code, 200)
        self.assertEqual(night.json()["killed_players"], [5])

        day = self.client.post(
            f"/api/werewolf/{simulation_id}/run-day",
            json={
                "actions": [
                    {"actor_seat": 1, "type": "vote", "target": 4},
                    {"actor_seat": 2, "type": "vote", "target": 4},
                    {"actor_seat": 3, "type": "vote", "target": 4},
                ],
                "discussion_events": ["mock day discussion"],
            },
        )
        self.assertEqual(day.status_code, 200)
        self.assertEqual(day.json()["executed_player"], 4)

        events = self.client.get(f"/api/werewolf/{simulation_id}/events")
        event_types = [event["event_type"] for event in events.json()]
        self.assertIn("wolf_kill", event_types)
        self.assertIn("seer_inspect", event_types)
        self.assertIn("PLAYER_EXECUTED", event_types)

    def test_private_information_isolation_api(self):
        simulation_id = self._create_game()

        sent = self.client.post(
            f"/api/werewolf/{simulation_id}/private-information",
            json={"target_seat": 3, "message": "Tonight protect seat 5."},
        )
        self.assertEqual(sent.status_code, 200)

        seat_three = self.client.get(
            f"/api/werewolf/{simulation_id}/seat/3/information"
        ).json()
        seat_four = self.client.get(
            f"/api/werewolf/{simulation_id}/seat/4/information"
        ).json()

        self.assertIn("seat-3", seat_three["private_information"])
        self.assertTrue(
            any(
                message == "Tonight protect seat 5."
                for message in seat_three["private_information"]["seat-3"]
            )
        )
        self.assertNotIn("seat-3", seat_four["private_information"])

    def test_missing_game_returns_404(self):
        response = self.client.get("/api/werewolf/missing/state")

        self.assertEqual(response.status_code, 404)

    def _create_game(self) -> str:
        response = self.client.post(
            "/api/werewolf/create",
            json={
                "player_count": 9,
                "config": {
                    "wolves": 3,
                    "seer": 1,
                    "witch": 1,
                    "hunter": 1,
                },
            },
        )
        self.assertEqual(response.status_code, 200)
        return response.json()["simulation_id"]


if __name__ == "__main__":
    unittest.main()
