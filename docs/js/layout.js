/** 테이블 위의 자리. 어디에 무엇을 놓을지만 정하고, 그리는 일은 하지 않습니다.
 *
 * 넓은 화면(컴퓨터)과 긴 화면(휴대폰)은 놓는 방법이 다릅니다. 좌표는 화면 크기와
 * 상관없는 우리만의 단위이고, 그릴 때 scale을 곱합니다.
 */

/** 이 비율보다 옆으로 넓으면 컴퓨터용으로 놓습니다. */
const WIDE_FROM = 1.2;

/** width, height는 테이블을 그릴 수 있는 크기, count는 나를 포함한 인원입니다. */
export function makeLayout(width, height, count) {
  return width / height >= WIDE_FROM ? wide(width, height, count) : tall(width, height, count);
}

// ---- 컴퓨터: 원래 게임과 같은 자리 ----

const WIDE = { width: 930, height: 640, middle: 465 };

const WIDE_LOOK = {
  plate: { width: 128, height: 50, name: 15, chips: 16, lines: [-10, 10], radius: 10 },
  myPlate: { width: 170, height: 50 },
  card: { width: 46, height: 65, gap: 4, shift: -17, lift: 27 },
  shownCard: { width: 46, height: 65, gap: 4, shift: -17, lift: 27 },
  myCard: { width: 68, height: 96, gap: 4, lift: 27 },
  boardCard: { width: 62, height: 88, gap: 8 },
  label: { size: 14, height: 22, drop: 39, longest: 150 },
  stack: { chip: 15, room: 48 },
  bet: { chip: 20, room: 200, size: 17, height: 24, drop: 4 },
  myBet: { chip: 24, room: 200 },
  pot: { chip: 24, room: 200, size: 22 },
  message: 22,
  dealer: 12,
};

// 9명부터는 둥글게 놓으면 겹쳐서 왼쪽 셋, 위, 오른쪽 셋으로 나눕니다.
const LEFT = [[160, 486], [92, 344], [135, 202]];
const RIGHT = [[795, 202], [838, 344], [757, 486]];
const CROWDED = {
  9: [...LEFT, [345, 95], [585, 95], ...RIGHT],
  10: [...LEFT, [300, 95], [465, 95], [630, 95], ...RIGHT],
};

function wide(width, height, count) {
  const scale = Math.min(width / WIDE.width, height / WIDE.height);
  const { middle } = WIDE;
  const seats = [{ x: middle, y: 602 }];
  for (let seat = 1; seat < count; seat++) {
    if (CROWDED[count]) {
      const [x, y] = CROWDED[count][seat - 1];
      seats.push({ x, y });
    } else {
      const angle = Math.PI / 2 + ((2 * Math.PI) / count) * seat;
      seats.push({ x: middle + 375 * Math.cos(angle), y: 318 + 212 * Math.sin(angle) });
    }
  }
  const bets = seats.map(({ x, y }, seat) => {
    if (seat === 0) return { x: middle, y: 468 };
    let spot;
    if (y < 110) spot = x + (middle - x) * 0.35; // 맨 위 자리는 바로 아래에 놓습니다.
    else if (x < middle) spot = Math.min(x + 130, middle - 54);
    else spot = Math.max(x - 120, middle + 54);
    // 가운데 카드와 이름표를 가리지 않는 높이
    return { x: spot, y: Math.min(Math.max(y - 14, 222), 412) };
  });
  return {
    wide: true,
    look: WIDE_LOOK,
    scale,
    left: (width - WIDE.width * scale) / 2,
    top: (height - WIDE.height * scale) / 2,
    width: WIDE.width,
    height: WIDE.height,
    seats,
    bets,
    stacks: seats.map(({ x, y }) => ({ x: x + 57, y: y - 28 })),
    felt: { x: middle, y: 300, width: 720, height: 400, edge: 14, radius: null },
    board: { x: middle, y: 262 },
    pot: { x: middle - 52, y: 412, textX: middle + 6, textY: 394, align: "left" },
    message: { x: middle, y: 238, longest: 460 },
    myLabel: { x: middle + 94, y: 602, longest: 260 },
    dealer: (seat) => ({ x: seats[seat].x - (seat === 0 ? 100 : 78), y: seats[seat].y }),
    myChips: { x: 252, y: 626, width: 36 },
    toys: {
      lamp: { x: 22, y: 0, scale: 1 },
      cat: { x: 826, y: 4, scale: 1 },
      dice: { x: 16, y: 556, scale: 1 },
      coffee: { x: 838, y: 534, scale: 1 },
    },
  };
}

// ---- 휴대폰: 상대를 왼쪽, 위, 오른쪽에 나눠 앉힙니다 ----

