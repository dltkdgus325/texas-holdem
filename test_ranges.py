"""상대 패 좁히기 확인. 실행: python -m unittest test_ranges"""

import random
import unittest

from cards import Card
from equity import win_rate
from hands import best_hand
from ranges import likely_hands, win_rate_against
from test_step4 import view

RAISED, CALLED = (0, "raise", 0), (0, "call", 1)
BET, CHECKED = (3, "raise", 0), (3, "check", 0)


def my_win(hole, board, *opponents, seats=6):
    seen = view(hole, board)
    hands = [likely_hands(seen.cards, seen.board, actions, seats) for actions in opponents]
    return win_rate_against(seen.cards, seen.board, hands, 4000, random.Random(1))


class RangesTest(unittest.TestCase):
    def test_unknown_opponents_can_hold_anything(self):
        for hole, board, count in (("As 4h", "", 1), ("9s 8s", "7s 6d 2c", 2)):
            seen = view(hole, board)
            answer = win_rate(seen.cards, seen.board, count, 4000, random.Random(2))
            self.assertAlmostEqual(my_win(hole, board, *[[]] * count), answer, delta=0.04)

    def test_stronger_actions_mean_stronger_hands(self):
        hand = ("Ac 2d", "Jd Qd 3s")
        rates = [
            my_win(*hand, actions)
            for actions in (
                [],
                [CALLED],
                [RAISED, BET],
                [RAISED, CHECKED, (3, "raise", 1)],  # 체크했다가 내 벳에 레이즈
            )
        ]
        self.assertEqual(rates, sorted(rates, reverse=True))
        self.assertGreater(rates[0], 0.42)
        self.assertLess(rates[2], 0.27)

    def test_gto_bluffs_more(self):
        """GTO 상대의 벳에는 약한 패도 섞여 있어, 어중간한 내 패의 승률이 더 높습니다."""
        seen = view("9c 9d", "Kd 7s 3h")
        rates = []
        for gto in (False, True):
            hands = [likely_hands(seen.cards, seen.board, [RAISED, BET], 6, gto)]
            rates.append(win_rate_against(seen.cards, seen.board, hands, 4000, random.Random(1)))
        self.assertGreater(rates[1], rates[0] + 0.02)

    def test_check_hides_little(self):
        hand = ("Ac 2d", "Jd Qd 3s")
        self.assertAlmostEqual(my_win(*hand, [CHECKED]), my_win(*hand, []), delta=0.08)

    def test_fewer_players_come_in_with_weaker_hands(self):
        many = my_win("Ks Qh", "", [RAISED], seats=6)
        self.assertGreater(my_win("Ks Qh", "", [RAISED], seats=2), many + 0.02)

    def test_only_cards_i_cannot_see(self):
        seen = view("As Ah", "Ad Kh 9c")
        hands, weights = likely_hands(seen.cards, seen.board, [RAISED, BET], 6)
        self.assertEqual(len(hands), 47 * 46 // 2)
        self.assertTrue(all(weight > 0 for weight in weights))
        for pair in hands:
            self.assertTrue(set(pair).isdisjoint({*seen.cards, *seen.board}))

    def test_two_opponents_never_share_a_card(self):
        # 두 상대가 모두 A 한 장씩만 가질 수 있게 하면, 남은 A 두 장을 나눠 가져야 합니다.
        seen = view("As Ah", "Kd 9c 4h 3s 2d")
        aces = [Card(14, "♦"), Card(14, "♣")]
        five = [(ace, Card(5, suit)) for ace in aces for suit in "♠♥"]
        opponents = [(five, [1.0] * 4), (five, [1.0] * 4)]
        # A-2-3-4-5 스트레이트라서 내가 이기는 일은 없습니다.
        self.assertEqual(best_hand([*five[0], *seen.board])[0][0], 4)
        rate = win_rate_against(seen.cards, seen.board, opponents, 200, random.Random(3))
        self.assertEqual(rate, 0)


if __name__ == "__main__":
    unittest.main()
