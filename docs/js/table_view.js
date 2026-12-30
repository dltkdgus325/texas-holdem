/** 테이블 그리기. 누가 이겼는지 같은 규칙은 모르고, 받은 장면을 보여 주기만 합니다. */

import {
  BLUE,
  box,
  countChips,
  drawCard,
  drawPile,
  EDGE,
  FELT,
  FELT_EDGE,
  fill,
  GOLD,
  GRAY,
  INK,
  oval,
  RED,
  stroke,
  SURFACE,
  textWidth,
  WHITE,
  write,
} from "./draw.js";
import { makeLayout } from "./layout.js";
import { ME } from "./levels.js";
import { commas } from "./review.js";
import { between, ease, Toys } from "./toys.js";

const MOVE_TIME = 380; // 칩이 옮겨 가는 시간

/** 자리마다 앞에 놓인 칩. 쇼다운부터는 모두 팟으로 모은 것으로 봅니다. */
export function betsOnTable(frame) {
  const gathered = frame.winners.length || frame.shown.length || frame.text === "--- 쇼다운";
  return gathered ? frame.bets.map(() => 0) : frame.bets;
}

/** 한 장면에서 다음 장면이 될 때 옮겨진 칩. before가 null이면 판의 첫 장면입니다.
 *
 * 장소는 { kind: "칩", seat }, { kind: "벳", seat }, { kind: "팟" } 중 하나입니다.
 */
export function chipMoves(before, after) {
  const pot = { kind: "팟" };
  const bets = betsOnTable(after);
  const oldBets = before ? betsOnTable(before) : bets.map(() => 0);
  const oldChips = before ? before.chips : after.chips.map((chips, seat) => chips + bets[seat]);
  const moves = [];
  for (const [seat, bet] of bets.entries()) {
    const chips = { kind: "칩", seat };
    const spot = { kind: "벳", seat };
    const gained = after.chips[seat] - oldChips[seat];
    if (gained < 0) {
      moves.push({ start: chips, end: spot, amount: -gained, delay: 0 });
    } else if (gained > 0 && !after.winners.includes(seat)) {
      moves.push({ start: spot, end: chips, amount: gained, delay: 0 }); // 돌려받은 칩
    } else if (oldBets[seat] > bet) {
      moves.push({ start: spot, end: pot, amount: oldBets[seat], delay: 0 });
    }
  }
  // 건 칩을 팟에 모은 다음에 이긴 사람에게 보냅니다.
  const delay = moves.length ? MOVE_TIME : 0;
  for (const seat of new Set(after.winners)) {
    const gained = after.chips[seat] - oldChips[seat];
    if (gained > 0) moves.push({ start: pot, end: { kind: "칩", seat }, amount: gained, delay });
  }
  return moves;
}

const withCommas = (text) => text.replace(/\d{4,}/g, (number) => commas(number));

/** 여럿이 나눠 가졌으면 이름 대신 몇 명인지 적습니다. 예: 메인팟 16,698 -> 6명이 나눔 */
function shortResult(text) {
  const [pot, winners] = withCommas(text).split(" -> ");
  const count = winners.split(", ").length;
  return `${pot} -> ${count > 2 ? `${count}명이 나눔` : winners}`;
}