const TALL = { width: 400, height: 470, tallest: 640 };

const TALL_LOOK = {
  plate: { width: 88, height: 36, name: 11.5, chips: 13, lines: [-9, 7], radius: 8 },
  myPlate: { width: 130, height: 38 },
  card: { width: 25, height: 35, gap: 2, shift: -17, lift: 19 },
  shownCard: { width: 31, height: 43, gap: 2, shift: 0, lift: 14 }, // 공개한 카드는 크게
  myCard: { width: 56, height: 78, gap: 4, lift: 21 },
  boardCard: { width: 37, height: 52, gap: 4 },
  label: { size: 11, height: 16, drop: 24, longest: 88 },
  stack: { chip: 9, room: 32 },
  bet: { chip: 12, room: 42, size: 12, height: 16, drop: 2 },
  myBet: { chip: 13, room: 50 },
  pot: { chip: 13, room: 60, size: 15 },
  message: 13,
  dealer: 7,
};

// 상대 수마다 [왼쪽과 오른쪽에 앉는 수, 위에 앉는 수]
const SPLIT = {
  1: [0, 1],
  2: [1, 0],
  3: [1, 1],
  4: [1, 2],
  5: [2, 1],
  6: [2, 2],
  7: [2, 3],
  8: [3, 2],
  9: [3, 3],
};
// 옆에 앉은 사람의 높이와 건 칩의 높이. 위에서부터이고, 가장 짧은 화면이 기준입니다.
const SIDE = { 1: [200], 2: [170, 292], 3: [148, 235, 322] };
const SIDE_BETS = { 1: [163], 2: [163, 288], 3: [163, 271, 316] };
const TOP_GAP = { 1: 0, 2: 130, 3: 95 };

function tall(width, height, count) {
  const scale = Math.min(width / TALL.width, height / TALL.height);
  const wide = width / scale; // 화면이 짧으면 옆으로 남는 자리가 생깁니다.
  const high = Math.min(height / scale, TALL.tallest);
  const middle = wide / 2;
  const mine = high - 28; // 내 이름표의 높이
  /** 가장 짧은 화면의 높이를 지금 화면에 맞게 늘립니다. */
  const stretch = (y) => 90 + ((y - 90) * (high - 128 - 90)) / (TALL.height - 128 - 90);

  const [side, top] = SPLIT[count - 1];
  const seats = [{ x: middle, y: mine }];
  const bets = [{ x: middle - 26, y: high - 137 }]; // 오른쪽에 금액을 쓸 자리를 남깁니다.
  const sit = (x, y, betX, betY) => {
    seats.push({ x, y });
    bets.push({ x: betX, y: betY });
  };
  const rows = [...Array(side).keys()];
  // 내 왼쪽부터 시계 방향으로 돕니다.
  for (const row of [...rows].reverse()) {
    sit(48, stretch(SIDE[side][row]), 124, stretch(SIDE_BETS[side][row]));
  }
  for (let index = 0; index < top; index++) {
    const x = middle + (index - (top - 1) / 2) * TOP_GAP[top];
    sit(x, 60, middle + (x - middle) * 0.8, 117 + (stretch(117) - 117) * 0.3);
  }
  for (const row of rows) {
    sit(wide - 48, stretch(SIDE[side][row]), wide - 124, stretch(SIDE_BETS[side][row]));
  }

  const boardY = stretch(215) - 26;
  return {
    wide: false,
    look: TALL_LOOK,
    scale,
    left: 0,
    top: (height - high * scale) / 2,
    width: wide,
    height: high,
    seats,
    bets,
    stacks: seats.map(({ x, y }) => ({ x: x + 27, y: y - 19 })),
    felt: {
      x: middle,
      y: (40 + high - 70) / 2,
      width: wide - 64,
      height: high - 110,
      edge: 8,
      radius: 110,
    },
    board: { x: middle, y: boardY },
    pot: { x: middle, y: boardY - 28, textX: middle, textY: boardY - 15, align: "center" },
    message: { x: middle, y: boardY + 70, longest: wide - 200 },
    myLabel: { x: middle + 71, y: mine, longest: 74 },
    dealer: (seat) =>
      seat === 0
        ? { x: middle - 54, y: mine - 9 }
        : { x: seats[seat].x - 35, y: seats[seat].y - 9 },
    myChips: { x: 72, y: high - 14, width: 23 },
    toys: {
      lamp: { x: 6, y: 0, scale: 0.6 },
      cat: { x: wide - 60, y: 5, scale: 0.58 },
      dice: { x: middle + 68, y: high - 116, scale: 0.58 },
      coffee: { x: wide - 56, y: high - 68, scale: 0.62 },
    },
  };
}
