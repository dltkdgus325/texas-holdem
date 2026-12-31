/** 게임의 기본 설정과 난이도. (play.py) */

import { GTO, GtoAI } from "./gto_ai.js";
import { PRO, ProAI } from "./pro_ai.js";
import { EASY, HARD, PERSONALITIES, SmartAI } from "./smart_ai.js";

export const ME = 0; // 내 자리 번호
export const START_CHIPS = 10_000; // 100BB
export const SMALL_BLIND = 50;
export const BIG_BLIND = 100;
export const BET_UNIT = 100; // 벳과 레이즈는 100, 200, 300처럼 100 단위로 겁니다.
export const MIN_PLAYERS = 2; // 나를 포함한 인원
export const MAX_PLAYERS = 10;
const SAMPLES = 1000; // AI가 승률을 구할 때 카드를 깔아 보는 횟수

/** opponents 가운데서 뽑아 앉힙니다. */
export const LEVELS = {
  쉬움: { note: "약한 패로도 많이 들어오고 벳은 드문 상대들입니다.", opponents: EASY },
  보통: { note: "성향이 제각각인 상대들입니다. 게임이 끝나면 공개합니다.", opponents: PERSONALITIES },
  어려움: { note: "좋은 패를 골라 강하게 벳하는 상대들입니다.", opponents: HARD },
  프로: { note: "실제 프로 선수들의 1만 판 기록을 따라 치는 상대들입니다.", opponents: [PRO] },
  GTO: { note: "균형 전략을 계산해 치는 상대들입니다. 약점을 찾기 어렵습니다.", opponents: [GTO] },
};
export const FIRST_LEVEL = "GTO"; // 따로 고르지 않았을 때의 난이도

/** 난이도에 맞는 성향을 상대 수만큼 뽑습니다. */
export function choosePersonalities(count, level, rng) {
  const chosen = [];
  while (chosen.length < count - 1) {
    // 성향이 모자라면 처음부터 다시 뽑습니다.
    chosen.push(...rng.shuffle([...LEVELS[level].opponents]));
  }
  return chosen.slice(0, count - 1);
}

export function makeAI(personality, rng, samples = SAMPLES) {
  if (personality === GTO) return new GtoAI(rng);
  if (personality === PRO) return new ProAI(rng, samples);
  return new SmartAI(personality, rng, samples);
}
