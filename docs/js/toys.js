/** 고민하는 동안 만질 수 있는 것들. 게임의 결과에는 아무 영향도 주지 않습니다. (toys.py)
 *
 * 내 칩        누르면 섞고, 끌면 들어 올렸다가 놓습니다.
 * 네 모서리    램프, 고양이, 주사위, 커피
 *
 * 시각(now)은 모두 1000이 1초입니다.
 */

import {
  box,
  countChips,
  drawChip,
  fill,
  GOLD,
  INK,
  oval,
  polygon,
  RED,
  stroke,
  thickness,
  WHITE,
} from "./draw.js";
import { Rng } from "./rng.js";
import { clamp } from "./smart_ai.js";

/** 0~1을 부드럽게 시작해 부드럽게 멈추는 0~1로 바꿉니다. */
export function ease(progress) {
  const p = clamp(progress, 0, 1);
  return p * p * (3 - 2 * p);
}

export const between = (start, end, progress) => ({
  x: start.x + (end.x - start.x) * progress,
  y: start.y + (end.y - start.y) * progress,
});

// ---- 내 칩 ----

/** 반으로 나눠 한 장씩 번갈아 쌓습니다. 맨 아래 칩은 그대로 맨 아래에 남습니다. */
export function riffle(chips) {
  const half = chips.length / 2;
  return chips.slice(0, half).flatMap((chip, index) => [chip, chips[half + index]]);
}

const HANDFUL = 5; // 한 줄에서 집는 칩 수. 두 줄을 집어 섞습니다.
const CUT = 200; // 나누는 시간
const DROP = 170; // 칩 하나가 떨어지는 시간
const SHUFFLE = 620; // 섞는 데 걸리는 전체 시간
const REST = 2500; // 섞은 뒤 이만큼 가만히 두면 제자리로 돌아갑니다.

/** 내 앞에 쌓인 칩. */
export class MyChips {
  constructor(knock = () => {}) {
    this.knock = knock; // 칩이 부딪힐 시각과 세기를 알려 줄 곳. 소리를 낼 때 씁니다.
    this.spot = { x: 0, y: 0 }; // 바닥의 가운데
    this.width = 36;
    this.amount = 0;
    this.columns = []; // { color, count }
    this.shuffledAt = -Infinity;
    this.target = { x: 0, y: 0 };
    this.time = 0;
    this.putDown();
  }

  /** 화면 크기가 바뀌면 새 자리로 옮깁니다. */
  moveTo({ x, y, width }) {
    this.spot = { x, y };
    this.width = width;
    this.putDown();
  }

  /** 칩이 늘거나 줄면 만지던 칩을 모두 내려놓습니다. */
  setAmount(amount) {
    if (amount === this.amount) return;
    this.amount = amount;
    this.columns = amount > 0 ? countChips(amount) : [];
    this.putDown();
  }

  putDown() {
    this.putBack();
    this.held = null; // 들어 올린 줄 번호
    this.lifted = []; // 들어 올린 칩마다 { x, y, speed }
    this.pressedAt = null; // 누른 곳
  }

  putBack() {
    this.hand = []; // 섞으려고 앞에 꺼낸 칩의 색. 맨 아래부터입니다.
    this.origins = []; // 이번 섞기를 시작할 때 각 칩이 있던 곳
    this.taken = new Map(); // 줄 번호 -> 그 줄에서 꺼낸 칩 수
  }

  get moving() {
    return this.hand.length > 0 || this.held !== null;
  }

  // ---- 어디에 있는지 ----

  /** index번째 줄에서 아래로부터 level번째 칩의 바닥. */
  columnSpot(index, level = 0) {
    const gap = this.width + 2;
    const left = this.spot.x - ((this.columns.length - 1) * gap) / 2;
    return { x: left + index * gap, y: this.spot.y - level * thickness(this.width) };
  }

