import unittest

from fastapi.testclient import TestClient

from app.simulation.games.werewolf.actions import WerewolfAction
from app.simulation.games.werewolf.conversation_v5 import WerewolfConversationV5Controller
from app.simulation.games.werewolf.engine import WerewolfEngine
from app.simulation.games.werewolf.private_chat import WerewolfPrivateChatService
from app.simulation.games.werewolf.rules import WerewolfConfig
from app.simulation.games.werewolf.scheduling import get_active_vote_session
from app.simulation.manager import simulation_manager
from main import app


def guard_engine() -> WerewolfEngine:
    config = WerewolfConfig(
        players_count=5,
        roles={
            "werewolf": 1,
            "seer": 1,
            "witch": 1,
            "guard": 1,
            "villager": 1,
        },
        sheriff_enabled=True,
    )
    players = [
        {"role": "werewolf"},
        {"role": "seer"},
        {"role": "witch"},
        {"role": "guard"},
        {"role": "villager"},
    ]
    return WerewolfEngine(config).initialize(players=players)


class WerewolfGuardSheriffV5Tests(unittest.TestCase):
    def setUp(self):
        simulation_manager.clear()

    def test_guard_protect_blocks_wolf_kill_but_not_witch_poison(self):
        engine = guard_engine()
        controller = WerewolfConversationV5Controller(engine)

        controller.record_guard_protect(actor_seat=4, target=5)
        engine.submit_action(WerewolfAction(actor_seat=1, action_type="kill", target_seat=5))
        killed = engine._resolve_pending_night()

        self.assertEqual(killed, [])
        self.assertEqual(engine.game_state.guard_last_protected_seat, 5)

        engine.start_night()
        controller.record_guard_protect(actor_seat=4, target=4)
        engine.submit_action(WerewolfAction(actor_seat=1, action_type="kill", target_seat=4))
        engine.submit_action(WerewolfAction(actor_seat=3, action_type="poison", target_seat=4))
        killed = engine._resolve_pending_night()

        self.assertEqual(killed, [4])

    def test_guard_can_self_protect_but_not_same_target_two_nights_or_dead_target(self):
        engine = guard_engine()
        controller = WerewolfConversationV5Controller(engine)

        first = controller.record_guard_protect(actor_seat=4, target=4)
        self.assertEqual(first["action"]["target_seat"], 4)
        engine._resolve_pending_night()
        engine.start_night()

        with self.assertRaises(ValueError):
            controller.record_guard_protect(actor_seat=4, target=4)

        engine.kill_player(5)
        with self.assertRaises(ValueError):
            controller.record_guard_protect(actor_seat=4, target=5)

    def test_guard_private_channel_is_isolated(self):
        engine = guard_engine()
        controller = WerewolfConversationV5Controller(engine)

        guard_chat = controller.ensure_role_chat("guard")
        controller.god_private_message(chat_id=guard_chat.id, content="守卫今晚考虑保护5号。")

        self.assertEqual(guard_chat.participants, [4])
        visible_to_guard = WerewolfPrivateChatService(engine).get_chat(guard_chat.id, requester_seat=4)
        self.assertEqual(visible_to_guard.id, guard_chat.id)
        with self.assertRaises(PermissionError):
            WerewolfPrivateChatService(engine).get_chat(guard_chat.id, requester_seat=5)

        guard_input = controller.public_agent_input_for_seat(4)
        villager_input = controller.public_agent_input_for_seat(5)
        self.assertTrue(any("保护5号" in message for message in guard_input.private_history))
        self.assertFalse(any("保护5号" in message for message in villager_input.private_history))

    def test_v5_sheriff_badge_grant_transfer_destroy_and_weighted_vote(self):
        engine = guard_engine()
        controller = WerewolfConversationV5Controller(engine)

        granted = controller.grant_sheriff_badge(seat_number=4)
        self.assertEqual(granted["sheriff"]["sheriff_seat"], 4)

        transferred = controller.grant_sheriff_badge(seat_number=5)
        self.assertEqual(transferred["sheriff"]["sheriff_seat"], 5)

        controller.start_vote_collection(voters=[2, 5])
        session = get_active_vote_session(engine)
        session.record_vote(2, 1)
        session.record_vote(5, 1)

        self.assertEqual(controller.vote_count(), {1: 2.5})

        destroyed = controller.destroy_sheriff_badge()
        self.assertIsNone(destroyed["sheriff"]["sheriff_seat"])
        self.assertTrue(destroyed["sheriff"]["badge_destroyed"])

    def test_dead_sheriff_has_no_weight(self):
        engine = guard_engine()
        controller = WerewolfConversationV5Controller(engine)
        controller.grant_sheriff_badge(seat_number=5)
        controller.mark_dead(seat_number=5, reason="test")

        controller.start_vote_collection(voters=[2, 5])
        session = get_active_vote_session(engine)
        session.record_vote(2, 1)
        session.record_vote(5, 1)

        self.assertEqual(controller.vote_count(), {1: 1})

    def test_old_wolf_king_payload_is_ignored_and_guard_is_exposed(self):
        client = TestClient(app)
        response = client.post(
            "/api/werewolf/create",
            json={
                "player_count": 5,
                "config": {
                    "roles": {
                        "werewolf": 1,
                        "seer": 1,
                        "witch": 1,
                        "guard": 1,
                        "villager": 1,
                    },
                    "has_wolf_king": True,
                    "has_guard": True,
                    "has_badge": True,
                },
            },
        )

        self.assertEqual(response.status_code, 200)
        config = response.json()["config"]
        self.assertTrue(config["has_guard"])
        self.assertNotIn("has_wolf_king", config)
        self.assertNotIn("wolf_king", config["roles"])


if __name__ == "__main__":
    unittest.main()
