/** GTO(균형 전략)로 치는 AI. (gto_ai.py)
 *
 * GTO는 서로 상대의 전략을 다 알아도 더 고칠 것이 없는 전략입니다. 그래서 같은 상황에서도
 * 정해진 비율대로 행동을 섞습니다. 그 비율은 learn_gto.cpp가 스스로 천만 판쯤 치며 계산해
 * gto.txt에 적어 두었습니다. 비슷한 패와 비슷한 상황을 묶어 계산한 근사입니다.
 */

import { ALL_CARDS } from "./cards.js";
import { potOdds } from "./equity.js";
import { fitRaise } from "./game.js";
import { scoreHand } from "./hands.js";
import { hasStraight } from "./pro_ai.js";

export const GTO = { name: "GTO (균형 전략을 계산해서 그 비율대로 침)" };

const ACTIONS = 5; // 폴드, 콜(체크), 작은 벳, 큰 벳, 올인
const STACKS = 5;
const HANDS = 169;
const HAND_STEPS = 30;
// 프리플랍에서 앞에 레이즈가 0번, 1번, 2번, 3번 이상 나온 상황이 시작하는 번호와 끝
const SPOTS = [0, 20, 140, 284, 320];
const BEFORE_FLOP = SPOTS[4] * STACKS * HANDS; // 플랍부터의 상황은 이 번호부터입니다.

// 나보다 센 패의 비율로 패를 나누는 경계. 플랍과 턴, 리버입니다.
const EARLY_STEPS = [0.02, 0.05, 0.09, 0.15, 0.23, 0.33, 0.45, 0.6, 0.78];
const RIVER_STEPS = [0.01, 0.03, 0.06, 0.1, 0.15, 0.21, 0.28, 0.36, 0.46, 0.58, 0.72, 0.86];

const step = (value, borders) => borders.filter((border) => value >= border).length;

let table = null;

/** 표를 내려받습니다. 게임을 시작하기 전에 한 번 부릅니다. */
export async function loadTable(address = new URL("../gto.txt", import.meta.url)) {
  if (table === null) {
    const response = await fetch(address);
    if (!response.ok) throw new Error(`GTO 전략을 받지 못했습니다. (${response.status})`);
    table = await response.text();
  }
}

// ---- 상황에 번호 붙이기 ----

/** 0 빅블라인드, 1 스몰블라인드, 2 버튼, 3부터는 버튼에서 멀어지는 자리입니다. */
function seatNumber(position, seats) {
  if (seats === 2) return position === 0 ? 8 : 9; // 둘이면 버튼이 스몰블라인드도 냅니다.
  if (position === seats - 1) return 1;
  if (position === seats - 2) return 0;
  return Math.min(position + 2, 7);
}

function beforeFlopSpot(view) {
  const { position, seats, opponents, raises } = view;
  const seat = seatNumber(position, seats);
  // 아직 행동하지 않은 사람 수. 이보다 상대가 많으면 앞에 들어온 사람이 있는 것입니다.
  const behind = { 0: 0, 1: 1, 8: 1, 9: 0 }[seat] ?? position + 2;
  if (raises === 0) return seat * 2 + (opponents > behind);
  const raiser = seatNumber(view.raiser, seats);
  if (raises === 1) {
    const me = seat >= 8 ? 3 : ({ 0: 2, 1: 1 }[seat] ?? 0);
    const crowd = opponents - 1 > behind;
    const size = step((view.bet + view.toCall) / view.bigBlind, [2.6, 4.6]);
    return SPOTS[1] + ((me * 5 + area(raiser)) * 2 + crowd) * 3 + size;
  }

  const raisedBefore = view.bet > view.bigBlind;
  const afterRaiser = position < view.raiser; // 플랍부터 내가 나중에 행동하는지
  const price = step(potOdds(view), [0.3, 0.38]);
  if (raises === 2) {
    // 내가 처음 레이즈했으면 내 자리, 아니면 다시 레이즈한 사람의 자리. 뒤쪽일수록 넓게 겨룹니다.
    const where = seats === 2 ? 5 : area(raisedBefore ? seat : raiser);
    const spot = ((where * 2 + raisedBefore) * 2 + afterRaiser) * 2 + (opponents > 1);
    return SPOTS[2] + spot * 3 + price;
  }
  const where = seats === 2 ? 2 : Number(seat < 4 && raiser < 4);
  return SPOTS[3] + ((where * 2 + raisedBefore) * 2 + afterRaiser) * 3 + price;
}

