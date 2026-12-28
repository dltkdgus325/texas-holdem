"""1단계 체험: 6명에게 카드를 나눠 주고 누가 이겼는지 봅니다.

python step1_demo.py       실행할 때마다 다른 판
python step1_demo.py 7     7번 판 (항상 같은 카드)
"""

import sys

from cards import Deck
from hands import best_hand, hand_name

PLAYERS = ["나", "컴퓨터1", "컴퓨터2", "컴퓨터3", "컴퓨터4", "컴퓨터5"]


def show(cards):
    return " ".join(str(card) for card in cards)


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # ♦ 같은 무늬가 깨지지 않게 합니다.
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else None

    deck = Deck(seed)
    hole_cards = {name: deck.deal(2) for name in PLAYERS}
    board = deck.deal(5)

    print(f"바닥 카드: {show(board)}\n")

    scores = {}
    for name, hole in hole_cards.items():
        scores[name], five = best_hand(hole + board)
        print(f"{name}: {show(hole)}  ->  {hand_name(scores[name])} ({show(five)})")

    top = max(scores.values())
    winners = [name for name, score in scores.items() if score == top]
    result = "무승부" if len(winners) > 1 else "승자"
    print(f"\n{result}: {', '.join(winners)}")


if __name__ == "__main__":
    main()