  /** 더미 앞의 섞는 자리. side는 -1이 왼쪽, 0이 가운데, 1이 오른쪽입니다. */
  handSpot(side, level) {
    return {
      x: this.spot.x + side * (this.width / 2 + 2),
      y: this.spot.y + this.width / 3 - level * thickness(this.width),
    };
  }

  leftIn(index) {
    return this.columns[index].count - (this.taken.get(index) ?? 0);
  }

  /** 누른 곳에 있는 { index: 줄 번호, level: 아래로부터 몇 번째 칩 }. 없으면 null. */
  find({ x, y }) {
    for (const index of this.columns.keys()) {
      const count = this.leftIn(index);
      const bottom = this.columnSpot(index);
      const top = this.columnSpot(index, count).y - 14;
      if (count && Math.abs(x - bottom.x) <= this.width / 2 + 1 && top <= y && y <= bottom.y + 8) {
        const level = Math.floor((bottom.y - y) / thickness(this.width));
        return { index, level: clamp(level, 0, count - 1) };
      }
    }
    return null;
  }

  onHand({ x, y }) {
    if (!this.hand.length) return false;
    const bottom = this.handSpot(0, 0);
    const top = this.handSpot(0, this.hand.length).y - 12;
    return Math.abs(x - bottom.x) <= this.width && top <= y && y <= bottom.y + 4;
  }

  touches(position) {
    return this.onHand(position) || this.find(position) !== null;
  }

  // ---- 만지기 ----

  press(position, now) {
    if (this.onHand(position)) {
      this.shuffle(now);
      return;
    }
    const found = this.held === null ? this.find(position) : null;
    if (found === null) return;
    this.held = found.index;
    const count = this.leftIn(found.index) - found.level;
    this.lifted = Array.from({ length: count }, () => ({ x: 0, y: 0, speed: 0 }));
    this.pressedAt = position;
    this.target = { x: 0, y: 0 };
  }

  move({ x, y }) {
    if (this.pressedAt === null) return;
    const far = this.width * 2;
    this.target = {
      x: clamp(x - this.pressedAt.x, -far, far),
      y: clamp(y - this.pressedAt.y, -this.width * 3.3, 0),
    };
  }

  /** 움직이지 않고 뗐으면 누른 것으로 보고 칩을 섞습니다. */
  release(now) {
    if (this.pressedAt === null) return;
    this.pressedAt = null;
    if (Math.hypot(this.target.x, this.target.y) < 6) {
      const index = this.held;
      this.held = null;
      this.lifted = [];
      this.take(index, now);
    }
  }

  /** 누른 줄과 그 옆줄에서 같은 수만큼 꺼내 섞습니다. */
  take(index, now) {
    if (this.hand.length) {
      this.shuffle(now);
      return;
    }
    const beside = [index - 1, index + 1].filter((i) => i >= 0 && i < this.columns.length);
    let other = index;
    let count = Math.min(Math.floor(this.leftIn(index) / 2), HANDFUL);
    if (beside.length) {
      // 옆줄이 둘이면 더 높은 쪽
      other = beside.reduce((best, i) => (this.leftIn(i) > this.leftIn(best) ? i : best));
      count = Math.min(this.leftIn(index), this.leftIn(other), HANDFUL);
    }
    if (count === 0) {
      // 칩이 하나뿐이면 살짝 튕깁니다.
      this.held = index;
      this.lifted = [{ x: 0, y: -1, speed: -260 }];
      return;
    }
    for (const column of [index, other]) {
      for (let step = 0; step < count; step++) {
        this.taken.set(column, (this.taken.get(column) ?? 0) + 1);
        this.hand.push(this.columns[column].color);
        this.origins.push(this.columnSpot(column, this.leftIn(column)));
      }
    }
    this.startShuffle(now);
  }

  startShuffle(now) {
    this.shuffledAt = now;
    for (const final of this.hand.keys()) {
      this.knock(now + this.fallAt(final) + DROP * 0.8, 0.5);
    }
  }

