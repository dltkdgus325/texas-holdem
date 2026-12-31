/** 내 행동 복기. (review.py)
 *
 * 평가는 그때 내가 볼 수 있던 정보만으로 합니다. 이겼는지 졌는지는 보지 않습니다.
 * 좋은 결정도 질 수 있고, 나쁜 결정도 이길 수 있기 때문입니다.
 */

import { toCard } from "./cards.js";
import { potOdds, startingHandRank } from "./equity.js";
import { STREETS } from "./game.js";
import { strategy } from "./gto_ai.js";
import { place, round } from "./pro_ai.js";
import { likelyHands, winRateAgainst } from "./ranges.js";
import { Rng } from "./rng.js";

export const GOOD = "좋음";
export const UNSURE = "애매";
export const BAD = "아쉬움";

// 같은 상황에서 GTO(균형 전략)가 고르는 비율과 비교합니다. 이만큼 자주 하면 좋은 행동,
// 이보다 드물면 아쉬운 행동으로 봅니다.
const OFTEN = 0.35;
const RARELY = 0.1;
const MIN_HANDS = 30; // 이보다 적게 쳤으면 습관을 평가하지 않습니다.
const SAMPLES = 2000;

export const NOTE =
  "같은 상황에서 GTO(균형 전략)가 고르는 비율과 비교합니다. 비슷한 상황을 묶어 계산한 " +
  "근사이고, 승률은 상대의 행동으로 패를 짐작해 구합니다.";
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

/** 저장된 결정에서 그때 보이던 정보를 되살립니다. 예전 기록에 없는 것은 짐작합니다. */
function toView(decision) {
  const view = {
    ...decision,
    cards: decision.cards.map(toCard),
    board: decision.board.map(toCard),
    unit: decision.unit ?? 1,
  };
  if (view.raises > 0) view.raiser ??= view.position + 1;
  if ((view.atRisk ?? null) === null) {
    view.atRisk = view.chips;
    view.lead = view.board.length && view.raises === 0 ? view.raiser : null;
  }
  if (view.opened === undefined) {
    // 다른 사람이 프리플랍에서 한 행동을 보면 그때까지 나온 레이즈 횟수를 압니다.
    const before = (decision.others ?? []).flat().filter(([shown]) => shown === 0);
    const counts = before.map(([, action, raises]) => raises + (action === "raise"));
    view.opened = Math.max(0, ...counts);
    view.opener = view.opened ? view.raiser : null;
  }
  return view;
}

// ---- 결정 하나 평가하기 ----

/** 한 판에서 내가 한 결정을 차례로 평가합니다. */
export function reviewHand(record, estimate = estimateWinRate) {
  const gto = record.level === "GTO"; // 상대들이 GTO AI인지
  const win = (view, decision) => estimate(view, decision, gto);
  return record.decisions.map((decision) => review(record, decision, win));
}

