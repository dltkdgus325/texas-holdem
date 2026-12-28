"""기록과 복기 확인. 실행: python -m unittest test_review"""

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
        aces, trash, fair = "As Ah", "7s 2h", "Ks 9s"
        open_pot = {"pot": 150, "to_call": 100, "opponents": 5, "raises": 0}
        raised = {"pot": 550, "to_call": 400, "opponents": 5, "raises": 1}
        for hole, spot, action, raise_to, expected in (
            (aces, open_pot, "raise", 300, GOOD),
            (aces, open_pot, "raise", 10_000, UNSURE),  # 너무 큰 레이즈
            (aces, open_pot, "call", None, UNSURE),  # 레이즈가 더 나음
            (aces, open_pot, "fold", None, BAD),
            (aces, raised, "raise", 1200, GOOD),
            (aces, raised, "call", None, GOOD),
            (trash, open_pot, "fold", None, GOOD),
            (trash, open_pot, "call", None, BAD),
            (trash, raised, "raise", 1200, BAD),
            (fair, raised, "fold", None, GOOD),
        ):
            with self.subTest(hole=hole, action=action, raise_to=raise_to, **spot):
                self.assertEqual(level(view(hole, **spot), action, raise_to), expected)

    def test_after_flop(self):
        strong, weak = "As Ad", "Kh Qd"
        facing = {"pot": 2000, "to_call": 1000}
        for hole, spot, action, raise_to, expected in (
            (strong, {}, "raise", 700, GOOD),
            (strong, {}, "check", None, UNSURE),
            (strong, facing, "raise", 3000, GOOD),
            (strong, facing, "fold", None, BAD),
            (weak, facing, "fold", None, GOOD),
            (weak, facing, "raise", 3000, BAD),
            (weak, {}, "check", None, GOOD),
            ("7h 6d", facing, "call", None, BAD),
            ("7h 6d", {"opponents": 1}, "raise", 700, UNSURE),  # 한 명에게 블러프
            ("7h 6d", {"opponents": 3}, "raise", 700, BAD),  # 여러 명에게 블러프
        ):
            with self.subTest(hole=hole, action=action, **spot):
                seen = view(hole, self.BOARD, **spot)
                self.assertEqual(level(seen, action, raise_to), expected)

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
        mine = {name: value for name, value, _ in review.habits(records)}
        self.assertEqual(mine["참여"], 0.5)
        self.assertEqual(mine["프리플랍 레이즈"], 0.25)
        self.assertAlmostEqual(mine["플랍 후 벳"], 1 / 3)
        self.assertAlmostEqual(mine["벳에 폴드"], 1 / 3)

    def test_advice_waits_for_enough_hands(self):
        call = record((view("7s 2h", pot=150, to_call=100, raises=0), "call", None))
        self.assertIn("참고만", review.advice([call] * 5)[0])
        self.assertIn("너무 많은 판", review.advice([call] * 40)[0])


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
