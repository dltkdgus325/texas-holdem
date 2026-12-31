/** 상대가 한 행동을 보고 들고 있을 만한 패를 좁힙니다. 복기에서만 씁니다. (ranges.py)
 *
 * 레이즈하고 벳까지 한 상대는 아무 패나 들고 있지 않습니다. 그래서 가능한 카드 두 장마다
 * "이 패였다면 그렇게 행동했을 가능성"을 곱해, 그럴듯한 패일수록 자주 나오게 합니다.
 */

import { ALL_CARDS } from "./cards.js";
import { startingHandRank } from "./equity.js";
import { scoreHand } from "./hands.js";

// 패를 센 순서로 열 칸으로 나눴을 때, 칸마다 그 행동을 얼마나 자주 하는지. 맨 앞이 상위
// 10%이고, 가장 자주 하는 칸이 1입니다. GTO를 뺀 네 난이도의 AI끼리 2만 판을 치게 해서 쟀습니다.
const BEFORE_FLOP = {
  check: [0.6, 0.7, 0.85, 0.9, 0.95, 1, 1, 1, 1, 1],
  limp: [1, 1, 0.75, 0.65, 0.6, 0.3, 0.1, 0.1, 0.05, 0.05], // 레이즈 없이 콜
  raise: [1, 0.8, 0.45, 0.25, 0.2, 0.1, 0.01, 0.01, 0.01, 0.01],
  call: [1, 0.95, 0.6, 0.3, 0.2, 0.1, 0.05, 0.05, 0.05, 0.01],
  reraise: [1, 0.1, 0.05, 0.02, 0.01, 0.01, 0.01, 0.01, 0.01, 0.01],
};
const AFTER_FLOP = {
  check: [0.55, 0.65, 0.8, 0.9, 1, 1, 1, 1, 1, 1],
  raise: [1, 0.85, 0.6, 0.35, 0.25, 0.25, 0.25, 0.25, 0.25, 0.25],
  call: [0.8, 0.95, 1, 0.85, 0.7, 0.5, 0.3, 0.15, 0.1, 0.05],
  reraise: [1, 0.5, 0.1, 0.05, 0.03, 0.03, 0.03, 0.03, 0.03, 0.03],
};

// GTO AI끼리 칠 때. 아주 약한 패로도 벳(블러프)해서 어중간한 패보다 뒤쪽 칸이 더 큽니다.
const GTO_BEFORE_FLOP = {
  check: [0.24, 0.78, 0.97, 0.96, 1, 0.9, 0.94, 0.76, 0.76, 0.75],
  limp: [1, 0.97, 0.81, 1, 0.85, 0.54, 0.32, 0.22, 0.09, 0.01],
  raise: [1, 0.69, 0.36, 0.21, 0.11, 0.03, 0.01, 0.01, 0.01, 0.01],
  call: [1, 0.61, 0.23, 0.08, 0.14, 0.01, 0.01, 0.01, 0.01, 0.01],
  reraise: [1, 0.2, 0.05, 0.04, 0.01, 0.01, 0.01, 0.01, 0.01, 0.01],
};
const GTO_AFTER_FLOP = {
  check: [0.42, 0.74, 0.91, 1, 0.93, 0.97, 0.74, 0.72, 0.65, 0.57],
  raise: [1, 0.62, 0.42, 0.31, 0.39, 0.35, 0.62, 0.65, 0.73, 0.82],
  call: [0.72, 1, 0.85, 0.65, 0.37, 0.28, 0.22, 0.18, 0.13, 0.26],
  reraise: [1, 0.16, 0.14, 0.22, 0.24, 0.18, 0.12, 0.11, 0.12, 0.2],
};

/** 카드 두 장을 고르는 모든 방법. */
const pairsOf = (cards) =>
  cards.flatMap((first, index) => cards.slice(index + 1).map((second) => [first, second]));

/** 카드 두 장을 가리키는 이름. */
const nameOf = ([first, second]) => first.name + second.name;

/** 상대 한 명이 들고 있을 만한 패들과 그 무게.
 *
 * actions는 그 상대가 이번 판에 한 행동을 [바닥 카드 수, 행동, 그 전에 나온 벳과 레이즈
 * 횟수]로 차례로 적은 것입니다. 아직 행동하지 않았으면 모든 패의 무게가 같습니다.
 * gto는 그 상대가 GTO AI인지입니다.
 */
