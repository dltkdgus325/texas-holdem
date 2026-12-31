"""기록과 복기 확인. 실행: python -m unittest test_review"""

import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import pygame

import history
import play
import review
import screen
from cards import Deck
from game import Hand, Player
from play_gui import App
from review import BAD, GOOD, UNSURE
from test_step4 import view


def record(*decisions, number=1, profit=0):
    """(View, 행동, 레이즈 금액) 여러 개로 기록 하나를 만듭니다."""
    saved = []
    for seen, action, raise_to in decisions:
        fields = seen._asdict()
        fields["cards"] = [str(card) for card in seen.cards]
        fields["board"] = [str(card) for card in seen.board]
        saved.append({**fields, "action": action, "raise_to": raise_to})
    return {"number": number, "profit": profit, "decisions": saved}


def level(seen, action, raise_to=None):
    return review.review_hand(record((seen, action, raise_to)))[0].level


class HistoryTest(unittest.TestCase):
    def play_one_hand(self):
        """내가 콜하고 상대 하나는 폴드, 나머지는 쇼다운까지 가는 판."""
        players = [Player(str(seat), 1000) for seat in range(4)]
        hand = Hand(players, 0, 50, 100, Deck(3))
        views = []
        while hand.turn is not None:
            seen = hand.view()
            if hand.turn == 0:
                views.append(seen)
            folds = hand.turn == 3 and seen.to_call > 0
            hand.act("fold" if folds else "call" if seen.to_call else "check")
        return hand, views

    def test_saved_file_brings_back_what_i_saw(self):
        hand, views = self.play_one_hand()
        with tempfile.TemporaryDirectory() as folder:
            file = history.new_file(Path(folder) / "새 폴더")
            for number in (1, 2):
                history.save(file, history.hand_record(hand, 0, number, 7))
            records = history.load(file)
            self.assertEqual(history.files(file.parent), [file])
        self.assertEqual([r["number"] for r in records], [1, 2])
        self.assertEqual([history.to_view(d) for d in records[0]["decisions"]], views)
        self.assertEqual(records[0]["profit"], hand.players[0].chips - 1000)

    def test_remembers_what_the_others_did(self):
        players = [Player(str(seat), 10_000) for seat in range(4)]
        hand = Hand(players, 0, 50, 100, Deck(3))  # 1과 2가 블라인드, 3이 먼저 행동합니다.
        for action, raise_to in (
            *(("raise", 300), ("call", None), ("fold", None), ("call", None)),
            *(("raise", 500), ("call", None), ("raise", 1500), ("fold", None), ("fold", None)),
        ):
            hand.act(action, raise_to)
        self.assertIsNone(hand.turn)
        first, second = history.hand_record(hand, 0, 1, 7)["decisions"]
        self.assertEqual(first["others"], [[], [], [[0, "raise", 0]]])
        self.assertEqual(
            second["others"],
            [[[0, "call", 1], [3, "raise", 0]], [[0, "raise", 0], [3, "call", 1]]],
        )

    def test_exe_keeps_records_next_to_itself(self):
        """exe가 풀리는 임시 폴더에 저장하면 게임을 끌 때 기록이 사라집니다."""
        spec = importlib.util.spec_from_file_location("history_in_exe", history.__file__)
        module = importlib.util.module_from_spec(spec)
        exe = str(Path("어딘가") / "텍사스 홀덤.exe")
        with patch("sys.frozen", True, create=True), patch("sys.executable", exe):
            spec.loader.exec_module(module)
        self.assertEqual(module.FOLDER, Path("어딘가") / "기록")
        self.assertEqual(history.FOLDER, Path(history.__file__).parent / "기록")

    def test_unshown_cards_are_not_saved(self):
        hand, _ = self.play_one_hand()
        text = json.dumps(history.hand_record(hand, 0, 1, 7), ensure_ascii=False)
        self.assertTrue(hand.players[3].folded)
        for card in hand.players[3].cards:
            self.assertNotIn(f'"{card}"', text)
            self.assertNotRegex(text, rf"(?<!\d){card}")