/** 레이즈가 나온 자리. 0 맨 앞자리, 1 버튼 세 칸 앞, 2 버튼 가까이, 3 버튼, 4 블라인드. */
function area(seat) {
  if (seat === 2 || seat === 8) return 3;
  if (seat < 2 || seat === 9) return 4;
  return seat < 5 ? 2 : Number(seat === 5);
}

/** 콜한 뒤에 더 걸 수 있는 칩이 팟의 몇 배인지. */
const stackToPot = ({ atRisk, toCall, pot }) => (atRisk - toCall) / (pot + toCall);

function afterFlopSpot(view) {
  let lead = 0;
  if (view.lead !== null) lead = view.lead === view.position ? 1 : 2;
  let facing = 0;
  if (view.toCall > 0) {
    facing = 1 + step(potOdds(view), [0.23, 0.31, 0.37]) + 4 * (view.raises > 1);
  }
  // 프리플랍에서 누가 팟을 키웠는지에 따라 패의 넓이가 다릅니다.
  // 0 둘이서 칠 때, 1 버튼과 블라인드가 연 팟, 2 버튼 가까이에서 연 팟, 3 앞자리가 연 팟
  const opener = view.opener === null ? 4 : area(seatNumber(view.opener, view.seats));
  let spot = view.seats === 2 ? 0 : [3, 3, 2, 1, 1][opener];
  spot = spot * 2 + (view.opened > 1);
  spot = spot * 3 + view.board.length - 3;
  spot = spot * 3 + Math.min(view.opponents, 3) - 1;
  spot = spot * 2 + view.last;
  spot = spot * 3 + lead;
  spot = spot * 5 + step(stackToPot(view), [0.6, 1.5, 3.5, 8]);
  return spot * 9 + facing;
}

/** 표에서 이 상황이 몇 번째인지. */
export function situation(view) {
  if (view.board.length) {
    const hand = handStep(view.cards, view.board);
    return BEFORE_FLOP + afterFlopSpot(view) * HAND_STEPS + hand;
  }
  const stack = step((view.atRisk + view.bet) / view.bigBlind, [10, 20, 40, 75]);
  const [first, second] = view.cards;
  const low = Math.min(first.rank, second.rank) - 2;
  const high = Math.max(first.rank, second.rank) - 2;
  const hand = first.suit === second.suit ? high * 13 + low : low * 13 + high;
  return (beforeFlopSpot(view) * STACKS + stack) * HANDS + hand;
}

// ---- 플랍부터 내 패의 세기 ----

/** 이 바닥에서 나보다 센 두 장의 비율. 비기는 패는 절반만 셉니다. */
function betterShare(cards, board) {
  const mine = scoreHand([...cards, ...board]);
  const left = ALL_CARDS.filter((card) => !board.includes(card));
  let below = 0;
  let count = 0;
  for (const [index, first] of left.entries()) {
    for (const second of left.slice(index + 1)) {
      const other = scoreHand([first, second, ...board]);
      if (other < mine) below += 2;
      else if (other === mine) below += 1;
      count += 1;
    }
  }
  return 1 - below / 2 / count;
}

/** 0 없음, 1 숫자 하나로 되는 스트레이트, 2 플러시나 양쪽으로 열린 스트레이트. */
function draw(cards, board) {
  const all = [...cards, ...board];
  const sameSuit = (suit) => all.filter((card) => card.suit === suit).length;
  if (cards.some((card) => sameSuit(card.suit) === 4)) return 2;
  const onTable = board.map((card) => card.rank);
  const mine = all.map((card) => card.rank);
  if (hasStraight(mine)) return 0;
  let helpful = 0;
  for (let rank = 2; rank <= 14; rank++) {
    if (hasStraight([...mine, rank]) && !hasStraight([...onTable, rank])) helpful += 1;
  }
  return Math.min(helpful, 2);
}

