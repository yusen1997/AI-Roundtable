import unittest

from fastapi.testclient import TestClient

from app.simulation.games.werewolf.engine import WerewolfEngine
from app.simulation.games.werewolf.phase_controller import WerewolfPhaseController
from app.simulation.games.werewolf.rules import WerewolfConfig
from app.simulation.games.werewolf.sheriff import SheriffController
from app.simulation.manager import simulation_manager
from main import app


def sheriff_config(enabled=True):
    return WerewolfConfig(
        players_count=5,
        roles={"werewolf": 1, "seer": 1, "witch": 0, "hunter": 0, "villager": 3},
        sheriff_enabled=enabled,
        tie_mode="no_execute",
    )


class WerewolfSheriffTests(unittest.TestCase):
    def setUp(self):
        simulation_manager.clear()
        self.client = TestClient(app)

    def test_sheriff_disabled_skips_signup(self):
        engine = WerewolfEngine(sheriff_config(False)).initialize()
        controller = WerewolfPhaseController(engine)
        engine.god_phase = "DAY_ANNOUNCEMENT"

        transition = controller.advance()

        self.assertEqual(transition.current_phase, "DISCUSSION")

    def test_signup_candidate_speech_withdraw_vote_and_selection(self):
        engine = WerewolfEngine(sheriff_config(True)).initialize()
        sheriff = SheriffController(engine)

        order = sheriff.start_signup()
        sheriff.signup(seat_number=1, participate=True)
        sheriff.signup(seat_number=2, participate=False)
        sheriff.signup(seat_number=3, participate=True)
        speech_order = sheriff.start_candidate_speech(start_seat=3)
        sheriff.record_candidate_speech(seat_number=3, content="I want the badge.")
        sheriff.withdraw(seat_number=1)
        voters = sheriff.start_vote()
        sheriff.cast_vote(voter=2, target=3)
        sheriff.cast_vote(voter=4, target=3)
        resolution = sheriff.resolve_vote()

        self.assertEqual(order, [1, 2, 3, 4, 5])
        self.assertEqual(speech_order, [3, 1])
        self.assertIn(2, voters)
        self.assertEqual(resolution.sheriff_seat, 3)
        self.assertEqual(engine.game_state.sheriff_seat, 3)
        self.assertIn(1, engine.game_state.sheriff_withdrawn)

    def test_sheriff_vote_weight_applies_to_normal_execution_vote(self):
        engine = WerewolfEngine(sheriff_config(True)).initialize()
        engine.game_state.sheriff_seat = 3
        engine.submit_action({"actor_seat": 3, "type": "vote", "target": 1})
        engine.submit_action({"actor_seat": 4, "type": "vote", "target": 2})

        executed = engine._resolve_pending_votes()

        self.assertEqual(executed, 1)
        self.assertEqual(engine.game_state.vote_history[-1]["vote_counts"][1], 3)
        self.assertEqual(engine.game_state.vote_history[-1]["vote_counts"][2], 2)

    def test_badge_transfer_and_destruction(self):
        engine = WerewolfEngine(sheriff_config(True)).initialize()
        sheriff = SheriffController(engine)
        engine.game_state.sheriff_seat = 2

        sheriff.decide_badge(action="transfer_badge", target=3)
        self.assertEqual(engine.game_state.sheriff_seat, 3)

        sheriff.decide_badge(action="destroy_badge")
        self.assertIsNone(engine.game_state.sheriff_seat)
        self.assertTrue(engine.game_state.badge_destroyed)

    def test_sheriff_api_flow(self):
        created = self.client.post(
            "/api/werewolf/create",
            json={
                "player_count": 5,
                "config": {
                    "roles": {"werewolf": 1, "seer": 1, "witch": 0, "hunter": 0, "villager": 3},
                    "has_badge": True,
                },
            },
        )
        self.assertEqual(created.status_code, 200)
        simulation_id = created.json()["simulation_id"]

        self.assertEqual(
            self.client.post(f"/api/werewolf/{simulation_id}/sheriff/signup/start").status_code,
            200,
        )
        self.client.post(
            f"/api/werewolf/{simulation_id}/sheriff/signup",
            json={"seat": 1, "participate": True},
        )
        self.client.post(
            f"/api/werewolf/{simulation_id}/sheriff/signup",
            json={"seat": 2, "participate": True},
        )
        self.assertEqual(
            self.client.post(
                f"/api/werewolf/{simulation_id}/sheriff/withdraw",
                json={"seat": 2},
            ).status_code,
            200,
        )
        self.client.post(f"/api/werewolf/{simulation_id}/sheriff/vote/start")
        self.client.post(
            f"/api/werewolf/{simulation_id}/sheriff/vote",
            json={"voter": 3, "target": 1},
        )
        resolved = self.client.post(f"/api/werewolf/{simulation_id}/sheriff/resolve")
        self.assertEqual(resolved.status_code, 200)
        self.assertEqual(resolved.json()["sheriff_seat"], 1)

        badge = self.client.post(
            f"/api/werewolf/{simulation_id}/sheriff/badge",
            json={"action": "transfer_badge", "target": 3},
        )
        self.assertEqual(badge.status_code, 200)
        self.assertEqual(badge.json()["sheriff_seat"], 3)


if __name__ == "__main__":
    unittest.main()
