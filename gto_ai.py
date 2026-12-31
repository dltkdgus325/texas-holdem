"""GTO(균형 전략)로 치는 AI.

GTO는 서로 상대의 전략을 다 알아도 더 고칠 것이 없는 전략입니다. 그래서 같은 상황에서도
정해진 비율대로 행동을 섞습니다. 그 비율은 learn_gto.cpp가 스스로 천만 판쯤 치며 계산해
gto.txt에 적어 두었습니다. 진짜 홀덤은 상황이 너무 많아서 비슷한 패와 비슷한 상황을 묶어
계산한 근사입니다.

묶는 방법과 고를 수 있는 금액은 learn_gto.cpp와 같아야 합니다.
"""

from bisect import bisect_left, bisect_right
from functools import lru_cache
from itertools import combinations
from pathlib import Path

from equity import ALL_CARDS, pot_odds
from game import fit_raise
from hands import quick_score
from pro_ai import PRO, ProAI, has_straight
from smart_ai import Personality, SmartAI

TABLE_FILE = Path(__file__).parent / "gto.txt"
GTO = Personality("GTO (균형 전략을 계산해서 그 비율대로 침)", None, None, None)

ACTIONS = 5  # 폴드, 콜(체크), 작은 벳, 큰 벳, 올인
STACKS, HANDS, HAND_STEPS = 5, 169, 30
# 프리플랍에서 앞에 레이즈가 0번, 1번, 2번, 3번 이상 나온 상황의 수
SPOTS = (20, 120, 144, 36)
BEFORE_FLOP = sum(SPOTS) * STACKS * HANDS  # 플랍부터의 상황은 이 번호부터입니다.

# 나보다 센 패의 비율로 패를 나누는 경계. 플랍과 턴, 리버입니다.
EARLY_STEPS = (0.02, 0.05, 0.09, 0.15, 0.23, 0.33, 0.45, 0.60, 0.78)
RIVER_STEPS = (0.01, 0.03, 0.06, 0.10, 0.15, 0.21, 0.28, 0.36, 0.46, 0.58, 0.72, 0.86)


def _step(value, borders):
    return sum(value >= border for border in borders)


# ---- 상황에 번호 붙이기 ----


def _seat(position, seats):
    """0 빅블라인드, 1 스몰블라인드, 2 버튼, 3부터는 버튼에서 멀어지는 자리입니다."""
    if seats == 2:
        return 8 if position == 0 else 9  # 둘이면 버튼이 스몰블라인드도 냅니다.
    return {seats - 1: 1, seats - 2: 0}.get(position, min(position + 2, 7))


def _before_flop_spot(view):
    seat = _seat(view.position, view.seats)
    # 아직 행동하지 않은 사람 수. 이보다 상대가 많으면 앞에 들어온 사람이 있는 것입니다.
    behind = {0: 0, 1: 1, 8: 1, 9: 0}.get(seat, view.position + 2)
    if view.raises == 0:
        return seat * 2 + (view.opponents > behind)
    raiser = _seat(view.raiser, view.seats)
    if view.raises == 1:
        me = 3 if seat >= 8 else {0: 2, 1: 1}.get(seat, 0)
        crowd = view.opponents - 1 > behind
        size = _step((view.bet + view.to_call) / view.big_blind, (2.6, 4.6))
        return SPOTS[0] + ((me * 5 + _area(raiser)) * 2 + crowd) * 3 + size

    raised_before = view.bet > view.big_blind
    after_raiser = view.position < view.raiser  # 플랍부터 내가 나중에 행동하는지
    price = _step(pot_odds(view), (0.3, 0.38))
    if view.raises == 2:
        # 내가 처음 레이즈했으면 내 자리, 아니면 다시 레이즈한 사람의 자리. 뒤쪽일수록 넓게
        # 겨룹니다.
        where = 5 if view.seats == 2 else _area(seat if raised_before else raiser)
        spot = ((where * 2 + raised_before) * 2 + after_raiser) * 2 + (view.opponents > 1)
        return sum(SPOTS[:2]) + spot * 3 + price
    where = 2 if view.seats == 2 else int(seat < 4 and raiser < 4)
    return sum(SPOTS[:3]) + ((where * 2 + raised_before) * 2 + after_raiser) * 3 + price


def _area(seat):
    """레이즈가 나온 자리. 0 맨 앞자리, 1 버튼 세 칸 앞, 2 버튼 가까이, 3 버튼, 4 블라인드."""
    if seat in (2, 8):
        return 3
    if seat in (0, 1, 9):
        return 4
    return 2 if seat < 5 else int(seat == 5)


def _stack_to_pot(view):
    """콜한 뒤에 더 걸 수 있는 칩이 팟의 몇 배인지."""
    return (view.at_risk - view.to_call) / (view.pot + view.to_call)


def _after_flop_spot(view):
    lead = 0 if view.lead is None else 1 if view.lead == view.position else 2
    facing = 0
    if view.to_call > 0:
        facing = 1 + _step(pot_odds(view), (0.23, 0.31, 0.37)) + 4 * (view.raises > 1)
    # 프리플랍에서 누가 팟을 키웠는지에 따라 패의 넓이가 다릅니다.
    # 0 둘이서 칠 때, 1 버튼과 블라인드가 연 팟, 2 버튼 가까이에서 연 팟, 3 앞자리가 연 팟
    opener = 4 if view.opener is None else _area(_seat(view.opener, view.seats))
    spot = 0 if view.seats == 2 else {0: 3, 1: 3, 2: 2}.get(opener, 1)
    spot = spot * 2 + (view.opened > 1)
    spot = spot * 3 + len(view.board) - 3
    spot = spot * 3 + min(view.opponents, 3) - 1
    spot = spot * 2 + view.last
    spot = spot * 3 + lead
    spot = spot * 5 + _step(_stack_to_pot(view), (0.6, 1.5, 3.5, 8))
    return spot * 9 + facing


