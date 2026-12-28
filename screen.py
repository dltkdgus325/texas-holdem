"""테이블, 카드, 버튼 그리기. 게임이 어떻게 진행되는지는 모릅니다."""

import math
import re

import pygame

from cards import SUITS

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


def write(surface, text, size, color, bold=False, **position):
    """글자를 씁니다. 위치는 center=(x, y)나 topleft=(x, y)처럼 정합니다."""
    image = font(size, bold).render(text, True, color)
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


def wrap(text, size, width):
    """width보다 긴 글을 여러 줄로 나눕니다."""
    lines = [""]
    for word in text.split(" "):
        longer = f"{lines[-1]} {word}" if lines[-1] else word
        if font(size).size(longer)[0] > width and lines[-1]:
            lines.append(word)
        else:
            lines[-1] = longer
    return lines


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


def seat_center(seat, count):
    """자리 이름표의 가운데. 0번(나)이 아래 가운데이고 시계 방향으로 돕니다."""
    if seat == 0:
        return TABLE.centerx, 602
    angle = math.radians(90 + 360 / count * seat)
    return TABLE.centerx + 375 * math.cos(angle), 318 + 212 * math.sin(angle)


def _toward_center(point, amount):
    """point에서 테이블 가운데 쪽으로 amount(0~1)만큼 옮긴 곳."""
    x, y = point
    return x + (TABLE.centerx - x) * amount, y + (300 - y) * amount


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
    for index, card in enumerate(cards):
        left = x - width - 2 + index * (width + 4)
        draw_card(surface, card, (left, y - 27 - height, width, height))


def draw_label(surface, center, text, is_me):
    """방금 한 행동을 이름표 아래(나는 오른쪽)에 붙입니다."""
    x, y = center
    width = font(14).size(text)[0] + 18
    rect = pygame.Rect(0, 0, width, 22)
    if is_me:
        rect.midleft = (x + 94, y)
    else:
        rect.midtop = (x, y + 28)
    pygame.draw.rect(surface, INK, rect, border_radius=11)
    pygame.draw.rect(surface, EDGE, rect, 1, border_radius=11)
    write(surface, text, 14, WHITE, center=rect.center)


def draw_bet(surface, center, amount, is_me):
    x, y = (center[0], 440) if is_me else _toward_center(center, 0.42)
    pygame.draw.circle(surface, GOLD, (x - 24, y), 9)
    pygame.draw.circle(surface, (150, 108, 32), (x - 24, y), 9, 2)
    write(surface, f"{amount:,}", 17, WHITE, True, midleft=(x - 10, y))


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