  /** 섞을 때 아래에서 final번째가 될 칩이 떨어지기 시작하는 때. */
  fallAt(final) {
    return CUT + (final * (SHUFFLE - CUT - DROP)) / Math.max(this.hand.length - 1, 1);
  }

  shuffle(now) {
    if (now - this.shuffledAt < SHUFFLE) return; // 섞는 중에는 기다립니다.
    this.hand = riffle(this.hand);
    this.origins = this.hand.map((_, level) => this.handSpot(0, level));
    this.startShuffle(now);
  }

  // ---- 움직임 ----

  update(now) {
    const seconds = Math.min(now - this.time, 50) / 1000;
    this.time = now;
    if (now - this.shuffledAt > SHUFFLE + REST + CUT) this.putBack();
    for (const [level, chip] of this.lifted.entries()) {
      if (this.pressedAt !== null) {
        // 위에 있는 칩일수록 조금 늦게 따라옵니다.
        const follow = Math.min(1, (seconds * 30) / (1 + level * 0.25));
        chip.x += (this.target.x - chip.x) * follow;
        chip.y += (this.target.y - chip.y) * follow;
        chip.speed = -level * 25; // 놓으면 아래 칩부터 차례로 떨어집니다.
        continue;
      }
      chip.x -= chip.x * Math.min(1, seconds * 14);
      chip.speed += 2200 * seconds;
      chip.y += chip.speed * seconds;
      if (chip.y >= 0) {
        chip.y = 0; // 바닥에 닿으면 작게 한두 번 튑니다.
        if (chip.speed > 120) {
          this.knock(now, Math.min(chip.speed / 900, 1));
          chip.speed *= -0.3;
        } else {
          chip.speed = 0;
        }
      }
    }
    const settled = this.lifted.every(
      ({ x, y, speed }) => Math.abs(x) < 0.5 && y === 0 && speed === 0,
    );
    if (this.pressedAt === null && settled) {
      this.held = null;
      this.lifted = [];
    }
  }

  /** 앞에 꺼낸 칩이 지금 있는 곳. 섞은 뒤의 순서로 돌려줍니다. */
  handPositions(now) {
    const passed = now - this.shuffledAt;
    const half = this.hand.length / 2;
    const spots = [];
    for (const [index, origin] of this.origins.entries()) {
      const right = index >= half;
      const level = right ? index - half : index;
      const final = level * 2 + Number(right);
      const cut = between(origin, this.handSpot(right ? 1 : -1, level + 1), ease(passed / CUT));
      const drop = ease((passed - this.fallAt(final)) / DROP);
      spots[final] = between(cut, this.handSpot(0, final), drop);
    }
    const back = ease((passed - SHUFFLE - REST) / CUT);
    if (back <= 0) return spots;
    // 한동안 만지지 않으면 꺼냈던 줄로 돌아갑니다.
    const homes = this.homes();
    return riffle(this.hand).map((color, index) =>
      between(spots[index], homes.get(color).shift(), back),
    );
  }

  /** 꺼낸 칩이 돌아갈 곳. 색마다 아래에서부터입니다. */
  homes() {
    const homes = new Map();
    for (const [index, count] of this.taken) {
      const bottom = this.leftIn(index);
      const spots = Array.from({ length: count }, (_, step) => this.columnSpot(index, bottom + step));
      homes.set(this.columns[index].color, spots);
    }
    return homes;
  }

