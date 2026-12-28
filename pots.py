"""팟 나누기.

올인한 사람은 자기가 낸 만큼만 각 상대에게서 따갈 수 있습니다.
그래서 낸 칩을 높이별로 잘라 여러 개의 팟으로 만듭니다.

    A 100(올인), B 300(올인), C 300을 냈다면
    0~100 높이   ->  100 x 3 = 300   A, B, C가 겨루는 메인팟
    100~300 높이 ->  200 x 2 = 400   B, C만 겨루는 사이드팟
"""

from typing import NamedTuple


class Pot(NamedTuple):
    amount: int
    seats: list  # 이 팟을 두고 겨루는 자리 번호


def split_pots(totals, live):
    """메인팟부터 차례로 팟 목록을 만듭니다.

    totals: 자리마다 이번 판에 낸 칩. 폴드한 사람이 낸 칩도 들어 있습니다.
    live: 폴드하지 않은 자리 번호
    """
    pots = []
    floor = 0
    for level in sorted({totals[seat] for seat in live}):
        # 각자 낸 칩 중 floor와 level 사이에 있는 부분만 모읍니다.
        amount = sum(min(total, level) - min(total, floor) for total in totals)
        pots.append(Pot(amount, [seat for seat in live if totals[seat] >= level]))
        floor = level
    return pots
