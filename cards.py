"""카드와 덱."""

import random
from typing import NamedTuple

# 숫자 크기를 비교하기 쉽도록 J, Q, K, A를 11, 12, 13, 14로 다룹니다.
RANK_NAMES = {11: "J", 12: "Q", 13: "K", 14: "A"}
RANKS = range(2, 15)  # 2부터 14(A)까지
SUITS = "♠♥♦♣"


class Card(NamedTuple):
    """카드 한 장. 예: Card(14, "♠")는 스페이드 에이스입니다."""

    rank: int
    suit: str

    def __str__(self):
        return f"{RANK_NAMES.get(self.rank, self.rank)}{self.suit}"


class Deck:
    """섞인 카드 52장.

    seed에 같은 숫자를 넣으면 항상 같은 순서로 섞입니다.
    문제가 생긴 판을 똑같이 다시 만들어 볼 때 씁니다.
    """

    def __init__(self, seed=None):
        self.cards = [Card(rank, suit) for suit in SUITS for rank in RANKS]
        random.Random(seed).shuffle(self.cards)

    def deal(self, count):
        """카드를 count장 뽑습니다. 뽑은 카드는 덱에서 사라집니다."""
        if count > len(self.cards):
            raise ValueError("덱에 남은 카드가 부족합니다.")
        return [self.cards.pop() for _ in range(count)]
