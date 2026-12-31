"""무작위 AI끼리 많은 판을 돌리며 규칙의 오류를 찾습니다.

python simulate.py             1만 판
python simulate.py 500 3       500판, 3번 순서 (같은 번호는 항상 같은 결과)
"""

import random
import sys
import time
from collections import Counter

from game import Player, Table
from hands import best_hand
from random_ai import RandomAI

START_CHIPS = 200  # 100BB
SMALL_BLIND, BIG_BLIND = 1, 2
REFILL_HANDS = 20  # 칩을 채워 주는 테이블에서 치는 판 수


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def fair_payouts(totals, live, scores):
    """각자 받아야 할 칩을 pots.py와 다른 방법으로 계산합니다.

    칩을 바닥에서부터 한 층씩 보면서, 그 층에 칩을 낸 사람 중 가장 센 패가
    그 층의 칩을 가져갑니다. 느리지만 단순해서 답을 맞춰 보기에 좋습니다.
    """
    payouts = [0.0] * len(totals)
    for level in range(1, max(totals) + 1):
        chips = sum(total >= level for total in totals)
        rivals = [seat for seat in live if totals[seat] >= level]
        top = max(scores[seat] for seat in rivals)
        winners = [seat for seat in rivals if scores[seat] == top]
        for seat in winners:
            payouts[seat] += chips / len(winners)
    return payouts


def check_result(hand, start_chips):
    """끝난 판의 칩이 올바르게 나뉘었는지 확인합니다."""
    players = hand.players
    live = [seat for seat, player in enumerate(players) if not player.folded]
    if len(live) > 1:
        check(len(hand.board) == 5, "쇼다운인데 바닥 카드가 5장이 아닙니다.")
        scores = {s: best_hand(players[s].cards + hand.board)[0] for s in live}
    else:
        scores = {live[0]: 0}

    dealt = hand.board + [card for player in players for card in player.cards]
    check(len(dealt) == len(set(dealt)), "같은 카드가 두 번 나왔습니다.")

    fair = fair_payouts([player.total for player in players], live, scores)
    for seat, player in enumerate(players):
        received = player.chips - (start_chips[seat] - player.total)
        # 나누어떨어지지 않는 칩 때문에 팟마다 1개 미만의 차이는 생길 수 있습니다.
        check(
            abs(received - fair[seat]) < len(hand.results),
            f"{player.name}이(가) {received}을 받았는데 {fair[seat]:.2f}이어야 합니다.",
        )


def play_hand(table, ai, seed, stats):
    start_chips = [player.chips for player in table.players]
    total_chips = sum(start_chips)
    hand = table.new_hand(seed)
    try:
        while hand.turn is not None:
            check(
                sum(player.chips for player in table.players) + hand.pot == total_chips,
                "판 도중에 칩 총량이 달라졌습니다.",
            )
            action, raise_to = ai.decide(hand.view())
            hand.act(action, raise_to)
            stats["행동"] += 1

        chips = [player.chips for player in table.players]
        check(sum(chips) == total_chips, "판이 끝난 뒤 칩 총량이 달라졌습니다.")
        check(min(chips) >= 0, "칩이 0보다 작은 사람이 있습니다.")
        check_result(hand, start_chips)
    except Exception:
        print("\n".join(hand.log))  # 무슨 일이 있었는지 보여 주고 멈춥니다.
        raise

    dealt_in = sum(chips > 0 for chips in start_chips)
    stats["쇼다운까지 간 판"] += sum(not p.folded for p in table.players) > 1
    stats["사이드팟이 생긴 판"] += len(hand.results) > 1
    stats["사이드팟이 2개 이상인 판"] += len(hand.results) > 2
    stats["팟을 나눠 가진 판"] += any(len(winners) > 1 for _, winners in hand.results)
    stats["둘이서 한 판"] += dealt_in == 2
    stats["9~10명이 한 판"] += dealt_in >= 9


def simulate(hands, seed=0):
    """hands판을 돌리고 통계를 돌려줍니다. 오류를 찾으면 그 자리에서 멈춥니다.

    두 가지 테이블을 번갈아 씁니다. 탈락만 있으면 금방 둘만 남기 때문입니다.
    - 한 명만 남을 때까지 치는 테이블: 인원이 줄어드는 상황을 확인
    - 칩을 잃으면 무작위로 채워 주는 테이블: 2~10명이 서로 다른 칩으로 치는 상황을 확인
    """
    rng = random.Random(seed)
    ai = RandomAI(rng)
    stats = Counter()
    table = None
    refill = False
    hands_left = 0
    for number in range(1, hands + 1):
        if table is None or table.is_over or (refill and hands_left == 0):
            count = rng.randint(2, 10)
            players = [Player(f"AI{i + 1}", START_CHIPS) for i in range(count)]
            unit = rng.choice((1, BIG_BLIND))  # 아무 금액이나 걸거나, 단위에 맞춰 걸거나
            table = Table(players, SMALL_BLIND, BIG_BLIND, unit)
            stats["새로 시작한 게임"] += 1
            refill = not refill
            hands_left = REFILL_HANDS
        if refill:
            hands_left -= 1
            for player in table.players:
                if player.chips == 0:
                    player.chips = rng.randint(1, 2 * START_CHIPS)
        try:
            play_hand(table, ai, rng.random(), stats)
        except Exception as error:
            raise RuntimeError(f"{number}번째 판에서 오류 (순서 번호 {seed})") from error
    return stats


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    hands = int(sys.argv[1]) if len(sys.argv) > 1 else 10_000
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 0

    start = time.perf_counter()
    stats = simulate(hands, seed)
    print(f"{hands:,}판을 {time.perf_counter() - start:.1f}초 동안 돌렸고 오류가 없었습니다.\n")
    for name, count in stats.items():
        print(f"{name}: {count:,}")


if __name__ == "__main__":
    main()
