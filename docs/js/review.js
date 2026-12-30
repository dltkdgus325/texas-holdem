/** 내 행동 복기. (review.py)
 *
 * 평가는 그때 내가 볼 수 있던 정보만으로 합니다. 이겼는지 졌는지는 보지 않습니다.
 * 좋은 결정도 질 수 있고, 나쁜 결정도 이길 수 있기 때문입니다.
 */

import { toCard } from "./cards.js";
import { potOdds, startingHandRank } from "./equity.js";
import { STREETS } from "./game.js";
import { actionShares, beforeFlopKey, place, round } from "./pro_ai.js";
import { likelyHands, winRateAgainst } from "./ranges.js";
import { Rng } from "./rng.js";

export const GOOD = "좋음";
export const UNSURE = "애매";
export const BAD = "아쉬움";

// 프리플랍은 같은 자리에서 프로들이 한 행동과 비교합니다. 이만큼 자주 하면 좋은 행동,
// 이보다 드물면 아쉬운 행동으로 봅니다.
const OFTEN = 0.35;
const RARELY = 0.1;

// 플랍부터는 상대의 행동을 보고 패를 좁혀 승률을 구하고(ranges.js), 아래 기준과 비교합니다.
// 네 난이도의 AI끼리 2만 판을 치게 해서, 실제로 칩을 벌기 시작한 승률로 정했습니다.
// 콜한 뒤에도 벳이 더 나올 수 있으면 승률이 팟 오즈보다 이만큼 높아야 이득입니다.
const CHEAP_CALL = 0.03; // 프리플랍의 아주 싼 콜
const MORE_BETS = 0.1; // 플랍과 턴의 콜
const BET_FROM = 0.6; // 먼저 벳할 만한 승률
const RAISE_FROM = 0.7; // 상대의 벳에 레이즈할 만한 승률

// 습관의 기준. 7만 판을 돌렸을 때 가장 많이 번 "정석" 성향을 따릅니다.
const BETS = 0.3; // 플랍 뒤에 벳하는 비율
const BET_FOLDS = 0.36; // 벳에 폴드하는 비율
// 상대 한 명이 플랍부터 벳에 폴드하는 비율. 난이도마다 [둘이서 칠 때, 여럿이서 칠 때]
const FOLDS = {
  쉬움: [0.3, 0.5],
  보통: [0.4, 0.3],
  어려움: [0.45, 0.3],
  프로: [0.6, 0.5],
};
const MIN_HANDS = 30; // 이보다 적게 쳤으면 습관을 평가하지 않습니다.
const SAMPLES = 2000;

export const NOTE =
  "프리플랍은 프로 기록과 비교하고, 플랍부터는 상대의 행동으로 패를 짐작해 승률을 구합니다. " +
  "참고 기준이며, 유일한 정답은 아닙니다.";
const PLACES = { 0: "버튼", SB: "스몰블라인드", BB: "빅블라인드" };

export const commas = (number) => String(number).replace(/\B(?=(\d{3})+$)/g, ",");
export const signed = (number) => (number < 0 ? "-" : "+") + commas(Math.abs(number));
const wholePercent = (value) => `${round(value * 100)}%`;
const percent = (value) => (value > 0 ? wholePercent(Math.max(value, 0.01)) : "0%");

// ---- 끝난 판에서 복기에 필요한 것만 남기기. (history.py) ----

const names = (cards) => cards.map((card) => card.name);

export function handRecord(hand, me, number, level) {
  const player = hand.players[me];
  return {
    level,
    number,
    cards: names(player.cards),
    board: names(hand.board),
    profit: player.chips - hand.startChips[me],
    decisions: othersBefore(hand, me).map(([{ view, action, raiseTo }, others]) => ({
      ...view,
      cards: names(view.cards),
      board: names(view.board),
      action,
      raiseTo,
      others,
    })),
  };
}

/** 내 결정마다, 그때 남아 있던 상대들이 그 판에서 한 행동을 붙여 돌려줍니다.
 *
 * 행동은 [바닥 카드 수, 행동, 그 전에 나온 벳과 레이즈 횟수]입니다. 복기할 때 상대의
 * 패를 짐작하는 데 씁니다.
 */
function othersBefore(hand, me) {
  const done = new Map(hand.order.filter((seat) => seat !== me).map((seat) => [seat, []]));
  const found = [];
  for (const decision of hand.decisions) {
    const { seat, view, action } = decision;
    if (seat === me) found.push([decision, [...done.values()].map((actions) => [...actions])]);
    else if (action === "fold") done.delete(seat);
    else done.get(seat).push([view.board.length, action, view.raises]);
  }
  return found;
}

/** 저장된 결정에서 그때 보이던 정보를 되살립니다. */
const toView = (decision) => ({
  ...decision,
  cards: decision.cards.map(toCard),
  board: decision.board.map(toCard),
});

