"""2단계 확인. 실행: python -m unittest test_step2"""

import unittest

from cards import Deck
from game import Hand, Player, fit_raise
from pots import split_pots
from simulate import simulate
from test_step1 import cards


class FixedDeck(Deck):
    """정해 둔 순서대로 나오는 덱. 앞자리부터 두 장씩, 그다음 바닥 카드입니다."""

    def __init__(self, text):
        self.cards = cards(text)[::-1]


def new_hand(stacks, button=0, deck=None):
    """블라인드 50/100으로 한 판을 시작합니다. 자리 번호는 0부터입니다."""
    players = [Player(str(seat), chips) for seat, chips in enumerate(stacks)]
    return Hand(players, button, 50, 100, deck or Deck(1))


def chips(hand):
    return [player.chips for player in hand.players]


class PotTest(unittest.TestCase):
    def test_side_pot(self):
        pots = split_pots([100, 300, 300], [0, 1, 2])
        self.assertEqual(pots, [(300, [0, 1, 2]), (400, [1, 2])])

    def test_folded_chips_stay_in_pots(self):
        pots = split_pots([100, 200, 300, 300], [0, 2, 3])
        self.assertEqual(pots, [(400, [0, 2, 3]), (500, [2, 3])])


class TurnOrderTest(unittest.TestCase):
    def test_blinds_and_first_turn(self):
        hand = new_hand([1000] * 6)
        self.assertEqual(chips(hand), [1000, 950, 900, 1000, 1000, 1000])
        self.assertEqual(hand.turn, 3)  # 빅블라인드 다음 자리

    def test_heads_up_button_posts_small_blind(self):
        hand = new_hand([1000, 1000])
        self.assertEqual(chips(hand), [950, 900])
        self.assertEqual(hand.turn, 0)  # 프리플랍은 버튼이 먼저
        hand.act("call")
        hand.act("check")
        self.assertEqual(len(hand.board), 3)
        self.assertEqual(hand.turn, 1)  # 플랍부터는 버튼이 나중

    def test_big_blind_gets_last_word(self):
        hand = new_hand([1000] * 3)
        hand.act("call")
        hand.act("call")
        self.assertEqual((hand.turn, len(hand.board)), (2, 0))
        self.assertIsNotNone(hand.view().min_raise_to)
        hand.act("check")
        self.assertEqual((hand.turn, len(hand.board)), (1, 3))

    def test_raise_gives_everyone_another_turn(self):
        hand = new_hand([1000] * 3)
        hand.act("call")
        hand.act("call")
        hand.act("raise", 300)
        self.assertEqual(hand.turn, 0)
        hand.act("call")
        self.assertEqual((hand.turn, len(hand.board)), (1, 0))

    def test_player_without_chips_is_skipped(self):
        hand = new_hand([1000, 0, 1000, 1000])
        self.assertEqual(chips(hand), [1000, 0, 950, 900])
        self.assertEqual(hand.turn, 0)

    def test_everyone_folds_to_big_blind(self):
        hand = new_hand([1000] * 3)
        hand.act("fold")
        hand.act("fold")
        self.assertIsNone(hand.turn)
        self.assertEqual(chips(hand), [1000, 950, 1050])


