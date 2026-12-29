"""테이블, 카드, 버튼 그리기. 게임이 어떻게 진행되는지는 모릅니다."""

import math
import re
from functools import lru_cache

import pygame

from cards import SUITS
from chips import draw_pile

WIDTH, HEIGHT = 1240, 760
TABLE = pygame.Rect(0, 0, 930, 640)  # 테이블이 놓이는 곳
PANEL = pygame.Rect(930, 0, 310, HEIGHT)  # 오른쪽 기록
BAR = pygame.Rect(0, 640, 930, 120)  # 아래쪽 버튼

BACKGROUND = (24, 28, 34)
SURFACE = (36, 42, 51)
EDGE = (66, 76, 90)
FELT = (30, 98, 72)
FELT_EDGE = (74, 52, 38)
WHITE = (244, 245, 247)
GRAY = (150, 160, 173)
GOLD = (236, 190, 92)
BLUE = (64, 124, 214)
RED = (198, 62, 62)
INK = (30, 34, 40)

_fonts = {}


def font(size, bold=False):
    if (size, bold) not in _fonts:
        names = "malgungothic,applesdgothicneo,nanumgothic,notosanscjkkr"
        _fonts[size, bold] = pygame.font.SysFont(names, size, bold)
    return _fonts[size, bold]


@lru_cache(maxsize=1024)
def _text_image(text, size, color, bold):
    """같은 글자를 매번 새로 그리지 않도록 기억해 둡니다."""
    return font(size, bold).render(text, True, color)


def write(surface, text, size, color, bold=False, **position):
    """글자를 씁니다. 위치는 center=(x, y)나 topleft=(x, y)처럼 정합니다."""
    image = _text_image(text, size, color, bold)
    surface.blit(image, image.get_rect(**position))


def write_log_line(surface, text, size, color, topleft):
    """무늬가 섞인 글을 씁니다. ♦가 없는 글꼴이 있어 무늬는 도형으로 그립니다."""
    x, y = topleft
    for part in re.split(f"([{SUITS}])", text):
        if part and part in SUITS:
            suit_color = (232, 96, 96) if part in "♥♦" else WHITE
            center = (x + size * 0.45, y + size * 0.75)
            draw_suit(surface, part, center, size * 0.9, suit_color)
            x += size
        elif part:
            write(surface, part, size, color, topleft=(x, y))
            x += font(size).size(part)[0]


@lru_cache(maxsize=1024)
def wrap(text, size, width):
    """width보다 긴 글을 여러 줄로 나눕니다."""
    lines = [""]
    for word in text.split(" "):
        longer = f"{lines[-1]} {word}" if lines[-1] else word
        if font(size).size(longer)[0] > width and lines[-1]:
            lines.append(word)
        else:
            lines[-1] = longer
    return tuple(lines)


# ---- 카드 ----


def draw_suit(surface, suit, center, size, color):
    """무늬를 도형으로 그립니다. 글꼴에 무늬가 없는 컴퓨터에서도 똑같이 보입니다."""
    x, y = center
    r = size / 4

    def circle(dx, dy, radius=r):
        pygame.draw.circle(surface, color, (x + dx, y + dy), radius)

    def polygon(*points):
        pygame.draw.polygon(surface, color, [(x + dx, y + dy) for dx, dy in points])

    if suit == "♦":
        polygon((0, -2 * r), (1.5 * r, 0), (0, 2 * r), (-1.5 * r, 0))
    elif suit == "♥":
        circle(-0.92 * r, -0.7 * r)
        circle(0.92 * r, -0.7 * r)
        polygon((-1.8 * r, -0.25 * r), (0, -0.9 * r), (1.8 * r, -0.25 * r), (0, 1.9 * r))
    else:
        polygon((-0.8 * r, 2 * r), (0.8 * r, 2 * r), (0, 0.2 * r))  # 줄기
        if suit == "♠":
            circle(-0.92 * r, 0.45 * r)
            circle(0.92 * r, 0.45 * r)
            polygon((-1.8 * r, 0.05 * r), (1.8 * r, 0.05 * r), (0, -2 * r))
            circle(0, 0.2 * r, 0.6 * r)  # 도형 사이의 빈틈을 메웁니다.
        else:
            circle(0, -0.95 * r)
            circle(-1.0 * r, 0.45 * r)
            circle(1.0 * r, 0.45 * r)
            circle(0, 0.1 * r, 0.6 * r)  # 세 원 사이의 빈틈을 메웁니다.


