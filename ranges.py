"""상대가 한 행동을 보고 들고 있을 만한 패를 좁힙니다. 복기에서만 씁니다.

레이즈하고 벳까지 한 상대는 아무 패나 들고 있지 않습니다. 그래서 가능한 카드 두 장마다
"이 패였다면 그렇게 행동했을 가능성"을 곱해, 그럴듯한 패일수록 자주 나오게 합니다.
"""

from bisect import bisect_left, bisect_right
from functools import lru_cache
from itertools import accumulate, combinations

from equity import ALL_CARDS, starting_hand_rank
from hands import quick_score

# 패를 센 순서로 열 칸으로 나눴을 때, 칸마다 그 행동을 얼마나 자주 하는지. 맨 앞이 상위
# 10%이고, 가장 자주 하는 칸이 1입니다. GTO를 뺀 네 난이도의 AI끼리 2만 판을 치게 해서 쟀습니다.
BEFORE_FLOP = {
    "check": (0.6, 0.7, 0.85, 0.9, 0.95, 1, 1, 1, 1, 1),
    "limp": (1, 1, 0.75, 0.65, 0.6, 0.3, 0.1, 0.1, 0.05, 0.05),  # 레이즈 없이 콜
    "raise": (1, 0.8, 0.45, 0.25, 0.2, 0.1, 0.01, 0.01, 0.01, 0.01),
    "call": (1, 0.95, 0.6, 0.3, 0.2, 0.1, 0.05, 0.05, 0.05, 0.01),
    "reraise": (1, 0.1, 0.05, 0.02, 0.01, 0.01, 0.01, 0.01, 0.01, 0.01),
}
AFTER_FLOP = {
    "check": (0.55, 0.65, 0.8, 0.9, 1, 1, 1, 1, 1, 1),
    "raise": (1, 0.85, 0.6, 0.35, 0.25, 0.25, 0.25, 0.25, 0.25, 0.25),
    "call": (0.8, 0.95, 1, 0.85, 0.7, 0.5, 0.3, 0.15, 0.1, 0.05),
    "reraise": (1, 0.5, 0.1, 0.05, 0.03, 0.03, 0.03, 0.03, 0.03, 0.03),
}
# GTO AI끼리 칠 때. 아주 약한 패로도 벳(블러프)해서 어중간한 패보다 뒤쪽 칸이 더 큽니다.
GTO_BEFORE_FLOP = {
    "check": (0.24, 0.78, 0.97, 0.96, 1, 0.9, 0.94, 0.76, 0.76, 0.75),
    "limp": (1, 0.97, 0.81, 1, 0.85, 0.54, 0.32, 0.22, 0.09, 0.01),
    "raise": (1, 0.69, 0.36, 0.21, 0.11, 0.03, 0.01, 0.01, 0.01, 0.01),
    "call": (1, 0.61, 0.23, 0.08, 0.14, 0.01, 0.01, 0.01, 0.01, 0.01),
    "reraise": (1, 0.2, 0.05, 0.04, 0.01, 0.01, 0.01, 0.01, 0.01, 0.01),
}
GTO_AFTER_FLOP = {
    "check": (0.42, 0.74, 0.91, 1, 0.93, 0.97, 0.74, 0.72, 0.65, 0.57),
    "raise": (1, 0.62, 0.42, 0.31, 0.39, 0.35, 0.62, 0.65, 0.73, 0.82),
    "call": (0.72, 1, 0.85, 0.65, 0.37, 0.28, 0.22, 0.18, 0.13, 0.26),
    "reraise": (1, 0.16, 0.14, 0.22, 0.24, 0.18, 0.12, 0.11, 0.12, 0.2),
}


def likely_hands(cards, board, actions, seats, gto=False):
    """상대 한 명이 들고 있을 만한 패들과 그 무게.

    actions는 그 상대가 이번 판에 한 행동을 (바닥 카드 수, 행동, 그 전에 나온 벳과 레이즈
    횟수)로 차례로 적은 것입니다. 아직 행동하지 않았으면 모든 패의 무게가 같습니다.
    gto는 그 상대가 GTO AI인지입니다.
    """
    before = GTO_BEFORE_FLOP if gto else BEFORE_FLOP
    after = GTO_AFTER_FLOP if gto else AFTER_FLOP
    known = {*cards, *board}
    hands = [pair for pair in combinations(ALL_CARDS, 2) if known.isdisjoint(pair)]
    weights = [1.0] * len(hands)
    for shown, action, raises in actions:
        if shown:
            steps, chances = _steps_after_flop(tuple(board[:shown])), after
        else:
            steps, chances = _steps_before_flop(seats), before
        chance = chances[_name(shown, action, raises)]
        for index, pair in enumerate(hands):
            weights[index] *= chance[steps[pair]]
    return hands, weights


def _name(shown, action, raises):
    if action == "raise" and raises > 0:
        return "reraise"
    if action == "call" and raises == 0 and not shown:
        return "limp"
    return action


@lru_cache
def _steps_before_flop(seats):
    """시작 패마다 열 칸 중 몇 번째인지. 0이 가장 셉니다."""
    # 사람이 적으면 그만큼 약한 패로도 들어오므로 6명일 때의 순위로 바꿉니다.
    others = min(seats - 1, 5)
    return {
        pair: _step(1 - (1 - starting_hand_rank(pair)) ** (others / 5))
        for pair in combinations(ALL_CARDS, 2)
    }


@lru_cache(maxsize=16)
def _steps_after_flop(board):
    """이 바닥에서 지금까지 맞은 족보로 본 칸."""
    left = [card for card in ALL_CARDS if card not in board]
    scores = {pair: quick_score([*pair, *board]) for pair in combinations(left, 2)}
    order = sorted(scores.values())

    def better(score):
        """나보다 센 패의 비율. 비기는 패는 절반만 셉니다."""
        return 1 - (bisect_left(order, score) + bisect_right(order, score)) / 2 / len(order)

    steps = {score: _step(better(score)) for score in set(order)}
    return {pair: steps[score] for pair, score in scores.items()}


def _step(better):
    return min(int(better * 10), 9)


def win_rate_against(cards, board, opponents, samples, rng):
    """상대마다 likely_hands로 좁힌 패를 들었다고 볼 때의 승률.

    equity.py의 win_rate와 같은 방법이지만, 상대의 카드를 무게에 맞춰 뽑습니다.
    """
    cards, board = list(cards), list(board)
    unseen = [card for card in ALL_CARDS if card not in cards and card not in board]
    missing = 5 - len(board)
    choices = [(hands, list(accumulate(weights))) for hands, weights in opponents]

    wins = 0.0
    for _ in range(samples):
        used, pairs = set(), []
        for hands, totals in choices:
            pair = _pick(hands, totals, rng)
            while not used.isdisjoint(pair):  # 다른 상대에게 준 카드면 다시 뽑습니다.
                pair = _pick(hands, totals, rng)
            used.update(pair)
            pairs.append(pair)
        drawn = rng.sample(unseen, missing + len(used)) if missing else []
        full_board = board + [card for card in drawn if card not in used][:missing]

        mine = quick_score(cards + full_board)
        others = [quick_score([*pair, *full_board]) for pair in pairs]
        if max(others) <= mine:
            wins += 1 / (1 + others.count(mine))
    return wins / samples


def _pick(hands, totals, rng):
    return hands[bisect_right(totals, rng.random() * totals[-1])]
