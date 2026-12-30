/** 실제 프로 선수들의 기록을 따라 치는 AI. (pro_ai.py)
 *
 * 프로들이 비슷한 상황에서 폴드, 콜, 레이즈를 얼마나 자주 했는지 적은
 * 표(pro_stats.json)에서 그 비율대로 고릅니다.
 */

import { potOdds, startingHandRank, winRate } from "./equity.js";
import { clamp } from "./smart_ai.js";

export const PRO = { name: "프로 (실제 프로 선수들의 기록을 따라 침)" };

// 패의 세기를 나누는 경계. 프리플랍은 시작 패 상위 몇 %인지, 그 뒤는 1:1 승률입니다.
const RANK_STEPS = [0.02, 0.05, 0.08, 0.12, 0.17, 0.23, 0.3, 0.4, 0.55];
const WIN_STEPS = [0.25, 0.35, 0.45, 0.52, 0.6, 0.68, 0.76, 0.84, 0.91, 0.96];
const SIZE_STEPS = [0.23, 0.31, 0.38]; // 콜에 필요한 승률(팟 오즈). 클수록 큰 벳입니다.

// 프로들이 보통 만난 레이즈 크기(BB). 첫 레이즈, 두 번째, 세 번째 이상입니다.
const USUAL_RAISE = { 1: 2.5, 2: 10, 3: 24 };

let stats = null;

/** 표를 내려받습니다. 게임을 시작하기 전에 한 번 부릅니다. */
export async function loadStats(address = new URL("../pro_stats.json", import.meta.url)) {
  if (stats === null) {
    const response = await fetch(address);
    if (!response.ok) throw new Error(`프로 기록을 받지 못했습니다. (${response.status})`);
    stats = await response.json();
  }
  return stats;
}

// ---- 상황에 이름표 붙이기 ----

const step = (value, steps) => steps.filter((border) => value >= border).length;

/** 자리 이름. 블라인드가 아니면 버튼까지 남은 칸 수이고, 3칸 이상은 묶습니다. */
export function place(position, seats) {
  if (seats === 2) return position === 0 ? "0" : "BB"; // 둘이면 버튼이 스몰블라인드도 냅니다.
  if (position === seats - 1) return "SB";
  if (position === seats - 2) return "BB";
  return String(Math.min(position, 3));
}

/** 프로 기록은 모두 6명 게임입니다. 인원이 다르면 패의 세기를 6명일 때로 바꿔 봅니다. */
function asSixPlayers(view, rank) {
  if (view.seats === 2) return rank * 0.75; // 이겨야 할 상대가 하나뿐이라 버튼보다도 넓게 칩니다.
  const behind = view.position + 2; // 버튼까지 남은 사람과 블라인드 두 명
  if (view.raises === 0 && behind > 5 && place(view.position, view.seats) === "3") {
    // 뒤에 다섯 명보다 많이 남았으면 누군가 더 좋은 패를 들었을 가능성이 큽니다.
    return 1 - (1 - rank) ** (behind / 5);
  }
  return rank;
}

/** 프리플랍 상황. 앞에 있을수록 중요한 정보입니다. */
export function beforeFlopKey(view, rank) {
  const strength = asSixPlayers(view, rank);
  const level = Math.min(view.raises, 3);
  const raisedBefore = view.raises >= 2 && view.bet > view.bigBlind;
  const late = view.raiser !== null && ["0", "1", "SB"].includes(place(view.raiser, view.seats));
  const [first, second] = view.cards;
  const high = Math.max(first.rank, second.rank);
  const low = Math.min(first.rank, second.rank);
  const suited = first.suit === second.suit ? "s" : "";

  // 프로 기록에 드문 큰 레이즈라면 그만큼 약한 패로 여깁니다.
  const usual = (USUAL_RAISE[level] ?? 1) * view.bigBlind;
  const ratio = (view.bet + view.toCall) / usual;
  if (level > 0 && ratio > 1.4) {
    return [`프리${level}`, step(strength * Math.sqrt(ratio), RANK_STEPS), raisedBefore];
  }
  const seat = place(view.position, view.seats);
  const key = [`프리${level}`, step(strength, RANK_STEPS), raisedBefore, seat, late];
  // 6명 게임과 다르게 본 상황이면 같은 카드의 기록은 쓰지 않습니다.
  return strength === rank ? [...key, `${high}-${low}${suited}`] : key;
}

