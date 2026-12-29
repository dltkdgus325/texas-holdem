"""칩 그리기. 금액만큼 칩을 쌓아 보여 줍니다."""

from functools import lru_cache

import pygame

# (칩 하나의 금액, 색, 이만큼 쌓이면 더 큰 칩으로 넘어감)
# 작은 칩부터 채우므로 금액이 커지면 칩 수도 늘어나기만 합니다.
KINDS = (
    (50, (226, 229, 234), 6),
    (100, (204, 60, 60), 7),
    (500, (56, 108, 208), 10),
    (1000, (232, 174, 54), 10),
    (5000, (122, 78, 180), 100),
)
FINE = 4  # 이만큼 크게 그린 뒤 줄여서 가장자리를 매끈하게 합니다.


def count_chips(amount):
    """금액을 (색, 개수) 목록으로 바꿉니다. 비싼 칩부터입니다.

    정확한 금액은 글자로 보여 주므로, 끝수는 가까운 쪽으로 맞춥니다.
    """
    found = []
    left = amount
    for value, color, limit in KINDS:
        if left <= 0:
            break
        count = min(int(left / value + 0.5), limit)
        if not found:
            count = max(count, 1)  # 아주 적어도 하나는 보입니다.
        if count:
            found.append((color, count))
        left -= count * value
    return found[::-1]


def thickness(width):
    return max(3, width // 6)


def _top_height(width):
    """비스듬히 내려다본 윗면의 높이."""
    return round(width * 0.38)


@lru_cache(maxsize=None)
def _chip_image(color, width):
    side, top = thickness(width) * FINE, _top_height(width) * FINE
    wide = width * FINE
    shade = tuple(int(part * 0.62) for part in color)
    mark = (246, 247, 250) if min(color) < 200 else (70, 104, 176)

    # 옆면. 줄무늬는 옆면 모양 안에만 남깁니다.
    outline = pygame.Surface((wide, top + side), pygame.SRCALPHA)
    pygame.draw.ellipse(outline, (255, 255, 255), (0, side, wide, top))
    pygame.draw.rect(outline, (255, 255, 255), (0, top // 2, wide, side))
    image = pygame.Surface(outline.get_size(), pygame.SRCALPHA)
    image.fill(shade)
    for left in (0.10, 0.42, 0.74):
        pygame.draw.rect(image, mark, (wide * left, 0, wide * 0.16, top + side))
    image.blit(outline, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)

    # 윗면
    face = pygame.Rect(0, 0, wide, top)
    pygame.draw.ellipse(image, color, face)
    pygame.draw.ellipse(image, shade, face, FINE // 2)
    pygame.draw.ellipse(image, mark, face.inflate(-wide * 0.34, -top * 0.34), FINE // 2 + 1)
    return pygame.transform.smoothscale(image, (width, (top + side) // FINE))


def draw_chip(surface, color, spot, width):
    """spot은 칩 바닥의 가운데입니다."""
    image = _chip_image(color, width)
    x, y = spot
    surface.blit(image, (round(x - width / 2), round(y - image.get_height())))


def draw_column(surface, colors, spot, width):
    """칩을 아래에서부터 한 줄로 쌓습니다."""
    x, y = spot
    for level, color in enumerate(colors):
        lean = (0, 1, 0, -1, 0)[level % 5]  # 손으로 쌓은 것처럼 조금씩 어긋나게 합니다.
        draw_chip(surface, color, (x + lean, y - level * thickness(width)), width)


@lru_cache(maxsize=512)
def _pile_image(amount, width, room):
    columns = count_chips(amount)
    step = width + 1
    if len(columns) > 1:  # 자리가 좁으면 조금씩 겹쳐 놓습니다.
        step = min(step, (room - width) / (len(columns) - 1))
    tallest = max(count for _, count in columns)
    size = (
        round(step * (len(columns) - 1)) + width + 4,
        tallest * thickness(width) + _top_height(width),
    )
    image = pygame.Surface(size, pygame.SRCALPHA)
    for index, (color, count) in enumerate(columns):
        draw_column(image, [color] * count, (2 + width / 2 + index * step, size[1]), width)
    return image


def draw_pile(surface, amount, spot, width, room=200, alpha=255):
    """amount만큼 쌓은 칩 더미를 그리고 그 너비를 돌려줍니다.

    spot은 바닥의 가운데, room은 더미가 차지해도 되는 너비입니다.
    """
    if amount <= 0:
        return 0
    image = _pile_image(amount, width, room)
    if alpha < 255:
        image = image.copy()
        image.set_alpha(alpha)
    surface.blit(image, image.get_rect(midbottom=(round(spot[0]), round(spot[1]))))
    return image.get_width()