def draw_card(surface, card, rect):
    """card가 None이면 뒷면을 그립니다."""
    rect = pygame.Rect(rect)
    radius = rect.width // 9
    if card is None:
        pygame.draw.rect(surface, WHITE, rect, border_radius=radius)
        inner = rect.inflate(-6, -6)
        pygame.draw.rect(surface, (52, 78, 140), inner, border_radius=radius)
        draw_suit(surface, "♦", inner.center, rect.width * 0.55, (96, 124, 190))
        return

    color = RED if card.suit in "♥♦" else INK
    pygame.draw.rect(surface, WHITE, rect, border_radius=radius)
    pygame.draw.rect(surface, (190, 194, 200), rect, 1, border_radius=radius)
    rank = str(card).rstrip(card.suit)
    size = int(rect.width * 0.46)
    write(surface, rank, size, color, True, topleft=(rect.x + 4, rect.y - 1))
    center = (rect.centerx + rect.width * 0.1, rect.y + rect.height * 0.68)
    draw_suit(surface, card.suit, center, rect.width * 0.55, color)


# ---- 테이블 ----


# 9명부터는 둥글게 놓으면 겹쳐서 왼쪽 셋, 위, 오른쪽 셋으로 나눕니다.
_LEFT = ((160, 486), (92, 344), (135, 202))
_RIGHT = ((795, 202), (838, 344), (757, 486))
CROWDED = {
    9: (*_LEFT, (345, 95), (585, 95), *_RIGHT),
    10: (*_LEFT, (300, 95), (465, 95), (630, 95), *_RIGHT),
}


def seat_center(seat, count):
    """자리 이름표의 가운데. 0번(나)이 아래 가운데이고 시계 방향으로 돕니다."""
    if seat == 0:
        return TABLE.centerx, 602
    if count in CROWDED:
        return CROWDED[count][seat - 1]
    angle = math.radians(90 + 360 / count * seat)
    return TABLE.centerx + 375 * math.cos(angle), 318 + 212 * math.sin(angle)


def stack_spot(seat, count):
    """상대의 남은 칩을 쌓는 곳의 바닥 가운데. 카드 옆입니다."""
    x, y = seat_center(seat, count)
    return x + 57, y - 28


def bet_spot(seat, count):
    """건 칩을 놓는 곳의 바닥 가운데."""
    if seat == 0:
        return TABLE.centerx, 468
    x, y = seat_center(seat, count)
    if y < 110:  # 맨 위 자리는 바로 아래에, 나머지는 이름표 옆의 안쪽에 놓습니다.
        x += (TABLE.centerx - x) * 0.35
    else:
        # 왼쪽 자리는 이름표 옆에 남은 칩이 쌓여 있어 조금 더 띄웁니다.
        middle = TABLE.centerx
        x = min(x + 130, middle - 54) if x < middle else max(x - 120, middle + 54)
    return x, min(max(y - 14, 222), 412)  # 가운데 카드와 이름표를 가리지 않는 높이


POT_SPOT = (TABLE.centerx, 412)


def draw_table(surface, board, message):
    felt = pygame.Rect(0, 0, 720, 400)
    felt.center = (TABLE.centerx, 300)
    pygame.draw.ellipse(surface, FELT_EDGE, felt.inflate(28, 28))
    pygame.draw.ellipse(surface, FELT, felt)

    width, height, gap = 62, 88, 8
    left = TABLE.centerx - (width * 5 + gap * 4) // 2
    for index in range(5):
        rect = pygame.Rect(left + index * (width + gap), 262, width, height)
        if index < len(board):
            draw_card(surface, board[index], rect)
        else:
            pygame.draw.rect(surface, (44, 116, 88), rect, 2, border_radius=7)
    write(surface, message, 22, WHITE, True, center=(TABLE.centerx, 238))