const knownSteps = new Map(); // 복기에서 같은 장면을 여러 번 보므로 기억해 둡니다.

/** 표에서 쓰는 패의 등급. */
function handStep(cards, board) {
  const name = [...cards, ...board].map((card) => card.name).join("");
  if (!knownSteps.has(name)) {
    const share = betterShare(cards, board);
    const early = () => step(share, EARLY_STEPS) * 3 + draw(cards, board);
    knownSteps.set(name, board.length === 5 ? step(share, RIVER_STEPS) : early());
  }
  return knownSteps.get(name);
}

// ---- 고를 수 있는 행동 ----

/** 행동 다섯 가지마다 [행동, 레이즈 금액]. 지금 할 수 없으면 null입니다. */
export function choices(view) {
  const { bet, toCall, unit, minRaiseTo, maxRaiseTo, raises, bigBlind } = view;
  const stay = [toCall ? "call" : "check", null];
  const found = [toCall ? ["fold", null] : null, stay, null, null, null];
  if (minRaiseTo === null) return found;
  const current = bet + toCall;
  const pot = view.pot + toCall; // 콜한 뒤의 팟
  let whole = bet + view.atRisk; // 상대가 맞출 수 있는 만큼 다 건 금액

  const offer = (index, wanted, limit) => {
    const amount = fitRaise(view, wanted);
    // 남은 칩을 거의 다 거는 크기면 올인만 씁니다.
    if (amount - current < limit) found[index] = ["raise", amount];
  };

  let shove;
  if (view.board.length === 0) {
    // 레이즈하기 전에 콜로 들어온 사람들의 칩만큼 더 크게 겁니다.
    const dead = Math.max(0, view.pot - 1.5 * bigBlind - (raises ? current : 0));
    let amount = 2.3 * current;
    if (raises === 0) amount = 3 * bigBlind + dead;
    if (raises === 1) amount = (view.position < view.raiser ? 3 : 4) * current + dead;
    if (raises < 3) offer(2, amount, 0.4 * whole - current);
    shove = raises >= 2 || whole / bigBlind <= (raises ? 40 : 25);
  } else {
    const limit = 0.6 * (view.atRisk - toCall);
    if (toCall === 0) {
      offer(2, current + pot / 3, limit);
      offer(3, current + pot * 0.75, limit);
    } else if (raises < 4) {
      offer(2, current + pot * 0.5, limit);
    }
    shove = stackToPot(view) <= 2;
  }
  if (shove) {
    whole = Math.ceil(whole / unit) * unit; // 단위에 맞춰 올립니다.
    found[4] = ["raise", Math.min(Math.max(whole, minRaiseTo), maxRaiseTo)];
  }
  return found;
}

// ---- AI ----

/** 이 상황에서 GTO가 고르는 [[행동, 레이즈 금액], 비율]들. 비율의 합은 1입니다. */
export function strategy(view) {
  const start = situation(view) * ACTIONS;
  // 표에는 비율이 0~35로 바뀌어 글자 하나씩(0~9, a~z) 적혀 있습니다.
  const row = [...table.slice(start, start + ACTIONS)].map((letter) => parseInt(letter, 36));
  const able = choices(view)
    .map((choice, index) => [choice, row[index]])
    .filter(([choice]) => choice !== null);
  const total = able.reduce((sum, [, share]) => sum + share, 0);
  if (total === 0) {
    // 표에서는 레이즈만 했는데 지금은 레이즈할 수 없는 때
    return able.map(([choice]) => [choice, Number(["call", "check"].includes(choice[0]))]);
  }
  return able.map(([choice, share]) => [choice, share / total]);
}

export class GtoAI {
  constructor(rng) {
    this.personality = GTO;
    this.rng = rng;
  }

  /** [행동, 레이즈 금액]을 돌려줍니다. */
  decide(view) {
    const able = strategy(view);
    const shares = able.map(([, share]) => share);
    return this.rng.weighted(able.map(([choice]) => choice), shares);
  }
}
