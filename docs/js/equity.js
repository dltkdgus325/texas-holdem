/** 승률 계산과 시작 패 순위. (equity.py) */

import { ALL_CARDS } from "./cards.js";
import { scoreHand } from "./hands.js";

/** 몬테카를로 승률. 0.62라면 62%입니다.
 *
 * 보이지 않는 카드를 무작위로 나눠 보기를 samples번 반복해 이긴 비율을 셉니다.
 * 셋이 비기면 팟을 셋이 나누므로 1/3번 이긴 것으로 칩니다.
 */
export function winRate(cards, board, opponents, samples, rng) {
  const unseen = ALL_CARDS.filter((card) => !cards.includes(card) && !board.includes(card));
  const missing = 5 - board.length; // 앞으로 깔릴 바닥 카드 수
  const needed = missing + 2 * opponents;

  let wins = 0;
  for (let round = 0; round < samples; round++) {
    rng.shuffle(unseen, needed);
    const fullBoard = [...board, ...unseen.slice(0, missing)];
    const mine = scoreHand([...cards, ...fullBoard]);
    let sharing = 1;
    for (let start = missing; start < needed; start += 2) {
      const other = scoreHand([unseen[start], unseen[start + 1], ...fullBoard]);
      if (other > mine) {
        sharing = 0; // 한 명에게라도 지면 더 볼 필요가 없습니다.
        break;
      }
      if (other === mine) sharing++;
    }
    if (sharing > 0) wins += 1 / sharing;
  }
  return wins / samples;
}

/** 콜하려면 필요한 최소 승률. 팟 900에 콜 100이면 0.1입니다. */
export const potOdds = (view) => view.toCall / (view.pot + view.toCall);

/** 시작 패 두 장의 점수. 널리 쓰이는 '첸 공식'입니다.
 *
 * 높은 카드, 페어, 같은 무늬, 이어지는 숫자에 점수를 줍니다.
 */
function chenPoints([first, second]) {
  const high = Math.max(first.rank, second.rank);
  const low = Math.min(first.rank, second.rank);
  let points = { 14: 10, 13: 8, 12: 7, 11: 6 }[high] ?? high / 2;
  if (low === high) return Math.max(points * 2, 5);
  if (first.suit === second.suit) points += 2;
  const gap = high - low - 1;
  points -= [0, 1, 2, 4][gap] ?? 5;
  if (gap <= 1 && high < 12) points += 1;
  return points + (low + high) / 1000; // 점수가 같으면 숫자가 큰 쪽이 앞섭니다.
}

const ALL_POINTS = ALL_CARDS.flatMap((first, index) =>
  ALL_CARDS.slice(index + 1).map((second) => chenPoints([first, second])),
);

/** 시작 패가 상위 몇 %인지. 0.05면 1326가지 중 상위 5%입니다. */
export function startingHandRank(cards) {
  const points = chenPoints(cards);
  return ALL_POINTS.filter((other) => other >= points).length / ALL_POINTS.length;
}
