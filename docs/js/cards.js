/** 카드와 덱. (cards.py) */

// 숫자 크기를 비교하기 쉽도록 J, Q, K, A를 11, 12, 13, 14로 다룹니다.
const RANK_NAMES = { 11: "J", 12: "Q", 13: "K", 14: "A" };
export const SUITS = [..."♠♥♦♣"];

function makeCard(rank, suit) {
  const name = `${RANK_NAMES[rank] ?? rank}${suit}`; // 예: K♦
  return Object.freeze({ rank, suit, name });
}

/** 카드 52장. 같은 카드는 언제나 같은 물건이라서 ===로 비교할 수 있습니다. */
export const ALL_CARDS = SUITS.flatMap((suit) =>
  Array.from({ length: 13 }, (_, index) => makeCard(index + 2, suit)),
);

const BY_NAME = new Map(ALL_CARDS.map((card) => [card.name, card]));

/** "K♦"를 카드로 바꿉니다. */
export const toCard = (name) => BY_NAME.get(name);

export class Deck {
  constructor(cards) {
    this.cards = [...cards];
  }

  static shuffled(rng) {
    return new Deck(rng.shuffle([...ALL_CARDS]));
  }

  /** 카드를 count장 뽑습니다. 뽑은 카드는 덱에서 사라집니다. */
  deal(count) {
    if (count > this.cards.length) throw new Error("덱에 남은 카드가 부족합니다.");
    return Array.from({ length: count }, () => this.cards.pop());
  }
}
