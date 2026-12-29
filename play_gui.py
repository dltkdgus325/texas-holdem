"""게임 화면에서 플레이합니다.

python play_gui.py          새 게임
python play_gui.py 7        7번 게임 (카드를 섞은 순서가 항상 같음)
"""

import ctypes
import random
import sys
from functools import partial
from math import sqrt
from pathlib import Path
from typing import NamedTuple

import pygame

import history
import review
import screen
import sounds
from chips import count_chips, draw_pile
from game import Player, Table
from play import (
    BIG_BLIND,
    LEVELS,
    MAX_PLAYERS,
    ME,
    MIN_PLAYERS,
    SMALL_BLIND,
    START_CHIPS,
    make_ais,
)
from screen import BLUE, GOLD, GRAY, PANEL, RED, WHITE, Button, write
from toys import MyChips, Toys, between, ease

ICON = Path(__file__).parent / "icon" / "window.png"
DELAY = 800  # 한 장면을 보여 주는 시간(1000이면 1초)
CHIP_STEP = 50  # 금액 막대와 +, - 단추가 움직이는 단위
SLIDER = pygame.Rect(424, 667, 226, 24)
RAISE_AREA = pygame.Rect(376, 656, 544, 82)  # 금액을 정하고 레이즈하는 곳
MOVE_TIME = 380  # 칩이 옮겨 가는 시간


class ChipMove(NamedTuple):
    """칩 한 무더기의 이동. 장소는 ("칩", 자리), ("벳", 자리), ("팟", None) 중 하나입니다."""

    start: tuple
    end: tuple
    amount: int
    delay: int = 0


def bets_on_table(frame):
    """자리마다 앞에 놓인 칩. 쇼다운부터는 모두 팟으로 모은 것으로 봅니다."""
    if frame.winners or frame.shown or frame.text == "--- 쇼다운":
        return (0,) * len(frame.bets)
    return frame.bets


def chip_moves(before, after):
    """한 장면에서 다음 장면이 될 때 옮겨진 칩. before가 None이면 판의 첫 장면입니다."""
    pot = ("팟", None)
    bets = bets_on_table(after)
    old_bets = bets_on_table(before) if before else (0,) * len(bets)
    old_chips = before.chips if before else tuple(map(sum, zip(after.chips, bets)))
    moves = []
    for seat, (old_bet, bet) in enumerate(zip(old_bets, bets)):
        gained = after.chips[seat] - old_chips[seat]
        if gained < 0:
            moves.append(ChipMove(("칩", seat), ("벳", seat), -gained))
        elif gained > 0 and seat not in after.winners:  # 아무도 콜하지 않아 돌려받은 칩
            moves.append(ChipMove(("벳", seat), ("칩", seat), gained))
        elif old_bet > bet:
            moves.append(ChipMove(("벳", seat), pot, old_bet))
    # 건 칩을 팟에 모은 다음에 이긴 사람에게 보냅니다.
    delay = MOVE_TIME if moves else 0
    for seat in set(after.winners):
        gained = after.chips[seat] - old_chips[seat]
        if gained > 0:
            moves.append(ChipMove(pot, ("칩", seat), gained, delay))
    return moves