  draw(ctx, now) {
    for (const [index, { color }] of this.columns.entries()) {
      const count = this.leftIn(index) - (index === this.held ? this.lifted.length : 0);
      for (let level = 0; level < count; level++) {
        const { x, y } = this.columnSpot(index, level);
        drawChip(ctx, color, x, y, this.width);
      }
    }
    if (this.held !== null) {
      // 들어 올린 칩은 다른 줄보다 앞에 그립니다.
      const still = this.leftIn(this.held) - this.lifted.length;
      for (const [level, chip] of this.lifted.entries()) {
        const { x, y } = this.columnSpot(this.held, still + level);
        drawChip(ctx, this.columns[this.held].color, x + chip.x, y + chip.y, this.width);
      }
    }
    if (this.hand.length) {
      const spots = this.handPositions(now);
      for (const [index, color] of riffle(this.hand).entries()) {
        drawChip(ctx, color, spots[index].x, spots[index].y, this.width);
      }
    }
  }
}

// ---- 모서리의 소품 ----

/** 소품의 공통 부분. 왼쪽 위가 (0, 0)이고, 누르면 length 동안 움직입니다. */
class Toy {
  constructor(width, height, length) {
    Object.assign(this, { width, height, length });
    this.place = { x: 0, y: 0, scale: 1 };
    this.pressedAt = -Infinity;
  }

  /** 움직임이 얼마나 지났는지 0~1. 가만히 있으면 1입니다. */
  progress(now) {
    return clamp((now - this.pressedAt) / this.length, 0, 1);
  }

  press(now) {
    this.pressedAt = now;
  }

  touches({ x, y }) {
    const { place, width, height } = this;
    const dx = (x - place.x) / place.scale;
    const dy = (y - place.y) / place.scale;
    return dx >= 0 && dy >= 0 && dx <= width && dy <= height;
  }

  drawAt(ctx, now) {
    ctx.save();
    ctx.translate(this.place.x, this.place.y);
    ctx.scale(this.place.scale, this.place.scale);
    this.draw(ctx, now);
    ctx.restore();
  }
}

const turned = (ctx, x, y, degrees, draw) => {
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate((-degrees * Math.PI) / 180);
  draw();
  ctx.restore();
};

function line(ctx, color, width, ...points) {
  ctx.beginPath();
  for (const [x, y] of points) ctx.lineTo(x, y);
  stroke(ctx, color, width);
}

/** 누르면 흔들리면서 켜지거나 꺼집니다. */
class Lamp extends Toy {
  constructor() {
    super(80, 80, 1600);
    this.lit = true;
  }

  press(now) {
    super.press(now);
    this.lit = !this.lit;
  }

  draw(ctx, now) {
    const passed = this.progress(now);
    const angle = 16 * Math.sin(passed * 6 * Math.PI) * (1 - passed);
    turned(ctx, 40, 0, angle, () => {
      if (this.lit) this.drawLight(ctx);
      line(ctx, "#5c6470", 1.5, [0, -3], [0, 35]);
      oval(ctx, 0, 54, 16, 16);
      fill(ctx, this.lit ? "#fff0c4" : "#70767e");
      polygon(ctx, [[-12, 33], [12, 33], [30, 54], [-30, 54]]);
      fill(ctx, this.lit ? "#2c7a5c" : "#245040");
      line(ctx, this.lit ? GOLD : "#806a3c", 2, [-30, 54], [30, 54]);
    });
  }

  /** 가운데가 가장 밝은 둥근 빛. */
  drawLight(ctx) {
    const light = ctx.createRadialGradient(0, 58, 0, 0, 58, 190);
    for (const step of [0, 0.2, 0.4, 0.6, 0.8, 1]) {
      light.addColorStop(step, `rgba(82, 66, 34, ${(1 - step) ** 2})`);
    }
    ctx.save();
    ctx.globalCompositeOperation = "lighter";
    oval(ctx, 0, 58, 380, 380);
    fill(ctx, light);
    ctx.restore();
  }
}

/** 누르면 웃으면서 앞발을 흔듭니다. */
class Cat extends Toy {
  constructor() {
    super(98, 106, 1800);
  }