// ---- 결정 하나 평가하기 ----

/** 한 판에서 내가 한 결정을 차례로 평가합니다. */
export function reviewHand(record, estimate = estimateWinRate) {
  return record.decisions.map((decision) => review(record, decision, estimate));
}

function review(record, decision, estimate) {
  const view = toView(decision);
  const folds = FOLDS[record.level][view.seats > 2 ? 1 : 0];
  const { action, raiseTo } = decision;
  let { numbers, level, comment } = view.board.length
    ? judgeAfterFlop(view, decision, estimate, folds)
    : judgeBeforeFlop(view, decision, estimate);

  let added = 0; // 이 행동으로 낸 칩
  if (action === "call") {
    added = view.toCall;
  } else if (action === "raise") {
    added = raiseTo - view.bet;
    const size = (added - view.toCall) / (view.pot + view.toCall);
    if (level === GOOD && size > 2.5) {
      level = UNSURE;
      comment =
        `들어갈 만한 패지만 팟의 ${round(size)}배를 얹었습니다. ` +
        "너무 크면 약한 패는 다 폴드하고 센 패만 남습니다.";
    }
  }

  const bet = view.toCall ? `콜 ${commas(view.toCall)}` : "낼 칩 없음";
  let situation = `팟 ${commas(view.pot)}, ${bet}, 상대 ${view.opponents}명`;
  if (!view.board.length) situation = `${placeText(view)}, ${situation}`;
  return {
    number: record.number, // 몇 번째 판
    street: STREETS[view.board.length],
    cards: decision.cards, // 그때 보이던 카드
    board: decision.board,
    situation, // 예: 버튼, 팟 474, 콜 324, 상대 3명
    action: actionText(view, action, raiseTo, added), // 내가 한 행동
    numbers, // 판단에 쓴 숫자
    level, // GOOD, UNSURE, BAD
    comment,
    amount: added || view.pot, // 걸려 있던 칩. 중요한 결정부터 보여 줄 때 씁니다.
  };
}

const placeText = (view) =>
  PLACES[place(view.position, view.seats)] ?? `버튼 ${view.position}칸 앞`;

function actionText(view, action, raiseTo, added) {
  let text = { fold: "폴드", check: "체크" }[action];
  if (action === "raise") {
    text = `${view.bet + view.toCall === 0 ? "벳" : "레이즈"} ${commas(raiseTo)}`;
  } else if (action === "call") {
    text = `콜 ${commas(added)}`;
  }
  return text + (added === view.chips ? " (올인)" : "");
}

/** 비슷한 상황에서 프로들이 폴드, 콜(체크), 레이즈한 비율. */
function proShares(decision) {
  let view = toView(decision);
  const seat = place(view.position, view.seats);
  if (view.raises === 0 && seat !== "BB") {
    // 프로 기록에는 레이즈 없이 콜만 하고 들어온 사람이 드뭅니다. 그런 사람이 있으면
    // 이겨야 할 상대가 그만큼 많으므로, 한 명마다 한 칸 앞자리로 여깁니다.
    const callers = view.opponents - (seat === "SB" ? 1 : view.position + 2);
    if (callers > 0) {
      const spot = seat === "SB" ? callers : view.position + callers;
      view = { ...view, position: spot, seats: spot + 3 };
    }
  }
  const [fold, call, raise] = actionShares(beforeFlopKey(view, startingHandRank(view.cards)));
  // 레이즈할 수 없으면 콜이 가장 센 행동입니다.
  return view.minRaiseTo === null ? [fold, call + raise, 0] : [fold, call, raise];
}