def situation(view):
    """표에서 이 상황이 몇 번째인지."""
    if view.board:
        hand = hand_step(view.cards, view.board)
        return BEFORE_FLOP + _after_flop_spot(view) * HAND_STEPS + hand
    stack = _step((view.at_risk + view.bet) / view.big_blind, (10, 20, 40, 75))
    low, high = sorted(card.rank - 2 for card in view.cards)
    suited = view.cards[0].suit == view.cards[1].suit
    hand = high * 13 + low if suited else low * 13 + high
    return (_before_flop_spot(view) * STACKS + stack) * HANDS + hand


# ---- 플랍부터 내 패의 세기 ----


@lru_cache(maxsize=16)
def _all_scores(board):
    """이 바닥에서 나올 수 있는 모든 두 장의 세기를 약한 것부터."""
    left = [card for card in ALL_CARDS if card not in board]
    return sorted(quick_score([*pair, *board]) for pair in combinations(left, 2))


def better_share(cards, board):
    """나보다 센 패의 비율. 비기는 패는 절반만 셉니다."""
    scores, mine = _all_scores(board), quick_score([*cards, *board])
    below = bisect_left(scores, mine) + bisect_right(scores, mine)
    return 1 - below / 2 / len(scores)


def draw(cards, board):
    """0 없음, 1 숫자 하나로 되는 스트레이트, 2 플러시나 양쪽으로 열린 스트레이트."""
    suits = [card.suit for card in (*cards, *board)]
    if any(suits.count(card.suit) == 4 for card in cards):
        return 2
    table = {card.rank for card in board}
    mine = table | {card.rank for card in cards}
    if has_straight(mine):
        return 0
    helpful = [n for n in range(2, 15) if has_straight(mine | {n}) and not has_straight(table | {n})]
    return min(len(helpful), 2)


@lru_cache(maxsize=4096)
def hand_step(cards, board):
    """표에서 쓰는 패의 등급. cards와 board는 튜플입니다."""
    share = better_share(cards, board)
    if len(board) == 5:
        return _step(share, RIVER_STEPS)
    return _step(share, EARLY_STEPS) * 3 + draw(cards, board)


# ---- 고를 수 있는 행동 ----


def choices(view):
    """행동 다섯 가지마다 (행동, 레이즈 금액). 지금 할 수 없으면 None입니다."""
    stay = ("call", None) if view.to_call else ("check", None)
    found = [("fold", None) if view.to_call else None, stay, None, None, None]
    if view.min_raise_to is None:
        return found
    current = view.bet + view.to_call
    pot = view.pot + view.to_call  # 콜한 뒤의 팟
    whole = view.bet + view.at_risk  # 상대가 맞출 수 있는 만큼 다 건 금액

    def offer(index, amount, limit):
        amount = fit_raise(view, amount)
        if amount - current < limit:  # 남은 칩을 거의 다 거는 크기면 올인만 씁니다.
            found[index] = ("raise", amount)

    if not view.board:
        blind = view.big_blind
        # 레이즈하기 전에 콜로 들어온 사람들의 칩만큼 더 크게 겁니다.
        dead = max(0, view.pot - 1.5 * blind - (current if view.raises else 0))
        if view.raises == 0:
            amount = 3 * blind + dead
        elif view.raises == 1:
            amount = (3 if view.position < view.raiser else 4) * current + dead
        else:
            amount = 2.3 * current
        if view.raises < 3:
            offer(2, amount, 0.4 * whole - current)
        shove = view.raises >= 2 or whole / blind <= (40 if view.raises else 25)
    else:
        limit = 0.6 * (view.at_risk - view.to_call)
        if view.to_call == 0:
            offer(2, current + pot / 3, limit)
            offer(3, current + pot * 0.75, limit)
        elif view.raises < 4:
            offer(2, current + pot * 0.5, limit)
        shove = _stack_to_pot(view) <= 2
    if shove:
        whole = -(-whole // view.unit) * view.unit  # 단위에 맞춰 올립니다.
        found[4] = ("raise", min(max(whole, view.min_raise_to), view.max_raise_to))
    return found


# ---- AI ----


@lru_cache
def load_table(file=TABLE_FILE):
    return Path(file).read_text(encoding="ascii")


def strategy(view):
    """이 상황에서 GTO가 고르는 [((행동, 레이즈 금액), 비율)]. 비율의 합은 1입니다."""
    start = situation(view) * ACTIONS
    # 표에는 비율이 0~35로 바뀌어 글자 하나씩(0~9, a~z) 적혀 있습니다.
    row = [int(letter, 36) for letter in load_table()[start : start + ACTIONS]]
    able = [(choice, share) for choice, share in zip(choices(view), row) if choice]
    total = sum(share for _, share in able)
    if total == 0:  # 표에서는 레이즈만 했는데 지금은 레이즈할 수 없는 때
        return [(choice, float(choice[0] in ("call", "check"))) for choice, _ in able]
    return [(choice, share / total) for choice, share in able]


def make_ai(personality, rng, samples):
    if personality == GTO:
        return GtoAI(rng)
    if personality == PRO:
        return ProAI(rng, samples)
    return SmartAI(personality, rng, samples)


class GtoAI:
    personality = GTO

    def __init__(self, rng):
        self.rng = rng

    def decide(self, view):
        """(행동, 레이즈 금액)을 돌려줍니다."""
        able, shares = zip(*strategy(view))
        return self.rng.choices(able, shares)[0]