export function likelyHands(cards, board, actions, seats, gto = false) {
  const before = gto ? GTO_BEFORE_FLOP : BEFORE_FLOP;
  const after = gto ? GTO_AFTER_FLOP : AFTER_FLOP;
  const hands = pairsOf(ALL_CARDS.filter((card) => !cards.includes(card) && !board.includes(card)));
  const weights = hands.map(() => 1);
  for (const [shown, action, raises] of actions) {
    const steps = shown ? stepsAfterFlop(board.slice(0, shown)) : stepsBeforeFlop(seats);
    const chance = (shown ? after : before)[kindOf(shown, action, raises)];
    for (const [index, pair] of hands.entries()) weights[index] *= chance[steps.get(nameOf(pair))];
  }
  return { hands, weights };
}

function kindOf(shown, action, raises) {
  if (action === "raise" && raises > 0) return "reraise";
  if (action === "call" && raises === 0 && !shown) return "limp";
  return action;
}

const remembered = new Map(); // 오래 걸리는 계산의 결과

function remember(key, calculate) {
  if (!remembered.has(key)) {
    if (remembered.size > 20) remembered.clear();
    remembered.set(key, calculate());
  }
  return remembered.get(key);
}

/** 시작 패마다 열 칸 중 몇 번째인지. 0이 가장 셉니다. */
function stepsBeforeFlop(seats) {
  // 사람이 적으면 그만큼 약한 패로도 들어오므로 6명일 때의 순위로 바꿉니다.
  const others = Math.min(seats - 1, 5);
  return remember(others, () => {
    const step = (pair) => stepOf(1 - (1 - startingHandRank(pair)) ** (others / 5));
    return new Map(pairsOf(ALL_CARDS).map((pair) => [nameOf(pair), step(pair)]));
  });
}

/** 이 바닥에서 지금까지 맞은 족보로 본 칸. */
function stepsAfterFlop(board) {
  return remember(board.map((card) => card.name).join(), () => {
    const pairs = pairsOf(ALL_CARDS.filter((card) => !board.includes(card)));
    const scores = pairs.map((pair) => scoreHand([...pair, ...board]));
    const order = [...scores].sort((a, b) => a - b);
    /** 나보다 센 패의 비율. 비기는 패는 절반만 셉니다. */
    const better = (score) =>
      1 - (firstAbove(order, score - 0.5) + firstAbove(order, score)) / 2 / order.length;
    return new Map(pairs.map((pair, index) => [nameOf(pair), stepOf(better(scores[index]))]));
  });
}

const stepOf = (better) => Math.min(Math.trunc(better * 10), 9);

/** 작은 순서로 늘어놓은 numbers에서 value보다 큰 첫 번째 자리. */
function firstAbove(numbers, value) {
  let low = 0;
  let high = numbers.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (numbers[middle] > value) high = middle;
    else low = middle + 1;
  }
  return low;
}

/** 상대마다 likelyHands로 좁힌 패를 들었다고 볼 때의 승률.
 *
 * equity.js의 winRate와 같은 방법이지만, 상대의 카드를 무게에 맞춰 뽑습니다.
 */
export function winRateAgainst(cards, board, opponents, samples, rng) {
  const unseen = ALL_CARDS.filter((card) => !cards.includes(card) && !board.includes(card));
  const missing = 5 - board.length;
  const choices = opponents.map(({ hands, weights }) => {
    let total = 0;
    return { hands, totals: weights.map((weight) => (total += weight)) };
  });
  const pick = ({ hands, totals }) => hands[firstAbove(totals, rng.random() * totals.at(-1))];

  let wins = 0;
  for (let round = 0; round < samples; round++) {
    const used = new Set();
    const pairs = choices.map((choice) => {
      let pair = pick(choice);
      while (used.has(pair[0]) || used.has(pair[1])) pair = pick(choice); // 이미 준 카드면 다시
      used.add(pair[0]).add(pair[1]);
      return pair;
    });
    rng.shuffle(unseen, missing ? missing + used.size : 0);
    const drawn = unseen.slice(0, missing + used.size).filter((card) => !used.has(card));
    const fullBoard = [...board, ...drawn.slice(0, missing)];

    const mine = scoreHand([...cards, ...fullBoard]);
    const others = pairs.map((pair) => scoreHand([...pair, ...fullBoard]));
    if (Math.max(...others) <= mine) {
      wins += 1 / (1 + others.filter((other) => other === mine).length);
    }
  }
  return wins / samples;
}
