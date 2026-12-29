"""고민하는 동안 만질 수 있는 것들. 게임의 결과에는 아무 영향도 주지 않습니다.

내 칩        클릭하면 섞고, 끌면 들어 올렸다가 놓습니다.
네 모서리    램프, 고양이, 주사위, 커피

시각(now)은 모두 1000이 1초입니다.
"""

import math
import random
from functools import lru_cache

import pygame

from chips import FINE, count_chips, draw_chip, thickness

WHITE = (244, 245, 247)
INK = (30, 34, 40)
GOLD = (236, 190, 92)
RED = (198, 62, 62)


def ease(progress):
    """0~1을 부드럽게 시작해 부드럽게 멈추는 0~1로 바꿉니다."""
    progress = min(max(progress, 0), 1)
    return progress * progress * (3 - 2 * progress)


def between(start, end, progress):
    return tuple(a + (b - a) * progress for a, b in zip(start, end))


# ---- 내 칩 ----


def riffle(chips):
    """반으로 나눠 한 장씩 번갈아 쌓습니다. 맨 아래 칩은 그대로 맨 아래에 남습니다."""
    half = len(chips) // 2
    return [chip for pair in zip(chips[:half], chips[half:]) for chip in pair]


class MyChips:
    """내 앞에 쌓인 칩."""

    SPOT = (252, 626)  # 바닥의 가운데
    WIDTH = 36
    HANDFUL = 5  # 한 줄에서 집는 칩 수. 두 줄을 집어 섞습니다.
    CUT, DROP, SHUFFLE = 200, 170, 620  # 나누기, 칩 하나 떨어지기, 전체에 걸리는 시간
    REST = 2500  # 섞은 뒤 이만큼 가만히 두면 제자리로 돌아갑니다.

    def __init__(self, knock=lambda time, size: None):
        self.knock = knock  # 칩이 부딪힐 시각과 세기를 알려 줄 곳. 소리를 낼 때 씁니다.
        self.amount = 0
        self.columns = []  # (색, 개수)
        self.hand = []  # 섞으려고 앞에 꺼낸 칩의 색. 맨 아래부터입니다.
        self.origins = []  # 이번 섞기를 시작할 때 각 칩이 있던 곳
        self.taken = {}  # 줄 번호 -> 그 줄에서 꺼낸 칩 수
        self.shuffled_at = 0
        self.held = None  # 들어 올린 줄 번호
        self.lifted = []  # 들어 올린 칩마다 [가로, 세로, 떨어지는 속도]
        self.pressed_at = None  # 누른 곳
        self.target = (0, 0)
        self.time = 0

    def set_amount(self, amount):
        """칩이 늘거나 줄면 만지던 칩을 모두 내려놓습니다."""
        if amount == self.amount:
            return
        self.amount = amount
        self.columns = count_chips(amount) if amount > 0 else []
        self.put_back()
        self.held, self.lifted, self.pressed_at = None, [], None

    def put_back(self):
        self.hand, self.origins, self.taken = [], [], {}

    # ---- 어디에 있는지 ----

    def column_spot(self, index, level=0):
        """index번째 줄에서 아래로부터 level번째 칩의 바닥."""
        x, y = self.SPOT
        left = x - (len(self.columns) - 1) * (self.WIDTH + 2) / 2
        return left + index * (self.WIDTH + 2), y - level * thickness(self.WIDTH)

    def hand_spot(self, side, level):
        """더미 앞의 섞는 자리. side는 -1이 왼쪽, 0이 가운데, 1이 오른쪽입니다."""
        x, y = self.SPOT
        return x + side * (self.WIDTH / 2 + 2), y + 12 - level * thickness(self.WIDTH)

    def left_in(self, index):
        return self.columns[index][1] - self.taken.get(index, 0)

    def find(self, position):
        """position에 있는 (줄 번호, 아래로부터 몇 번째 칩인지). 없으면 None."""
        px, py = position
        for index in range(len(self.columns)):
            count = self.left_in(index)
            x, y = self.column_spot(index)
            top = self.column_spot(index, count)[1] - 12
            if count and abs(px - x) <= self.WIDTH / 2 + 1 and top <= py <= y + 4:
                level = int((y - py) / thickness(self.WIDTH))
                return index, min(max(level, 0), count - 1)
        return None

    def on_hand(self, position):
        if not self.hand:
            return False
        x, y = self.hand_spot(0, 0)
        top = self.hand_spot(0, len(self.hand))[1] - 12
        return abs(position[0] - x) <= self.WIDTH and top <= position[1] <= y + 4

    def touches(self, position):
        return self.on_hand(position) or self.find(position) is not None

    # ---- 만지기 ----

    def press(self, position, now):
        if self.on_hand(position):
            self.shuffle(now)
        elif self.held is None and self.find(position) is not None:
            self.held, level = self.find(position)
            self.lifted = [[0, 0, 0] for _ in range(self.left_in(self.held) - level)]
            self.pressed_at, self.target = position, (0, 0)

    def move(self, position):
        if self.pressed_at is None:
            return
        dx, dy = position[0] - self.pressed_at[0], position[1] - self.pressed_at[1]
        self.target = min(max(dx, -70), 70), min(max(dy, -120), 0)

    def release(self, now):
        """움직이지 않고 뗐으면 클릭한 것으로 보고 칩을 섞습니다."""
        if self.pressed_at is None:
            return
        self.pressed_at = None
        if math.hypot(*self.target) < 6:
            index, self.held, self.lifted = self.held, None, []
            self.take(index, now)

    def take(self, index, now):
        """누른 줄과 그 옆줄에서 같은 수만큼 꺼내 섞습니다."""
        if self.hand:
            return self.shuffle(now)
        beside = [i for i in (index - 1, index + 1) if 0 <= i < len(self.columns)]
        if beside:  # 옆줄이 둘이면 더 높은 쪽
            other = max(beside, key=self.left_in)
            count = min(self.left_in(index), self.left_in(other), self.HANDFUL)
        else:  # 한 줄뿐이면 그 줄을 반으로 나눕니다.
            other, count = index, min(self.left_in(index) // 2, self.HANDFUL)
        if count == 0:  # 칩이 하나뿐이면 살짝 튕깁니다.
            self.held, self.lifted = index, [[0, -1, -260]]
            return None

        for column in (index, other):
            for _ in range(count):
                self.taken[column] = self.taken.get(column, 0) + 1
                self.hand.append(self.columns[column][0])
                self.origins.append(self.column_spot(column, self.left_in(column)))
        self.start_shuffle(now)
        return None

    def start_shuffle(self, now):
        self.shuffled_at = now
        for final in range(len(self.hand)):
            self.knock(now + self.fall_at(final) + self.DROP * 0.8, 0.5)

    def fall_at(self, final):
        """섞을 때 아래에서 final번째가 될 칩이 떨어지기 시작하는 때."""
        gap = (self.SHUFFLE - self.CUT - self.DROP) / max(len(self.hand) - 1, 1)
        return self.CUT + final * gap

    def shuffle(self, now):
        if now - self.shuffled_at < self.SHUFFLE:
            return  # 섞는 중에는 기다립니다.
        self.hand = riffle(self.hand)
        self.origins = [self.hand_spot(0, level) for level in range(len(self.hand))]
        self.start_shuffle(now)

    # ---- 움직임 ----

    def update(self, now):
        seconds = min(now - self.time, 50) / 1000
        self.time = now
        if now - self.shuffled_at > self.SHUFFLE + self.REST + self.CUT:
            self.put_back()
        for level, chip in enumerate(self.lifted):
            if self.pressed_at is not None:  # 위에 있는 칩일수록 조금 늦게 따라옵니다.
                follow = min(1, seconds * 30 / (1 + level * 0.25))
                chip[0] += (self.target[0] - chip[0]) * follow
                chip[1] += (self.target[1] - chip[1]) * follow
                chip[2] = -level * 25  # 놓으면 아래 칩부터 차례로 떨어집니다.
            else:
                chip[0] -= chip[0] * min(1, seconds * 14)
                chip[2] += 2200 * seconds
                chip[1] += chip[2] * seconds
                if chip[1] >= 0:  # 바닥에 닿으면 작게 한두 번 튑니다.
                    chip[1] = 0
                    if chip[2] > 120:
                        self.knock(now, min(chip[2] / 900, 1))
                    chip[2] = -chip[2] * 0.3 if chip[2] > 120 else 0
        settled = all(abs(x) < 0.5 and y == 0 and speed == 0 for x, y, speed in self.lifted)
        if self.pressed_at is None and settled:
            self.held, self.lifted = None, []

    def hand_positions(self, now):
        """앞에 꺼낸 칩이 지금 있는 곳. 섞은 뒤의 순서로 돌려줍니다."""
        passed = now - self.shuffled_at
        half = len(self.hand) // 2
        spots = []
        for index, origin in enumerate(self.origins):
            right = index >= half
            level = index - half if right else index
            final = level * 2 + right
            cut = self.hand_spot(1 if right else -1, level + 1)
            spot = between(origin, cut, ease(passed / self.CUT))
            drop = ease((passed - self.fall_at(final)) / self.DROP)
            spots.append((final, between(spot, self.hand_spot(0, final), drop)))
        spots = [spot for _, spot in sorted(spots)]
        back = ease((passed - self.SHUFFLE - self.REST) / self.CUT)
        if back > 0:  # 한동안 만지지 않으면 꺼냈던 줄로 돌아갑니다.
            homes = self.homes()
            spots = [
                between(spot, homes[color].pop(0), back)
                for color, spot in zip(riffle(self.hand), spots)
            ]
        return spots

    def homes(self):
        """꺼낸 칩이 돌아갈 곳. 색마다 아래에서부터입니다."""
        return {
            self.columns[index][0]: [
                self.column_spot(index, self.left_in(index) + step) for step in range(count)
            ]
            for index, count in self.taken.items()
        }

    def draw(self, surface, now):
        width = self.WIDTH
        for index, (color, _) in enumerate(self.columns):
            count = self.left_in(index)
            still = count - len(self.lifted) if index == self.held else count
            for level in range(still):
                draw_chip(surface, color, self.column_spot(index, level), width)
        if self.held is not None:  # 들어 올린 칩은 다른 줄보다 앞에 그립니다.
            color, still = self.columns[self.held][0], self.left_in(self.held) - len(self.lifted)
            for level, (dx, dy, _) in enumerate(self.lifted):
                x, y = self.column_spot(self.held, still + level)
                draw_chip(surface, color, (x + dx, y + dy), width)
        if self.hand:
            for color, spot in zip(riffle(self.hand), self.hand_positions(now)):
                draw_chip(surface, color, spot, width)


# ---- 모서리의 소품 ----


@lru_cache(maxsize=256)
def _paint(painter, size, *details):
    """크게 그린 뒤 줄여서 매끈한 그림을 만듭니다. 한 번 만든 그림은 다시 씁니다."""
    big = pygame.Surface((size[0] * FINE, size[1] * FINE), pygame.SRCALPHA)
    painter(big, FINE, *details)
    return pygame.transform.smoothscale(big, size)


def _draw_turned(surface, image, center, angle):
    """image를 가운데를 축으로 돌려 그립니다."""
    turned = pygame.transform.rotozoom(image, angle, 1)
    surface.blit(turned, turned.get_rect(center=(round(center[0]), round(center[1]))))


class Toy:
    """모서리 소품의 공통 부분. rect 안을 누르면 움직입니다."""

    rect = pygame.Rect(0, 0, 0, 0)
    LENGTH = 1000  # 한 번 움직이는 시간

    def __init__(self):
        self.pressed_at = None

    def progress(self, now):
        """움직임이 얼마나 지났는지 0~1. 가만히 있으면 1입니다."""
        if self.pressed_at is None:
            return 1
        return min(max((now - self.pressed_at) / self.LENGTH, 0), 1)

    def press(self, now):
        self.pressed_at = now


def _paint_lamp(image, scale, lit):
    def spot(x, y):
        return x * scale, y * scale

    pygame.draw.line(image, (92, 100, 112), spot(60, 60), spot(60, 98), scale)
    if lit:
        pygame.draw.circle(image, (255, 240, 196), spot(60, 117), 8 * scale)
    else:
        pygame.draw.circle(image, (112, 118, 126), spot(60, 117), 8 * scale)
    shade = [spot(48, 96), spot(72, 96), spot(90, 117), spot(30, 117)]
    pygame.draw.polygon(image, (44, 122, 92) if lit else (36, 80, 64), shade)
    trim = GOLD if lit else (128, 106, 60)
    pygame.draw.line(image, trim, spot(30, 117), spot(90, 117), 2 * scale)


@lru_cache(maxsize=None)
def _glow(radius):
    """가운데가 가장 밝은 둥근 빛."""
    image = pygame.Surface((radius * 2, radius * 2))
    for step in range(radius, 0, -2):
        strength = (1 - step / radius) ** 2
        color = tuple(int(part * strength) for part in (82, 66, 34))
        pygame.draw.circle(image, color, (radius, radius), step)
    return image


class Lamp(Toy):
    """누르면 흔들리면서 켜지거나 꺼집니다."""

    rect = pygame.Rect(22, 0, 80, 80)
    LENGTH = 1600

    def __init__(self):
        super().__init__()
        self.lit = True

    def press(self, now):
        super().press(now)
        self.lit = not self.lit

    def draw(self, surface, now):
        passed = self.progress(now)
        angle = 16 * math.sin(passed * 6 * math.pi) * (1 - passed)
        hook = (62, 0)  # 줄을 매단 곳. 그림의 가운데가 여기에 오게 그립니다.
        if self.lit:
            turn = math.radians(angle)
            bulb = hook[0] + 58 * math.sin(turn), hook[1] + 58 * math.cos(turn)
            light = _glow(190)
            surface.blit(light, light.get_rect(center=bulb), special_flags=pygame.BLEND_RGB_ADD)
        _draw_turned(surface, _paint(_paint_lamp, (120, 126), self.lit), hook, angle)


def _paint_cat(image, scale, happy):
    def oval(color, x, y, width, height):
        rect = pygame.Rect(0, 0, width * scale, height * scale)
        rect.center = (x * scale, y * scale)
        pygame.draw.ellipse(image, color, rect)

    def points(*spots):
        return [(x * scale, y * scale) for x, y in spots]

    for side in (-1, 1):  # 귀
        ear = points((45 + side * 24, 8), (45 + side * 25, 32), (45 + side * 6, 20))
        pygame.draw.polygon(image, WHITE, ear)
        ear = points((45 + side * 21, 14), (45 + side * 21, 26), (45 + side * 12, 21))
        pygame.draw.polygon(image, (232, 128, 128), ear)
    oval(WHITE, 45, 78, 56, 52)  # 몸
    oval(WHITE, 45, 38, 54, 42)  # 얼굴
    pygame.draw.rect(image, RED, (24 * scale, 56 * scale, 42 * scale, 6 * scale), 0, 3 * scale)
    oval(GOLD, 45, 64, 11, 11)  # 방울
    oval(INK, 45, 66, 3, 3)
    oval(GOLD, 45, 85, 20, 26)  # 금화
    oval((176, 128, 40), 45, 85, 13, 18)
    oval(GOLD, 45, 85, 9, 14)
    for side in (-1, 1):
        x = 45 + side * 12
        if happy:  # 웃는 눈
            arc = pygame.Rect((x - 5) * scale, 34 * scale, 10 * scale, 9 * scale)
            pygame.draw.arc(image, INK, arc, 0, math.pi, 2 * scale)
        else:
            oval(INK, x, 37, 6, 8)
            oval(WHITE, x + 1, 35, 2, 2)
        for y in (41, 45):  # 수염
            line = points((45 + side * 17, y), (45 + side * 28, y * 2 - 43))
            pygame.draw.line(image, (150, 154, 160), *line, scale)
        oval((250, 190, 190), 45 + side * 17, 45, 7, 4)  # 볼
    oval((232, 128, 128), 45, 43, 5, 4)  # 코


def _paint_paw(image, scale):
    """축은 그림의 가운데이고, 그 위로 앞발이 뻗어 있습니다."""
    rect = pygame.Rect(22 * scale, 2 * scale, 16 * scale, 34 * scale)
    pygame.draw.rect(image, WHITE, rect, 0, 8 * scale)
    line = (206, 210, 216)
    pygame.draw.rect(image, line, rect, scale, 8 * scale)
    for x in (27 * scale, 33 * scale):
        pygame.draw.line(image, line, (x, 3 * scale), (x, 9 * scale), scale)


class Cat(Toy):
    """누르면 웃으면서 앞발을 흔듭니다."""

    rect = pygame.Rect(826, 4, 98, 106)
    LENGTH = 1800

    def draw(self, surface, now):
        passed = self.progress(now)
        happy = passed < 1
        surface.blit(_paint(_paint_cat, (90, 106), happy), (830, 4))
        wave = 20 * (1 - math.cos(passed * 8 * math.pi)) if happy else 0
        _draw_turned(surface, _paint(_paint_paw, (60, 60)), (902, 72), wave - 4)


PIPS = {
    1: ((0, 0),),
    2: ((-1, -1), (1, 1)),
    3: ((-1, -1), (0, 0), (1, 1)),
    4: ((-1, -1), (1, -1), (-1, 1), (1, 1)),
    5: ((-1, -1), (1, -1), (0, 0), (-1, 1), (1, 1)),
    6: ((-1, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (1, 1)),
}


def _paint_die(image, scale, number):
    size = image.get_width()
    pygame.draw.rect(image, WHITE, image.get_rect(), 0, 7 * scale)
    pygame.draw.rect(image, (198, 202, 208), image.get_rect(), scale, 7 * scale)
    for dx, dy in PIPS[number]:
        center = size / 2 + dx * size * 0.26, size / 2 + dy * size * 0.26
        radius = size * (0.13 if number == 1 else 0.09)
        pygame.draw.circle(image, RED if number in (1, 4) else INK, center, radius)


class Dice(Toy):
    """누르면 주사위 두 개를 굴립니다. 카드를 섞는 순서와는 상관없습니다."""

    rect = pygame.Rect(16, 556, 106, 76)
    LENGTH = 800

    def __init__(self):
        super().__init__()
        self.random = random.Random()
        self.numbers = (5, 2)

    def press(self, now):
        super().press(now)
        self.numbers = tuple(self.random.randint(1, 6) for _ in range(2))

    def draw(self, surface, now):
        passed = self.progress(now)
        left = 1 - ease(passed)  # 남은 움직임
        for index, number in enumerate(self.numbers):
            if passed < 0.85:  # 구르는 동안에는 여러 눈이 번갈아 보입니다.
                number = (number + index + int((0.85 - passed) * 12)) % 6 + 1
            jump = abs(math.sin(passed * 3 * math.pi)) * 46 * left
            center = 45 + index * 48 - 20 * left, 604 - index * 8 - jump
            angle = (12, -9)[index] + (420, -500)[index] * left
            _draw_turned(surface, _paint(_paint_die, (36, 36), number), center, angle)


def _paint_coffee(image, scale, level):
    """level은 커피가 남은 정도이고 0~20입니다."""

    def cup(top, bottom=92):
        """컵 안쪽에서 높이가 top~bottom인 부분. 컵은 아래로 갈수록 좁습니다."""
        spots = []
        for y, side in ((top, -1), (top, 1), (bottom, 1), (bottom, -1)):
            half = 27 - (y - 26) * 0.13
            spots.append(((40 + side * half) * scale, y * scale))
        return spots

    straw = (47 * scale, 86 * scale), (58 * scale, 3 * scale)
    pygame.draw.line(image, (70, 160, 120), *straw, 4 * scale)
    glass = pygame.Surface(image.get_size(), pygame.SRCALPHA)
    pygame.draw.polygon(glass, (210, 224, 236, 60), cup(26))
    if level:
        surface_y = 90 - 54 * level / 20
        pygame.draw.polygon(glass, (92, 54, 30, 235), cup(surface_y, 90))
        for x, y, turn in ((28, 4, 12), (47, 8, -14), (36, 20, 30)):  # 얼음
            if surface_y + y > 80:
                continue
            cube = pygame.Surface((13 * scale, 13 * scale), pygame.SRCALPHA)
            pygame.draw.rect(cube, (226, 238, 248, 120), cube.get_rect(), 0, 3 * scale)
            cube = pygame.transform.rotate(cube, turn)
            center = x * scale, (surface_y + y) * scale
            glass.blit(cube, cube.get_rect(center=center))
    image.blit(glass, (0, 0))
    pygame.draw.polygon(image, (206, 218, 230), cup(26), scale)
    rim = pygame.Rect(11 * scale, 22 * scale, 58 * scale, 7 * scale)
    pygame.draw.rect(image, (228, 236, 244), rim, 0, 3 * scale)


class Coffee(Toy):
    """누를 때마다 한 모금씩 줄고, 다 마시면 새로 채워집니다."""

    rect = pygame.Rect(838, 534, 80, 98)
    LENGTH = 700
    SIPS = 5

    def __init__(self):
        super().__init__()
        self.left = self.before = self.SIPS

    def press(self, now):
        super().press(now)
        self.before = self.left
        self.left = self.left - 1 if self.left else self.SIPS

    def draw(self, surface, now):
        passed = ease(self.progress(now))
        level = round((self.before + (self.left - self.before) * passed) * 20 / self.SIPS)
        lift = 5 * math.sin(passed * math.pi)
        surface.blit(_paint(_paint_coffee, (80, 96), level), (838, round(536 - lift)))


class Toys:
    """테이블에서 만질 수 있는 것 전부."""

    def __init__(self, *knock):
        self.chips = MyChips(*knock)
        self.corners = [Lamp(), Cat(), Dice(), Coffee()]

    def touches(self, position):
        return self.chips.touches(position) or self.corner_at(position) is not None

    def corner_at(self, position):
        return next((toy for toy in self.corners if toy.rect.collidepoint(position)), None)

    def press(self, position, now):
        corner = self.corner_at(position)
        if corner is not None:
            corner.press(now)
        else:
            self.chips.press(position, now)

    def draw_corners(self, surface, now, mouse):
        for toy in self.corners:
            if toy.rect.collidepoint(mouse):  # 만질 수 있다는 표시
                halo = pygame.Surface(toy.rect.size, pygame.SRCALPHA)
                pygame.draw.rect(halo, (255, 255, 255, 20), halo.get_rect(), 0, 14)
                surface.blit(halo, toy.rect)
            toy.draw(surface, now)