function judgeBeforeFlop(view, decision, estimate) {
  const { action } = decision;
  const [fold, call, raise] = proShares(decision);
  const shares = [
    [fold, "폴드"],
    [call, view.toCall ? "콜" : "체크"],
    [raise, "레이즈"],
  ].sort((a, b) => b[0] - a[0] || (a[1] < b[1] ? 1 : -1));
  let numbers = `시작 패 상위 ${percent(startingHandRank(view.cards))}, 프로 기록: `;
  numbers += shares
    .filter(([share]) => share >= 0.01)
    .map(([share, name]) => `${name} ${wholePercent(share)}`)
    .join(", ");
  const result = (level, comment) => ({ numbers, level, comment });

  if (action === "fold") {
    if (fold >= OFTEN) return result(GOOD, "프로들도 이 상황에서 자주 버리는 패입니다.");
    if (fold >= RARELY) return result(UNSURE, "프로들은 들어갈 때가 더 많은 패입니다.");
    return result(BAD, "프로들은 거의 버리지 않는 패입니다. 폴드하기에는 아깝습니다.");
  }

  if (action === "check") {
    if (call >= OFTEN) return result(GOOD, "공짜로 플랍을 봤습니다.");
    return result(UNSURE, "좋은 패이니 레이즈로 팟을 키워 볼 만했습니다.");
  }

  if (action === "raise") {
    if (raise >= OFTEN) return result(GOOD, "프로들도 이 상황에서 자주 레이즈하는 패입니다.");
    if (raise >= RARELY) return result(UNSURE, "프로들은 가끔만 레이즈하는 패입니다.");
    if (call >= OFTEN) {
      const advice = view.toCall ? "콜이 무난합니다." : "체크가 무난합니다.";
      return result(UNSURE, `레이즈하기에는 살짝 모자란 패입니다. ${advice}`);
    }
    return result(BAD, "레이즈하기에는 약한 패입니다. 폴드가 무난합니다.");
  }

  if (call >= OFTEN) return result(GOOD, "프로들도 이 상황에서 자주 콜하는 패입니다.");
  if (raise >= OFTEN) {
    return result(UNSURE, "들어갈 패는 맞습니다. 콜보다 레이즈가 보통 더 낫습니다.");
  }
  if (potOdds(view) < 0.15) {
    const win = estimate(view, decision);
    const need = neededWinRate(view);
    if (win >= need) {
      numbers += `, 승률 ${percent(win)}, 콜 기준 ${percent(need)}`;
      return result(GOOD, "패는 약하지만 팟에 비해 아주 싸서 볼 만합니다.");
    }
  }
  if (call + raise >= RARELY) return result(UNSURE, "프로들은 폴드할 때가 더 많은 패입니다.");
  return result(BAD, "약한 패로 따라갔습니다. 이런 콜이 쌓이면 칩이 새어 나갑니다.");
}

function judgeAfterFlop(view, decision, estimate, folds) {
  const { action, raiseTo } = decision;
  const win = estimate(view, decision);
  const odds = potOdds(view);
  const need = neededWinRate(view);
  const strong = view.toCall > 0 ? RAISE_FROM : BET_FROM;
  let numbers = `내 승률 ${percent(win)}`;
  if (view.toCall > 0) numbers += `, 팟 오즈 ${percent(odds)}, 콜 기준 ${percent(need)}`;
  else numbers += `, 벳 기준 ${percent(strong)}`;
  const result = (level, comment) => ({ numbers, level, comment });

  if (action === "check") {
    if (win >= strong) return result(UNSURE, "강한 패입니다. 벳해서 팟을 키울 기회였습니다.");
    return result(GOOD, "벳하기에는 모자란 패라 체크가 무난합니다.");
  }

  if (action === "fold") {
    if (win >= need + 0.1) return result(BAD, "콜할 만한 승률이었는데 폴드했습니다.");
    if (win >= need) return result(UNSURE, "콜 기준을 조금 넘은 폴드입니다. 콜도 괜찮았습니다.");
    return result(GOOD, "승률이 모자랄 때 잘 물러났습니다.");
  }

  if (action === "call") {
    if (win >= strong && view.minRaiseTo !== null) {
      return result(UNSURE, "콜도 좋지만, 레이즈로 더 받아 낼 만큼 강한 패입니다.");
    }
    if (win >= need) return result(GOOD, "콜 금액에 비해 승률이 충분합니다.");
    if (win >= odds) {
      return result(
        UNSURE,
        "팟 오즈는 넘지만 여유가 없습니다. 뒤에 벳이 더 나오면 손해 보기 쉽습니다.",
      );
    }
    return result(BAD, "승률이 팟 오즈보다 낮습니다. 폴드가 이득입니다.");
  }

  if (win >= strong) return result(GOOD, "강한 패로 팟을 잘 키웠습니다.");
  if (view.toCall > 0) {
    if (win >= need) return result(UNSURE, "콜은 충분하지만 레이즈하기에는 살짝 모자랍니다.");
    return result(BAD, "상대가 벳했는데 약한 패로 레이즈했습니다. 폴드가 무난합니다.");
  }
  if (win >= 1 / (view.opponents + 1)) {
    return result(
      UNSURE,
      "중간쯤 되는 패로 한 벳입니다. 약한 패는 폴드하고 센 패만 콜할 수 있습니다.",
    );
  }
  // 벳에 상대가 폴드하는 비율이 이보다 높아야 블러프가 이득입니다.
  const size = raiseTo - view.bet;
  return result(
    view.opponents > 1 ? BAD : UNSURE,
    `약한 패로 한 벳입니다. 상대가 ${percent(size / (view.pot + size))} 넘게` +
      ` 모두 폴드해야 이득인데, 이 AI들은 한 명이 ${percent(folds)}쯤 폴드합니다.`,
  );
}

/** 콜이 이득이 되는 승률. */
function neededWinRate(view) {
  // 리버이거나 누군가 올인해서 더 걸 일이 없으면 팟 오즈만 넘으면 됩니다.
  if (view.board.length === 5 || view.minRaiseTo === null) return potOdds(view);
  return potOdds(view) + (view.board.length ? MORE_BETS : CHEAP_CALL);
}