export class TableView {
  constructor(canvas, sounds) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.sounds = sounds;
    this.toys = new Toys((time, size) => sounds.knock(time, size));
    this.session = null;
    this.layout = null;
    this.preview = null; // 버튼을 고르는 중이면 걸게 될 금액
    this.mouse = null; // 마우스가 있는 곳. 손가락으로 누를 때는 null
    this.moves = []; // 지금 옮겨지는 칩
    this.movedAt = 0;
    this.shown = ""; // 마지막으로 그린 장면
    this.dirty = true;
    new ResizeObserver(() => this.resize()).observe(canvas.parentElement);
    this.listen();
  }

  show(session) {
    this.session = session;
    this.preview = null;
    this.moves = [];
    this.resize();
  }

  resize() {
    const { clientWidth: width, clientHeight: height } = this.canvas.parentElement;
    if (this.session === null || !width || !height) return;
    const sharp = Math.min(window.devicePixelRatio || 1, 3);
    this.canvas.width = Math.round(width * sharp);
    this.canvas.height = Math.round(height * sharp);
    this.sharp = sharp;
    this.layout = makeLayout(width, height, this.session.players.length);
    this.toys.moveTo(this.layout);
    this.dirty = true;
  }

  // ---- 만지기 ----

  listen() {
    const { canvas } = this;
    canvas.addEventListener("pointerdown", (event) => {
      if (event.button !== 0 || !this.layout) return;
      canvas.setPointerCapture(event.pointerId);
      this.toys.press(this.positionOf(event), performance.now());
      this.dirty = true;
    });
    canvas.addEventListener("pointermove", (event) => {
      if (!this.layout) return;
      const position = this.positionOf(event);
      this.toys.chips.move(position);
      this.mouse = event.pointerType === "mouse" ? position : null;
      canvas.style.cursor = this.toys.touches(position) ? "pointer" : "";
      this.dirty = true;
    });
    for (const name of ["pointerup", "pointercancel"]) {
      canvas.addEventListener(name, () => this.toys.chips.release(performance.now()));
    }
    canvas.addEventListener("pointerleave", () => {
      this.mouse = null;
      this.dirty = true;
    });
  }

  positionOf(event) {
    const { left, top } = this.canvas.getBoundingClientRect();
    const { layout } = this;
    return {
      x: (event.clientX - left - layout.left) / layout.scale,
      y: (event.clientY - top - layout.top) / layout.scale,
    };
  }

  // ---- 움직임 ----

  /** 화면을 새로 고칠 때마다 부릅니다. 바뀐 것이 없으면 그리지 않습니다. */
  update(now) {
    const { session, layout } = this;
    if (session === null || layout === null) return;
    this.trackMoves(now);
    this.toys.chips.setAmount(session.frame.chips[ME] - this.coming("칩", ME));
    this.toys.chips.update(now);
    if (this.dirty || this.moves.length || this.toys.moving(now)) {
      this.dirty = false;
      this.draw(now);
    }
  }

  /** 장면이 바뀌었으면 칩을 옮기기 시작합니다. */
  trackMoves(now) {
    const { session } = this;
    const { frames, turn } = session.hand;
    const scene = [session.number, session.position].join();
    const shown = [scene, turn, this.preview].join();
    if (shown !== this.shown) {
      if (!this.shown.startsWith(`${scene},`)) {
        const before = session.position > 0 ? frames[session.position - 1] : null;
        this.moves = chipMoves(before, session.frame);
        this.movedAt = now;
      }
      this.shown = shown;
      this.dirty = true;
    }
    const arrived = this.moves.filter((move) => now >= this.movedAt + move.delay + MOVE_TIME);
    if (arrived.length) {
      this.moves = this.moves.filter((move) => !arrived.includes(move));
      const piles = arrived.flatMap((move) => countChips(move.amount));
      this.sounds.pour(now, piles.reduce((sum, { count }) => sum + count, 0));
      this.dirty = true;
    }
  }

  /** 그곳으로 오고 있어서 아직 쌓이지 않은 칩. */
  coming(kind, seat) {
    return this.moves
      .filter(({ end }) => end.kind === kind && end.seat === seat)
      .reduce((sum, move) => sum + move.amount, 0);
  }

  /** 칩이 놓이는 곳. */
  spotOf({ kind, seat }) {
    const { layout } = this;
    if (kind === "팟") return layout.pot;
    if (kind === "벳") return layout.bets[seat];
    return seat === ME ? layout.myChips : layout.stacks[seat];
  }

  // ---- 그리기 ----

  draw(now) {
    const { ctx, layout, session, sharp } = this;
    const { frame, hand } = session;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
    const zoom = layout.scale * sharp;
    ctx.setTransform(zoom, 0, 0, zoom, layout.left * sharp, layout.top * sharp);

    this.drawFelt();
    this.toys.drawCorners(ctx, now, this.mouse);
    this.drawBoard(frame);
    this.drawPot(frame, now);

    const labels = session.labels();
    const turn = session.caughtUp ? hand.turn : null;
    for (const seat of session.players.keys()) {
      this.drawPlayer(seat, frame, labels[seat], seat === turn);
    }
    for (const [seat, bet] of betsOnTable(frame).entries()) {
      if (seat === ME && this.preview !== null) {
        ctx.globalAlpha = 0.6; // 아직 걸지 않은 칩은 흐리게 보여 줍니다.
        this.drawBet(seat, this.preview, this.preview, GOLD);
      } else if (bet > 0) {
        this.drawBet(seat, bet, bet - this.coming("벳", seat), WHITE);
      }
    }
    this.drawMoves(now);
    this.toys.chips.draw(ctx, now);
    if (this.mouse && this.toys.chips.touches(this.mouse)) {
      const { x, y } = layout.myChips;
      const hint = "클릭: 칩 섞기   끌기: 들었다 놓기";
      write(ctx, hint, x, y + (layout.wide ? -110 : -70), { size: 12, color: GRAY });
    }
  }

  drawFelt() {
    const { ctx, layout } = this;
    const { x, y, width, height, edge, radius } = layout.felt;
    for (const [more, color] of [[edge * 2, FELT_EDGE], [0, FELT]]) {
      if (radius === null) oval(ctx, x, y, width + more, height + more);
      else {
        const [w, h] = [width + more, height + more];
        box(ctx, x - w / 2, y - h / 2, w, h, radius + more / 2);
      }
      fill(ctx, color);
    }
  }

  drawBoard({ board, text, winners }) {
    const { ctx, layout } = this;
    const { width, height, gap } = layout.look.boardCard;
    const left = layout.board.x - (width * 5 + gap * 4) / 2;
    for (let index = 0; index < 5; index++) {
      const x = left + index * (width + gap);
      if (index < board.length) {
        drawCard(ctx, board[index], x, layout.board.y, width, height);
      } else {
        box(ctx, x + 1, layout.board.y + 1, width - 2, height - 2, width / 9);
        stroke(ctx, "#2c7458", layout.wide ? 2 : 1.5);
      }
    }
    if (winners.length) {
      // 판이 끝나면 누가 가져갔는지 보여 줍니다.
      const { x, y, longest } = layout.message;
      write(ctx, shortResult(text), x, y, { size: layout.look.message, bold: true, longest });
    }
  }

  /** 팟 금액과, 앞 라운드까지 가운데로 모인 칩. */
  drawPot(frame, now) {
    const { ctx, layout } = this;
    const { x, y, textX, textY, align } = layout.pot;
    const { chip, room, size } = layout.look.pot;
    const bets = betsOnTable(frame).reduce((sum, bet) => sum + bet, 0);
    // 이긴 사람에게 가기 전까지는 칩이 팟에 남아 있는 것으로 그립니다.
    const waiting = this.moves
      .filter((move) => move.start.kind === "팟" && now < this.movedAt + move.delay)
      .reduce((sum, move) => sum + move.amount, 0);
    const piled = frame.pot - bets - this.coming("팟") + waiting;
    if (frame.pot <= 0 && piled <= 0) return;
    drawPile(ctx, piled, x, y, chip, room);
    write(ctx, `팟 ${commas(frame.pot || piled)}`, textX, textY, { size, bold: true, align });
  }

  drawBet(seat, amount, piled, color) {
    const { ctx, layout } = this;
    const { x, y } = layout.bets[seat];
    const { bet, myBet } = layout.look;
    const mine = seat === ME;
    const pile = drawPile(ctx, piled, x, y, mine ? myBet.chip : bet.chip, mine ? myBet.room : bet.room);
    ctx.globalAlpha = 1;

    // 초록 바탕에서 잘 보이도록 어두운 판 위에 금액을 씁니다.
    const text = commas(amount);
    const width = textWidth(ctx, text, bet.size, true) + bet.size;
    let left = x - width / 2;
    let top = y + bet.drop;
    if (mine) {
      // 아래에 내 카드가 있어 옆에 씁니다.
      left = x + Math.max(pile, myBet.chip) / 2 + 7;
      top = y - bet.height - 1;
    }
    box(ctx, left, top, width, bet.height, bet.height / 2);
    fill(ctx, "#0e2c21");
    const options = { size: bet.size, color, bold: true };
    write(ctx, text, left + width / 2, top + bet.height / 2, options);
  }

  drawMoves(now) {
    const { chip, room } = this.layout.look.bet;
    for (const move of this.moves) {
      const passed = (now - this.movedAt - move.delay) / MOVE_TIME;
      if (passed < 0) continue;
      const { x, y } = between(this.spotOf(move.start), this.spotOf(move.end), ease(passed));
      drawPile(this.ctx, move.amount, x, y, chip, room);
    }
  }

  drawPlayer(seat, frame, label, active) {
    const { ctx, layout, session } = this;
    const { look } = layout;
    const player = session.players[seat];
    const { x, y } = layout.seats[seat];
    const mine = seat === ME;
    const chips = frame.chips[seat];
    const folded = frame.folded[seat];
    const inHand = player.cards.length > 0; // 이번 판에 카드를 받았는지
    const shown = frame.shown.includes(seat);
    const winner = frame.winners.includes(seat);

    // 상대 카드는 쇼다운에서 공개한 뒤에만 앞면으로 그립니다.
    if (inHand && (mine || !folded)) {
      const cards = mine || shown ? player.cards : [null, null];
      let size = shown ? look.shownCard : look.card;
      if (mine) size = look.myCard;
      const middle = x + (size.shift ?? 0);
      for (const [index, card] of cards.entries()) {
        const left = middle + (index ? size.gap / 2 : -size.width - size.gap / 2);
        drawCard(ctx, card, left, y - size.lift - size.height, size.width, size.height);
      }
    }
    // 휴대폰에서는 공개한 카드를 크게 보여 주느라 쌓인 칩을 그릴 자리가 없습니다.
    if (!mine && (layout.wide || !shown)) {
      const spot = layout.stacks[seat];
      const { chip, room } = look.stack;
      drawPile(ctx, chips - this.coming("칩", seat), spot.x, spot.y, chip, room);
    }

    let status = commas(chips);
    if (!inHand || (session.handOver && chips === 0)) status = "탈락";
    else if (chips === 0 && !folded) status = "올인";
    this.drawPlate(seat, player.name, status, { active, winner, dim: folded || !inHand });

    if (seat === session.hand.button) this.drawDealer(seat);
    let text = folded && inHand ? "폴드" : label;
    if (winner) text = `${shown ? `${label}  ` : ""}+${commas(session.winnings(seat))}`;
    if (text) this.drawLabel(seat, text);
  }

  drawPlate(seat, name, status, { active, winner, dim }) {
    const { ctx, layout } = this;
    const { plate, myPlate } = layout.look;
    const { x, y } = layout.seats[seat];
    const { width, height } = seat === ME ? myPlate : plate;
    box(ctx, x - width / 2, y - height / 2, width, height, plate.radius);
    fill(ctx, SURFACE);
    const thick = layout.wide ? 3 : 2;
    if (winner) stroke(ctx, GOLD, thick);
    else if (active) stroke(ctx, BLUE, thick);
    else stroke(ctx, EDGE);
    const color = dim ? GRAY : WHITE;
    write(ctx, name, x, y + plate.lines[0], { size: plate.name, color, bold: true });
    write(ctx, status, x, y + plate.lines[1], { size: plate.chips, color: dim ? GRAY : GOLD });
  }

  drawDealer(seat) {
    const { ctx, layout } = this;
    const { x, y } = layout.dealer(seat);
    const radius = layout.look.dealer;
    oval(ctx, x, y, radius * 2, radius * 2);
    fill(ctx, WHITE);
    stroke(ctx, INK);
    write(ctx, "D", x, y, { size: radius * 1.2, color: INK, bold: true });
  }

  /** 방금 한 행동을 이름표 아래(나는 오른쪽)에 붙입니다. 칩을 건 행동은 색을 칠합니다. */
  drawLabel(seat, label) {
    const { ctx, layout } = this;
    const { size, height, drop, longest } = layout.look.label;
    const allIn = label.includes("올인");
    let text = label;
    if (!layout.wide) {
      // 휴대폰에서는 자리가 좁아 짧게 줄입니다. 예: 레이즈 9800 (올인) -> 올인 9800
      text = text.replace("블라인드", "");
      if (allIn) text = `올인 ${text.split(" ")[1]}`;
    }
    text = withCommas(text);

    const mine = seat === ME;
    const room = (mine ? layout.myLabel.longest : longest) - size;
    const width = Math.min(textWidth(ctx, text, size), room) + size * 1.2;
    let { x, y } = layout.seats[seat];
    if (mine) ({ x, y } = layout.myLabel);
    else {
      x = Math.min(Math.max(x, width / 2 + 2), layout.width - width / 2 - 2) - width / 2;
      y += drop;
    }
    let color = INK;
    if (allIn) color = RED;
    else if (/^(벳|레이즈)/.test(text)) color = "#a06c18";
    else if (/^콜/.test(text)) color = "#2c5aa4";
    box(ctx, x, y - height / 2, width, height, height / 2);
    fill(ctx, color);
    stroke(ctx, EDGE);
    write(ctx, text, x + width / 2, y, { size, longest: room });
  }
}
