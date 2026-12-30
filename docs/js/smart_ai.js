/** 승률과 팟 오즈로 판단하는 AI. (smart_ai.py)
 *
 * 성향 숫자 세 개만 바꾸면 다른 스타일의 상대가 됩니다.
 */

import { potOdds, startingHandRank, winRate } from "./equity.js";

/** 성향.
 *
 * looseness   참여율. 0.25면 시작 패 상위 25%로 참여합니다.
 * aggression  공격성. 좋은 패일 때 콜이나 체크 대신 레이즈할 확률
 * bluff       블러프. 약한 패로 벳할 확률(상대가 한 명일 때)
 */
const personality = (name, looseness, aggression, bluff) => ({ name, looseness, aggression, bluff });

export const PERSONALITIES = [
  personality("바위 (아주 좋은 패만 참여)", 0.12, 0.45, 0.02),
  personality("신중한 콜러 (적게 참여, 주로 콜)", 0.2, 0.2, 0.03),
  personality("정석 (적게 참여, 강하게 벳)", 0.22, 0.75, 0.12),
  personality("균형", 0.28, 0.55, 0.1),
  personality("공격수 (많이 참여, 강하게 벳)", 0.38, 0.8, 0.25),
  personality("구경꾼 (많이 참여, 주로 콜)", 0.5, 0.12, 0.03),
  personality("폭주 (거의 다 참여, 계속 벳)", 0.6, 0.9, 0.4),
];

export const EASY = [
  personality("구경꾼 (많이 참여, 주로 콜)", 0.5, 0.12, 0.03),
  personality("느긋한 콜러 (많이 참여, 벳은 가끔)", 0.55, 0.09, 0.02),
  personality("호기심쟁이 (거의 다 참여, 벳은 드묾)", 0.6, 0.06, 0.01),
];

export const HARD = [
  personality("정석 (적게 참여, 강하게 벳)", 0.22, 0.75, 0.12),
  personality("단단한 정석 (더 적게 참여, 강하게 벳)", 0.18, 0.75, 0.1),
  personality("날 선 정석 (조금 더 참여, 더 강하게 벳)", 0.25, 0.8, 0.15),
];

export const clamp = (value, low, high) => Math.min(Math.max(value, low), high);

// ---- 판단 기준. 복기(review.js)도 플랍부터는 같은 승률 기준을 씁니다. ----

/** 참여할 시작 패의 범위. 0.12면 상위 12%까지입니다.
 *
 * 콜 금액이 클수록 더 좋은 패만 고릅니다. 4BB면 범위가 절반이 됩니다.
 */
export function playRange(view, looseness) {
  // 상대가 적으면 누군가 더 좋은 패를 들었을 가능성도 작아 그만큼 넓게 참여합니다.
  const range = view.seats < 6 ? 1 - (1 - looseness) ** (5 / (view.seats - 1)) : looseness;
  return range / Math.sqrt(Math.max(1, view.toCall / view.bigBlind));
}

/** 팟 오즈에 여유를 둔, 실제로 콜하는 기준.
 *
 * winRate는 상대 패를 완전히 무작위로 봅니다. 하지만 벳한 상대는 보통
 * 그보다 강하므로 더 높은 승률을 요구합니다. 벳에 레이즈가 돌아왔다면 더욱
 * 그렇습니다. 참여율이 높은 성향일수록 여유를 적게 둡니다.
 */
export function neededWinRate(view, looseness) {
  const caution = 1.8 - looseness;
  const need = potOdds(view) * caution * (1 + 0.5 * reraises(view));
  return Math.min(need, 0.92); // 최고 수준의 패로는 언제나 콜할 수 있게 합니다.
}

/** 벳이나 레이즈를 할 만한 강한 패의 기준.
 *
 * 상대가 많으면 평균 승률이 낮으므로 기준도 낮아지고, 상대가 크게 걸거나
 * 레이즈가 거듭되면 기준이 높아집니다. 둘이서 먼저 벳할 때는 65%입니다.
 */
export function strongWinRate(view) {
  const average = 1 / (view.opponents + 1);
  const height = 0.3 + potOdds(view) + 0.2 * reraises(view);
  return average + (1 - average) * Math.min(height, 0.95);
}

/** 첫 벳 뒤에 레이즈가 몇 번 더 나왔는지. */
const reraises = (view) => Math.max(0, view.raises - 1);

export class SmartAI {
  constructor(personality, rng, samples) {
    this.personality = personality;
    this.rng = rng;
    this.samples = samples; // 클수록 승률이 정확하지만 느립니다.
  }

  /** [행동, 레이즈 금액]을 돌려줍니다. */
  decide(view) {
    return view.board.length ? this.afterFlop(view) : this.beforeFlop(view);
  }

  /** 시작 패가 상위 몇 %인지로 참여할지 정합니다. */
  beforeFlop(view) {
    const me = this.personality;
    const rank = startingHandRank(view.cards);
    const limit = playRange(view, me.looseness);
    // 이미 레이즈가 나왔다면 그중에서도 좋은 패로만 다시 레이즈합니다.
    const raiseLimit = view.raises > 0 ? limit * 0.3 : limit;

    if (rank <= raiseLimit && this.rng.chance(me.aggression)) return this.raise(view);
    if (view.toCall === 0) return ["check", null];
    if (rank <= limit) return ["call", null];

    // 범위 밖이라도 팟에 비해 아주 싸면 승률을 보고 따라갑니다.
    if (potOdds(view) < 0.15 && this.winRate(view) >= neededWinRate(view, me.looseness)) {
      return ["call", null];
    }
    return ["fold", null];
  }

  /** 승률을 필요한 승률과 비교합니다. */
  afterFlop(view) {
    const me = this.personality;
    const win = this.winRate(view);
    const strong = strongWinRate(view);

    if (win >= strong && this.rng.chance(me.aggression)) return this.raise(view);
    if (view.toCall === 0) {
      const bluffs = win < strong && this.rng.chance(me.bluff / view.opponents);
      return bluffs ? this.raise(view) : ["check", null];
    }
    return [win >= neededWinRate(view, me.looseness) ? "call" : "fold", null];
  }

  winRate(view) {
    return winRate(view.cards, view.board, view.opponents, this.samples, this.rng);
  }

  /** 팟의 40~100%를 얹습니다. 레이즈할 수 없으면 콜이나 체크를 합니다. */
  raise(view) {
    if (view.minRaiseTo === null) return [view.toCall > 0 ? "call" : "check", null];
    // 패의 세기와 상관없이 크기를 정해, 금액으로 패를 들키지 않게 합니다.
    const size = this.rng.uniform(0.4, 1.0) * (view.pot + view.toCall);
    const raiseTo = Math.trunc(view.bet + view.toCall + size);
    return ["raise", clamp(raiseTo, view.minRaiseTo, view.maxRaiseTo)];
  }
}
