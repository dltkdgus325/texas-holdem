/** 노리밋 텍사스 홀덤 진행. (game.py, pots.py)
 *
 * 화면과 AI는 여기에 없습니다. 바깥에서는 이렇게만 쓰면 됩니다.
 *
 *     const hand = table.newHand(deck);
 *     while (hand.turn !== null) {   // 누군가 행동할 차례인 동안
 *       const view = hand.view();    // 차례인 사람이 볼 수 있는 정보
 *       hand.act("call");            // fold, check, call, raise 중 하나
 *     }
 */

import { handName, scoreHand } from "./hands.js";

export const STREETS = { 0: "프리플랍", 3: "플랍", 4: "턴", 5: "리버" }; // 바닥 카드 수로 구분

export class Player {
  constructor(name, chips) {
    this.name = name;
    this.chips = chips;
    this.reset([]);
  }

  reset(cards) {
    this.cards = cards;
    this.folded = cards.length === 0; // 카드를 못 받았으면(칩이 없으면) 쉬는 사람
    this.bet = 0; // 이번 베팅 라운드에 낸 칩
    this.total = 0; // 이번 판 전체에 낸 칩
    this.actedAt = null; // 마지막으로 행동했을 때의 베팅 금액
  }

  /** 폴드도 올인도 하지 않아 아직 행동할 수 있는지. */
  get canAct() {
    return !this.folded && this.chips > 0;
  }

  pay(amount) {
    const paid = Math.min(amount, this.chips);
    this.chips -= paid;
    this.bet += paid;
    this.total += paid;
  }
}

/** 낸 칩을 높이별로 잘라 메인팟부터 차례로 나눕니다.
 *
 *     A 100(올인), B 300(올인), C 300을 냈다면
 *     0~100 높이   ->  100 x 3 = 300   A, B, C가 겨루는 메인팟
 *     100~300 높이 ->  200 x 2 = 400   B, C만 겨루는 사이드팟
 *
 * totals는 자리마다 낸 칩, live는 폴드하지 않은 자리입니다.
 */
export function splitPots(totals, live) {
  const levels = [...new Set(live.map((seat) => totals[seat]))].sort((a, b) => a - b);
  let floor = 0;
  return levels.map((level) => {
    const amount = sum(totals.map((total) => Math.min(total, level) - Math.min(total, floor)));
    floor = level;
    return { amount, seats: live.filter((seat) => totals[seat] >= level) };
  });
}

const sum = (numbers) => numbers.reduce((total, number) => total + number, 0);

/** 금액을 베팅 단위에 맞추고, 낼 수 있는 범위 안으로 넣습니다. */
export function fitRaise({ unit, minRaiseTo, maxRaiseTo }, amount) {
  const fitted = Math.floor(amount / unit + 0.5) * unit;
  return Math.min(Math.max(fitted, minRaiseTo), maxRaiseTo);
}

/** 한 판. */
export class Hand {
  constructor(players, button, smallBlind, bigBlind, deck, unit = 1) {
    this.players = players;
    this.unit = unit; // 벳과 레이즈 금액의 단위. 올인은 예외입니다.
    this.button = button;
    this.bigBlind = bigBlind;
    this.deck = deck;
    this.board = [];
    this.frames = []; // 기록 한 줄마다 그 순간의 테이블 모습
    this.decisions = []; // 누가 무엇을 보고 어떻게 행동했는지. 복기할 때 씁니다.
    this.startChips = players.map((player) => player.chips);
    this.shown = []; // 쇼다운에서 카드를 공개한 자리
    this.results = []; // { amount, winners }
    this.turn = null; // 행동할 자리 번호. null이면 판이 끝난 것입니다.

    for (const player of players) player.reset(player.chips > 0 ? deck.deal(2) : []);
    // 카드를 받은 자리들. 스몰블라인드부터 세어 버튼이 마지막입니다.
    this.order = this.seatsAfter(button).filter((seat) => !players[seat].folded);
    this.raiser = null; // 마지막으로 레이즈한 자리
    this.lead = null; // 지난 라운드까지 마지막으로 레이즈한 자리
    this.opener = null; // 프리플랍에서 맨 처음 레이즈한 자리
    this.opened = 0; // 프리플랍에서 나온 레이즈 횟수

    // 둘만 남으면 버튼이 스몰블라인드를 냅니다.
    const small = this.order.length === 2 ? button : this.nextLive(button);
    const big = this.nextLive(small);
    this.postBlind(small, smallBlind, "스몰블라인드");
    this.postBlind(big, bigBlind, "빅블라인드");

    // 빅블라인드가 칩이 모자라 덜 냈어도 콜 금액은 그대로입니다.
    this.currentBet = bigBlind;
    this.minRaise = bigBlind;
    this.raises = 0; // 이번 라운드에 나온 벳과 레이즈 횟수
    this.continueFrom(big);
  }

