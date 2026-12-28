"""2단계 체험: 칩이 서로 다른 6명이 치는 한 판을 처음부터 끝까지 봅니다.

python step2_demo.py       실행할 때마다 다른 판
python step2_demo.py 7     7번 판 (항상 같은 내용)
"""

import random
import sys

from game import Player, Table
from random_ai import RandomAI


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else random.randrange(10_000)
    ai = RandomAI(random.Random(seed))

    stacks = [1000, 300, 2000, 500, 1500, 800]
    players = [Player(f"AI{i + 1}", chips) for i, chips in enumerate(stacks)]
    table = Table(players, small_blind=5, big_blind=10)

    print(f"{seed}번 판")
    print("시작 칩:", ", ".join(f"{p.name} {p.chips}" for p in players), "\n")

    hand = table.new_hand(seed)
    while hand.turn is not None:
        hand.act(*ai.decide(hand.view()))

    print("\n".join(hand.log))
    print("\n끝난 칩:", ", ".join(f"{p.name} {p.chips}" for p in players))
    print(f"칩 합계: {sum(stacks)} -> {sum(p.chips for p in players)}")


if __name__ == "__main__":
    main()
