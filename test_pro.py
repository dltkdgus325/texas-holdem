"""프로 기록을 따라 치는 AI 확인."""

import json
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pygame

import history
import review
import screen
from cards import Deck
from game import Hand, Player
from learn_pro import make_stats, read_choices, replay, to_cards
from play_gui import App
from pro_ai import PRO, ProAI, before_flop_key, has_draw, load_stats, look_up, make_ai, place
from random_ai import RandomAI
from smart_ai import PERSONALITIES

# 기록과 같은 모양의 예. 첫 사람이 스몰블라인드, 마지막 사람이 버튼입니다.
RECORD = {
    "players": ["가", "나", "Pluribus", "다", "라", "마"],
    "starting_stacks": [10000] * 6,
    "actions": [
        "d dh p1 2c7d", "d dh p2 KhQh", "d dh p3 3c8d", "d dh p4 AhAd", "d dh p5 4c9d",
        "d dh p6 5c5d", "p3 f", "p4 cbr 250", "p5 f", "p6 f", "p1 f", "p2 cc",
        "d db Kd8s2h", "p2 cc", "p4 cbr 300", "p2 cc", "d db 9s", "p2 cc", "p4 cc",
        "d db 3h", "p2 cc", "p4 cbr 800", "p2 cc", "p4 sm AhAd", "p2 sm KhQh",
    ],
    "finishing_stacks": [9950, 8650, 10000, 11400, 10000, 10000],
}  # fmt: skip


class ViewTest(unittest.TestCase):
    def new_hand(self, count, button=0):
        players = [Player(str(seat), 10_000) for seat in range(count)]
        return Hand(players, button, 50, 100, Deck(1))

    def test_positions(self):
        hand = self.new_hand(6)
        seen = []
        while not hand.board:
            seen.append((hand.turn, hand.view().position))
            hand.act("call" if hand.view().to_call else "check")
        # 버튼(0번)에서 세 칸 뒤인 3번이 먼저, 빅블라인드(2번)가 마지막입니다.
        self.assertEqual(seen, [(3, 3), (4, 2), (5, 1), (0, 0), (1, 5), (2, 4)])

    def test_two_players(self):
        hand = self.new_hand(2)
        self.assertEqual((hand.turn, hand.view().position), (0, 0))
        hand.act("call")
        self.assertEqual((hand.turn, hand.view().position), (1, 1))
        self.assertEqual([place(position, 2) for position in (0, 1)], ["0", "BB"])

    def test_raiser_and_last(self):
        hand = self.new_hand(6)
        self.assertIsNone(hand.view().raiser)
        hand.act("fold")
        hand.act("raise", 300)  # 4번 자리
        self.assertEqual(hand.view().raiser, 2)
        for action in ("fold", "fold", "fold", "call"):
            hand.act(action)
        view = hand.view()  # 플랍. 빅블라인드가 먼저, 레이즈한 4번이 마지막입니다.
        self.assertEqual((hand.turn, view.last, view.raiser), (2, False, 2))
        hand.act("check")
        view = hand.view()
        self.assertEqual((hand.turn, view.last, view.raiser == view.position), (4, True, True))

    def test_old_records_still_open(self):
        hand = self.new_hand(6)
        while hand.turn is not None:
            hand.act("call" if hand.view().to_call else "check")
        record = json.loads(json.dumps(history.hand_record(hand, 3, 1, 1)))
        del record["level"]
        for decision in record["decisions"]:
            for name in ("position", "seats", "raiser", "last"):
                del decision[name]
        self.assertEqual(len(review.review_hand(record)), len(record["decisions"]))


class LearnTest(unittest.TestCase):
    def test_replay_gives_recorded_result(self):
        hand = replay(RECORD)
        self.assertEqual([p.chips for p in hand.players], RECORD["finishing_stacks"])

    def test_only_human_choices_are_learned(self):
        choices = read_choices(("x/data/pluribus/100b/1.phh", RECORD))
        self.assertEqual({choice.player for choice in choices}, set("가나다라마"))
        self.assertEqual({choice.group for choice in choices}, {"100"})

        stats = make_stats(choices)
        # 다가 레이즈한 뒤 라, 마, 가는 폴드, 나는 콜했습니다.
        self.assertEqual(stats["행동"]["프리0"], [0, 0, 1])
        self.assertEqual(stats["행동"]["프리1"], [0.75, 0.25, 0])
        # 250으로 올릴 때 콜한 뒤의 팟은 250이고, 거기에 150을 얹었습니다.
        self.assertEqual(set(stats["크기"]["0|0"]), {0.6})