/** 한 장만 더 맞으면 플러시나 스트레이트가 되는지. 흔히 드로라고 부릅니다. */
export function hasDraw(cards, board) {
  if (board.length === 5) return false; // 더 깔릴 카드가 없습니다.
  const everything = [...cards, ...board];
  const sameSuit = (suit) => everything.filter((card) => card.suit === suit).length;
  if (cards.some((card) => sameSuit(card.suit) === 4)) return true;

  /** 더해지면 스트레이트가 되는 숫자들. */
  const helpful = (have) => {
    const ranks = have.map((card) => card.rank);
    const all = Array.from({ length: 13 }, (_, index) => index + 2);
    return all.filter((rank) => hasStraight([...ranks, rank]));
  };
  if (hasStraight(everything.map((card) => card.rank))) return false;
  // 필요한 숫자가 하나뿐이면 맞을 확률이 낮아 드로로 치지 않습니다.
  const already = helpful(board);
  return helpful(everything).filter((rank) => !already.includes(rank)).length >= 2;
}

function hasStraight(ranks) {
  const have = new Set(ranks);
  if (have.has(14)) have.add(1); // A는 1로도 씁니다.
  for (let low = 1; low <= 10; low++) {
    if ([0, 1, 2, 3, 4].every((step) => have.has(low + step))) return true;
  }
  return false;
}

/** 플랍부터의 상황. win은 상대가 한 명이고 아무 카드나 들었다고 볼 때의 승률입니다. */
export function afterFlopKey(view, win) {
  const strength = step(win, WIN_STEPS);
  const draw = hasDraw(view.cards, view.board);
  const crowd = view.opponents > 1;
  const street = view.board.length;
  if (view.toCall === 0) {
    const lead = view.raiser === view.position; // 마지막으로 레이즈한 사람이 나인지
    return ["체크 가능", strength, lead, draw, view.last, crowd, street];
  }
  const size = step(potOdds(view), SIZE_STEPS);
  return [`벳 받음${Math.min(view.raises, 2)}`, strength, size, draw, street, crowd];
}

/** 벳 크기를 따라 할 때 보는 상황. 패의 세기는 넣지 않아 금액으로 들키지 않습니다. */
export const sizeKey = (view) => [view.board.length, Math.min(view.raises, 2)];

/** 표에서 찾을 때 쓰는 이름. 참과 거짓은 1과 0으로 적습니다. */
export const keyText = (key) =>
  key.map((part) => (typeof part === "boolean" ? Number(part) : part)).join("|");

/** 가장 자세한 상황부터 찾고, 없으면 덜 중요한 정보를 하나씩 뺍니다. */
function lookUp(table, key) {
  for (let length = key.length; length > 0; length--) {
    const found = table[keyText(key.slice(0, length))];
    if (found !== undefined) return found;
  }
  throw new Error(`표에 없는 상황입니다: ${keyText(key)}`);
}

/** 이 상황에서 프로들이 폴드, 콜(체크), 레이즈한 비율. */
export const actionShares = (key) => lookUp(stats["행동"], key);

// ---- AI ----

/** 0.5로 끝나면 짝수 쪽으로 반올림합니다. Python의 round와 같습니다. */
export function round(value) {
  const near = Math.round(value);
  return Math.abs(value % 1) === 0.5 && near % 2 !== 0 ? near - 1 : near;
}

export class ProAI {
  constructor(rng, samples) {
    this.personality = PRO;
    this.rng = rng;
    this.samples = samples;
  }

  /** [행동, 레이즈 금액]을 돌려줍니다. */
  decide(view) {
    let key;
    let sure; // 절대 폴드하지 않을 상황인지
    if (view.board.length) {
      const strength = this.winRate(view);
      key = afterFlopKey(view, strength);
      sure = strength >= 0.97; // 거의 지지 않는 패
    } else {
      key = beforeFlopKey(view, startingHandRank(view.cards));
      sure = potOdds(view) < 0.1; // 프로 기록에 없을 만큼 싼 콜
    }

    const action = this.rng.weighted(["fold", "call", "raise"], actionShares(key));
    if (action === "raise" && view.minRaiseTo !== null) return ["raise", this.raiseTo(view)];
    if (view.toCall === 0) return ["check", null];
    return [action === "fold" && !sure ? "fold" : "call", null];
  }

  winRate(view) {
    return winRate(view.cards, view.board, 1, this.samples, this.rng);
  }

  /** 프로들이 쓴 벳 크기 중 하나를 고릅니다. 크기는 콜한 뒤의 팟에 대한 비율입니다. */
  raiseTo(view) {
    const size = this.rng.choice(lookUp(stats["크기"], sizeKey(view)));
    const raiseTo = round(view.bet + view.toCall + size * (view.pot + view.toCall));
    return clamp(raiseTo, view.minRaiseTo, view.maxRaiseTo);
  }
}
