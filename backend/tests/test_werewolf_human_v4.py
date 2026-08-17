import uuid
import unittest

from fastapi.testclient import TestClient

from app.auth.jwt import create_access_token
from app.database.users import create_user
from app.simulation.manager import simulation_manager
from main import app


class WerewolfHumanV4Tests(unittest.TestCase):
    def setUp(self):
        simulation_manager.clear()
        self.client = TestClient(app)
        self.user_a = create_user(
            username=f"human-a-{uuid.uuid4().hex}",
            password_hash="hash",
        )
        self.user_b = create_user(
            username=f"human-b-{uuid.uuid4().hex}",
            password_hash="hash",
        )
        self.headers_a = {"Authorization": f"Bearer {create_access_token(self.user_a.id)}"}
        self.headers_b = {"Authorization": f"Bearer {create_access_token(self.user_b.id)}"}

    def test_human_claim_identity_view_and_refresh_recovery(self):
        simulation_id = self._create_mixed_room()

        join = self.client.post(f"/api/werewolf/{simulation_id}/join", headers=self.headers_a)
        self.assertEqual(join.status_code, 200)
        self.assertIn(3, join.json()["available_human_seats"])

        claim = self.client.post(
            f"/api/werewolf/{simulation_id}/seat/3/claim",
            headers=self.headers_a,
        )
        self.assertEqual(claim.status_code, 200)
        self.assertEqual(claim.json()["seat"]["seat_number"], 3)
        self.assertEqual(claim.json()["identity"]["role"], "seer")
        self.assertNotIn("roles", claim.json()["public_state"])

        recovered = self.client.get(
            f"/api/werewolf/{simulation_id}/player/state?seat=3",
            headers=self.headers_a,
        )
        self.assertEqual(recovered.status_code, 200)
        self.assertEqual(recovered.json()["identity"]["role"], "seer")

    def test_claim_occupied_seat_denied_and_foreign_private_info_forbidden(self):
        simulation_id = self._create_mixed_room()
        self.assertEqual(
            self.client.post(
                f"/api/werewolf/{simulation_id}/seat/3/claim",
                headers=self.headers_a,
            ).status_code,
            200,
        )

        occupied = self.client.post(
            f"/api/werewolf/{simulation_id}/seat/3/claim",
            headers=self.headers_b,
        )
        self.assertEqual(occupied.status_code, 409)

        foreign_state = self.client.get(
            f"/api/werewolf/{simulation_id}/player/state?seat=3",
            headers=self.headers_b,
        )
        self.assertEqual(foreign_state.status_code, 403)

    def test_human_speech_vote_and_night_action_share_action_contract(self):
        simulation_id = self._create_mixed_room()
        self.client.post(
            f"/api/werewolf/{simulation_id}/seat/3/claim",
            headers=self.headers_a,
        )

        speech = self.client.post(
            f"/api/werewolf/{simulation_id}/human/speech",
            headers=self.headers_a,
            json={"seat": 3, "content": "I checked the logic and suspect Seat 1."},
        )
        self.assertEqual(speech.status_code, 200)
        self.assertEqual(speech.json()["message_type"], "PLAYER_SPEECH")

        vote = self.client.post(
            f"/api/werewolf/{simulation_id}/human/vote",
            headers=self.headers_a,
            json={"seat": 3, "action": {"type": "vote", "target": 1}},
        )
        self.assertEqual(vote.status_code, 200)
        self.assertEqual(vote.json()["action"]["action_type"], "vote")

        night = self.client.post(
            f"/api/werewolf/{simulation_id}/human/action",
            headers=self.headers_a,
            json={"seat": 3, "action": {"type": "inspect", "target": 1}},
        )
        self.assertEqual(night.status_code, 200)
        self.assertEqual(night.json()["action"]["action_type"], "inspect")

    def test_human_cannot_submit_other_seat_action_or_read_owned_god_view(self):
        simulation_id = self._create_mixed_room()
        self.client.post(
            f"/api/werewolf/{simulation_id}/seat/3/claim",
            headers=self.headers_a,
        )

        wrong_seat = self.client.post(
            f"/api/werewolf/{simulation_id}/human/vote",
            headers=self.headers_a,
            json={"seat": 4, "action": {"type": "vote", "target": 1}},
        )
        self.assertEqual(wrong_seat.status_code, 400)

        god_view = self.client.get(
            f"/api/werewolf/{simulation_id}/god-view",
            headers=self.headers_b,
        )
        self.assertEqual(god_view.status_code, 403)

        owner_god_view = self.client.get(
            f"/api/werewolf/{simulation_id}/god-view",
            headers=self.headers_a,
        )
        self.assertEqual(owner_god_view.status_code, 200)

    def _create_mixed_room(self) -> str:
        response = self.client.post(
            "/api/werewolf/create",
            headers=self.headers_a,
            json={
                "player_count": 5,
                "config": {
                    "roles": {"werewolf": 1, "seer": 1, "witch": 0, "hunter": 0, "villager": 3},
                    "has_badge": True,
                },
                "players": [
                    {"role": "werewolf", "model": "deepseek", "player_type": "AI"},
                    {"role": "villager", "model": "kimi", "player_type": "AI"},
                    {"role": "seer", "player_type": "HUMAN"},
                    {"role": "villager", "model": "qwen", "player_type": "AI"},
                    {"role": "villager", "model": "doubao", "player_type": "AI"},
                ],
            },
        )
        self.assertEqual(response.status_code, 200)
        return response.json()["simulation_id"]


if __name__ == "__main__":
    unittest.main()
