"""4단계 체험: AI가 무슨 계산을 하고 행동하는지 한 판을 들여다봅니다.

공부용이라 모든 AI의 카드와 생각을 보여 줍니다. 실제 게임에서는 보이지 않습니다.

python step4_demo.py       실행할 때마다 다른 판
python step4_demo.py 7     7번 판 (항상 같은 내용)
"""

import random
import sys

from game import Player, Table
from smart_ai import PERSONALITIES, SmartAI


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else random.randrange(10_000)
    rng = random.Random(seed)
    ais = [SmartAI(personality, rng) for personality in rng.sample(PERSONALITIES, 6)]
    names = [ai.personality.name.split(" (")[0] for ai in ais]
    table = Table([Player(name, 10_000) for name in names], 50, 100)

    print(f"{seed}번 판\n")
    hand = table.new_hand(seed)
    for player in hand.players:
        print(f"{player.name}: {' '.join(map(str, player.cards))}")
    print()

    shown = 0
    while True:
        print("\n".join(hand.log[shown:]))
        shown = len(hand.log)
        if hand.turn is None:
            return
        ai = ais[hand.turn]
        action = ai.decide(hand.view())
        print(f"    생각: {ai.reason}")
        hand.act(*action)


if __name__ == "__main__":
    main()
