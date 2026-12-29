"""칩 더미와 소품 확인. 실행: python -m unittest test_toys"""

import random
import unittest
from unittest.mock import patch

import pygame

import screen
import sounds
from chips import count_chips
from play import ME
from play_gui import MOVE_TIME, Session, bets_on_table, chip_moves
from test_step5 import GuiTest, click
from toys import MyChips, Toys, riffle


def mouse(kind, position):
    return pygame.event.Event(kind, button=1, pos=position)


class PileTest(unittest.TestCase):
    def test_more_money_never_looks_smaller(self):
        last = 0
        for amount in range(1, 80_001):
            count = sum(count for _, count in count_chips(amount))
            self.assertGreaterEqual(count, last, amount)
            last = count
        self.assertEqual(count_chips(0), [])


class MoveTest(GuiTest):
    def test_moves_explain_every_change(self):
        """장면마다 옮긴 칩을 따라가면 다음 장면의 칩과 정확히 같아야 합니다."""
        rng = random.Random(3)
        session = Session(7, 5)
        for _ in range(60):
            while not session.hand_over:
                if session.my_turn:
                    view = session.hand.view()
                    if view.min_raise_to and rng.random() < 0.3:
                        session.act("raise", rng.choice([view.min_raise_to, view.max_raise_to]))
                    else:
                        session.act("call" if view.to_call else "check")
                session.step()
            self.follow(session)
            if session.game_over:
                session = Session(7, rng.randrange(1000))
            else:
                session.next_hand()

    def follow(self, session):
        seats = range(len(session.players))
        table = {("칩", seat): chips for seat, chips in enumerate(session.hand.start_chips)}
        table |= {("벳", seat): 0 for seat in seats} | {("팟", None): 0}
        before = None
        for frame in session.hand.frames:
            for move in chip_moves(before, frame):
                self.assertGreater(move.amount, 0)
                table[move.start] -= move.amount
                table[move.end] += move.amount
            bets = bets_on_table(frame)
            for seat in seats:
                self.assertEqual(table["칩", seat], frame.chips[seat], frame.text)
                self.assertEqual(table["벳", seat], bets[seat], frame.text)
            self.assertEqual(table["팟", None], frame.pot - sum(bets), frame.text)
            before = frame

    def test_chips_arrive_after_moving(self):
        app = self.new_app()
        with patch("play_gui.draw_pile") as draw_pile:
            for now, moving in ((0, 1), (MOVE_TIME // 2, 2), (MOVE_TIME, 2)):
                with patch("pygame.time.get_ticks", return_value=now):
                    app.draw()
                self.assertEqual(draw_pile.call_count, moving)
        self.assertEqual(app.moves, [])

    def test_preview_shows_what_a_button_would_bet(self):
        app = self.new_app()
        self.run_until_stop(app)
        call, raise_ = app.action_buttons()[1], app.action_buttons()[-1]
        self.assertEqual(app.preview(call.rect.center), app.view.bet + app.view.to_call)
        app.set_raise_by_pot(1)
        self.assertEqual(app.preview(raise_.rect.center), app.raise_to)
        self.assertIsNone(app.preview((5, 5)))
        app.act("fold")
        self.assertIsNone(app.preview(call.rect.center))


class MyChipsTest(unittest.TestCase):
    def setUp(self):
        self.chips = MyChips()
        self.chips.set_amount(10_000)
        self.now = 0

    def wait(self, time):
        for _ in range(time // 10):
            self.now += 10
            self.chips.update(self.now)

    def spot(self, index, level):
        x, y = self.chips.column_spot(index, level)
        return x, y - 3

    def test_six_perfect_shuffles_bring_ten_chips_back(self):
        chips = list("aaaaabbbbb")
        shuffled = riffle(chips)
        self.assertEqual("".join(shuffled), "ababababab")
        for _ in range(5):
            shuffled = riffle(shuffled)
        self.assertEqual(shuffled, chips)

    def test_click_shuffles_and_rest_puts_chips_back(self):
        chips = self.chips
        chips.press(self.spot(1, 5), self.now)
        chips.release(self.now)
        self.assertEqual(len(chips.hand), 10)
        self.assertEqual(sum(chips.taken.values()), 10)
        self.wait(chips.SHUFFLE)
        first = list(chips.hand)
        for _ in range(3):  # 섞는 동안 더 눌러도 한 번만 섞입니다.
            chips.press((chips.SPOT[0], chips.SPOT[1] - 10), self.now)
        self.assertEqual(chips.hand, riffle(first))
        self.assertEqual(len(chips.hand_positions(self.now)), 10)
        self.wait(chips.SHUFFLE + chips.REST + chips.CUT + 20)
        self.assertEqual((chips.hand, chips.taken), ([], {}))

    def test_dragged_chips_fall_back(self):
        chips = self.chips
        x, y = self.spot(1, 4)
        chips.press((x, y), self.now)
        self.assertEqual(len(chips.lifted), chips.columns[1][1] - 4)
        chips.move((x + 30, y - 60))
        self.wait(500)
        self.assertLess(max(chip[1] for chip in chips.lifted), -50)
        chips.release(self.now)
        self.wait(2000)
        self.assertEqual((chips.held, chips.lifted, chips.hand), (None, [], []))

    def test_every_amount_can_be_played_with(self):
        surface = pygame.Surface((screen.WIDTH, screen.HEIGHT))
        for amount in (1, 50, 100, 150, 350, 1000, 7205, 80_000):
            for column in range(len(count_chips(amount))):
                self.chips = chips = MyChips()
                chips.set_amount(amount)
                for _ in range(3):
                    chips.press(self.spot(column, 0), self.now)
                    chips.release(self.now)
                    for _ in range(8):
                        self.wait(100)
                        chips.draw(surface, self.now)
                self.wait(4000)
                self.assertEqual((chips.held, chips.taken), (None, {}))

    def test_losing_chips_while_holding_them(self):
        self.chips.press(self.spot(1, 0), self.now)
        self.chips.set_amount(0)
        self.chips.move((300, 500))
        self.chips.release(self.now)
        self.wait(100)
        self.assertFalse(self.chips.touches(self.chips.SPOT))


class CornerTest(GuiTest):
    def test_toys_do_not_change_the_game(self):
        app, plain = self.new_app(), self.new_app()
        for _ in range(4):
            for one in (app, plain):
                self.run_until_stop(one)
            for position in [toy.rect.center for toy in app.toys.corners] + [(252, 620)]:
                app.handle(click(position))
                app.handle(mouse(pygame.MOUSEBUTTONUP, position))
                app.draw(position)
            self.assertEqual(app.session.log, plain.session.log)
            self.assertEqual(app.raise_to, plain.raise_to)
            for one in (app, plain):
                if one.view is not None:
                    one.act("call" if one.view.to_call else "check")

    def test_toys_do_not_cover_seats_or_buttons(self):
        toys = Toys()
        toys.chips.set_amount(80_000)
        app = self.new_app()
        self.run_until_stop(app)
        rects = [toy.rect for toy in toys.corners]
        for button in app.buttons():
            self.assertEqual(button.rect.collidelist(rects), -1, button.label)
        for count in range(2, 11):
            for seat in range(1, count):
                tag = pygame.Rect(0, 0, 128, 50)
                tag.center = screen.seat_center(seat, count)
                cards = pygame.Rect(tag.x, tag.y - 67, 148, 67)
                for rect in (tag, cards):
                    self.assertEqual(rect.collidelist(rects), -1, (count, seat))
                    self.assertFalse(toys.chips.touches(rect.midbottom))

    def test_each_toy_reacts(self):
        lamp, cat, dice, coffee = Toys().corners
        lamp.press(0)
        self.assertFalse(lamp.lit)
        cat.press(0)
        self.assertLess(cat.progress(100), 1)
        self.assertEqual(cat.progress(cat.LENGTH), 1)
        for _ in range(50):
            dice.press(0)
            self.assertTrue(all(1 <= number <= 6 for number in dice.numbers))
        left = []
        for _ in range(coffee.SIPS + 1):
            coffee.press(0)
            left.append(coffee.left)
        self.assertEqual(left, [4, 3, 2, 1, 0, 5])

    def test_toys_only_work_at_the_table(self):
        app = self.new_app()
        lamp = app.toys.corners[0]
        app.end()
        app.handle(click(lamp.rect.center))
        self.assertTrue(lamp.lit)


class SoundTest(GuiTest):
    def test_chips_knock_once_each_when_shuffled(self):
        knocks = []
        chips = MyChips(lambda time, size: knocks.append((time, size)))
        chips.set_amount(10_000)
        x, y = chips.column_spot(1, 5)
        chips.press((x, y - 3), 1000)
        chips.release(1000)
        self.assertEqual(len(knocks), 10)
        times = [time for time, _ in knocks]
        self.assertEqual(times, sorted(times))
        self.assertGreater(times[0], 1000)
        self.assertLessEqual(times[-1], 1000 + chips.SHUFFLE)

    def test_dropped_chips_knock_when_they_land(self):
        knocks = []
        chips = MyChips(lambda time, size: knocks.append(size))
        chips.set_amount(10_000)
        x, y = chips.column_spot(1, 4)
        chips.press((x, y - 3), 0)
        chips.move((x, y - 80))
        for now in range(0, 500, 10):
            chips.update(now)
        self.assertEqual(knocks, [])  # 들고 있는 동안에는 조용합니다.
        lifted = len(chips.lifted)
        chips.release(500)
        for now in range(500, 2500, 10):
            chips.update(now)
        self.assertGreaterEqual(len(knocks), lifted)
        self.assertTrue(all(0 < size <= 1 for size in knocks))

    def test_bet_sounds_when_chips_arrive(self):
        app = self.new_app()
        for now, waiting in ((0, False), (MOVE_TIME - 1, False), (MOVE_TIME, True)):
            with patch("pygame.time.get_ticks", return_value=now):
                app.draw()
            self.assertEqual(bool(app.sounds.waiting), waiting)

    def test_sounds_play_on_time_and_can_be_turned_off(self):
        app = self.new_app()
        with patch.object(app.sounds, "play") as play:
            app.sounds.knock(100)
            app.sounds.update(99)
            play.assert_not_called()
            app.sounds.update(100)
            app.sounds.update(200)
            play.assert_called_once()
            app.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_m))
            self.assertIn("소리 끔", " ".join(button.label for button in app.buttons()))
            app.sounds.knock(300)
            app.sounds.update(300)
            play.assert_called_once()
            self.assertEqual(app.sounds.waiting, [])

    def test_clack_is_short_and_fades_out(self):
        wave = sounds.make_clack(random.Random(1))
        self.assertLess(len(wave) / sounds.RATE, 0.1)
        self.assertLessEqual(max(map(abs, wave)), 32_767)
        self.assertLess(max(map(abs, wave[-200:])), max(map(abs, wave)) / 100)

    def test_game_works_without_a_speaker(self):
        with patch("pygame.mixer.init", side_effect=pygame.error):
            sounds.prepare()
        with patch("pygame.mixer.get_init", return_value=None):
            silent = sounds.ChipSounds()
        silent.pour(0, 5)
        silent.update(1000)
        self.assertEqual((silent.clacks, silent.waiting), ([], []))


if __name__ == "__main__":
    unittest.main()
