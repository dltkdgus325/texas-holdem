/** 한 게임의 진행. 지금 몇 번째 장면을 보여 주는지도 기억합니다. (play_gui.py의 Session) */

import { Deck } from "./cards.js";
import { Player, Table } from "./game.js";
import { BET_UNIT, BIG_BLIND, choosePersonalities, LEVELS, makeAI, ME, SMALL_BLIND, START_CHIPS } from "./levels.js";
import { handRecord, reviewHand } from "./review.js";
import { Rng } from "./rng.js";

const SAVE_NAME = "texas-holdem"; // 브라우저에 저장할 때의 이름
const LOG_LINES = 300; // 이보다 오래된 기록은 버립니다.

export class Session {
  constructor(count, level, rng = new Rng()) {
    this.rng = rng;
    this.level = level;
    this.players = [];
    for (let seat = 0; seat < count; seat++) {
      this.players.push(new Player(seat === ME ? "나" : `컴퓨터${seat}`, START_CHIPS));
    }
    this.personalities = choosePersonalities(count, level, rng); // 컴퓨터1부터
    this.table = new Table(this.players, SMALL_BLIND, BIG_BLIND, BET_UNIT);
    this.number = 0;
    this.log = [];
    this.records = []; // 끝난 판들
    this.feedback = new Map(); // 판 번호 -> 내 결정을 평가한 목록
    this.sitAIs();
  }

  sitAIs() {
    this.ais = [null, ...this.personalities.map((choice) => makeAI(choice, this.rng))];
  }

  nextHand() {
    this.number += 1;
    this.chipsBefore = this.players[ME].chips;
    this.hand = this.table.newHand(Deck.shuffled(this.rng));
    this.addLog(`===== ${this.number}번째 판 =====`);
    this.position = -1;
    this.finishIfOver();
    this.nextFrame();
  }

  /** 판이 끝났으면 복기를 준비하고 저장합니다. 화면에는 아직 보여 주지 않습니다. */
  finishIfOver() {
    if (this.hand.turn !== null) return;
    this.records.push(handRecord(this.hand, ME, this.number, this.level));
    this.save();
  }

  nextFrame() {
    this.position += 1;
    this.addLog(this.frame.text);
  }

  addLog(line) {
    this.log.push(line);
    if (this.log.length > LOG_LINES) this.log.shift();
  }

  get frame() {
    return this.hand.frames[this.position];
  }

  /** 지금까지 일어난 일을 화면에 모두 보여 줬는지. */
  get caughtUp() {
    return this.position === this.hand.frames.length - 1;
  }

  get myTurn() {
    return this.caughtUp && this.hand.turn === ME;
  }

  get handOver() {
    return this.caughtUp && this.hand.turn === null;
  }

  get gameOver() {
    return this.handOver && (this.players[ME].chips === 0 || this.table.isOver);
  }

  /** 다음 장면으로 넘어갑니다. 보여 줄 장면이 없으면 AI가 행동합니다. */
  step() {
    if (this.myTurn || this.handOver) return;
    if (this.caughtUp) {
      this.hand.act(...this.ais[this.hand.turn].decide(this.hand.view()));
      this.finishIfOver();
    }
    this.nextFrame();
  }

  /** 내 행동. */
  act(action, raiseTo) {
    this.hand.act(action, raiseTo);
    this.finishIfOver();
    this.nextFrame();
  }

  /** 이번 판에 팟에서 받은 칩. */
  winnings(seat) {
    const before = this.hand.frames.filter((frame) => !frame.winners.length).at(-1);
    return this.frame.chips[seat] - before.chips[seat];
  }

  /** 자리마다 이번 라운드에 마지막으로 한 행동. */
  labels() {
    let labels = {};
    for (const frame of this.hand.frames.slice(0, this.position + 1)) {
      if (frame.text.startsWith("---")) labels = {}; // 새 카드가 깔리면 지웁니다.
      else if (frame.seat !== null) labels[frame.seat] = frame.label;
    }
    return labels;
  }

  /** 끝난 판의 복기. 승률 계산이 오래 걸릴 수 있어 한 번만 하고 기억합니다. */
  review(record) {
    if (!this.feedback.has(record.number)) {
      this.feedback.set(record.number, reviewHand(record));
    }
    return this.feedback.get(record.number);
  }

  // ---- 이어서 하기. 휴대폰은 다른 앱을 보고 오면 페이지를 새로 열기도 합니다. ----

  save() {
    const saved = {
      level: this.level,
      number: this.number,
      chips: this.players.map((player) => player.chips),
      button: this.table.button,
      personalities: this.personalities.map((choice) => choice.name),
      log: this.log,
      records: this.records,
    };
    try {
      localStorage.setItem(SAVE_NAME, JSON.stringify(saved));
    } catch {
      // 저장을 막아 둔 브라우저에서도 게임은 계속합니다.
    }
  }

  /** 저장된 게임. 없거나 이어서 할 수 없으면 null입니다. */
  static load() {
    try {
      const saved = JSON.parse(localStorage.getItem(SAVE_NAME));
      const { chips, level, personalities } = saved;
      const session = new Session(chips.length, level);
      const { opponents } = LEVELS[level];
      session.personalities = personalities.map((name) =>
        opponents.find((choice) => choice.name === name),
      );
      session.sitAIs();
      for (const [seat, amount] of chips.entries()) session.players[seat].chips = amount;
      session.table.button = saved.button;
      session.number = saved.number;
      session.log = saved.log;
      session.records = saved.records;
      return chips[ME] > 0 && !session.table.isOver ? session : null;
    } catch {
      return null; // 저장된 것이 없거나 예전 모양이라 읽을 수 없는 경우
    }
  }

  static forget() {
    try {
      localStorage.removeItem(SAVE_NAME);
    } catch {
      // 저장을 막아 둔 브라우저
    }
  }
}
