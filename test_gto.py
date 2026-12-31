"""GTO AI 확인. 실행: python -m unittest test_gto"""

import random
import unittest
from collections import Counter

from cards import Deck
from game import Hand, Player
from gto_ai import (
    ACTIONS,
    BEFORE_FLOP,
    GTO,
    GtoAI,
    better_share,
    choices,
    draw,
    hand_step,
    load_table,
    make_ai,
    situation,
    strategy,
)
from pro_ai import PRO, ProAI
from smart_ai import PERSONALITIES
from test_step1 import cards


def shares(view):
    """행동마다 GTO가 고르는 비율."""
    found = Counter()
    for (action, _), share in strategy(view):
        found[action] += share
    return found


def spot(hole, *actions, count=6, board="", chips=10_000):
    """정해진 행동을 한 뒤, 차례인 사람이 hole을 들었을 때 보는 화면."""
    hand = Hand([Player(str(s), chips) for s in range(count)], 0, 50, 100, Deck(1), 100)
    for action in actions:
        hand.act(*(action if isinstance(action, tuple) else (action,)))
    return hand.view()._replace(cards=tuple(cards(hole)), board=tuple(cards(board)))


class TableTest(unittest.TestCase):
    def test_table_fits_the_situations(self):
        table = load_table()
        self.assertEqual(len(table), (BEFORE_FLOP + 8 * 3 * 3 * 2 * 3 * 5 * 9 * 30) * ACTIONS)
        self.assertTrue(set(table) <= set("0123456789abcdefghijklmnopqrstuvwxyz"))

    def test_strength_of_a_hand(self):
        def tupled(*texts):
            return [tuple(cards(text)) for text in texts]

        nuts, board = tupled("As Ks", "Qs Js Ts")
        self.assertLess(better_share(nuts, board), 0.001)
        for hole, table, expected in (
            ("As 4s", "Ks 9s 2h", 2),  # 플러시까지 한 장
            ("9h 8c", "7d 6s 2h", 2),  # 5나 10
            ("9h 8c", "6d 5s 2h", 1),  # 7
            ("9h 8c", "7d 6s 5h", 0),  # 이미 스트레이트
            ("Ah Kc", "7d 6s 5h", 0),  # 바닥만으로 되는 숫자는 세지 않습니다.
        ):
            self.assertEqual(draw(*tupled(hole, table)), expected, (hole, table))
        river = tupled("As Ad", "Ah 9d 4c Ks 7h")
        self.assertEqual(hand_step(*river), 0)

    def test_any_hand_can_be_looked_up(self):
        """아무렇게나 친 판에서도 표를 벗어나지 않고, 고른 행동이 규칙에 맞습니다."""
        rng = random.Random(5)
        size = len(load_table()) // ACTIONS
        ai = GtoAI(rng)
        for number in range(400):
            count = rng.randint(2, 10)
            players = [Player(str(s), rng.choice((150, 990, 4000, 10_000))) for s in range(count)]
            hand = Hand(players, rng.randrange(count), 50, 100, Deck(number), 100)
            while hand.turn is not None:
                view = hand.view()
                self.assertTrue(0 <= situation(view) < size)
                self.assertAlmostEqual(sum(share for _, share in strategy(view)), 1)
                if rng.random() < 0.3:  # 가끔은 GTO가 하지 않을 행동도 합니다.
                    able = [choice for choice in choices(view) if choice]
                    hand.act(*rng.choice(able))
                else:
                    hand.act(*ai.decide(view))


class StrategyTest(unittest.TestCase):
    """널리 알려진 GTO의 모습."""

    def test_opening(self):
        self.assertGreater(shares(spot("As Ah"))["raise"], 0.95)
        self.assertGreater(shares(spot("7s 2h"))["fold"], 0.95)
        button, first = ["fold"] * 3, []  # 버튼은 넓게, 앞자리는 좁게
        for hole in ("Ks 9h", "As 5h", "Qs 9h"):
            self.assertGreater(shares(spot(hole, *button))["raise"], 0.5, hole)
            self.assertGreater(shares(spot(hole, *first))["fold"], 0.9, hole)

    def test_facing_a_raise(self):
        opened = ("raise", 300)
        self.assertGreater(shares(spot("Ks Kh", opened))["raise"], 0.6)
        self.assertGreater(shares(spot("Js 4h", opened))["fold"], 0.95)

    def test_river(self):
        """팟만 한 벳에는 절반쯤 지키고, 벳에는 센 패와 아주 약한 패가 섞입니다."""
        before = [("raise", 300), "call", "check", "check", "check", "check", "check"]
        board = "Ks 9h 4d 2c 7s"
        rng, dealt = random.Random(3), [c for c in Deck(1).cards if c not in cards(board)]
        folds, came, bets, seen = 0, 0, Counter(), Counter()
        bet = spot("As Ah", *before, ("raise", 600), count=2, board=board)
        first = spot("As Ah", *before, count=2, board=board)
        raised = spot("As Ah", before[0], count=2)
        for _ in range(400):
            hole = tuple(rng.sample(dealt, 2))
            called = shares(raised._replace(cards=hole))["call"]  # 프리플랍에서 콜했을 패만 셉니다.
            folds += called * shares(bet._replace(cards=hole))["fold"]
            came += called
            place = min(int(better_share(hole, first.board) * 4), 3)
            seen[place] += 1
            bets[place] += shares(first._replace(cards=hole))["raise"]
        self.assertTrue(0.35 < folds / came < 0.65, folds / came)
        rate = [bets[place] / seen[place] for place in range(4)]
        self.assertGreater(rate[0], rate[2])  # 센 패는 자주
        self.assertGreater(rate[3], rate[2])  # 아주 약한 패도 어중간한 패보다 자주(블러프)

    def test_make_ai(self):
        rng = random.Random(1)
        self.assertIsInstance(make_ai(GTO, rng, 5), GtoAI)
        self.assertIsInstance(make_ai(PRO, rng, 5), ProAI)
        self.assertEqual(make_ai(PERSONALITIES[0], rng, 5).personality, PERSONALITIES[0])


if __name__ == "__main__":
    unittest.main()