  draw(ctx, now) {
    const passed = this.progress(now);
    const happy = passed < 1;
    ctx.translate(4, 0);
    this.drawBody(ctx, happy);
    const wave = happy ? 20 * (1 - Math.cos(passed * 8 * Math.PI)) : 0;
    turned(ctx, 72, 68, wave - 4, () => {
      box(ctx, -8, -28, 16, 34, 8);
      fill(ctx, WHITE);
      stroke(ctx, "#ced2d8");
      line(ctx, "#ced2d8", 1, [-3, -27], [-3, -21]);
      line(ctx, "#ced2d8", 1, [3, -27], [3, -21]);
    });
  }

  drawBody(ctx, happy) {
    const paint = (color, ...shape) => {
      oval(ctx, ...shape);
      fill(ctx, color);
    };
    for (const side of [-1, 1]) {
      const x = (away) => 45 + side * away;
      polygon(ctx, [[x(24), 8], [x(25), 32], [x(6), 20]]); // 귀
      fill(ctx, WHITE);
      polygon(ctx, [[x(21), 14], [x(21), 26], [x(12), 21]]);
      fill(ctx, "#e88080");
    }
    paint(WHITE, 45, 78, 56, 52); // 몸
    paint(WHITE, 45, 38, 54, 42); // 얼굴
    box(ctx, 24, 56, 42, 6, 3);
    fill(ctx, RED);
    paint(GOLD, 45, 64, 11, 11); // 방울
    paint(INK, 45, 66, 3, 3);
    paint(GOLD, 45, 85, 20, 26); // 금화
    paint("#b08028", 45, 85, 13, 18);
    paint(GOLD, 45, 85, 9, 14);
    for (const side of [-1, 1]) {
      const x = 45 + side * 12;
      if (happy) {
        ctx.beginPath(); // 웃는 눈
        ctx.arc(x, 39, 4, Math.PI, 0);
        stroke(ctx, INK, 2);
      } else {
        paint(INK, x, 37, 6, 8);
        paint(WHITE, x + 1, 35, 2, 2);
      }
      for (const y of [41, 45]) {
        line(ctx, "#969aa0", 1, [45 + side * 17, y], [45 + side * 28, y * 2 - 43]); // 수염
      }
      paint("#fabebe", 45 + side * 17, 45, 7, 4); // 볼
    }
    paint("#e88080", 45, 43, 5, 4); // 코
  }
}

const PIPS = {
  1: [[0, 0]],
  2: [[-1, -1], [1, 1]],
  3: [[-1, -1], [0, 0], [1, 1]],
  4: [[-1, -1], [1, -1], [-1, 1], [1, 1]],
  5: [[-1, -1], [1, -1], [0, 0], [-1, 1], [1, 1]],
  6: [[-1, -1], [1, -1], [-1, 0], [1, 0], [-1, 1], [1, 1]],
};

/** 누르면 주사위 두 개를 굴립니다. 카드를 섞는 순서와는 상관없습니다. */
class Dice extends Toy {
  constructor() {
    super(106, 76, 800);
    this.rng = new Rng();
    this.numbers = [5, 2];
  }

  press(now) {
    super.press(now);
    this.numbers = this.numbers.map(() => this.rng.choice([1, 2, 3, 4, 5, 6]));
  }

  draw(ctx, now) {
    const passed = this.progress(now);
    const left = 1 - ease(passed); // 남은 움직임
    for (const [index, result] of this.numbers.entries()) {
      let number = result;
      if (passed < 0.85) {
        // 구르는 동안에는 여러 눈이 번갈아 보입니다.
        number = ((number + index + Math.floor((0.85 - passed) * 12)) % 6) + 1;
      }
      const jump = Math.abs(Math.sin(passed * 3 * Math.PI)) * 46 * left;
      const angle = [12, -9][index] + [420, -500][index] * left;
      turned(ctx, 29 + index * 48 - 20 * left, 48 - index * 8 - jump, angle, () => {
        this.drawDie(ctx, number);
      });
    }
  }