  // ---- 바깥에서 쓰는 기능 ----

  get pot() {
    return sum(this.players.map((player) => player.total));
  }

  /** 차례인 사람에게 보여 주는 정보. 상대의 카드는 들어 있지 않습니다. */
  view() {
    const me = this.players[this.turn];
    const toCall = this.toCall(me);
    const mayRaise = this.mayRaise(me);
    const maxRaiseTo = mayRaise ? me.bet + me.chips : null; // 이 금액이 올인입니다.
    const lowest = Math.ceil((this.currentBet + this.minRaise) / this.unit) * this.unit;
    return {
      cards: me.cards,
      board: [...this.board],
      chips: me.chips,
      pot: this.pot,
      opponents: this.live().length - 1, // 폴드하지 않은 상대 수
      toCall, // 콜에 필요한 칩. 0이면 체크할 수 있습니다.
      minRaiseTo: mayRaise ? Math.min(lowest, maxRaiseTo) : null,
      maxRaiseTo,
      bet: me.bet, // 내가 이번 라운드에 이미 낸 칩
      bigBlind: this.bigBlind,
      raises: this.raises,
      // 자리는 버튼까지 남은 칸 수입니다. 0이 버튼, 1이 그 앞자리입니다.
      position: this.position(this.turn),
      seats: this.order.length, // 이번 판에 카드를 받은 사람 수
      raiser: this.raiser === null ? null : this.position(this.raiser),
      // 남은 사람 중 내가 마지막에 행동하는지
      last: this.turn === this.order.filter((seat) => !this.players[seat].folded).at(-1),
      unit: this.unit,
      lead: this.lead === null ? null : this.position(this.lead),
      atRisk: this.atRisk(me),
      opener: this.opener === null ? null : this.position(this.opener),
      opened: this.opened,
    };
  }

  /** 차례인 사람이 행동합니다.
   *
   * raiseTo는 더 얹는 칩이 아니라 이번 라운드에 낸 칩의 합계입니다.
   * 예: 100을 낸 상태에서 raiseTo가 300이면 200을 더 냅니다.
   */
  act(action, raiseTo = null) {
    if (this.turn === null) throw new Error("이미 끝난 판입니다.");
    const me = this.players[this.turn];
    const view = this.view();
    let text;

    if (action === "fold") {
      if (view.toCall === 0) throw new Error("공짜로 체크할 수 있을 때는 폴드하지 않습니다.");
      me.folded = true;
      text = "폴드";
    } else if (action === "check") {
      if (view.toCall > 0) throw new Error("낼 칩이 있어서 체크할 수 없습니다.");
      text = "체크";
    } else if (action === "call") {
      if (view.toCall === 0) throw new Error("콜할 베팅이 없습니다.");
      me.pay(view.toCall);
      text = `콜 ${view.toCall}`;
    } else if (action === "raise") {
      if (view.minRaiseTo === null) throw new Error("지금은 레이즈할 수 없습니다.");
      if (!(raiseTo >= view.minRaiseTo && raiseTo <= view.maxRaiseTo)) {
        throw new Error(`${view.minRaiseTo}~${view.maxRaiseTo} 사이로 정해야 합니다.`);
      }
      if (raiseTo % this.unit && raiseTo !== view.maxRaiseTo) {
        throw new Error(`올인이 아니면 ${this.unit} 단위로 걸어야 합니다.`);
      }
      text = `${this.currentBet === 0 ? "벳" : "레이즈"} ${raiseTo}`;
      me.pay(raiseTo - me.bet);
      // 다음 레이즈는 직전 레이즈 폭 이상이어야 합니다.
      // 칩이 모자란 올인은 그 폭을 줄이지 않습니다.
      this.minRaise = Math.max(this.minRaise, raiseTo - this.currentBet);
      this.currentBet = raiseTo;
      this.raises += 1;
      this.raiser = this.turn;
      if (!this.board.length) {
        this.opened += 1;
        this.opener ??= this.turn;
      }
    } else {
      throw new Error(`모르는 행동입니다: ${action}`);
    }

    me.actedAt = this.currentBet;
    this.decisions.push({ seat: this.turn, view, action, raiseTo });
    if (me.chips === 0 && (action === "call" || action === "raise")) text += " (올인)";
    this.recordSeat(this.turn, text);
    this.continueFrom(this.turn);
  }

