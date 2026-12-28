"""족보 판정.

패의 세기를 (족보 번호, 비교할 숫자들) 모양으로 나타냅니다.
Python은 이런 묶음을 앞에서부터 차례로 비교하므로,
족보가 같으면 저절로 다음 숫자(키커)를 비교하게 됩니다.

    K 원페어, 키커 A-9-4  ->  (1, (13, 14, 9, 4))
    K 원페어, 키커 Q-9-4  ->  (1, (13, 12, 9, 4))   위쪽이 이깁니다
"""

from collections import Counter
from itertools import combinations

HAND_NAMES = [
    "하이카드",
    "원페어",
    "투페어",
    "트리플",
    "스트레이트",
    "플러시",
    "풀하우스",
    "포카드",
    "스트레이트 플러시",
]


def score_five(cards):
    """카드 5장의 세기를 계산합니다."""
    counts = Counter(card.rank for card in cards)

    # 여러 장 있는 숫자를 앞으로, 장수가 같으면 큰 숫자를 앞으로 보냅니다.
    # 예: 9, K, 4, K, A -> (13, 14, 9, 4)
    ranks = tuple(sorted(counts, key=lambda rank: (counts[rank], rank), reverse=True))
    # 같은 숫자가 몇 장씩인지. 예: 풀하우스는 [3, 2], 투페어는 [2, 2, 1]
    shape = sorted(counts.values(), reverse=True)

    is_flush = len({card.suit for card in cards}) == 1
    is_straight = len(ranks) == 5 and ranks[0] - ranks[4] == 4
    if ranks == (14, 5, 4, 3, 2):  # A-2-3-4-5에서는 A가 1 역할을 합니다.
        is_straight = True
        ranks = (5, 4, 3, 2, 1)

    if is_straight and is_flush:
        return 8, ranks
    if shape == [4, 1]:
        return 7, ranks
    if shape == [3, 2]:
        return 6, ranks
    if is_flush:
        return 5, ranks
    if is_straight:
        return 4, ranks
    if shape == [3, 1, 1]:
        return 3, ranks
    if shape == [2, 2, 1]:
        return 2, ranks
    if shape == [2, 1, 1, 1]:
        return 1, ranks
    return 0, ranks


def best_hand(cards):
    """5~7장 중 가장 센 5장을 찾아 (세기, 그 5장)을 돌려줍니다."""
    best = max(combinations(cards, 5), key=score_five)
    return score_five(best), best


def hand_name(score):
    """세기를 사람이 읽을 이름으로 바꿉니다."""
    category, ranks = score
    if category == 8 and ranks[0] == 14:
        return "로열 플러시"
    return HAND_NAMES[category]


def quick_score(cards):
    """best_hand(cards)[0]과 같은 값을 훨씬 빨리 구합니다. 카드는 5~7장입니다.

    승률을 구하려면 패를 수천 번 비교해야 해서, 21가지 조합을 다 해 보는 대신
    센 족보부터 있는지 바로 확인합니다.
    """
    suits = [card[1] for card in cards]
    for suit in set(suits):
        if suits.count(suit) >= 5:
            # 7장 안에 플러시가 있으면 포카드나 풀하우스는 함께 나올 수 없습니다.
            ranks = sorted([card[0] for card in cards if card[1] == suit], reverse=True)
            straight = _find_straight(ranks)
            return (8, straight) if straight else (5, tuple(ranks[:5]))

    ranks = [card[0] for card in cards]
    distinct = sorted(set(ranks), reverse=True)
    straight = _find_straight(distinct)
    if len(distinct) == len(ranks):  # 같은 숫자가 하나도 없는 경우
        return (4, straight) if straight else (0, tuple(distinct[:5]))

    groups = {1: [], 2: [], 3: [], 4: []}  # 장수별 숫자. 큰 숫자가 앞에 옵니다.
    for rank in distinct:
        groups[ranks.count(rank)].append(rank)
    pairs, triples, fours = groups[2], groups[3], groups[4]

    if fours:
        return 7, (fours[0], max(rank for rank in distinct if rank != fours[0]))
    if triples and (pairs or len(triples) > 1):
        return 6, (triples[0], max(triples[1:] + pairs))
    if straight:
        return 4, straight
    if triples:
        return 3, (triples[0], *groups[1][:2])
    if len(pairs) > 1:
        kicker = max(rank for rank in distinct if rank not in pairs[:2])
        return 2, (pairs[0], pairs[1], kicker)
    return 1, (pairs[0], *groups[1][:3])


def _find_straight(ranks):
    """큰 순서로 늘어놓은 서로 다른 숫자에서 가장 높은 스트레이트를 찾습니다."""
    for start in range(len(ranks) - 4):
        if ranks[start] - ranks[start + 4] == 4:
            return tuple(ranks[start : start + 5])
    if ranks[0] == 14 and ranks[-4:] == [5, 4, 3, 2]:
        return 5, 4, 3, 2, 1
    return None