  drawDie(ctx, number) {
    box(ctx, -18, -18, 36, 36, 7);
    fill(ctx, WHITE);
    stroke(ctx, "#c6cad0");
    for (const [dx, dy] of PIPS[number]) {
      const size = number === 1 ? 9.4 : 6.5;
      oval(ctx, dx * 9.4, dy * 9.4, size, size);
      fill(ctx, number === 1 || number === 4 ? RED : INK);
    }
  }
}

const SIPS = 5;

/** 누를 때마다 한 모금씩 줄고, 다 마시면 새로 채워집니다. */
class Coffee extends Toy {
  constructor() {
    super(80, 98, 700);
    this.left = SIPS;
    this.before = SIPS;
  }

  press(now) {
    super.press(now);
    this.before = this.left;
    this.left = this.left ? this.left - 1 : SIPS;
  }

  draw(ctx, now) {
    const passed = ease(this.progress(now));
    const level = (this.before + (this.left - this.before) * passed) / SIPS;
    ctx.translate(0, 2 - 5 * Math.sin(passed * Math.PI));

    /** 컵 안쪽에서 높이가 top~bottom인 부분. 컵은 아래로 갈수록 좁습니다. */
    const cup = (top, bottom) => {
      const half = (y) => 27 - (y - 26) * 0.13;
      polygon(ctx, [
        [40 - half(top), top],
        [40 + half(top), top],
        [40 + half(bottom), bottom],
        [40 - half(bottom), bottom],
      ]);
    };

    line(ctx, "#46a078", 4, [47, 86], [58, 3]); // 빨대
    cup(26, 92);
    fill(ctx, "rgba(210, 224, 236, 0.24)");
    if (level > 0.02) {
      const surface = 90 - 54 * level;
      cup(surface, 90);
      fill(ctx, "rgba(92, 54, 30, 0.92)");
      for (const [x, y, turn] of [[28, 4, 12], [47, 8, -14], [36, 20, 30]]) {
        if (surface + y > 80) continue;
        turned(ctx, x, surface + y, turn, () => {
          box(ctx, -6.5, -6.5, 13, 13, 3); // 얼음
          fill(ctx, "rgba(226, 238, 248, 0.47)");
        });
      }
    }
    cup(26, 92);
    stroke(ctx, "#cedae6");
    box(ctx, 11, 22, 58, 7, 3);
    fill(ctx, "#e4ecf4");
  }
}

/** 테이블에서 만질 수 있는 것 전부. */
export class Toys {
  constructor(knock) {
    this.chips = new MyChips(knock);
    this.corners = { lamp: new Lamp(), cat: new Cat(), dice: new Dice(), coffee: new Coffee() };
  }

  /** 화면 크기에 맞춰 자리를 옮깁니다. */
  moveTo(layout) {
    this.chips.moveTo(layout.myChips);
    for (const [name, toy] of Object.entries(this.corners)) toy.place = layout.toys[name];
  }

  cornerAt(position) {
    return Object.values(this.corners).find((toy) => toy.touches(position));
  }

  touches(position) {
    return this.chips.touches(position) || this.cornerAt(position) !== undefined;
  }

  press(position, now) {
    if (this.chips.touches(position)) this.chips.press(position, now);
    else this.cornerAt(position)?.press(now);
  }

  /** 움직이는 것이 있어 계속 새로 그려야 하는지. */
  moving(now) {
    return (
      this.chips.moving || Object.values(this.corners).some((toy) => now - toy.pressedAt < toy.length + 50)
    );
  }

  drawCorners(ctx, now, mouse) {
    for (const toy of Object.values(this.corners)) {
      if (mouse && toy.touches(mouse)) {
        const { x, y, scale } = toy.place; // 만질 수 있다는 표시
        box(ctx, x, y, toy.width * scale, toy.height * scale, 14 * scale);
        fill(ctx, "rgba(255, 255, 255, 0.08)");
      }
      toy.drawAt(ctx, now);
    }
  }
}
