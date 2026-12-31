"""인원과 난이도 고르기 확인. 실행: python -m unittest test_levels"""

import random
import unittest
from collections import Counter
from unittest.mock import patch

import pygame

import play
import screen
from cards import Deck
from game import Hand, Player
from play import LEVELS, make_ais
from smart_ai import PERSONALITIES, play_range
from test_step5 import GuiTest


class OpponentTest(unittest.TestCase):
    def test_opponents_match_the_level(self):
        for level, (_, choices) in LEVELS.items():
            for count in range(2, 11):
                ais = make_ais(count, 3, level)
                self.assertEqual(list(ais), list(range(1, count)))
                seated = Counter(ai.personality for ai in ais.values())
                self.assertLessEqual(set(seated), set(choices))
                # 모든 성향이 한 번씩 앉은 다음에만 같은 성향이 또 나옵니다.
                times = [seated[personality] for personality in choices]
                self.assertLessEqual(max(times) - min(times), 1, (level, count))

    def test_old_game_numbers_seat_the_same_opponents(self):
        expected = random.Random("7-성향").sample(PERSONALITIES, 7)
        self.assertEqual([ai.personality for ai in make_ais(8, 7, "보통").values()], expected)

    def test_fewer_players_means_more_hands(self):
        ranges = []
        for count in (2, 3, 5, 6, 10):
            hand = Hand([Player(str(s), 10_000) for s in range(count)], 0, 50, 100, Deck(1))
            ranges.append(round(play_range(hand.view(), 0.22), 2))
        self.assertEqual(ranges, [0.71, 0.46, 0.27, 0.22, 0.22])


class CommandTest(unittest.TestCase):
    def run_with(self, *words):
        with patch("sys.argv", ["play.py", *words]), patch("play.play_game") as game:
            with patch("sys.stdout"):
                play.main()
        return game.call_args

    def test_words_in_any_order(self):
        for words in (("8", "어려움", "5"), ("어려움", "8", "5")):
            call = self.run_with(*words)
            self.assertEqual((call.args, call.kwargs["level"]), ((8, 5), "어려움"))
        self.assertEqual(self.run_with().kwargs["level"], "GTO")

    def test_wrong_words(self):
        for words in (("1",), ("11",), ("아주어려움",)):
            with self.assertRaises(SystemExit):
                self.run_with(*words)


class StartScreenTest(GuiTest):
    def test_every_choice_starts_that_game(self):
        for level in LEVELS:
            for count in (2, 6, 10):
                app = self.new_app()
                app.new_game()
                for label in (level, f"{count}명"):
                    app.draw()
                    next(b for b in app.buttons() if b.label == label).on_click()
                self.assertEqual(len(app.session.players), count)
                self.assertEqual(app.session.level, level)
                app.draw()
                app.end()
                app.draw()
                app.new_game()
                self.assertEqual(app.level, level)  # 다음 게임에도 그대로입니다.

    def test_start_buttons_do_not_overlap(self):
        app = self.new_app()
        app.new_game()
        rects = [button.rect for button in app.buttons()]
        self.assertEqual(len(rects), 14)
        for index, rect in enumerate(rects):
            self.assertEqual(rect.collidelist(rects[index + 1 :]), -1)
            self.assertTrue(app.surface.get_rect().contains(rect))

    def test_seats_and_bets_have_room(self):
        """몇 명이든 이름표와 카드가 서로 겹치지 않고, 건 칩이 바닥 카드를 가리지 않습니다."""
        board = pygame.Rect(294, 262, 342, 88)
        for count in range(2, 11):
            seats, bets = [], []
            for seat in range(1, count):
                x, y = screen.seat_center(seat, count)
                seats.append(pygame.Rect(x - 66, y - 92, 146, 142))  # 카드, 이름표, 한 행동
                x, y = screen.bet_spot(seat, count)
                bets.append(pygame.Rect(x - 43, y - 56, 86, 82))  # 칩 네 줄과 금액
            for index, rect in enumerate(seats):
                with self.subTest(count=count, seat=index + 1):
                    self.assertTrue(screen.TABLE.contains(rect))
                    self.assertEqual(rect.collidelist(seats[index + 1 :]), -1)
                    self.assertFalse(bets[index].colliderect(board))
                    self.assertEqual(bets[index].collidelist(bets[index + 1 :]), -1)


if __name__ == "__main__":
    unittest.main()