class RaiseTest(unittest.TestCase):
    def test_min_raise_follows_last_raise(self):
        hand = new_hand([5000] * 4)
        self.assertEqual(hand.view().min_raise_to, 200)
        hand.act("raise", 500)  # 100에서 500으로, 폭은 400
        self.assertEqual(hand.view().min_raise_to, 900)
        with self.assertRaises(ValueError):
            hand.act("raise", 899)

    def test_bets_follow_the_unit(self):
        """100 단위 테이블에서는 올인만 아무 금액이나 됩니다."""
        players = [Player(str(seat), amount) for seat, amount in enumerate([5000, 350, 5000])]
        hand = Hand(players, 0, 50, 100, Deck(1), unit=100)
        with self.assertRaises(ValueError):
            hand.act("raise", 250)
        self.assertEqual([fit_raise(hand.view(), n) for n in (0, 249, 250, 9e9)], [200, 200, 300, 5000])
        hand.act("call")
        hand.act("raise", 350)  # 올인
        self.assertEqual(hand.view().min_raise_to, 600)
        self.assertEqual((hand.view().at_risk, hand.view().lead), (4900, None))
        hand.act("call")
        hand.act("raise", 700)
        self.assertEqual(hand.view().min_raise_to, 1100)  # 700에 폭 350을 더한 1050을 올린 값
        hand.act("call")
        view = hand.view()
        self.assertEqual(view.lead, 0)  # 플랍 전에 마지막으로 레이즈한 버튼
        self.assertEqual((view.opener, view.opened), (2, 2))  # 맨 처음은 스몰블라인드

    def test_min_bet_after_flop_is_big_blind(self):
        hand = new_hand([1000] * 2)
        hand.act("raise", 400)
        hand.act("call")
        self.assertEqual(hand.view().min_raise_to, 100)

    def test_short_all_in_does_not_reopen_raising(self):
        # 자리 3이 300으로 레이즈, 자리 0은 400으로 올인(폭 100이라 모자람)
        hand = new_hand([400, 5000, 5000, 5000])
        hand.act("raise", 300)
        hand.act("raise", 400)
        self.assertEqual(hand.view().min_raise_to, 600)  # 아직 행동 전인 사람은 가능
        hand.act("call")
        hand.act("fold")
        self.assertEqual((hand.turn, hand.view().to_call), (3, 100))
        self.assertIsNone(hand.view().min_raise_to)  # 이미 행동한 사람은 불가능

    def test_two_short_all_ins_can_add_up_to_a_raise(self):
        # 300 -> 400 -> 500. 하나씩은 모자라지만 합치면 폭 200이 됩니다.
        hand = new_hand([400, 500, 5000, 5000])
        hand.act("raise", 300)
        hand.act("raise", 400)
        hand.act("raise", 500)
        hand.act("call")
        self.assertEqual((hand.turn, hand.view().min_raise_to), (3, 700))

    def test_cannot_raise_when_others_are_all_in(self):
        hand = new_hand([300, 1000])
        hand.act("raise", 300)
        self.assertEqual(hand.view().to_call, 200)
        self.assertIsNone(hand.view().min_raise_to)

    def test_wrong_actions_are_refused(self):
        hand = new_hand([1000] * 3)
        for action in ("check", "dance"):
            with self.assertRaises(ValueError):
                hand.act(action)
        hand.act("call")
        hand.act("call")
        for action in ("call", "fold"):
            with self.assertRaises(ValueError):
                hand.act(action)


class PayoutTest(unittest.TestCase):
    BOARD = " 2c 7d 9h Jc 3s"

    def test_short_stack_wins_only_main_pot(self):
        # 자리 0이 AA로 가장 세지만 100만 냈습니다. 나머지는 KK인 자리 1이 가져갑니다.
        deck = FixedDeck("As Ah Ks Kh Qs Qh" + self.BOARD)
        hand = new_hand([100, 300, 500], deck=deck)
        hand.act("call")
        hand.act("raise", 300)
        hand.act("call")
        self.assertEqual(hand.results, [(300, [0]), (400, [1])])
        self.assertEqual(chips(hand), [300, 400, 200])

    def test_uncalled_bet_comes_back(self):
        deck = FixedDeck("Qs Qh As Ah" + self.BOARD)
        hand = new_hand([1000, 300], deck=deck)
        hand.act("raise", 1000)
        hand.act("call")
        self.assertEqual(hand.results, [(600, [1])])
        self.assertEqual(chips(hand), [700, 600])

    def test_odd_chip_goes_to_first_seat_after_button(self):
        # 자리 1과 2가 비기고, 폴드한 자리 3의 칩 때문에 팟이 홀수입니다.
        deck = FixedDeck("2s 2h Ks Qh Kh Qs 4s 5h" + " Ac Kd 9h 8c 3s")
        hand = new_hand([1000, 1000, 1000, 1000], deck=deck)
        hand.act("raise", 201)
        hand.act("fold")
        hand.act("call")
        hand.act("call")
        hand.act("raise", 300)
        hand.act("call")
        hand.act("fold")
        while hand.turn is not None:
            hand.act("check")
        self.assertEqual(hand.results, [(1203, [1, 2])])
        self.assertEqual(chips(hand), [1000, 1101, 1100, 799])

    def test_big_blind_too_short_to_pay_in_full(self):
        # 빅블라인드가 30만 내고 올인. 스몰블라인드는 이미 50을 냈으니 더 낼 것이 없습니다.
        deck = FixedDeck("As Ah Ks Kh" + self.BOARD)
        hand = new_hand([1000, 30], deck=deck)
        self.assertIsNone(hand.turn)
        self.assertEqual(chips(hand), [1030, 0])


class ViewTest(unittest.TestCase):
    def test_view_has_no_opponent_cards(self):
        hand = new_hand([1000] * 6)
        shown = repr(hand.view())
        for seat, player in enumerate(hand.players):
            for card in player.cards:
                self.assertEqual(repr(card) in shown, seat == hand.turn)


class SimulationTest(unittest.TestCase):
    def test_random_hands(self):
        simulate(500, seed=1)


if __name__ == "__main__":
    unittest.main()
