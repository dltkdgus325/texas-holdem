"""6단계 확인. 실행: python -m unittest test_step6"""

import unittest
from unittest.mock import patch

import analyze
from analyze import compete, mean_and_error, play_group, play_hand
from smart_ai import PERSONALITIES, Personality


class Scripted:
    """받은 카드를 기록하면서 정해진 행동만 하는 AI."""

    def __init__(self, style):
        self.style = style
        self.seen = set()

    def decide(self, view):
        self.seen.add(view.cards)
        if self.style == "all-in" and view.max_raise_to:
            return "raise", view.max_raise_to
        if self.style == "fold" and view.to_call > 0:
            return "fold", None
        return ("call" if view.to_call > 0 else "check"), None


class HandStatsTest(unittest.TestCase):
    def test_win_without_showdown(self):
        # 자리 3이 올인하고 모두 폴드하면 블라인드 150을 법니다.
        ais = [Scripted("fold") for _ in range(6)]
        ais[3] = Scripted("all-in")
        profits, did = play_hand(ais, 1)
        self.assertEqual(profits, [0, -50, -100, 150, 0, 0])
        self.assertEqual((did[3]["참여"], did[3]["프리플랍 레이즈"]), (1, 1))
        self.assertEqual((did[3]["그 외 수익"], did[3]["쇼다운"]), (150, 0))
        self.assertEqual((did[2]["참여"], did[2]["그 외 수익"]), (0, -100))

    def test_showdown(self):
        profits, did = play_hand([Scripted("call") for _ in range(6)], 1)
        self.assertEqual(sum(profits), 0)
        for seat in range(6):
            self.assertEqual(did[seat]["쇼다운"], 1)
            self.assertEqual(did[seat]["쇼다운 수익"], profits[seat])
            # 빅블라인드는 체크만 했으므로 스스로 참여한 것이 아닙니다.
            self.assertEqual(did[seat]["참여"], int(seat != 2))
            self.assertEqual(did[seat]["check"], 3)


class FairnessTest(unittest.TestCase):
    def test_everyone_gets_every_hand_once(self):
        ais = {p.name: Scripted("call") for p in PERSONALITIES}
        with patch("analyze.make_ai", side_effect=lambda p, *_: ais[p.name]):
            totals, _ = play_group((PERSONALITIES, 5))
        seen = [ai.seen for ai in ais.values()]
        self.assertEqual(len(seen[0]), 7)
        self.assertTrue(all(cards == seen[0] for cards in seen))
        # 모두 똑같이 치면 카드 운이 완전히 상쇄됩니다.
        self.assertEqual(totals, [0] * 7)


class ResultTest(unittest.TestCase):
    def test_mean_and_error(self):
        mean, error = mean_and_error([1, 2, 3, 4, 5])
        self.assertEqual(mean, 3)
        self.assertAlmostEqual(error, 1.96 * (2.5 / 5) ** 0.5)

    def test_results_are_consistent_and_repeatable(self):
        with patch("analyze.SAMPLES", 20):
            results = compete(PERSONALITIES, 140)
            again = compete(PERSONALITIES, 140)
        self.assertEqual(results, again)
        self.assertAlmostEqual(sum(result.profit for result in results), 0)
        for result in results:
            did = result.did
            self.assertEqual(did["판"], 140)
            self.assertLessEqual(did["프리플랍 레이즈"], did["참여"])
            self.assertLessEqual(did["쇼다운 승리"], did["쇼다운"])
            total = (did["쇼다운 수익"] + did["그 외 수익"]) / analyze.BIG_BLIND / 140 * 100
            self.assertAlmostEqual(result.profit, total)

    def test_experiments_change_only_one_number(self):
        for index, title in enumerate(("참여율", "공격성", "블러프"), start=1):
            for field in (1, 2, 3):
                values = {p[field] for p in analyze.EXPERIMENTS[title]}
                self.assertEqual(len(values), 7 if field == index else 1)


if __name__ == "__main__":
    unittest.main()
