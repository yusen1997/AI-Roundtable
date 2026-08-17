import unittest
from collections import Counter

from app.simulation.games.werewolf.random_assignment import (
    RandomAssignmentOptions,
    randomize_all,
    randomize_models,
    randomize_personas,
    randomize_roles,
    shuffle_seat_order,
)
from app.simulation.games.werewolf.rules import WerewolfConfig


def seats(count=9):
    return [
        {
            "seatNumber": index,
            "modelId": f"model-{index}",
            "personaId": "analyst",
            "roleId": "hidden",
            "playerType": "AI",
        }
        for index in range(1, count + 1)
    ]


class WerewolfRandomAssignmentTests(unittest.TestCase):
    def test_classic_9_role_counts_remain_correct(self):
        assigned = randomize_roles(
            seats(),
            WerewolfConfig.classic_9_player(),
            random_seed=123,
        )
        counts = Counter(seat["roleId"] for seat in assigned)

        self.assertEqual(counts["werewolf"], 3)
        self.assertEqual(counts["villager"], 3)
        self.assertEqual(counts["seer"], 1)
        self.assertEqual(counts["witch"], 1)
        self.assertEqual(counts["hunter"], 1)

    def test_roles_randomly_distributed(self):
        config = WerewolfConfig.classic_9_player()
        first = [seat["roleId"] for seat in randomize_roles(seats(), config, random_seed=1)]
        second = [seat["roleId"] for seat in randomize_roles(seats(), config, random_seed=2)]

        self.assertNotEqual(first, second)

    def test_model_assignment_works_without_duplication_when_enough_models(self):
        models = [{"id": f"m{index}", "provider": "test"} for index in range(9)]
        assigned = randomize_models(seats(), models, random_seed=1)

        self.assertEqual(len({seat["modelId"] for seat in assigned}), 9)

    def test_model_duplication_fallback_is_balanced(self):
        models = [{"id": "a"}, {"id": "b"}, {"id": "c"}, {"id": "d"}]
        assigned = randomize_models(seats(), models, random_seed=1)
        counts = Counter(seat["modelId"] for seat in assigned)

        self.assertLessEqual(max(counts.values()) - min(counts.values()), 1)

    def test_moderator_persona_excluded(self):
        assigned = randomize_personas(seats(), random_seed=1)

        self.assertNotIn("moderator", {seat["personaId"] for seat in assigned})

    def test_human_seat_preserved_when_shuffle_seats(self):
        current = seats(3)
        current[0]["playerType"] = "HUMAN"
        current[0]["modelId"] = "human-model"
        current[0]["roleId"] = "seer"
        shuffled = shuffle_seat_order(current, random_seed=4)

        self.assertEqual(shuffled[0]["playerType"], "HUMAN")
        self.assertEqual(shuffled[0]["modelId"], "human-model")
        self.assertEqual(shuffled[0]["roleId"], "seer")

    def test_seeded_randomize_all_is_deterministic(self):
        models = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
        config = WerewolfConfig.classic_9_player()
        first = randomize_all(
            seats(),
            models,
            config,
            options=RandomAssignmentOptions(random_seed=42, shuffle_seats=True),
        )
        second = randomize_all(
            seats(),
            models,
            config,
            options=RandomAssignmentOptions(random_seed=42, shuffle_seats=True),
        )

        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
