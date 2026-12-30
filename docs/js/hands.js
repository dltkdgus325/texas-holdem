/** 족보 판정. (hands.py)
 *
 * 패의 세기를 숫자 하나로 나타냅니다. 큰 쪽이 이기고, 같으면 비깁니다.
 * 맨 앞자리는 족보 번호, 그 뒤 다섯 자리는 차례로 비교할 카드 숫자입니다.
 *
 *     K 원페어, 키커 A-9-4  ->  1 | 13 14 9 4 0
 *     K 원페어, 키커 Q-9-4  ->  1 | 13 12 9 4 0   위쪽이 이깁니다
 */

const HAND_NAMES = [
  "하이카드",
  "원페어",
  "투페어",
  "트리플",
  "스트레이트",
  "플러시",
  "풀하우스",
  "포카드",
  "스트레이트 플러시",
];

const BASE = 15; // 카드 숫자가 14까지라서 한 자리를 15로 잡습니다.

function encode(category, ranks) {
  let value = category;
  for (let index = 0; index < 5; index++) value = value * BASE + (ranks[index] ?? 0);
  return value;
}

/** 세기를 족보 번호와 비교할 숫자들로 되돌립니다. */
export function decode(score) {
  const ranks = [];
  let left = score;
  for (let index = 0; index < 5; index++) {
    ranks.unshift(left % BASE);
    left = Math.floor(left / BASE);
  }
  return { category: left, ranks };
}

/** 세기를 사람이 읽을 이름으로 바꿉니다. */
export function handName(score) {
  const { category, ranks } = decode(score);
  return category === 8 && ranks[0] === 14 ? "로열 플러시" : HAND_NAMES[category];
}

/** 카드 5~7장으로 만들 수 있는 가장 센 패의 세기. */
export function scoreHand(cards) {
  const counts = new Array(BASE).fill(0); // 숫자마다 몇 장인지
  const bySuit = { "♠": [], "♥": [], "♦": [], "♣": [] };
  for (const card of cards) {
    counts[card.rank]++;
    bySuit[card.suit].push(card.rank);
  }

  for (const suit in bySuit) {
    const ranks = bySuit[suit];
    if (ranks.length >= 5) {
      // 7장 안에 플러시가 있으면 포카드나 풀하우스는 함께 나올 수 없습니다.
      ranks.sort((a, b) => b - a);
      const straight = findStraight(ranks);
      return straight ? encode(8, straight) : encode(5, ranks);
    }
  }

  // 장수별 숫자. 큰 숫자가 앞에 옵니다.
  const distinct = [];
  const singles = [];
  const pairs = [];
  const triples = [];
  let four = 0;
  for (let rank = 14; rank >= 2; rank--) {
    const count = counts[rank];
    if (count === 0) continue;
    distinct.push(rank);
    if (count === 1) singles.push(rank);
    else if (count === 2) pairs.push(rank);
    else if (count === 3) triples.push(rank);
    else four = rank;
  }

  if (four) return encode(7, [four, distinct.find((rank) => rank !== four)]);
  if (triples.length > 1 || (triples.length && pairs.length)) {
    return encode(6, [triples[0], Math.max(triples[1] ?? 0, pairs[0] ?? 0)]);
  }
  const straight = findStraight(distinct);
  if (straight) return encode(4, straight);
  if (triples.length) return encode(3, [triples[0], singles[0], singles[1]]);
  if (pairs.length > 1) {
    const kicker = distinct.find((rank) => rank !== pairs[0] && rank !== pairs[1]);
    return encode(2, [pairs[0], pairs[1], kicker]);
  }
  if (pairs.length) return encode(1, [pairs[0], singles[0], singles[1], singles[2]]);
  return encode(0, distinct);
}

/** 큰 순서로 늘어놓은 서로 다른 숫자에서 가장 높은 스트레이트를 찾습니다. */
function findStraight(ranks) {
  for (let start = 0; start + 4 < ranks.length; start++) {
    if (ranks[start] - ranks[start + 4] === 4) return ranks.slice(start, start + 5);
  }
  // A-2-3-4-5에서는 A가 1 역할을 합니다.
  const low = ranks.slice(-4);
  if (ranks.length > 4 && ranks[0] === 14 && low[0] === 5 && low[3] === 2) return [5, 4, 3, 2, 1];
  return null;
}
