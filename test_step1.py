"""1단계 확인. 실행: python -m unittest test_step1"""

import unittest
from collections import Counter
from itertools import combinations

from cards import Card, Deck
from hands import best_hand, hand_name, score_five

LETTERS = {"T": 10, "J": 11, "Q": 12, "K": 13, "A": 14}
SUIT_LETTERS = {"s": "♠", "h": "♥", "d": "♦", "c": "♣"}


def cards(text):
    """"As Td"처럼 짧게 적은 글자를 카드로 바꿉니다."""
    return [
        Card(LETTERS.get(word[0]) or int(word[0]), SUIT_LETTERS[word[1]])
        for word in text.split()
    ]


def score(text):
    return best_hand(cards(text))[0]


class DeckTest(unittest.TestCase):
    def test_52_different_cards(self):
        self.assertEqual(len(set(Deck().deal(52))), 52)

    def test_same_seed_same_order(self):
        self.assertEqual(Deck(7).cards, Deck(7).cards)
        self.assertNotEqual(Deck(7).cards, Deck(8).cards)

    def test_cannot_deal_too_many(self):
        deck = Deck()
        deck.deal(50)
        with self.assertRaises(ValueError):
            deck.deal(3)


class HandTest(unittest.TestCase):
    def test_kicker_decides(self):
        self.assertGreater(score("Ks Kh Ad 9c 4s"), score("Kd Kc Qd 9h 4h"))

    def test_same_strength_is_tie(self):
        self.assertEqual(score("Ks Kh Ad 9c 4s"), score("Kd Kc Ah 9h 4h"))

    def test_ace_low_straight_is_the_lowest(self):
        wheel = score("As 2h 3d 4c 5s")
        self.assertEqual(hand_name(wheel), "스트레이트")
        self.assertLess(wheel, score("2s 3h 4d 5c 6s"))

    def test_straight_does_not_wrap(self):
        self.assertEqual(hand_name(score("Qs Kh Ad 2c 3s")), "하이카드")

    def test_full_house_compares_triple_first(self):
        self.assertGreater(score("3s 3h 3d 2c 2s"), score("2h 2d 2c As Ah"))

    def test_seven_cards_two_triples(self):
        self.assertEqual(score("9s 9h 9d 5c 5s 5h Ad"), (6, (9, 5)))

    def test_seven_cards_three_pairs(self):
        self.assertEqual(score("Ks Kh 8d 8c 3s 3h Ad"), (2, (13, 8, 14)))

    def test_board_plays_is_tie(self):
        board = " Ts Jh Qd Kc As"
        self.assertEqual(score("2s 3h" + board), score("4d 4c" + board))

    def test_royal_flush_name(self):
        self.assertEqual(hand_name(score("Ts Js Qs Ks As 2d 2c")), "로열 플러시")

    def test_every_five_card_hand(self):
        """5장짜리 패 2,598,960가지를 전부 판정해 알려진 개수와 비교합니다."""
        counts = Counter(score_five(five)[0] for five in combinations(Deck().cards, 5))
        self.assertEqual(
            [counts[category] for category in range(9)],
            [1302540, 1098240, 123552, 54912, 10200, 5108, 3744, 624, 40],
        )


if __name__ == "__main__":
    unittest.main()