def draw_seat(surface, center, name, status, *, is_me, active, winner, dim):
    """이름표를 그립니다."""
    rect = pygame.Rect(0, 0, 170 if is_me else 128, 50)
    rect.center = center
    pygame.draw.rect(surface, SURFACE, rect, border_radius=10)
    border = GOLD if winner else BLUE if active else EDGE
    width = 3 if winner or active else 1
    pygame.draw.rect(surface, border, rect, width, border_radius=10)
    color = GRAY if dim else WHITE
    write(surface, name, 15, color, True, center=(rect.centerx, rect.y + 15))
    write(surface, status, 16, GRAY if dim else GOLD, center=(rect.centerx, rect.y + 35))


def draw_seat_cards(surface, center, cards, is_me):
    """이름표 위에 카드 두 장을 그립니다. None은 뒷면입니다."""
    width, height = (68, 96) if is_me else (46, 65)
    x, y = center
    if not is_me:
        x -= 17  # 오른쪽에 남은 칩을 쌓을 자리를 둡니다.
    for index, card in enumerate(cards):
        left = x - width - 2 + index * (width + 4)
        draw_card(surface, card, (left, y - 27 - height, width, height))


LABEL_COLORS = {"벳": (160, 108, 24), "레이즈": (160, 108, 24), "콜": (44, 90, 164)}


def draw_label(surface, center, text, is_me):
    """방금 한 행동을 이름표 아래(나는 오른쪽)에 붙입니다. 칩을 건 행동은 색을 칠합니다."""
    x, y = center
    width = font(14).size(text)[0] + 18
    rect = pygame.Rect(0, 0, width, 22)
    if is_me:
        rect.midleft = (x + 94, y)
    else:
        rect.midtop = (x, y + 28)
    color = RED if "올인" in text else LABEL_COLORS.get(text.split(" ")[0], INK)
    pygame.draw.rect(surface, color, rect, border_radius=11)
    pygame.draw.rect(surface, EDGE, rect, 1, border_radius=11)
    write(surface, text, 14, WHITE, center=rect.center)


def draw_stack(surface, spot, amount):
    """상대에게 남은 칩."""
    draw_pile(surface, amount, spot, 15, room=48)


def _write_amount(surface, text, color, **position):
    """칩 옆에 붙이는 금액. 초록 바탕에서 잘 보이도록 어두운 판 위에 씁니다."""
    rect = pygame.Rect(0, 0, font(17, True).size(text)[0] + 18, 24)
    for name, value in position.items():  # 예: midtop=(x, y)
        setattr(rect, name, value)
    pygame.draw.rect(surface, (14, 44, 33), rect, border_radius=12)
    write(surface, text, 17, color, True, center=rect.center)


def draw_bet(surface, spot, amount, piled, is_me, preview=False):
    """건 칩과 금액. piled는 지금 쌓여 보이는 칩, preview는 아직 걸지 않은 금액인지입니다."""
    x, y = spot
    width = draw_pile(surface, piled, spot, 24 if is_me else 20, alpha=150 if preview else 255)
    color = GOLD if preview else WHITE
    if is_me:  # 아래에 내 카드가 있어 옆에 씁니다.
        _write_amount(surface, f"{amount:,}", color, midleft=(x + max(width, 24) / 2 + 8, y - 14))
    else:
        _write_amount(surface, f"{amount:,}", color, midtop=(x, y + 4))


def draw_pot(surface, amount, piled):
    """팟 금액과, 앞 라운드까지 가운데로 모인 칩."""
    x, y = POT_SPOT
    draw_pile(surface, piled, (x - 52, y), 24)
    write(surface, f"팟 {amount:,}", 22, WHITE, True, midleft=(x + 6, y - 18))


