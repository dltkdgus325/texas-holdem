"""실제 프로 선수들의 기록을 따라 치는 AI.

프로들이 비슷한 상황에서 폴드, 콜, 레이즈를 얼마나 자주 했는지 표(pro_stats.json)에
적어 두고, 그 비율대로 고릅니다. 표는 learn_pro.py가 만듭니다.
"""

import json
from functools import lru_cache
from math import sqrt
from pathlib import Path

from equity import pot_odds, starting_hand_rank, win_rate
from smart_ai import Personality, SmartAI

STATS_FILE = Path(__file__).parent / "pro_stats.json"
PRO = Personality("프로 (실제 프로 선수들의 기록을 따라 침)", None, None, None)

# 패의 세기를 나누는 경계. 프리플랍은 시작 패 상위 몇 %인지, 그 뒤는 1:1 승률입니다.
RANK_STEPS = (0.02, 0.05, 0.08, 0.12, 0.17, 0.23, 0.30, 0.40, 0.55)
WIN_STEPS = (0.25, 0.35, 0.45, 0.52, 0.60, 0.68, 0.76, 0.84, 0.91, 0.96)
SIZE_STEPS = (0.23, 0.31, 0.38)  # 콜에 필요한 승률(팟 오즈). 클수록 큰 벳입니다.

# 프로들이 보통 만난 레이즈 크기(BB). 첫 레이즈, 두 번째, 세 번째 이상입니다.
USUAL_RAISE = {1: 2.5, 2: 10, 3: 24}


# ---- 상황에 이름표 붙이기. 배울 때와 칠 때 똑같이 씁니다. ----


def _step(value, steps):
    return sum(value >= step for step in steps)


def place(position, seats):
    """자리 이름. 블라인드가 아니면 버튼까지 남은 칸 수이고, 3칸 이상은 묶습니다."""
    if seats == 2:
        return "0" if position == 0 else "BB"  # 둘이면 버튼이 스몰블라인드도 냅니다.
    return {seats - 1: "SB", seats - 2: "BB"}.get(position, str(min(position, 3)))


def _as_six_players(view, rank):
    """프로 기록은 모두 6명 게임입니다. 인원이 다르면 패의 세기를 6명일 때로 바꿔 봅니다."""
    if view.seats == 2:
        return rank * 0.75  # 이겨야 할 상대가 하나뿐이라 버튼보다도 넓게 칩니다.
    behind = view.position + 2  # 버튼까지 남은 사람과 블라인드 두 명
    if view.raises == 0 and behind > 5 and place(view.position, view.seats) == "3":
        # 뒤에 다섯 명보다 많이 남았으면 누군가 더 좋은 패를 들었을 가능성이 큽니다.
        return 1 - (1 - rank) ** (behind / 5)
    return rank


def before_flop_key(view, rank):
    """프리플랍 상황. 앞에 있을수록 중요한 정보입니다."""
    strength = _as_six_players(view, rank)
    level = min(view.raises, 3)
    raised_before = view.raises >= 2 and view.bet > view.big_blind
    late = view.raiser is not None and place(view.raiser, view.seats) in ("0", "1", "SB")
    high, low = sorted((card.rank for card in view.cards), reverse=True)
    suited = "s" if view.cards[0].suit == view.cards[1].suit else ""

    # 프로 기록에 드문 큰 레이즈라면 그만큼 약한 패로 여깁니다.
    usual = USUAL_RAISE.get(level, 1) * view.big_blind
    ratio = (view.bet + view.to_call) / usual
    if level > 0 and ratio > 1.4:
        return (f"프리{level}", _step(strength * sqrt(ratio), RANK_STEPS), raised_before)
    key = (
        f"프리{level}",
        _step(strength, RANK_STEPS),
        raised_before,
        place(view.position, view.seats),
        late,
    )
    # 6명 게임과 다르게 본 상황이면 같은 카드의 기록은 쓰지 않습니다.
    return key + (f"{high}-{low}{suited}",) if strength == rank else key


