/** 웹 버전 확인. test_web.py가 만든 문제를 풀어 답과 다른 점을 돌려보냅니다. */

import { Deck, toCard } from "./docs/js/cards.js";
import { startingHandRank, winRate } from "./docs/js/equity.js";
import { Hand, Player } from "./docs/js/game.js";
import { GtoAI, loadTable } from "./docs/js/gto_ai.js";
import { decode, handName, scoreHand } from "./docs/js/hands.js";
import { makeLayout } from "./docs/js/layout.js";
import * as levels from "./docs/js/levels.js";
import { loadStats, PRO } from "./docs/js/pro_ai.js";
import { likelyHands, winRateAgainst } from "./docs/js/ranges.js";
import * as review from "./docs/js/review.js";
import { Rng } from "./docs/js/rng.js";
import { PERSONALITIES } from "./docs/js/smart_ai.js";

const results = {};
const text = JSON.stringify;

/** check(문제)가 돌려준 [내 답, 정답]이 다르면 적어 둡니다. */
function compare(name, cases, check) {
  results[name] = [];
  for (const [index, item] of cases.entries()) {
    let wrong = null;
    try {
      const [mine, answer] = check(item, index);
      if (text(mine) !== text(answer)) wrong = `${text(mine)} != ${text(answer)}`;
    } catch (error) {
      wrong = String(error.stack);
    }
    if (wrong && results[name].length < 3) results[name].push(`${index}: ${wrong.slice(0, 1500)}`);
  }
}

const camel = (name) => name.replace(/_(\w)/g, (_, letter) => letter.toUpperCase());

/** 이름을 웹 버전 방식으로 바꾸고 순서를 맞춥니다. */
const renamed = (item) => Object.fromEntries(Object.entries(item).map(([k, v]) => [camel(k), v]));
const sorted = (item) => Object.entries(item).sort(([a], [b]) => (a < b ? -1 : 1));
const names = (cards) => cards.map((card) => card.name);
const toView = (item) => ({
  ...renamed(item),
  cards: item.cards.map(toCard),
  board: item.board.map(toCard),
});

const knownWin = ({ cards, board }) =>
  ([...cards, ...board].reduce((sum, card, index) => sum + card.rank * (index + 3), 0) % 101) / 100;

function givenNumbers(numbers) {
  let index = 0;
  return new Rng(() => numbers[index++]);
}

// 테이블을 그릴 자리의 크기. 휴대폰(세로, 짧은 것, 가로), 태블릿, 컴퓨터
const SCREENS = [
  ...[[390, 476], [390, 650], [360, 430], [375, 360], [320, 380], [480, 330], [560, 300]],
  ...[[768, 812], [970, 650], [930, 640], [1600, 940]],
];

/** 가려지면 안 되는 것들. { name, group, x, y, width, height }이고 x, y는 왼쪽 위입니다. */
function placedThings(layout) {
  const { look, seats, bets, board, toys } = layout;
  const things = [];
  const add = (group, name, x, y, width, height) => things.push({ group, name, x, y, width, height });
  const { width, height, gap } = look.boardCard;
  add("바닥", "카드", board.x - width * 2.5 - gap * 2, board.y, width * 5 + gap * 4, height);
  for (const [seat, { x, y }] of seats.entries()) {
    const group = `${seat}번`;
    const plate = seat ? look.plate : look.myPlate;
    add(group, "이름표", x - plate.width / 2, y - plate.height / 2, plate.width, plate.height);
    const card = seat ? look.shownCard : look.myCard;
    const middle = x + (card.shift ?? 0);
    const cards = card.width * 2 + card.gap;
    add(group, "카드", middle - cards / 2, y - card.lift - card.height, cards, card.height);
    const { size, drop } = look.label;
    if (seat) add(group, "행동", x - size * 3, y + drop - size / 2, size * 6, size);
    // 내 금액은 칩 오른쪽에, 상대의 금액은 칩 아래에 씁니다.
    const { bet } = look;
    const [left, top] = seat ? [-bet.size * 2, bet.drop] : [14, -bet.height - 1];
    add(`${group} 벳`, "금액", bets[seat].x + left, bets[seat].y + top, bet.size * 4, bet.height);
  }
  const { cat, coffee } = toys;
  add("고양이", "", cat.x + 10 * cat.scale, cat.y, 75 * cat.scale, 104 * cat.scale);
  add("커피", "", coffee.x + 12 * coffee.scale, coffee.y, 56 * coffee.scale, 92 * coffee.scale);
  return things;
}

/** 서로 겹치거나 화면 밖으로 나간 것들. */
function crowded([width, height], count) {
  const layout = makeLayout(width, height, count);
  const things = placedThings(layout);
  const found = [];
  for (const [index, a] of things.entries()) {
    const right = Math.max(layout.width, (width - layout.left) / layout.scale);
    if (a.x < -1 || a.y < -1 || a.x + a.width > right + 1 || a.y + a.height > layout.height + 1) {
      found.push(`${a.group} ${a.name} 밖으로`);
    }
    for (const b of things.slice(index + 1)) {
      const across = Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x);
      const down = Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y);
      if (a.group !== b.group && across > 2 && down > 2) {
        found.push(`${a.group} ${a.name} / ${b.group} ${b.name} ${across.toFixed()}x${down.toFixed()}`);
      }
    }
  }
  return found;
}