class JudgeTest(unittest.TestCase):
    BOARD = "Ah 9d 4c 2s"

    def test_before_flop(self):
        aces, trash = "As Ah", "7s 2h"
        first = {"pot": 150, "to_call": 100, "opponents": 5, "raises": 0}
        raised = {"pot": 550, "to_call": 400, "opponents": 5, "raises": 1}
        for hole, spot, action, raise_to, expected in (
            (aces, first, "raise", 300, GOOD),
            (aces, first, "raise", 10_000, UNSURE),  # 너무 큰 레이즈
            (aces, first, "call", None, BAD),  # GTO는 레이즈합니다.
            (aces, first, "fold", None, BAD),
            (aces, raised, "raise", 1200, GOOD),
            (trash, first, "fold", None, GOOD),
            (trash, first, "call", None, BAD),
            (trash, raised, "fold", None, GOOD),
            (trash, raised, "raise", 1200, BAD),
        ):
            with self.subTest(hole=hole, action=action, raise_to=raise_to, **spot):
                seen = view(hole, **spot)._replace(position=3)
                self.assertEqual(level(seen, action, raise_to), expected)

    def test_seat_matters(self):
        button, early = 0, 3  # 6명일 때의 자리
        for hole, seat, opponents, action, raise_to, expected in (
            ("As 5h", button, 2, "raise", 300, GOOD),
            ("As 5h", early, 5, "raise", 300, BAD),
            ("As 5h", early, 5, "fold", None, GOOD),
            ("Qs 9s", button, 2, "fold", None, BAD),
        ):
            with self.subTest(hole=hole, seat=seat, action=action):
                seen = view(hole, pot=150, to_call=100, opponents=opponents, raises=0)
                self.assertEqual(level(seen._replace(position=seat), action, raise_to), expected)

    def test_free_check(self):
        for hole, expected in (("As Ah", BAD), ("7s 2h", GOOD)):
            seen = view(hole, pot=200, raises=0)._replace(position=4, bet=100)
            self.assertEqual(level(seen, "check"), expected)

    def test_after_flop(self):
        """꼭 맞거나 꼭 틀린 행동들. 센 패, 약한 패, 상대의 큰 벳."""
        facing = {"pot": 2000, "to_call": 1000}
        for hole, action, raise_to, expected in (
            ("As Ad", "fold", None, BAD),
            ("Kh Qd", "fold", None, GOOD),
            ("Kh Qd", "call", None, BAD),
            ("Ac 8s", "fold", None, BAD),
        ):
            with self.subTest(hole=hole, action=action):
                self.assertEqual(level(view(hole, self.BOARD, **facing), action, raise_to), expected)

    def test_levels_follow_the_shares(self):
        """비율이 정해져 있을 때의 평가와 이유."""
        seen = view("As Ad", self.BOARD, pot=1000)
        checks, bet, big = ("check", None), ("raise", 300), ("raise", 800)
        for shares, action, raise_to, expected, words in (
            ((0.3, 0.3, 0.4), "raise", 300, GOOD, "자주 벳"),
            ((0.3, 0.3, 0.4), "raise", 5000, UNSURE, "커도 800쯤"),
            ((0.05, 0.05, 0.9), "raise", 800, GOOD, "거의 항상 벳"),
            ((0.2, 0.2, 0.6), "check", None, UNSURE, "벳할 때가 더 많은"),
            ((0.05, 0.35, 0.6), "check", None, BAD, "거의 체크하지 않는"),
            ((0.95, 0.05, 0), "raise", 300, BAD, "보통 체크합니다"),
        ):
            with self.subTest(shares=shares, action=action, raise_to=raise_to):
                with patch("review.strategy", return_value=list(zip((checks, bet, big), shares))):
                    [found] = review.review_hand(record((seen, action, raise_to)))
                self.assertEqual(found.level, expected)
                self.assertIn(words, found.comment)
                self.assertIn(f"벳 800({shares[2]:.0%})" if shares[2] else "체크(95%)", found.numbers)

    def test_bet_makes_my_hand_look_weaker(self):
        """상대가 레이즈하고 벳까지 했으면 A 하이로는 폴드가 맞습니다."""
        seen = view("Ac 2d", "Jd Qd 3s", pot=938, to_call=350, raises=1)
        saved = record((seen, "fold", None))
        for others in (None, [[[0, "raise", 0], [3, "raise", 0]]]):  # None은 예전 기록
            if others:
                saved["decisions"][0]["others"] = others
            self.assertEqual(review.review_hand(saved)[0].level, GOOD)

    def test_old_records_can_be_reviewed(self):
        """새로 생긴 정보가 없는 예전 기록도 읽습니다."""
        saved = record(
            (view("As Ah", pot=550, to_call=400, raises=1), "raise", 1200),
            (view("As Ah", self.BOARD, raises=0)._replace(raiser=0), "check", None),
            (view("As Ah", self.BOARD, to_call=500), "call", None),
        )
        for decision in saved["decisions"]:
            for name in ("unit", "lead", "at_risk", "opener", "opened"):
                del decision[name]
        self.assertEqual(len(review.review_hand(saved)), 3)
        self.assertEqual(history.to_view(saved["decisions"][1]).lead, 0)
        saved["decisions"][1]["others"] = [[[0, "call", 2]]]  # 두 번 레이즈한 뒤에 콜한 상대
        found = history.to_view(saved["decisions"][1])
        self.assertEqual((found.opened, found.opener), (2, 0))

    def test_winning_or_losing_does_not_change_feedback(self):
        spot = (view("7s 2h", pot=150, to_call=100, opponents=5, raises=0), "call", None)
        won = review.review_hand(record(spot, profit=5000))
        lost = review.review_hand(record(spot, profit=-5000))
        self.assertEqual(won, lost)
        self.assertEqual(won[0].level, BAD)


