"""4단계 확인. 실행: python -m unittest test_step4"""

import random
import unittest
from collections import Counter

from equity import ALL_CARDS, pot_odds, starting_hand_rank, win_rate
from game import Player, Table, View
from hands import best_hand, quick_score
from simulate import play_hand
from smart_ai import PERSONALITIES, Personality, SmartAI
from test_step1 import cards


def view(hole, board="", pot=1000, to_call=0, opponents=1, chips=10_000, raises=None):
    return View(
        cards=tuple(cards(hole)),
        board=tuple(cards(board)),
        chips=chips,
        pot=pot,
        opponents=opponents,
        to_call=to_call,
        min_raise_to=min(to_call * 2 or 100, chips),
        max_raise_to=chips,
        bet=0,
        big_blind=100,
        raises=raises if raises is not None else int(to_call > 0),
    )


def ai(looseness=0.25, aggression=0.0, bluff=0.0):
    return SmartAI(Personality("시험", looseness, aggression, bluff), random.Random(1))


class QuickScoreTest(unittest.TestCase):
    def test_same_as_best_hand(self):
        rng = random.Random(1)
        for _ in range(10_000):
            hand = rng.sample(ALL_CARDS, rng.choice([5, 6, 7]))
            self.assertEqual(quick_score(hand), best_hand(hand)[0], hand)

    def test_rare_hands(self):
        for text in (
            "As 2s 3s 4s 5s Kd Kc",  # 가장 낮은 스트레이트 플러시
            "Ts Js Qs Ks As 2d 2c",
            "9s 9h 9d 9c 5s 5h 5d",
            "9s 9h 9d 5c 5s 5h Ad",
            "Ks Kh 8d 8c 3s 3h Ad",
            "As Ah 2d 3c 4s 5h 9d",
        ):
            self.assertEqual(quick_score(cards(text)), best_hand(cards(text))[0], text)


class WinRateTest(unittest.TestCase):
    def rate(self, hole, board="", opponents=1):
        rng = random.Random(1)
        return win_rate(cards(hole), cards(board), opponents, 5000, rng)

    def test_known_values(self):
        for hole, opponents, known in (
            ("As Ah", 1, 0.852),
            ("As Ah", 7, 0.388),
            ("As Ks", 1, 0.670),
            ("7s 2h", 1, 0.346),
        ):
            self.assertAlmostEqual(self.rate(hole, "", opponents), known, delta=0.025)

    def test_certain_win_and_certain_tie(self):
        royal = "Ts Js Qs Ks"
        self.assertEqual(self.rate("As 2d", royal + " 3h", 3), 1)
        self.assertAlmostEqual(self.rate("2h 3d", royal + " As", 3), 1 / 4)


class DecisionTest(unittest.TestCase):
    BOARD = "Ah 9d 4c 2s"

    def test_pot_odds(self):
        self.assertAlmostEqual(pot_odds(view("As Ah", pot=900, to_call=100)), 0.1)

    def test_starting_hand_order(self):
        ranks = [starting_hand_rank(cards(t)) for t in ("As Ah", "As Ks", "7s 7h", "7s 2h")]
        self.assertEqual(ranks, sorted(ranks))
        self.assertLess(ranks[0], 0.01)
        self.assertEqual(ranks[-1], 1)

    def test_weak_hand_folds_to_big_bet_but_calls_tiny_one(self):
        big = view("Kh Qd", self.BOARD, pot=2000, to_call=1000)
        tiny = view("Kh Qd", self.BOARD, pot=2000, to_call=50)
        self.assertEqual(ai().decide(big)[0], "fold")
        self.assertEqual(ai().decide(tiny)[0], "call")

    def test_strong_hand(self):
        spot = view("As Ad", self.BOARD, pot=2000, to_call=1000)
        self.assertEqual(ai(aggression=0).decide(spot)[0], "call")
        self.assertEqual(ai(aggression=1).decide(spot)[0], "raise")

    def test_reraise_means_opponent_is_strong(self):
        # K 원페어로 상대의 벳은 받지만, 내 벳에 레이즈가 돌아오면 물러납니다.
        board = "7s 8c Jd 4s Kh"
        bet = view("Ts Kd", board, pot=6000, to_call=3000, raises=1)
        self.assertEqual(ai(looseness=0.2).decide(bet)[0], "call")
        reraise = bet._replace(raises=3)
        self.assertEqual(ai(looseness=0.2).decide(reraise)[0], "fold")
        nuts = view("Ts 9d", board, pot=6000, to_call=3000, raises=3)
        self.assertEqual(ai(aggression=1).decide(nuts)[0], "raise")

    def test_bluff_only_when_personality_allows(self):
        spot = view("7h 6d", "Ah Kd 4c 2s")
        self.assertEqual(ai(bluff=0).decide(spot)[0], "check")
        self.assertEqual(ai(bluff=1).decide(spot)[0], "raise")

    def test_bigger_raise_needs_better_hand(self):
        small = view("Ts 9s", pot=350, to_call=100, opponents=5)
        large = view("Ts 9s", pot=10_150, to_call=10_000, opponents=5)
        self.assertEqual(ai().decide(small)[0], "call")
        self.assertEqual(ai().decide(large)[0], "fold")
        aces = view("As Ah", pot=10_150, to_call=10_000, opponents=5)
        self.assertEqual(ai().decide(aces)[0], "call")

    def test_looser_personality_plays_more_hands(self):
        rng = random.Random(1)
        holes = [tuple(rng.sample(ALL_CARDS, 2)) for _ in range(400)]
        played = Counter()
        for personality in PERSONALITIES:
            player = SmartAI(personality, rng)
            for hole in holes:
                spot = view("As Ah", pot=150, to_call=100, opponents=5, raises=0)
                spot = spot._replace(cards=hole)
                played[personality.looseness] += player.decide(spot)[0] != "fold"
        for looseness, count in played.items():
            self.assertAlmostEqual(count / len(holes), looseness, delta=0.06)


class TableTest(unittest.TestCase):
    def test_every_personality_follows_the_rules(self):
        for number, personality in enumerate(PERSONALITIES):
            player = SmartAI(personality, random.Random(number), samples=20)
            table = Table([Player(f"AI{i}", 200) for i in range(7)], 1, 2)
            for hand in range(60):
                if not table.is_over:
                    play_hand(table, player, f"{number}-{hand}", Counter())


if __name__ == "__main__":
    unittest.main()