class ProTest(unittest.TestCase):
    def test_stats_are_shares(self):
        stats = load_stats()
        for name, shares in stats["행동"].items():
            self.assertAlmostEqual(sum(shares), 1, delta=0.003, msg=name)
            self.assertGreaterEqual(min(shares), 0)
            if name.startswith(("체크 가능", "프리0|0|0|BB")):
                self.assertEqual(shares[0], 0, name)  # 공짜일 때 폴드하지 않습니다.

    def test_look_up_goes_to_wider_situation(self):
        table = {"가": "넓음", "가|1": "자세함"}
        self.assertEqual(look_up(table, ("가", 1, "처음 봄")), "자세함")
        self.assertEqual(look_up(table, ("가", 2, "처음 봄")), "넓음")

    def test_draws(self):
        for cards, board, expected in (
            ("AhTh", "2h7h9c", True),  # 하트 네 장
            ("9c8d", "7h6s2c", True),  # 10이나 5가 오면 스트레이트
            ("9c8d", "7h5s2c", False),  # 6 하나만 되는 경우
            ("9c8d", "7h6s5c", False),  # 이미 스트레이트
            ("AhTh", "2h7h9c3s4d", False),  # 더 깔릴 카드가 없음
            ("AcKd", "9h8h7h6h", False),  # 하트 네 장이지만 모두 바닥 카드
        ):
            with self.subTest(cards=cards, board=board):
                self.assertEqual(has_draw(to_cards(cards), to_cards(board)), expected)

    def test_good_hands_are_played_more(self):
        hand = Hand([Player(str(s), 10_000) for s in range(6)], 0, 50, 100, Deck(1))
        ai, view = ProAI(random.Random(1), 10), hand.view()
        raises = {}
        for cards in ("AhAd", "AhTd", "7h2d"):
            spot = view._replace(cards=tuple(to_cards(cards)))
            raises[cards] = sum(ai.decide(spot)[0] == "raise" for _ in range(300)) / 300
        self.assertGreater(raises["AhAd"], 0.95)
        self.assertLess(raises["7h2d"], 0.03)
        self.assertLess(raises["7h2d"], raises["AhTd"])
        self.assertLess(raises["AhTd"], raises["AhAd"])

    def test_more_players_behind_means_fewer_hands(self):
        """6명 게임의 기록이지만 둘이면 더 넓게, 뒤에 사람이 많으면 더 좁게 칩니다."""

        def raises(count):
            hand = Hand([Player(str(s), 10_000) for s in range(count)], 0, 50, 100, Deck(1))
            view = hand.view()  # 맨 먼저 행동하는 사람
            ranks = [step / 100 for step in range(1, 100)]
            keys = [before_flop_key(view, rank)[:4] for rank in ranks]
            return sum(look_up(load_stats()["행동"], key)[2] for key in keys)

        shares = [raises(count) for count in (2, 3, 6, 8, 10)]
        self.assertEqual(shares, sorted(shares, reverse=True))
        self.assertEqual(len(set(shares)), len(shares))

    def test_big_raises_get_more_respect(self):
        hand = Hand([Player(str(s), 10_000) for s in range(6)], 0, 50, 100, Deck(1))
        hand.act("raise", 250)
        ai, view = ProAI(random.Random(1), 10), hand.view()
        spot = view._replace(cards=tuple(to_cards("AhQh")))
        folds = [
            sum(ai.decide(v)[0] == "fold" for _ in range(300))
            for v in (spot, spot._replace(to_call=5000, pot=5150, min_raise_to=9900))
        ]
        self.assertGreater(folds[1], folds[0] + 60)

    def test_every_decision_is_legal(self):
        """인원과 칩이 제각각이고 상대가 마구 쳐도 규칙에 맞게 행동합니다."""
        rng = random.Random(5)
        for number in range(400):
            chips = [rng.choice((60, 700, 10_000, 45_000)) for _ in range(rng.randint(2, 10))]
            players = [Player(str(seat), amount) for seat, amount in enumerate(chips)]
            hand = Hand(players, rng.randrange(len(chips)), 50, 100, Deck(number))
            ais = [rng.choice((ProAI(rng, 5), RandomAI(rng))) for _ in chips]
            while hand.turn is not None:
                hand.act(*ais[hand.turn].decide(hand.view()))
            self.assertEqual(sum(player.chips for player in players), sum(chips))

    def test_make_ai(self):
        self.assertIsInstance(make_ai(PRO, random.Random(1), 5), ProAI)
        self.assertEqual(make_ai(PERSONALITIES[0], random.Random(1), 5).personality, PERSONALITIES[0])


class ScreenTest(unittest.TestCase):
    def test_playing_against_pros(self):
        pygame.font.init()
        for name in ("play.SAMPLES", "review.SAMPLES"):
            patcher = patch(name, 10)
            patcher.start()
            self.addCleanup(patcher.stop)

        with tempfile.TemporaryDirectory() as folder:
            app = App(pygame.Surface((screen.WIDTH, screen.HEIGHT)), 3, Path(folder))
            next(b for b in app.buttons() if b.label == "프로").on_click()
            app.draw()
            next(b for b in app.buttons() if b.label == "8명").on_click()
            self.assertEqual({ai.personality for ai in app.session.ais.values()}, {PRO})

            while not app.session.hand_over:
                app.skip()
                app.update(0)
                if app.view is not None:
                    app.act("call" if app.view.to_call else "check")
            app.draw()
            [record] = history.load(history.files(folder)[0])
            self.assertEqual(record["level"], "프로")

    def test_review_knows_pros_fold_more(self):
        view = replay(RECORD).decisions[-3].view._replace(cards=tuple(to_cards("4h2c")), to_call=0)
        decision = {**view._asdict(), "action": "raise", "raise_to": 500}
        for name in ("cards", "board"):
            decision[name] = [str(card) for card in getattr(view, name)]
        for opponents, share in (
            ({"level": "프로"}, "50%"),
            ({"level": "보통"}, "30%"),
            ({"pro": True}, "50%"),  # 난이도가 생기기 전의 기록
            ({"pro": False}, "30%"),
        ):
            [item] = review.review_hand({"number": 1, **opponents, "decisions": [decision]})
            self.assertIn(f"한 명이 {share}쯤", item.comment)


if __name__ == "__main__":
    unittest.main()
