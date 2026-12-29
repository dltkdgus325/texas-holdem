"""3단계 확인. 실행: python -m unittest test_step3"""

import io
import random
import unittest
from contextlib import redirect_stdout
from itertools import cycle
from unittest.mock import patch

import play
from cards import Deck
from game import Hand, Player, View

FREE = View((), (), 1000, 300, 3, 0, 100, 1000, 0, 100, 0)  # 체크할 수 있는 상황
FACING_BET = View((), (), 1000, 300, 3, 200, 400, 1000, 0, 100, 1)  # 콜 200이 필요한 상황
SHORT = View((), (), 150, 300, 3, 150, None, None, 0, 100, 1)  # 콜하면 올인인 상황


class CommandTest(unittest.TestCase):
    def test_c_means_check_or_call(self):
        self.assertEqual(play.parse_command("c", FREE), ("check", None))
        self.assertEqual(play.parse_command("c", FACING_BET), ("call", None))

    def test_raise_amount(self):
        for text in ("r 600", "R600", "레이즈 600", "벳600", "ㄱ 600", " r  600 "):
            self.assertEqual(play.parse_command(text, FACING_BET), ("raise", 600))
        self.assertEqual(play.parse_command("r 1,000", FREE), ("raise", 1000))

    def test_all_in(self):
        self.assertEqual(play.parse_command("a", FACING_BET), ("raise", 1000))
        self.assertEqual(play.parse_command("올인", SHORT), ("call", None))

    def test_check_never_turns_into_call(self):
        self.assertEqual(play.parse_command("체크", FACING_BET), ("check", None))

    def test_unclear_input(self):
        for text in ("", "hello", "r", "r abc", "600", "c 600", "r -5", "f f"):
            with self.assertRaises(ValueError, msg=text):
                play.parse_command(text, FACING_BET)

    def test_quit(self):
        with self.assertRaises(play.Quit):
            play.parse_command("그만", FREE)


class ScreenTest(unittest.TestCase):
    def test_bad_input_asks_again_and_keeps_chips(self):
        players = [Player("나", 1000), Player("컴퓨터1", 1000)]
        hand = Hand(players, 0, 50, 100, Deck(1))
        answers = ["", "체크", "r 120", "r 99999", "f"]  # 마지막만 가능한 행동
        output = io.StringIO()
        with patch("builtins.input", side_effect=answers), redirect_stdout(output):
            play.my_turn(hand)
        self.assertIsNone(hand.turn)
        self.assertEqual([player.chips for player in players], [950, 1050])
        self.assertIn("체크할 수 없습니다", output.getvalue())
        self.assertIn("200~1000", output.getvalue())

    def test_opponent_cards_are_hidden_on_my_turn(self):
        players = [Player(str(seat), 1000) for seat in range(6)]
        hand = Hand(players, 3, 50, 100, Deck(1))  # 자리 0이 먼저 행동하는 판
        output = io.StringIO()
        with patch("builtins.input", return_value="f"), redirect_stdout(output):
            play.my_turn(hand)
        for player in players[1:]:
            for card in player.cards:
                self.assertNotIn(str(card), output.getvalue())


class WholeGameTest(unittest.TestCase):
    def test_games_finish_with_messy_input(self):
        """엉뚱한 입력까지 섞어 게임 30번을 끝까지 진행합니다."""
        for seed in range(30):
            rng = random.Random(seed)
            words = ["c"] * 6 + ["f", "a", "r 300", "r 2000", "체크", "콜", "", "음?"]
            output = io.StringIO()
            with (
                patch("builtins.input", side_effect=lambda _: rng.choice(words)),
                patch("play.SAMPLES", 10),  # 빨리 끝나도록 대충 계산합니다.
                redirect_stdout(output),
            ):
                level = list(play.LEVELS)[seed % 4]
                play.play_game(2 + seed % 9, seed, delay=0, level=level)
            won = "축하합니다!" in output.getvalue()
            lost = "만에 탈락했습니다." in output.getvalue()
            self.assertNotEqual(won, lost)
            self.assertIn("성향은 이랬습니다", output.getvalue())

    def test_winning_the_whole_game(self):
        """늘 물러나는 상대들에게 계속 올인하면 모두 이기고 끝납니다."""

        class Folder:
            def decide(self, view):
                return ("fold" if view.to_call > 0 else "check"), None

        ais = {seat: Folder() for seat in range(1, 6)}
        output = io.StringIO()
        with (
            # 상대가 이미 올인이라 더 올릴 수 없을 때는 c로 넘어갑니다.
            patch("builtins.input", side_effect=cycle(["a", "c"])),
            patch("play.START_CHIPS", 500),
            redirect_stdout(output),
        ):
            play.play_until_over(6, 1, ais, delay=0)
        self.assertIn("모두 이겼습니다", output.getvalue())
        self.assertNotIn("만에 탈락했습니다.", output.getvalue())


if __name__ == "__main__":
    unittest.main()
