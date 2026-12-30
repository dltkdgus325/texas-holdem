/** 글자로 된 화면 만들기: 기록, 복기, 족보. */

import { SUITS, toCard } from "./cards.js";
import * as review from "./review.js";

/** 태그 하나를 만듭니다. inside에는 글자나 다른 태그를 차례로 넣습니다. */
export function tag(name, className, ...inside) {
  const element = document.createElement(name);
  if (className) element.className = className;
  element.append(...inside);
  return element;
}

const isWarm = (suit) => suit === "♥" || suit === "♦";

/** 무늬에 색을 입힙니다. 뒤에 붙인 글자는 그림 문자로 바뀌지 않게 하는 표시입니다. */
const suitTag = (suit) => tag("span", isWarm(suit) ? "suit warm" : "suit", `${suit}\uFE0E`);

function colored(text) {
  const parts = text.split(new RegExp(`([${SUITS.join("")}])`));
  return parts.map((part) => (SUITS.includes(part) ? suitTag(part) : part));
}

function cardTag(name, extra = false) {
  const { suit } = toCard(name);
  const className = `card${isWarm(suit) ? " warm" : ""}${extra ? " extra" : ""}`;
  return tag("span", className, name.slice(0, -1), suitTag(suit));
}

const cardTags = (names) => names.map((name) => cardTag(name));

// ---- 기록 ----

/** 기록에 나오는 큰 숫자에 쉼표를 넣습니다. */
const readable = (line) => line.replace(/\d{4,}/g, (number) => review.commas(Number(number)));

export function logLine(line) {
  let className = "";
  if (line.startsWith("=")) className = "head";
  else if (line.startsWith("---") || line.startsWith("나:")) className = "mine";
  return tag("p", className, ...colored(readable(line)));
}

// ---- 복기 ----

const BADGES = { [review.GOOD]: "good", [review.UNSURE]: "unsure", [review.BAD]: "" };

/** title은 어느 결정인지 알려 주는 제목입니다. */
function itemTag(item, title) {
  const cards = tag("div", "cards", "내 카드 ", ...cardTags(item.cards));
  if (item.board.length) cards.append(" 바닥 ", ...cardTags(item.board));
  return tag(
    "article",
    "item",
    tag(
      "div",
      "top",
      tag("span", `badge ${BADGES[item.level]}`, item.level),
      title,
    ),
    cards,
    tag("p", "", item.comment),
    tag("p", "quiet", item.situation),
    tag("p", "quiet", item.numbers),
  );
}

/** 한 판의 복기. */
export function handReview(record, items) {
  const about = tag("div", "about");
  const cards = tag("p", "", "내 카드 ", ...cardTags(record.cards));
  if (record.board.length) cards.append(" 바닥 ", ...cardTags(record.board));
  about.append(
    cards,
    tag("p", "", `결과 ${review.signed(record.profit)}`),
    tag("p", "quiet", review.NOTE),
  );
  return [about, ...items.map((item) => itemTag(item, `${item.street} · ${item.action}`))];
}

/** 게임 전체의 습관과 아쉬운 결정. */
export function gameReview(records, items) {
  const worst = review.worstFirst(items);
  const list = tag("ul", "");
  for (const line of review.habitLines(records)) list.append(tag("li", "", line));
  const advice = review.advice(records).map((line) => tag("p", "", line));
  return [
    tag("h3", "", "습관"),
    list,
    ...advice,
    tag("h3", "", `아쉬운 결정 ${worst.length}개`),
    tag("p", "quiet", `걸린 칩이 큰 것부터 보여 줍니다. ${review.NOTE}`),
    ...worst.map((item) =>
      itemTag(item, `${item.number}번째 판 · ${item.street} · ${item.action}`),
    ),
  ];
}

// ---- 족보 ----

// 이름, 설명, 예, 그중 족보에 쓰이는 카드 수
const HANDS = [
  ["로열 플러시", "같은 무늬 10-J-Q-K-A", "10♠ J♠ Q♠ K♠ A♠", 5],
  ["스트레이트 플러시", "같은 무늬로 이어진 다섯 장", "5♥ 6♥ 7♥ 8♥ 9♥", 5],
  ["포카드", "같은 숫자 네 장", "9♠ 9♥ 9♦ 9♣ K♦", 4],
  ["풀하우스", "같은 숫자 세 장과 두 장", "Q♠ Q♥ Q♦ 4♣ 4♦", 5],
  ["플러시", "같은 무늬 다섯 장", "2♦ 6♦ 9♦ J♦ A♦", 5],
  ["스트레이트", "이어진 다섯 장", "4♣ 5♦ 6♠ 7♥ 8♣", 5],
  ["트리플", "같은 숫자 세 장", "7♠ 7♥ 7♣ 2♦ K♠", 3],
  ["투페어", "같은 숫자 두 장이 두 쌍", "J♠ J♦ 5♥ 5♣ A♠", 4],
  ["원페어", "같은 숫자 두 장", "10♥ 10♣ 3♠ 8♦ K♣", 2],
  ["하이카드", "아무것도 없으면 큰 숫자로", "A♣ J♦ 8♠ 6♥ 3♣", 1],
];

export function helpPage() {
  const page = document.querySelector("#help-text").content.cloneNode(true);
  const table = page.querySelector(".hands");
  for (const [name, note, cards, used] of HANDS) {
    const example = cards.split(" ").map((card, index) => cardTag(card, index >= used));
    table.append(
      tag("tr", "", tag("td", "", tag("b", "", name), tag("small", "", note)), tag("td", "", ...example)),
    );
  }
  return [page];
}