async function run() {
  const cases = await (await fetch("/cases")).json();
  await Promise.all([loadTable(), loadStats()]);

  compare("족보", cases.scores, ([cards, category, ranks, name]) => {
    const score = scoreHand(cards.map(toCard));
    const mine = decode(score);
    const used = Math.min(ranks.length, mine.ranks.filter(Boolean).length);
    return [
      [mine.category, mine.ranks.slice(0, used), handName(score)],
      [category, ranks.slice(0, used), name],
    ];
  });

  compare("이기고 지기", cases.scores.slice(1), ([cards, category, ranks], index) => {
    const [before, beforeCategory, beforeRanks] = cases.scores[index];
    const mine = Math.sign(scoreHand(cards.map(toCard)) - scoreHand(before.map(toCard)));
    const pairs = [[category, beforeCategory], ...ranks.map((rank, i) => [rank, beforeRanks[i]])];
    const [a, b] = pairs.find(([a, b]) => a !== b) ?? [0, 0];
    return [mine, Math.sign(a - b)];
  });

  compare("시작 패 순위", cases.ranks, ([cards, rank]) => [startingHandRank(cards.map(toCard)), rank]);

  compare("진행", cases.hands, ({ chips, button, unit, deck, actions, views, frames }) => {
    const players = chips.map((amount, seat) => new Player(`컴퓨터${seat}`, amount));
    const hand = new Hand(players, button, 50, 100, new Deck(deck.map(toCard)), unit);
    const mine = [];
    for (const action of actions) {
      const view = hand.view();
      mine.push(sorted({ ...view, cards: names(view.cards), board: names(view.board) }));
      hand.act(...action);
    }
    const shown = hand.frames.map((frame) => sorted({ ...frame, board: names(frame.board) }));
    return [
      [hand.turn, mine, shown],
      [null, views.map((view) => sorted(renamed(view))), frames.map(sorted)],
    ];
  });

  compare("AI의 판단", cases.decisions, ([view, name, numbers, answer]) => {
    const personality = [PRO, ...PERSONALITIES].find((choice) => choice.name === name);
    const ai = levels.makeAI(personality, givenNumbers(numbers));
    ai.winRate = knownWin;
    return [ai.decide(toView(view)), answer];
  });

  compare("GTO의 판단", cases.gto, ([view, number, answer]) => [
    new GtoAI(givenNumbers([number])).decide(toView(view)),
    answer,
  ]);

  compare("상대의 행동", cases.hands, ({ chips, button, unit, deck, actions, others }) => {
    const players = chips.map((amount, seat) => new Player(`컴퓨터${seat}`, amount));
    const hand = new Hand(players, button, 50, 100, new Deck(deck.map(toCard)), unit);
    for (const action of actions) hand.act(...action);
    return [review.handRecord(hand, 0, 1, "보통").decisions.map((made) => made.others), others];
  });

  compare("상대의 패", cases.ranges, ({ cards, board, others, seats, gto, weights, win }) => {
    const mine = [cards.map(toCard), board.map(toCard)];
    const opponents = others.map((actions) => likelyHands(...mine, actions, seats, gto));
    const rate = winRateAgainst(...mine, opponents, 8000, new Rng());
    const near = Math.abs(rate - win) < 0.03 ? win : rate;
    return [[opponents.map((opponent) => opponent.weights), near], [weights, win]];
  });

  const { records, items, habits } = cases.reviews;
  const mine = records.map((record) => ({ ...record, decisions: record.decisions.map(renamed) }));
  compare("복기", mine, (record, index) => {
    const found = review.reviewHand(record, knownWin);
    return [
      found.map((i) => [
        ...[i.number, i.street, "", i.situation, i.action, i.numbers, i.level, i.comment, i.amount],
      ]),
      items[index],
    ];
  });
  compare("습관", habits, ({ start, lines, advice }) => {
    const part = mine.slice(start, start + 40);
    return [
      [review.habitLines(part), review.advice(part)],
      [lines, advice],
    ];
  });

  compare("승률", cases.odds, ([cards, board, opponents, answer]) => {
    const rate = winRate(cards.map(toCard), board.map(toCard), opponents, 8000, new Rng());
    return Math.abs(rate - answer) < 0.03 ? [0, 0] : [rate, answer];
  });

  const tables = SCREENS.flatMap((size) => Array.from({ length: 9 }, (_, i) => [size, i + 2]));
  compare("자리", tables, ([size, count]) => {
    const found = crowded(size, count);
    return [found.length ? [size, count, found] : [], []];
  });

  compare("난이도", Object.entries(cases.levels), ([level, answer]) => [levels.LEVELS[level], answer]);
  compare("설정", [cases.settings], (answer) => [
    [
      levels.ME,
      levels.START_CHIPS,
      levels.SMALL_BLIND,
      levels.BIG_BLIND,
      levels.BET_UNIT,
      levels.FIRST_LEVEL,
      levels.MIN_PLAYERS,
      levels.MAX_PLAYERS,
    ],
    answer,
  ]);
}

try {
  await run();
} catch (error) {
  results["실행"] = [String(error.stack)];
}
await fetch("/", { method: "POST", body: text(results) });