class Session:
    """한 게임의 진행. 지금 몇 번째 장면을 보여 주는지도 기억합니다.

    file을 정하면 끝난 판을 그 파일에 기록합니다.
    """

    def __init__(self, count, seed, file=None, level="보통"):
        names = ["나"] + [f"컴퓨터{number}" for number in range(1, count)]
        self.players = [Player(name, START_CHIPS) for name in names]
        self.table = Table(self.players, SMALL_BLIND, BIG_BLIND)
        self.level = level
        self.ais = make_ais(count, seed, level)
        self.seed = seed
        self.number = 0
        self.log = []
        self.file = file
        self.save_failed = False
        self.records = []  # 끝난 판들
        self.feedback = []  # 판마다 내 결정을 평가한 목록
        self.next_hand()

    def next_hand(self):
        self.number += 1
        self.chips_before = self.players[ME].chips
        self.hand = self.table.new_hand(f"{self.seed}-{self.number}")
        self.log.append(f"===== {self.number}번째 판 =====")
        self.position = -1
        self._record_if_finished()
        self._next_frame()

    def _record_if_finished(self):
        """판이 끝났으면 저장하고 복기를 준비합니다. 화면에는 아직 보여 주지 않습니다."""
        if self.hand.turn is not None:
            return
        record = history.hand_record(self.hand, ME, self.number, self.seed, self.level)
        self.records.append(record)
        self.feedback.append(review.review_hand(record))
        if self.file is not None:
            try:
                history.save(self.file, record)
            except OSError:  # 저장하지 못해도 게임은 계속합니다.
                self.save_failed = True

    def _next_frame(self):
        self.position += 1
        self.log.append(self.frame.text)

    @property
    def frame(self):
        return self.hand.frames[self.position]

    @property
    def caught_up(self):
        """지금까지 일어난 일을 화면에 모두 보여 줬는지."""
        return self.position == len(self.hand.frames) - 1

    @property
    def my_turn(self):
        return self.caught_up and self.hand.turn == ME

    @property
    def hand_over(self):
        return self.caught_up and self.hand.turn is None

    @property
    def game_over(self):
        return self.hand_over and (self.players[ME].chips == 0 or self.table.is_over)

    def step(self):
        """다음 장면으로 넘어갑니다. 보여 줄 장면이 없으면 AI가 행동합니다."""
        if self.my_turn or self.hand_over:
            return
        if self.caught_up:
            self.hand.act(*self.ais[self.hand.turn].decide(self.hand.view()))
            self._record_if_finished()
        self._next_frame()

    def act(self, action, raise_to=None):
        """내 행동."""
        self.hand.act(action, raise_to)
        self._record_if_finished()
        self._next_frame()

    def winnings(self, seat):
        """이번 판에 팟에서 받은 칩."""
        before = [frame for frame in self.hand.frames if not frame.winners][-1]
        return self.frame.chips[seat] - before.chips[seat]

    def labels(self):
        """자리마다 이번 라운드에 마지막으로 한 행동."""
        labels = {}
        for frame in self.hand.frames[: self.position + 1]:
            if frame.text.startswith("---"):  # 새 카드가 깔리면 지웁니다.
                labels.clear()
            elif frame.seat is not None:
                labels[frame.seat] = frame.label
        return labels


class Page(NamedTuple):
    """복기 화면에 보여 줄 내용."""

    title: str
    lines: list
    items: list


