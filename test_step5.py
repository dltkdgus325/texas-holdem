"""5단계 확인. 실행: python -m unittest test_step5"""

import random
import unittest
from collections import Counter
from unittest.mock import patch

import pygame

import screen
from play import BET_UNIT, BIG_BLIND, ME
from play_gui import SLIDER, App, Session


def key(code):
    return pygame.event.Event(pygame.KEYDOWN, key=code)


def click(position):
    return pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=position)


class GuiTest(unittest.TestCase):
    """창을 띄우지 않고 그림판에만 그리며 확인합니다."""

    def setUp(self):
        pygame.font.init()
        for name in ("play.SAMPLES", "review.SAMPLES"):
            patcher = patch(name, 10)  # 빨리 끝나도록 대충 계산합니다.
            patcher.start()
            self.addCleanup(patcher.stop)

    def new_app(self, count=6, seed=7):
        app = App(pygame.Surface((screen.WIDTH, screen.HEIGHT)), seed)
        with patch("pygame.time.get_ticks", return_value=0):
            app.start(count)
        return app

    def run_until_stop(self, app):
        """내 차례가 되거나 판이 끝날 때까지 진행합니다."""
        while app.view is None and not app.session.hand_over:
            app.skip()
            app.update(0)

    def button(self, app, text):
        return next(button for button in app.buttons() if text in button.label)


class FrameTest(GuiTest):
    def test_chips_add_up_in_every_frame(self):
        session = Session(8, 1)
        rng = random.Random(1)
        for _ in range(40):
            while not session.hand_over:
                frame = session.frame
                self.assertEqual(sum(frame.chips) + frame.pot, 80_000, frame.text)
                if session.my_turn:
                    view = session.hand.view()
                    if view.min_raise_to and rng.random() < 0.3:
                        session.act("raise", rng.choice([view.min_raise_to, view.max_raise_to]))
                    else:
                        session.act("call" if view.to_call else "check")
                session.step()
            self.assertEqual((sum(session.frame.chips), session.frame.pot), (80_000, 0))
            if session.game_over:
                session = Session(8, rng.randrange(1000))
            else:
                session.next_hand()


class HiddenCardTest(GuiTest):
    def test_only_my_cards_and_shown_cards_are_drawn(self):
        app = self.new_app()
        for _ in range(8):
            while not app.session.hand_over:
                self.check_cards(app)
                if app.view is not None:
                    app.act("call" if app.view.to_call else "check")
                app.next_step_at = 0
                app.update(0)
            self.check_cards(app)
            if app.session.game_over:
                break
            app.next_hand()

    def check_cards(self, app):
        with patch("screen.draw_card") as draw_card:
            app.draw()
        drawn = {call.args[1] for call in draw_card.call_args_list} - {None}
        frame, players = app.session.frame, app.session.players
        allowed = set(frame.board) | set(players[ME].cards)
        for seat in frame.shown:
            allowed |= set(players[seat].cards)
        self.assertLessEqual(drawn, allowed)


class ControlTest(GuiTest):
    def test_keys_and_buttons_do_the_same_thing(self):
        by_key, by_mouse = self.new_app(), self.new_app()
        for app in (by_key, by_mouse):
            self.run_until_stop(app)
        by_key.handle(key(pygame.K_c))
        by_mouse.handle(click(self.button(by_mouse, "콜").rect.center))
        self.assertIn("나: 콜", by_key.session.log[-1])
        self.assertEqual(by_key.session.log, by_mouse.session.log)

    def test_raise_amount_stays_in_range(self):
        app = self.new_app()
        self.run_until_stop(app)
        low, high = app.view.min_raise_to, app.view.max_raise_to
        self.assertEqual(app.raise_to, low)
        self.button(app, "-").on_click()
        self.assertEqual(app.raise_to, low)
        app.handle(click((SLIDER.right + 5, SLIDER.centery)))
        self.assertEqual(app.raise_to, high)
        self.assertIn("올인", app.buttons()[-1].label)
        app.handle(click((SLIDER.x - 5, SLIDER.centery)))
        self.assertEqual(app.raise_to, low)
        app.handle(pygame.event.Event(pygame.MOUSEWHEEL, y=2))
        self.assertEqual(app.raise_to, low + 2 * BIG_BLIND)

    def test_pot_sized_raise(self):
        app = self.new_app()
        self.run_until_stop(app)
        view = app.view
        next(b for b in app.buttons() if b.label == "팟").on_click()
        # 콜을 먼저 한 뒤, 그때의 팟만큼 더 얹습니다.
        whole = view.to_call + view.pot + view.to_call
        self.assertEqual(app.raise_to, (whole + BET_UNIT // 2) // BET_UNIT * BET_UNIT)

    def test_bets_come_in_hundreds(self):
        app = self.new_app()
        self.run_until_stop(app)
        for x in range(SLIDER.x, SLIDER.right, 7):
            app.handle(click((x, SLIDER.centery)))
            self.assertEqual(app.raise_to % BET_UNIT, 0)

    def test_choosing_all_in_does_not_bet_yet(self):
        app = self.new_app()
        self.run_until_stop(app)
        lines = len(app.session.log)
        app.handle(click(next(b for b in app.buttons() if b.label == "올인").rect.center))
        self.assertEqual(len(app.session.log), lines)
        app.handle(key(pygame.K_r))
        self.assertIn("(올인)", app.session.log[-1])

    def test_skip_and_next_buttons_are_away_from_betting(self):
        app = self.new_app()
        self.run_until_stop(app)
        betting = [button.rect for button in app.action_buttons()]
        app.act("fold")
        for text in ("빨리 넘기기", "다음 판"):
            rect = self.button(app, text).rect
            self.assertEqual(rect.collidelist(betting), -1)
            self.run_until_stop(app)

    def test_quit_needs_two_clicks(self):
        app = self.new_app()
        spot = self.button(app, "그만하기").rect.center
        app.handle(click(spot))
        app.handle(click((5, 5)))  # 다른 곳을 누르면 취소
        app.handle(click(spot))
        self.assertFalse(app.ended)
        app.handle(click(spot))
        self.assertTrue(app.ended)
        app.draw()
        app.handle(click(self.button(app, "새 게임").rect.center))
        self.assertIsNone(app.session)

    def test_screen_waits_before_next_scene(self):
        app = self.new_app()
        app.update(app.next_step_at - 1)
        self.assertEqual(app.session.position, 0)
        app.update(app.next_step_at)
        self.assertEqual(app.session.position, 1)


class WholeGameTest(GuiTest):
    def test_random_clicking_never_breaks_the_game(self):
        """아무 버튼이나 누르며 게임 10번을 끝까지 진행합니다."""
        endings = Counter()
        for seed in range(10):
            rng = random.Random(seed)
            app = self.new_app(2 + seed % 9, seed)
            while not app.ended:
                self.run_until_stop(app)
                app.draw()
                choices = [b for b in app.buttons() if b.enabled and "그만" not in b.label]
                app.handle(click(rng.choice(choices).rect.center))
                app.handle(click((rng.randrange(930), rng.randrange(640))))
            app.draw()
            endings[app.session.game_over] += 1
        self.assertEqual(endings, {True: 10})


if __name__ == "__main__":
    unittest.main()