def draw_dealer_button(surface, center, is_me):
    x, y = center
    spot = (x - (100 if is_me else 78), y)
    pygame.draw.circle(surface, WHITE, spot, 12)
    pygame.draw.circle(surface, INK, spot, 12, 1)
    write(surface, "D", 14, INK, True, center=spot)


# ---- 기록과 버튼 ----


def draw_log(surface, lines):
    """최근 기록을 아래쪽부터 채웁니다."""
    pygame.draw.rect(surface, SURFACE, PANEL)
    write(surface, "기록", 18, WHITE, True, topleft=(PANEL.x + 18, 14))
    rows = []
    for line in lines[-60:]:
        if line.startswith("="):
            color = GOLD
        elif line.startswith("---") or line.startswith("나:"):
            color = WHITE
        else:
            color = GRAY
        rows += [(part, color) for part in wrap(line, 14, PANEL.width - 34)]

    space = (HEIGHT - 48 - 116) // 21  # 제목과 아래 버튼들을 뺀 줄 수
    for index, (text, color) in enumerate(rows[-space:]):
        write_log_line(surface, text, 14, color, (PANEL.x + 18, 48 + index * 21))


LEVEL_COLORS = {"좋음": (52, 140, 96), "애매": (178, 124, 30), "아쉬움": RED}


def draw_review(surface, title, lines, items, scroll):
    """복기 화면을 그리고, 더 내려 볼 수 있는 길이를 돌려줍니다."""
    write(surface, title, 30, WHITE, True, topleft=(60, 28))
    y = 84
    for line in lines:
        write_log_line(surface, line, 17, GRAY, (60, y))
        y += 27

    area = pygame.Rect(60, y + 10, WIDTH - 120, HEIGHT - y - 100)
    surface.set_clip(area)
    y = area.y - scroll
    for item in items:
        comment = wrap(item.comment, 16, area.width - 130)
        row = pygame.Rect(area.x, y, area.width, 72 + 23 * len(comment))
        pygame.draw.rect(surface, SURFACE, row, border_radius=10)
        chip = pygame.Rect(row.x + 14, row.y + 14, 76, 28)
        pygame.draw.rect(surface, LEVEL_COLORS[item.level], chip, border_radius=14)
        write(surface, item.level, 15, WHITE, True, center=chip.center)

        x = row.x + 108
        head = f"{item.number}번째 판  {item.street}  -  {item.action}"
        write(surface, head, 17, WHITE, True, topleft=(x, row.y + 11))
        write_log_line(surface, item.cards, 16, WHITE, (area.x + 600, row.y + 12))
        numbers = f"{item.situation}   |   {item.numbers}"
        write(surface, numbers, 15, GRAY, topleft=(x, row.y + 38))
        for index, text in enumerate(comment):
            write(surface, text, 16, WHITE, topleft=(x, row.y + 61 + index * 23))
        y = row.bottom + 10
    surface.set_clip(None)
    return max(0, y + scroll - 10 - area.bottom)


class Button:
    def __init__(self, rect, label, on_click, *, keys=(), color=EDGE, enabled=True):
        self.rect = pygame.Rect(rect)
        self.label = label
        self.on_click = on_click
        self.keys = keys  # 같은 일을 하는 자판
        self.color = color
        self.enabled = enabled

    def draw(self, surface, mouse):
        color = self.color if self.enabled else SURFACE
        if self.enabled and self.rect.collidepoint(mouse):
            color = tuple(min(255, part + 22) for part in color)
        pygame.draw.rect(surface, color, self.rect, border_radius=9)
        size = 17 if self.rect.height > 36 else 14
        text_color = WHITE if self.enabled else EDGE
        write(surface, self.label, size, text_color, True, center=self.rect.center)


def draw_slider(surface, rect, ratio):
    y = rect.centery
    x = rect.x + rect.width * ratio
    pygame.draw.line(surface, EDGE, (rect.x, y), (rect.right, y), 6)
    pygame.draw.line(surface, GOLD, (rect.x, y), (x, y), 6)
    pygame.draw.circle(surface, WHITE, (x, y), 11)