  // ---- 자리와 베팅 계산 ----

  /** 폴드하지 않은 자리 번호. */
  live() {
    return [...this.players.keys()].filter((seat) => !this.players[seat].folded);
  }

  /** seat 다음 자리부터 시계 방향으로 한 바퀴. seat 자신이 마지막입니다. */
  seatsAfter(seat) {
    const count = this.players.length;
    return this.players.map((_, step) => (seat + step + 1) % count);
  }

  position(seat) {
    return this.order.length - 1 - this.order.indexOf(seat);
  }

  nextLive(seat) {
    return this.seatsAfter(seat).find((other) => !this.players[other].folded);
  }

  othersCanAct(me) {
    return this.players.some((player) => player !== me && player.canAct);
  }

  toCall(me) {
    let target = this.currentBet;
    if (!this.othersCanAct(me)) {
      // 남은 상대가 모두 올인이면 상대가 낸 만큼만 맞추면 됩니다.
      const others = this.players.filter((player) => player !== me && !player.folded);
      target = Math.min(target, Math.max(...others.map((player) => player.bet)));
    }
    return Math.min(Math.max(target - me.bet, 0), me.chips);
  }

  /** 상대가 맞출 수 없는 칩은 걸어도 돌아오므로, 실제로 잃을 수 있는 칩만 셉니다. */
  atRisk(me) {
    const others = this.players.filter((player) => player !== me && !player.folded);
    const most = Math.max(...others.map((player) => player.bet + player.chips));
    return Math.min(Math.max(most - me.bet, 0), me.chips);
  }

  mayRaise(me) {
    if (!this.othersCanAct(me) || me.chips <= this.toCall(me)) return false;
    // 이미 행동한 사람은 그 뒤로 제대로 된 레이즈가 나왔을 때만 다시 레이즈합니다.
    // 칩이 모자란 올인 때문에 차례가 돌아왔다면 콜이나 폴드만 됩니다.
    return me.actedAt === null || this.currentBet - me.actedAt >= this.minRaise;
  }

  needsAction(me) {
    if (!me.canAct) return false;
    if (this.toCall(me) > 0) return true;
    // 낼 칩이 없어도 아직 행동 전이면 차례를 줍니다. 빅블라인드가 그런 경우입니다.
    return me.actedAt === null && this.othersCanAct(me);
  }

  // ---- 기록 ----

  recordSeat(seat, label) {
    this.record(`${this.players[seat].name}: ${label}`, seat, label);
  }

  record(text, seat = null, label = "") {
    this.frames.push({
      text,
      seat, // 행동한 자리. 카드가 깔리는 장면 등에서는 null
      label, // 자리 옆에 붙일 짧은 말. 예: "콜 300"
      board: [...this.board],
      pot: this.pot - sum(this.results.map((result) => result.amount)),
      chips: this.players.map((player) => player.chips),
      bets: this.players.map((player) => player.bet),
      folded: this.players.map((player) => player.folded),
      shown: [...this.shown],
      winners: this.results.flatMap((result) => result.winners), // 팟을 받은 자리
    });
  }

  // ---- 진행 ----

  postBlind(seat, amount, label) {
    const player = this.players[seat];
    player.pay(amount);
    this.recordSeat(seat, `${label} ${player.bet}`);
  }