def has_draw(cards, board):
    """한 장만 더 맞으면 플러시나 스트레이트가 되는지. 흔히 드로라고 부릅니다."""
    if len(board) == 5:
        return False  # 더 깔릴 카드가 없습니다.
    everything = [*cards, *board]
    suits = [card.suit for card in everything]
    if any(suits.count(card.suit) == 4 for card in cards):
        return True

    def helpful(have):
        """더해지면 스트레이트가 되는 숫자들."""
        ranks = {card.rank for card in have}
        return {new for new in range(2, 15) if _has_straight(ranks | {new})}

    mine = {card.rank for card in everything}
    # 필요한 숫자가 하나뿐이면 맞을 확률이 낮아 드로로 치지 않습니다.
    return not _has_straight(mine) and len(helpful(everything) - helpful(board)) >= 2


def _has_straight(ranks):
    ranks = ranks | {1} if 14 in ranks else ranks  # A는 1로도 씁니다.
    return any(all(low + step in ranks for step in range(5)) for low in range(1, 11))


def after_flop_key(view, win):
    """플랍부터의 상황. win은 상대가 한 명이고 아무 카드나 들었다고 볼 때의 승률입니다."""
    strength = _step(win, WIN_STEPS)
    draw = has_draw(view.cards, view.board)
    crowd = view.opponents > 1
    street = len(view.board)
    if view.to_call == 0:
        lead = view.raiser == view.position  # 마지막으로 레이즈한 사람이 나인지
        return ("체크 가능", strength, lead, draw, view.last, crowd, street)
    size = _step(pot_odds(view), SIZE_STEPS)
    return (f"벳 받음{min(view.raises, 2)}", strength, size, draw, street, crowd)


def size_key(view):
    """벳 크기를 따라 할 때 보는 상황. 패의 세기는 넣지 않아 금액으로 들키지 않습니다."""
    return (len(view.board), min(view.raises, 2))


def text(key):
    """표에서 찾을 때 쓰는 이름."""
    return "|".join(str(int(part) if isinstance(part, bool) else part) for part in key)


# ---- AI ----


@lru_cache
def load_stats(file=STATS_FILE):
    return json.loads(Path(file).read_text(encoding="utf-8"))


def look_up(table, key):
    """가장 자세한 상황부터 찾고, 없으면 덜 중요한 정보를 하나씩 뺍니다."""
    for length in range(len(key), 0, -1):
        found = table.get(text(key[:length]))
        if found is not None:
            return found
    raise KeyError(text(key))


def make_ai(personality, rng, samples):
    if personality == PRO:
        return ProAI(rng, samples)
    return SmartAI(personality, rng, samples)


class ProAI:
    personality = PRO

    def __init__(self, rng, samples=1000, stats=None):
        self.rng = rng
        self.samples = samples
        self.stats = stats or load_stats()

    def decide(self, view):
        """(행동, 레이즈 금액)을 돌려줍니다."""
        if view.board:
            strength = win_rate(view.cards, view.board, 1, self.samples, self.rng)
            key = after_flop_key(view, strength)
            sure = strength >= 0.97  # 거의 지지 않는 패는 폴드하지 않습니다.
        else:
            key = before_flop_key(view, starting_hand_rank(view.cards))
            sure = pot_odds(view) < 0.1  # 프로 기록에 없을 만큼 싼 콜

        weights = look_up(self.stats["행동"], key)
        action = self.rng.choices(("fold", "call", "raise"), weights)[0]
        if action == "raise" and view.min_raise_to is not None:
            return "raise", self._raise_to(view)
        if view.to_call == 0:
            return "check", None
        if action == "fold" and not sure:
            return "fold", None
        return "call", None

    def _raise_to(self, view):
        """프로들이 쓴 벳 크기 중 하나를 고릅니다. 크기는 콜한 뒤의 팟에 대한 비율입니다."""
        size = self.rng.choice(look_up(self.stats["크기"], size_key(view)))
        raise_to = round(view.bet + view.to_call + size * (view.pot + view.to_call))
        return min(max(raise_to, view.min_raise_to), view.max_raise_to)