class HabitTest(unittest.TestCase):
    def test_shares(self):
        before = view("As Ah", pot=150, to_call=100, raises=0)
        after = view("As Ah", "Kh 9d 4c", pot=900, to_call=300)
        records = [
            record((before, "fold", None)),
            record((before, "raise", 300), (after, "fold", None)),
            record((before, "call", None), (after, "call", None), (after, "raise", 900)),
            record((before, "fold", None)),
        ]
        mine = {habit.name: habit.mine for habit in review.habits(records)}
        self.assertEqual(mine["참여"], 0.5)
        self.assertEqual(mine["프리플랍 레이즈"], 0.25)
        self.assertAlmostEqual(mine["플랍 후 벳"], 1 / 3)
        self.assertAlmostEqual(mine["벳에 폴드"], 1 / 3)

    def test_compared_with_gto_holding_the_same_cards(self):
        for hole, low, high in (("As Ah", 0.9, 1), ("7s 2h", 0, 0.1)):
            seen = view(hole, pot=150, to_call=100, opponents=2, raises=0)
            play, preflop_raise, *_ = review.habits([record((seen, "fold", None))] * 3)
            for habit in (play, preflop_raise):
                self.assertEqual(habit.mine, 0)
                self.assertTrue(low <= habit.gto <= high, habit)
        # 모두 폴드해서 내 차례가 오지 않은 판도 셉니다.
        self.assertEqual(review.habits([record()])[0].gto, 0)

    def test_advice_waits_for_enough_hands(self):
        call = record((view("7s 2h", pot=150, to_call=100, raises=0), "call", None))
        self.assertIn("참고만", review.advice([call] * 5)[0])
        self.assertIn("GTO보다 많은 판", review.advice([call] * 40)[0])
        fold = record((view("As Ah", pot=150, to_call=100, raises=0), "fold", None))
        self.assertIn("GTO보다 적게", review.advice([fold] * 40)[0])


class ScreenTest(unittest.TestCase):
    def setUp(self):
        pygame.font.init()
        for name in ("play.SAMPLES", "review.SAMPLES"):
            patcher = patch(name, 10)
            patcher.start()
            self.addCleanup(patcher.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def new_app(self, folder):
        app = App(pygame.Surface((screen.WIDTH, screen.HEIGHT)), 7, folder)
        with patch("pygame.time.get_ticks", return_value=0):
            app.start(6)
        return app

    def play_hands(self, app, count):
        for number in range(count):
            if number:
                app.next_hand()
            while not app.session.hand_over:
                app.skip()
                app.update(0)
                labels = " ".join(button.label for button in app.buttons())
                if not app.session.hand_over:  # 판이 끝나기 전에는 복기할 수 없습니다.
                    self.assertNotIn("복기", labels)
                if app.view is not None:
                    app.act("call" if app.view.to_call else "check")

    def test_every_finished_hand_is_saved_and_can_be_reviewed(self):
        app = self.new_app(self.folder)
        self.play_hands(app, 3)
        (file,) = history.files(self.folder)
        self.assertEqual(history.load(file), app.session.records)
        self.assertEqual([r["number"] for r in app.session.records], [1, 2, 3])

        app.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_v))
        self.assertIn("3번째 판", app.page.title)
        app.draw()
        app.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE))
        self.assertIsNone(app.page)
        self.assertEqual(app.session.number, 3)  # 돌아가기가 다음 판을 시작하지 않습니다.

        app.end()
        app.review_game()
        app.draw()
        app.handle(pygame.event.Event(pygame.MOUSEWHEEL, y=-100))
        self.assertEqual(app.scroll, app.scroll_limit)

    def test_game_goes_on_when_saving_fails(self):
        blocked = self.folder / "파일"
        blocked.write_text("폴더가 아닙니다", encoding="utf-8")
        app = self.new_app(blocked)
        self.play_hands(app, 2)
        self.assertTrue(app.session.save_failed)
        self.assertEqual(len(app.session.records), 2)
        app.draw()

    def test_text_game_is_saved_too(self):
        file = self.folder / "글자.jsonl"
        output = io.StringIO()
        answers = ["f"] * 3 + ["c"] * 30 + ["q"] * 3
        with patch("builtins.input", side_effect=answers), redirect_stdout(output):
            play.play_game(6, 7, delay=0, file=file)
        self.assertGreater(len(history.load(file)), 0)
        with patch("history.files", return_value=[file]), patch("sys.argv", ["review.py"]):
            with patch("sys.stdout", io.TextIOWrapper(io.BytesIO(), "utf-8")) as shown:
                review.main()
                shown.flush()
                text = shown.buffer.getvalue().decode("utf-8")
        self.assertIn("1번째 판", text)
        self.assertIn("습관", text)


if __name__ == "__main__":
    unittest.main()