function review(record, decision, estimate) {
  const view = toView(decision);
  const { action, raiseTo } = decision;
  const { numbers, level, comment } = judge(view, decision, estimate);
  // 이 행동으로 낸 칩
  const added = { call: view.toCall, raise: raiseTo - view.bet }[action] ?? 0;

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

/** 이 상황에서 GTO가 폴드, 콜(체크), 레이즈(벳)하는 비율. */
function gtoShares(view) {
  const sum = (...names) =>
    strategy(view).reduce((all, [[action], share]) => all + (names.includes(action) ? share : 0), 0);
  return [sum("fold"), sum("call", "check"), sum("raise")];
}

/** 판단에 쓴 숫자, 평가, 이유를 돌려줍니다. */
function judge(view, decision, estimate) {
  const { action, raiseTo } = decision;
  const names = words(view);
  const shares = gtoShares(view);
  const mine = { fold: 0, raise: 2 }[action] ?? 1;
  const best = shares.indexOf(Math.max(...shares));

  let numbers = `GTO: ${strategyText(view).join(", ")}`;
  let win = null;
  if (view.board.length) {
    win = estimate(view, decision);
    numbers += ` / 내 승률 ${percent(win)}`;
    if (view.toCall > 0) numbers += `, 팟 오즈 ${percent(potOdds(view))}`;
  } else {
    numbers += ` / 시작 패 상위 ${percent(startingHandRank(view.cards))}`;
  }

  const share = shares[mine];
  let level;
  let comment;
  if (share >= OFTEN) {
    const often = share >= 0.9 ? "거의 항상" : "자주";
    const most = biggestRaise(view);
    if (action === "raise" && raiseTo > 2 * most) {
      comment =
        `${names[mine]}할 만한 패지만 GTO는 커도 ${commas(most)}쯤 겁니다. ` +
        "너무 크면 약한 패는 다 폴드하고 센 패만 남습니다.";
      return { numbers, level: UNSURE, comment };
    }
    comment = `GTO도 이 상황에서 ${often} ${names[mine]}하는 패입니다.`;
    level = GOOD;
  } else if (share >= RARELY) {
    comment = `GTO도 가끔 ${names[mine]}하지만, ${names[best]}할 때가 더 많은 패입니다.`;
    level = UNSURE;
  } else {
    comment = `GTO는 거의 ${names[mine]}하지 않는 패입니다. 보통 ${names[best]}합니다.`;
    level = BAD;
  }
  return { numbers, level, comment: `${comment} ${reason(view, action, best, level, win)}`.trim() };
}

/** 이 상황에서 폴드, 콜, 레이즈를 부르는 이름. */
const words = (view) => [
  "폴드",
  view.toCall ? "콜" : "체크",
  view.bet + view.toCall === 0 ? "벳" : "레이즈",
];

/** GTO의 행동과 비율을 자주 하는 것부터. 예: 벳 600(62%), 체크(38%) */
function strategyText(view) {
  const [fold, stay, raise] = words(view);
  // 팟이 작으면 작은 벳과 큰 벳의 금액이 같을 수 있어 이름이 같으면 더합니다.
  const found = new Map();
  for (const [[action, amount], share] of strategy(view)) {
    let name = { fold, call: stay, check: stay }[action];
    if (action === "raise") {
      name = amount >= view.bet + view.atRisk ? "올인" : `${raise} ${commas(amount)}`;
    }
    found.set(name, (found.get(name) ?? 0) + share);
  }
  return [...found]
    .filter(([, share]) => share >= 0.01)
    .sort((a, b) => b[1] - a[1])
    .map(([name, share]) => `${name}(${wholePercent(share)})`);
}

/** GTO가 이 상황에서 쓰는 가장 큰 금액. */
const biggestRaise = (view) =>
  Math.max(0, ...strategy(view).map(([[action, amount], share]) => (action === "raise" && share ? amount : 0)));

/** 숫자로 알 수 있는 이유 한마디. best는 GTO가 가장 자주 하는 행동(0 폴드, 1 콜, 2 레이즈). */
function reason(view, action, best, level, win) {
  if (win === null) {
    // 프리플랍은 승률보다 자리와 패의 순위가 중요합니다.
    return action === "call" && best === 2 && level !== GOOD
      ? "들어갈 패라면 콜보다 먼저 레이즈하는 쪽이 낫습니다."
      : "";
  }
  if (action === "raise") {
    if (level === GOOD && win < 0.4) {
      return "약한 패로 하는 벳(블러프)도 섞어야 센 패로 벳할 때 콜을 받습니다.";
    }
    if (level !== GOOD && win >= 0.4) return "약한 패는 폴드하고 센 패만 콜하기 쉽습니다.";
    return "";
  }
  if (level === GOOD) return "";
  if (best === 2) {
    return win >= 0.6 ? "팟을 키울 기회였습니다." : `블러프로 ${words(view)[2]}하기 좋은 자리였습니다.`;
  }
  if (view.toCall && best === 0 && percent(win) === percent(potOdds(view))) {
    return "승률이 팟 오즈와 비슷해 콜해도 남는 것이 없습니다.";
  }
  if (action === "fold" && win >= potOdds(view)) return "승률이 팟 오즈보다 높습니다.";
  if (action === "call" && best === 0) {
    return win < potOdds(view)
      ? "승률이 팟 오즈보다 낮습니다."
      : "팟 오즈는 넘지만, 뒤에 벳이 더 나오면 손해 보기 쉽습니다.";
  }
  return "";
}

function estimateWinRate(view, decision, gto) {
  const opponents = (decision.others ?? guessOthers(view)).map((actions) =>
    likelyHands(view.cards, view.board, actions, view.seats, gto),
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

/** 내 습관(mine)과, 내가 받은 패와 자리에서 GTO라면 어땠을지(gto).
 *
 * 같은 상황끼리 비교하므로, 좋은 패가 적게 온 날에는 기준도 함께 낮아집니다. 해당하는
 * 상황이 없었으면 null입니다.
 */
export function habits(records) {
  // [내가 했는지, GTO가 하는 비율]
  const played = [];
  const raised = [];
  const bets = [];
  const folds = [];
  for (const { decisions } of records) {
    const before = decisions.filter((decision) => !decision.board.length);
    const did = (...names) => before.some(({ action }) => names.includes(action));
    const shares = before.map((decision) => gtoShares(toView(decision)));
    let enter = 0; // 첫 결정에서 폴드도 체크도 하지 않아야 참여한 것입니다.
    if (before.length) enter = shares[0][2] + (before[0].toCall ? shares[0][1] : 0);
    played.push([did("call", "raise"), enter]);
    raised.push([did("raise"), 1 - shares.reduce((none, [, , more]) => none * (1 - more), 1)]);

    for (const decision of decisions.filter(({ board }) => board.length)) {
      const [fold, , more] = gtoShares(toView(decision));
      bets.push([decision.action === "raise", more]);
      if (decision.toCall > 0) folds.push([decision.action === "fold", fold]);
    }
  }
  const named = { 참여: played, "프리플랍 레이즈": raised, "플랍 후 벳": bets, "벳에 폴드": folds };
  return Object.entries(named).map(([name, pairs]) => ({
    name,
    mine: share(pairs.map(([mine]) => mine)),
    gto: share(pairs.map(([, gto]) => gto)),
  }));
}

function share(values) {
  if (!values.length) return null;
  return values.reduce((sum, value) => sum + Number(value), 0) / values.length;
}

export const habitLines = (records) =>
  habits(records).map(({ name, mine, gto }) =>
    mine === null ? `${name}: 아직 없음` : `${name}: ${wholePercent(mine)} (GTO ${wholePercent(gto)})`,
  );

/** 습관에서 고칠 만한 점. */
export function advice(records) {
  if (records.length < MIN_HANDS) {
    return [
      `아직 ${records.length}판이라 습관은 참고만 하세요. ${MIN_HANDS}판부터 조언합니다.`,
    ];
  }
  const [play, preflopRaise, bet, fold] = habits(records);
  const tips = [];
  if (play.mine > play.gto + 0.1) {
    tips.push("GTO보다 많은 판에 참여합니다. 약한 시작 패를 더 버려 보세요.");
  } else if (play.mine < play.gto - 0.1) {
    tips.push("GTO보다 적게 참여합니다. 버튼에 가까울수록 더 넓게 들어가 보세요.");
  }
  if (play.mine > 0 && preflopRaise.mine < preflopRaise.gto * 0.5) {
    tips.push("들어갈 때 콜이 많습니다. 좋은 패라면 먼저 레이즈해 보세요.");
  }
  if (bet.mine !== null && bet.mine < bet.gto - 0.12) {
    tips.push("플랍 뒤에 벳이 적습니다. 강한 패일 때 팟을 더 키워 보세요.");
  } else if (bet.mine !== null && bet.mine > bet.gto + 0.15) {
    tips.push("플랍 뒤에 벳이 많습니다. 어중간한 패는 체크해 보세요.");
  }
  if (fold.mine !== null && fold.mine > fold.gto + 0.15) {
    tips.push("벳에 자주 물러납니다. 팟 오즈와 승률을 비교해 보세요.");
  } else if (fold.mine !== null && fold.mine < fold.gto - 0.15) {
    tips.push("벳을 너무 많이 받아 줍니다. 승률이 모자랄 때는 폴드해 보세요.");
  }
  return tips.length ? tips : ["습관은 GTO에 가깝습니다. 아쉬운 결정들을 살펴보세요."];
}

/** 아쉬운 결정만, 걸린 칩이 큰 것부터. */
export const worstFirst = (items) =>
  items.filter((item) => item.level === BAD).sort((a, b) => b.amount - a.amount);
