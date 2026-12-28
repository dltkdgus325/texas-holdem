"""승률 계산과 시작 패 순위."""

from itertools import combinations

from cards import RANKS, SUITS, Card
from hands import quick_score

ALL_CARDS = [Card(rank, suit) for suit in SUITS for rank in RANKS]


def win_rate(cards, board, opponents, samples, rng):
    """몬테카를로 승률. 0.62라면 62%입니다.

    보이지 않는 카드를 무작위로 나눠 보기를 samples번 반복해 이긴 비율을 셉니다.
    셋이 비기면 팟을 셋이 나누므로 1/3번 이긴 것으로 칩니다.
    """
    cards, board = list(cards), list(board)
    unseen = [card for card in ALL_CARDS if card not in cards and card not in board]
    missing = 5 - len(board)  # 앞으로 깔릴 바닥 카드 수

    wins = 0.0
    for _ in range(samples):
        drawn = rng.sample(unseen, missing + 2 * opponents)
        full_board = board + drawn[:missing]
        mine = quick_score(cards + full_board)
        sharing = 1
        for start in range(missing, len(drawn), 2):
            other = quick_score(drawn[start : start + 2] + full_board)
            if other > mine:
                break  # 한 명에게라도 지면 더 볼 필요가 없습니다.
            if other == mine:
                sharing += 1
        else:
            wins += 1 / sharing
    return wins / samples


def pot_odds(view):
    """콜하려면 필요한 최소 승률. 팟 900에 콜 100이면 0.1입니다."""
    return view.to_call / (view.pot + view.to_call)


def _chen_points(cards):
    """시작 패 두 장의 점수. 널리 쓰이는 '첸 공식'입니다.

    높은 카드, 페어, 같은 무늬, 이어지는 숫자에 점수를 줍니다.
    """
    low, high = sorted(card.rank for card in cards)
    points = {14: 10, 13: 8, 12: 7, 11: 6}.get(high, high / 2)
    if low == high:
        return max(points * 2, 5)
    if cards[0].suit == cards[1].suit:
        points += 2
    gap = high - low - 1
    points -= {0: 0, 1: 1, 2: 2, 3: 4}.get(gap, 5)
    if gap <= 1 and high < 12:
        points += 1
    return points + (low + high) / 1000  # 점수가 같으면 숫자가 큰 쪽이 앞섭니다.


_ALL_POINTS = [_chen_points(pair) for pair in combinations(ALL_CARDS, 2)]


def starting_hand_rank(cards):
    """시작 패가 상위 몇 %인지. 0.05면 1326가지 중 상위 5%입니다."""
    points = _chen_points(cards)
    return sum(other >= points for other in _ALL_POINTS) / len(_ALL_POINTS)