  /** seat 다음 차례를 찾습니다. 없으면 다음 카드를 깔거나 판을 끝냅니다. */
  continueFrom(seat) {
    let from = seat;
    while (true) {
      this.turn = null;
      if (this.live().length > 1) {
        const next = this.seatsAfter(from).find((other) => this.needsAction(this.players[other]));
        if (next !== undefined) {
          this.turn = next;
          return;
        }
      }
      this.returnUncalledBet();
      if (this.live().length === 1 || this.board.length === 5) {
        this.payWinners();
        return;
      }
      this.dealStreet();
      from = this.button; // 플랍부터는 버튼 다음 사람이 먼저 행동합니다.
    }
  }

  /** 아무도 맞추지 못한 칩은 낸 사람에게 돌려줍니다. */
  returnUncalledBet() {
    const top = this.players.reduce((best, player) => (player.total > best.total ? player : best));
    const others = this.players.filter((player) => player !== top);
    const extra = top.total - Math.max(...others.map((player) => player.total));
    if (extra > 0) {
      top.chips += extra;
      top.total -= extra;
      top.bet -= extra;
      this.record(`${top.name}: 콜 받지 못한 ${extra} 돌려받음`);
    }
  }

  dealStreet() {
    this.board.push(...this.deck.deal(this.board.length ? 1 : 3));
    for (const player of this.players) {
      player.bet = 0;
      player.actedAt = null;
    }
    this.currentBet = 0;
    this.minRaise = this.bigBlind;
    this.lead = this.raiser;
    this.raises = 0;
    const cards = this.board.map((card) => card.name).join(" ");
    this.record(`--- ${STREETS[this.board.length]}: ${cards} (팟 ${this.pot})`);
  }

  payWinners() {
    const live = this.live();
    const scores = {};
    if (live.length > 1) {
      this.record("--- 쇼다운");
      for (const seat of live) {
        const player = this.players[seat];
        scores[seat] = scoreHand([...player.cards, ...this.board]);
        const name = handName(scores[seat]);
        const cards = player.cards.map((card) => card.name).join(" ");
        this.shown.push(seat);
        this.record(`${player.name}: ${cards} (${name})`, seat, name);
      }
    } else {
      scores[live[0]] = 0; // 혼자 남았으면 카드를 비교할 필요가 없습니다.
    }

    const pots = splitPots(this.players.map((player) => player.total), live);
    for (const [number, pot] of pots.entries()) {
      const top = Math.max(...pot.seats.map((seat) => scores[seat]));
      // 버튼 다음 자리부터 세어, 나누고 남은 칩은 앞사람부터 한 개씩 받습니다.
      const winners = this.seatsAfter(this.button).filter(
        (seat) => pot.seats.includes(seat) && scores[seat] === top,
      );
      const share = Math.floor(pot.amount / winners.length);
      const leftOver = pot.amount % winners.length;
      for (const [order, seat] of winners.entries()) {
        this.players[seat].chips += share + (order < leftOver ? 1 : 0);
      }
      this.results.push({ amount: pot.amount, winners });
      const label = number === 0 ? "메인팟" : `사이드팟${number}`;
      const names = winners.map((seat) => this.players[seat].name).join(", ");
      this.record(`${label} ${pot.amount} -> ${names}`);
    }
  }
}

/** 여러 판을 이어서 진행하는 테이블. 칩을 다 잃은 사람은 쉬게 됩니다. */
export class Table {
  /** unit은 벳과 레이즈 금액의 단위입니다. 100이면 300은 되고 250은 안 됩니다. */
  constructor(players, smallBlind, bigBlind, unit = 1) {
    this.players = players;
    this.unit = unit;
    this.smallBlind = smallBlind;
    this.bigBlind = bigBlind;
    this.button = null;
  }

  /** 버튼을 다음 사람에게 옮기고 새 판을 시작합니다. */
  newHand(deck) {
    const count = this.players.length;
    let seat = this.button ?? -1;
    do seat = (seat + 1) % count;
    while (this.players[seat].chips === 0);
    this.button = seat;
    const { players, button, smallBlind, bigBlind, unit } = this;
    return new Hand(players, button, smallBlind, bigBlind, deck, unit);
  }

  get isOver() {
    return this.players.filter((player) => player.chips > 0).length < 2;
  }
}