function estimateWinRate(view, decision) {
  const opponents = (decision.others ?? guessOthers(view)).map((actions) =>
    likelyHands(view.cards, view.board, actions, view.seats),
  );
  return winRateAgainst(view.cards, view.board, opponents, SAMPLES, new Rng());
}

/** 상대의 행동을 적지 않던 예전 기록에서, 알 수 있는 만큼만 되살립니다. */
function guessOthers(view) {
  const shown = view.board.length;
  const others = Array.from({ length: view.opponents }, () => (shown ? [[0, "call", 1]] : []));
  if (view.raises > 0) others[0].push([shown, "raise", view.raises - 1]);
  return others;
}

// ---- 습관 ----

/** 내 습관과 비교할 기준.
 *
 * 프리플랍은 내가 받은 패와 자리에서 프로라면 어땠을지와 비교합니다. 그래서 좋은 패가
 * 적게 온 날에는 기준도 함께 낮아집니다. mine은 해당하는 상황이 없었으면 null입니다.
 */
export function habits(records) {
  const played = [];
  const raised = [];
  const proPlayed = [];
  const proRaised = [];
  const after = [];
  for (const { decisions } of records) {
    const before = decisions.filter((decision) => !decision.board.length);
    played.push(before.some(({ action }) => action === "call" || action === "raise"));
    raised.push(before.some(({ action }) => action === "raise"));

    const shares = before.map(proShares);
    if (before.length) {
      // 첫 결정에서 폴드도 체크도 하지 않아야 참여한 것입니다.
      const [, call, raise] = shares[0];
      proPlayed.push(raise + (before[0].toCall ? call : 0));
    } else {
      proPlayed.push(0);
    }
    proRaised.push(1 - shares.reduce((none, [, , raise]) => none * (1 - raise), 1));
    after.push(...decisions.filter((decision) => decision.board.length));
  }
  const facingBet = after.filter((decision) => decision.toCall > 0);

  return [
    { name: "참여", mine: share(played), standard: share(proPlayed), source: "프로" },
    { name: "프리플랍 레이즈", mine: share(raised), standard: share(proRaised), source: "프로" },
    {
      name: "플랍 후 벳",
      mine: share(after.map(({ action }) => action === "raise")),
      standard: BETS,
      source: "정석",
    },
    {
      name: "벳에 폴드",
      mine: share(facingBet.map(({ action }) => action === "fold")),
      standard: BET_FOLDS,
      source: "정석",
    },
  ];
}

function share(values) {
  if (!values.length) return null;
  return values.reduce((sum, value) => sum + Number(value), 0) / values.length;
}

export const habitLines = (records) =>
  habits(records).map(({ name, mine, standard, source }) => {
    const shown = mine === null ? "아직 없음" : wholePercent(mine);
    return `${name}: ${shown} (${source} ${wholePercent(standard)})`;
  });

/** 습관에서 고칠 만한 점. */
export function advice(records) {
  if (records.length < MIN_HANDS) {
    return [
      `아직 ${records.length}판이라 습관은 참고만 하세요. ${MIN_HANDS}판부터 조언합니다.`,
    ];
  }
  const found = habits(records);
  const [play, preflopRaise, bet, fold] = found.map((habit) => habit.mine);
  const proPlay = found[0].standard;
  const tips = [];
  if (play > proPlay + 0.1) {
    tips.push("프로보다 많은 판에 참여합니다. 약한 시작 패를 더 버려 보세요.");
  } else if (play < proPlay - 0.1) {
    tips.push("프로보다 적게 참여합니다. 버튼에 가까울수록 더 넓게 들어가 보세요.");
  }
  if (play > 0 && preflopRaise < play * 0.35) {
    tips.push("들어갈 때 콜이 많습니다. 좋은 패라면 먼저 레이즈해 보세요.");
  }
  if (bet !== null && bet < 0.15) {
    tips.push("플랍 뒤에 벳이 적습니다. 강한 패일 때 팟을 더 키워 보세요.");
  }
  if (fold !== null && fold > 0.55) {
    tips.push("벳에 자주 물러납니다. 팟 오즈와 승률을 비교해 보세요.");
  } else if (fold !== null && fold < 0.2) {
    tips.push("벳을 거의 다 받아 줍니다. 승률이 모자랄 때는 폴드해 보세요.");
  }
  return tips.length ? tips : ["습관은 기준에 가깝습니다. 아쉬운 결정들을 살펴보세요."];
}

/** 아쉬운 결정만, 걸린 칩이 큰 것부터. */
export const worstFirst = (items) =>
  items.filter((item) => item.level === BAD).sort((a, b) => b.amount - a.amount);