class App:
    def __init__(self, surface, seed=None, folder=None):
        self.surface = surface
        self.seed = seed
        self.folder = folder  # 기록을 저장할 폴더. None이면 저장하지 않습니다.
        self.level = "보통"  # 첫 화면에서 고른 난이도
        self.page = None  # 복기 화면을 보는 중이면 그 내용
        self.scroll = 0
        self.scroll_limit = 0
        self.session = None
        self.ended = False  # 결과 화면을 보여 주는 중인지
        self.running = True
        self.next_step_at = 0
        self.skipping = False  # 내 차례까지 빨리 넘기는 중인지
        self.quit_asked = False
        self.view = None  # 내 차례일 때 할 수 있는 행동
        self.raise_to = None
        self.dragging = False
        self.sounds = sounds.ChipSounds()
        self.toys = Toys(self.sounds.knock)
        self.moves = []  # 지금 옮겨지는 칩
        self.moved_at = 0
        self.drawn = None  # 마지막으로 그린 장면

    # ---- 진행 ----

    def choose_level(self, level):
        self.level = level

    def start(self, count):
        seed = random.randrange(10_000) if self.seed is None else self.seed
        file = None if self.folder is None else history.new_file(self.folder)
        self.session = Session(count, seed, file, self.level)
        self.ended = False
        self.next_step_at = pygame.time.get_ticks() + DELAY

    def update(self, now):
        """시간이 되면 다음 장면으로 넘어갑니다."""
        self.toys.chips.update(now)
        self.sounds.update(now)
        session = self.session
        if session is None or self.ended:
            return
        if session.my_turn or session.hand_over:
            self.skipping = False
        elif self.skipping or now >= self.next_step_at:
            session.step()
            self.next_step_at = now + DELAY
        if session.my_turn and self.view is None:
            self.view = session.hand.view()
            self.raise_to = self.view.min_raise_to

    def act(self, action, raise_to=None):
        self.session.act(action, raise_to)
        self.view = None
        self.dragging = False
        self.next_step_at = pygame.time.get_ticks() + DELAY

    def next_hand(self):
        self.session.next_hand()
        self.next_step_at = pygame.time.get_ticks() + DELAY

    def skip(self):
        self.skipping = True

    def review_hand(self):
        """방금 끝난 판의 복기."""
        record, items = self.session.records[-1], self.session.feedback[-1]
        cards = " ".join(record["cards"])
        board = " ".join(record["board"]) or "없음"
        lines = [f"내 카드 {cards}   바닥 {board}   결과 {record['profit']:+,}", review.NOTE]
        self.open_page(Page(f"{record['number']}번째 판 복기", lines, items))

    def review_game(self):
        """게임 전체의 습관과 아쉬운 결정."""
        records = self.session.records
        items = review.worst_first(i for items in self.session.feedback for i in items)
        lines = ["   ".join(review.habit_lines(records)), *review.advice(records)]
        lines.append(f"아쉬운 결정 {len(items)}개를 걸린 칩이 큰 것부터 보여 줍니다. {review.NOTE}")
        self.open_page(Page(f"전체 복기 ({len(records)}판)", lines, items))

    def open_page(self, page):
        self.page = page
        self.scroll = self.scroll_limit = 0

    def close_page(self):
        self.page = None

    def end(self):
        self.ended = True
        self.view = None
        self.quit_asked = False

    def ask_quit(self):
        """잘못 눌러 게임이 끝나지 않도록 두 번 눌러야 그만둡니다."""
        if self.quit_asked:
            self.end()
        else:
            self.quit_asked = True

    def switch_sound(self):
        self.sounds.on = not self.sounds.on

    def new_game(self):
        self.session = None
        self.ended = False

    def close(self):
        self.running = False

    # ---- 레이즈 금액 ----

    def set_raise(self, amount):
        """금액을 가능한 범위 안으로 맞춥니다."""
        low, high = self.view.min_raise_to, self.view.max_raise_to
        self.raise_to = min(max(int(amount), low), high)

    def set_raise_by_pot(self, share):
        """콜한 뒤의 팟에서 share만큼 얹습니다. 1이면 팟만큼입니다."""
        view = self.view
        pot = view.pot + view.to_call
        self.set_raise(view.bet + view.to_call + share * pot)

    def slide_to(self, x):
        """막대의 왼쪽 부분에서 작은 금액을 더 세밀하게 고를 수 있게 합니다."""
        low, high = self.view.min_raise_to, self.view.max_raise_to
        ratio = min(max((x - SLIDER.x) / SLIDER.width, 0), 1)
        amount = low + (high - low) * ratio**2
        if 0 < ratio < 1:
            amount = round(amount / CHIP_STEP) * CHIP_STEP
        self.set_raise(amount)

    @property
    def at_table(self):
        """테이블이 보이는 화면인지."""
        return self.session is not None and not self.ended and self.page is None

    @property
    def can_raise(self):
        return self.view is not None and self.view.min_raise_to is not None

    # ---- 버튼 ----

    def buttons(self):
        """지금 화면에 있는 버튼들."""
        space = (pygame.K_SPACE, pygame.K_RETURN)
        if self.page is not None:
            rect = (screen.WIDTH - 280, screen.HEIGHT - 70, 220, 50)
            return [Button(rect, "돌아가기 (Space)", self.close_page, keys=space, color=BLUE)]
        if self.session is None:
            levels = [
                Button(
                    (299 + index * 164, 320, 150, 50),
                    level,
                    partial(self.choose_level, level),
                    color=screen.FELT if self.level == level else screen.EDGE,
                )
                for index, level in enumerate(LEVELS)
            ]
            return levels + [
                Button(
                    (256 + index * 82, 500, 72, 60), f"{count}명", partial(self.start, count), color=BLUE
                )
                for index, count in enumerate(range(MIN_PLAYERS, MAX_PLAYERS + 1))
            ]
        if self.ended:
            return [
                Button(
                    (360, 640, 160, 54),
                    "전체 복기",
                    self.review_game,
                    color=(178, 124, 30),
                    enabled=bool(self.session.records),
                ),
                Button((540, 640, 160, 54), "새 게임", self.new_game, color=BLUE),
                Button((720, 640, 160, 54), "끝내기", self.close),
            ]

        quit_label = "한 번 더 누르면 그만둡니다" if self.quit_asked else "그만하기"
        rect = (PANEL.x + 18, PANEL.bottom - 42, PANEL.width - 36, 30)
        sound_label = "소리 켬 (M)" if self.sounds.on else "소리 끔 (M)"
        sound_rect = (PANEL.right - 118, 12, 100, 28)
        buttons = [
            Button(rect, quit_label, self.ask_quit),
            Button(sound_rect, sound_label, self.switch_sound, keys=(pygame.K_m,)),
        ]
        if self.view is not None:
            return buttons + self.action_buttons()

        # 연달아 누르다 실수로 베팅하지 않도록 행동 버튼과 떨어진 곳에 둡니다.
        rect = (PANEL.x + 18, PANEL.bottom - 102, PANEL.width - 36, 50)
        if self.session.hand_over:
            buttons.append(
                Button(
                    (430, 666, 220, 50),
                    "이번 판 복기 (V)",
                    self.review_hand,
                    keys=(pygame.K_v,),
                    color=(178, 124, 30),
                    enabled=bool(self.session.feedback[-1]),
                )
            )
        if self.session.game_over:
            buttons.append(Button(rect, "결과 보기", self.end, keys=space, color=BLUE))
        elif self.session.hand_over:
            label = "다음 판 (Space)"
            buttons.append(Button(rect, label, self.next_hand, keys=space, color=BLUE))
        else:
            label = "빨리 넘기기 (Space)"
            buttons.append(Button(rect, label, self.skip, keys=space))
        return buttons

    def action_buttons(self):
        view = self.view
        if view.to_call == 0:
            call_label, call = "체크 (C)", "check"
        else:
            all_in = "올인 콜" if view.to_call == view.chips else "콜"
            call_label, call = f"{all_in} {view.to_call:,} (C)", "call"
        buttons = [
            Button(
                (20, 664, 130, 66),
                "폴드 (F)",
                lambda: self.act("fold"),
                keys=(pygame.K_f,),
                color=RED,
                enabled=view.to_call > 0,
            ),
            Button(
                (162, 664, 200, 66),
                call_label,
                lambda: self.act(call),
                keys=(pygame.K_c,),
                color=BLUE,
            ),
        ]
        if not self.can_raise:
            return buttons

        if self.raise_to == view.max_raise_to:
            word = "올인"
        else:
            word = "벳" if view.bet + view.to_call == 0 else "레이즈"
        presets = (
            ("최소", lambda: self.set_raise(view.min_raise_to)),
            ("팟 1/2", lambda: self.set_raise_by_pot(0.5)),
            ("팟", lambda: self.set_raise_by_pot(1)),
            ("올인", lambda: self.set_raise(view.max_raise_to)),
        )
        buttons += [
            Button((384 + index * 77, 700, 70, 30), label, choose)
            for index, (label, choose) in enumerate(presets)
        ]
        buttons += [
            Button((384, 664, 28, 30), "-", lambda: self.set_raise(self.raise_to - CHIP_STEP)),
            Button((663, 664, 28, 30), "+", lambda: self.set_raise(self.raise_to + CHIP_STEP)),
            Button(
                (706, 664, 206, 66),
                f"{word} {self.raise_to:,} (R)",
                lambda: self.act("raise", self.raise_to),
                keys=(pygame.K_r,),
                color=(178, 124, 30),
            ),
        ]
        return buttons

    # ---- 입력 ----

    def handle(self, event):
        if event.type == pygame.QUIT:
            self.close()
        elif event.type == pygame.MOUSEWHEEL and self.page is not None:
            self.scroll = min(max(self.scroll - event.y * 40, 0), self.scroll_limit)
        elif event.type == pygame.KEYDOWN:
            self.click(lambda button: event.key in button.keys)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.at_table:
                self.toys.press(event.pos, pygame.time.get_ticks())
            if self.can_raise and SLIDER.inflate(16, 10).collidepoint(event.pos):
                self.dragging = True
                self.slide_to(event.pos[0])
            else:
                self.click(lambda button: button.rect.collidepoint(event.pos))
        elif event.type == pygame.MOUSEBUTTONUP:
            self.dragging = False
            self.toys.chips.release(pygame.time.get_ticks())
        elif event.type == pygame.MOUSEMOTION:
            self.toys.chips.move(event.pos)
            if self.dragging and self.can_raise:
                self.slide_to(event.pos[0])
        elif event.type == pygame.MOUSEWHEEL and self.can_raise:
            self.set_raise(self.raise_to + event.y * BIG_BLIND)

    def click(self, is_target):
        button = next((b for b in self.buttons() if is_target(b)), None)
        asked = self.quit_asked
        if button is not None and button.enabled:
            button.on_click()
        if asked:  # 다른 곳을 누르면 그만두기를 취소합니다.
            self.quit_asked = False

    # ---- 그리기 ----

    def draw(self, mouse=(-1, -1)):
        self.surface.fill(screen.BACKGROUND)
        if self.page is not None:
            self.draw_page()
        elif self.session is None:
            self.draw_start()
        elif self.ended:
            self.draw_end()
        else:
            self.draw_play(mouse)
        for button in self.buttons():
            button.draw(self.surface, mouse)

    def draw_page(self):
        limit = screen.draw_review(self.surface, *self.page, self.scroll)
        self.scroll_limit = limit
        if limit > 0:
            hint = "마우스 휠로 더 볼 수 있습니다."
            write(self.surface, hint, 15, GRAY, midleft=(60, screen.HEIGHT - 45))

    def draw_start(self):
        middle = screen.WIDTH // 2
        write(self.surface, "텍사스 홀덤", 52, WHITE, True, center=(middle, 160))
        info = f"시작 칩 {START_CHIPS:,}   블라인드 {SMALL_BLIND}/{BIG_BLIND}"
        write(self.surface, info, 20, GRAY, center=(middle, 225))
        write(self.surface, "난이도", 20, WHITE, center=(middle, 290))
        write(self.surface, LEVELS[self.level].note, 16, GRAY, center=(middle, 392))
        write(self.surface, "몇 명이서 할까요?", 20, WHITE, center=(middle, 452))
        hint = "나를 포함한 인원입니다. 누르면 바로 시작합니다."
        write(self.surface, hint, 15, GRAY, center=(middle, 480))

    def draw_end(self):
        session = self.session
        middle = screen.WIDTH // 2
        # 판 도중에 그만둬도 화면에서 보던 칩과 같은 숫자를 보여 줍니다.
        chips = session.frame.chips[ME]
        if session.game_over:
            title = "모두 이겼습니다!" if chips > 0 else "탈락했습니다"
        else:
            title = "게임을 마쳤습니다"
        write(self.surface, title, 42, GOLD, True, center=(middle, 110))
        info = f"{session.number}번째 판까지   내 칩 {chips:,} (시작 {START_CHIPS:,})"
        write(self.surface, info, 20, WHITE, center=(middle, 170))
        title = f"상대들의 성향 (난이도 {session.level})"
        write(self.surface, title, 20, GRAY, True, center=(middle, 240))
        gap = min(44, 340 // len(session.ais))  # 상대가 많으면 줄 사이를 좁힙니다.
        for index, (seat, ai) in enumerate(session.ais.items()):
            y = 285 + index * gap
            name = session.players[seat].name
            write(self.surface, name, 19, WHITE, True, midright=(middle - 90, y))
            write(self.surface, ai.personality.name, 19, GRAY, midleft=(middle - 65, y))

    def place(self, kind, seat):
        """칩이 놓이는 곳의 좌표."""
        count = len(self.session.players)
        if kind == "팟":
            return screen.POT_SPOT
        if kind == "벳":
            return screen.bet_spot(seat, count)
        return MyChips.SPOT if seat == ME else screen.stack_spot(seat, count)

    def track_moves(self, now):
        """장면이 바뀌었으면 칩을 옮기기 시작합니다."""
        session = self.session
        drawn = (session, session.number, session.position)
        if drawn != self.drawn:
            before = session.hand.frames[session.position - 1] if session.position else None
            self.moves = chip_moves(before, session.frame)
            self.moved_at = now
            self.drawn = drawn
        arrived = [m for m in self.moves if now >= self.moved_at + m.delay + MOVE_TIME]
        if arrived:
            self.moves = [move for move in self.moves if move not in arrived]
            chips = sum(count for move in arrived for _, count in count_chips(move.amount))
            self.sounds.pour(now, chips)

    def coming(self, *place):
        """그곳으로 오고 있어서 아직 쌓이지 않은 칩."""
        return sum(move.amount for move in self.moves if move.end == place)

    def draw_moves(self, now):
        for move in self.moves:
            passed = (now - self.moved_at - move.delay) / MOVE_TIME
            if passed >= 0:
                spot = between(self.place(*move.start), self.place(*move.end), ease(passed))
                draw_pile(self.surface, move.amount, spot, 20)

    def preview(self, mouse):
        """콜이나 레이즈 버튼에 마우스를 올리면 걸게 될 금액. 아니면 None."""
        view = self.view
        if view is None:
            return None
        if self.can_raise and (self.dragging or RAISE_AREA.collidepoint(mouse)):
            return self.raise_to
        call = self.action_buttons()[1]
        return view.bet + view.to_call if call.rect.collidepoint(mouse) and view.to_call else None

    def draw_play(self, mouse):
        session, surface = self.session, self.surface
        frame, hand = session.frame, session.hand
        now = pygame.time.get_ticks()
        self.track_moves(now)
        self.toys.chips.set_amount(frame.chips[ME] - self.coming("칩", ME))

        # 판이 끝나면 누가 가져갔는지 보여 줍니다.
        screen.draw_table(surface, frame.board, frame.text if frame.winners else "")
        self.toys.draw_corners(surface, now, mouse)
        screen.draw_log(surface, session.log)
        bets = bets_on_table(frame)
        # 이긴 사람에게 가기 전까지는 칩이 팟에 남아 있는 것으로 그립니다.
        waiting = sum(
            move.amount
            for move in self.moves
            if move.start[0] == "팟" and now < self.moved_at + move.delay
        )
        piled = frame.pot - sum(bets) - self.coming("팟", None) + waiting
        if frame.pot > 0 or piled > 0:
            screen.draw_pot(surface, frame.pot or piled, piled)

        labels = session.labels()
        turn = hand.turn if session.caught_up else None
        for seat, player in enumerate(session.players):
            self.draw_player(seat, player, frame, labels.get(seat), seat == turn)
        preview = self.preview(mouse)
        for seat, bet in enumerate(bets):
            spot = self.place("벳", seat)
            if seat == ME and preview:
                screen.draw_bet(surface, spot, preview, preview, True, preview=True)
            elif bet > 0:
                piled = bet - self.coming("벳", seat)
                screen.draw_bet(surface, spot, bet, piled, seat == ME)
        self.draw_moves(now)
        self.toys.chips.draw(surface, now)
        if self.toys.chips.touches(mouse):
            hint = "클릭: 칩 섞기   끌기: 들었다 놓기"
            write(surface, hint, 13, GRAY, center=(MyChips.SPOT[0], 650))

        if session.hand_over:
            change = session.players[ME].chips - session.chips_before
            color = GOLD if change > 0 else WHITE
            write(surface, f"이번 판 {change:+,}", 24, color, True, midleft=(24, 691))
            if session.save_failed:
                write(surface, "기록을 저장하지 못했습니다.", 14, GRAY, midleft=(24, 722))
        elif self.view is None and turn is not None:
            name = session.players[turn].name
            write(surface, f"{name}의 차례", 18, GRAY, midleft=(24, 691))
        elif self.can_raise:
            low, high = self.view.min_raise_to, self.view.max_raise_to
            ratio = sqrt((self.raise_to - low) / (high - low)) if high > low else 1
            screen.draw_slider(surface, SLIDER, ratio)

    def draw_player(self, seat, player, frame, label, active):
        surface = self.surface
        is_me = seat == ME
        center = screen.seat_center(seat, len(self.session.players))
        chips, folded = frame.chips[seat], frame.folded[seat]
        in_hand = bool(player.cards)  # 이번 판에 카드를 받았는지

        if not in_hand or (self.session.hand_over and chips == 0):
            status = "탈락"
        elif chips == 0 and not folded:
            status = "올인"
        else:
            status = f"{chips:,}"

        # 상대 카드는 쇼다운에서 공개한 뒤에만 앞면으로 그립니다.
        if in_hand and (is_me or not folded):
            visible = is_me or seat in frame.shown
            cards = player.cards if visible else [None, None]
            screen.draw_seat_cards(surface, center, cards, is_me)
        screen.draw_seat(
            surface,
            center,
            player.name,
            status,
            is_me=is_me,
            active=active,
            winner=seat in frame.winners,
            dim=folded or not in_hand,
        )
        if not is_me:
            piled = chips - self.coming("칩", seat)
            screen.draw_stack(surface, self.place("칩", seat), piled)
        if seat == self.session.hand.button:
            screen.draw_dealer_button(surface, center, is_me)
        if folded and in_hand:
            label = "폴드"
        if seat in frame.winners:
            hand_name = f"{label}  " if seat in frame.shown else ""
            label = f"{hand_name}+{self.session.winnings(seat):,}"
        if label:
            screen.draw_label(surface, center, label, is_me)


def main():
    try:
        seed = int(sys.argv[1]) if len(sys.argv) > 1 else None
    except ValueError:
        sys.exit("게임 번호는 숫자로 적어 주세요. 예: python play_gui.py 7")

    if sys.platform == "win32":
        # 작업 표시줄에 파이썬 대신 이 게임의 아이콘이 나오게 합니다.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("texas-holdem")
    sounds.prepare()
    pygame.init()
    pygame.display.set_caption("텍사스 홀덤")
    pygame.display.set_icon(pygame.image.load(ICON))
    # 창 크기를 바꾸면 화면도 함께 커지거나 작아집니다.
    flags = pygame.SCALED | pygame.RESIZABLE
    surface = pygame.display.set_mode((screen.WIDTH, screen.HEIGHT), flags)
    pygame.key.stop_text_input()  # 한글 입력 상태에서도 F, C, R이 눌리게 합니다.

    app = App(surface, seed, history.FOLDER)
    clock = pygame.time.Clock()
    while app.running:
        for event in pygame.event.get():
            app.handle(event)
        app.update(pygame.time.get_ticks())
        mouse = pygame.mouse.get_pos()
        app.draw(mouse)
        over_toy = app.at_table and app.toys.touches(mouse)
        pygame.mouse.set_cursor(
            pygame.SYSTEM_CURSOR_HAND if over_toy else pygame.SYSTEM_CURSOR_ARROW
        )
        pygame.display.flip()
        clock.tick(60)
    pygame.quit()


if __name__ == "__main__":
    main()
