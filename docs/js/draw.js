/** 글자, 무늬, 카드, 칩 그리기. (screen.py, chips.py) */

export const WHITE = "#f4f5f7";
export const GRAY = "#96a0ad";
export const GOLD = "#ecbe5c";
export const BLUE = "#407cd6";
export const RED = "#c63e3e";
export const INK = "#1e2228";
export const SURFACE = "#242a33";
export const EDGE = "#424c5a";
export const FELT = "#1e6248";
export const FELT_EDGE = "#4a3426";

const FONT = '"Malgun Gothic", "Apple SD Gothic Neo", "Noto Sans KR", "Noto Sans CJK KR", sans-serif';

/** 글자를 씁니다. (x, y)는 글자 높이의 가운데이고, longest보다 길면 줄여서 씁니다. */
export function write(ctx, text, x, y, options) {
  const { size, color = WHITE, bold = false, align = "center", longest = Infinity } = options;
  const used = fitSize(ctx, text, size, bold, longest);
  ctx.font = `${bold ? "bold " : ""}${used}px ${FONT}`;
  ctx.fillStyle = color;
  ctx.textAlign = align;
  ctx.textBaseline = "middle";
  ctx.fillText(text, x, y + used * 0.06); // 한글은 가운데보다 조금 위에 그려집니다.
}

export function textWidth(ctx, text, size, bold = false) {
  ctx.font = `${bold ? "bold " : ""}${size}px ${FONT}`;
  return ctx.measureText(text).width;
}

function fitSize(ctx, text, size, bold, longest) {
  if (longest === Infinity) return size;
  const width = textWidth(ctx, text, size, bold);
  return width > longest ? Math.max(size * (longest / width), 7) : size;
}

/** 모서리가 둥근 네모. radius가 크면 알약 모양이 됩니다. */
export function box(ctx, x, y, width, height, radius) {
  const r = Math.min(radius, width / 2, height / 2);
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + width, y, x + width, y + height, r);
  ctx.arcTo(x + width, y + height, x, y + height, r);
  ctx.arcTo(x, y + height, x, y, r);
  ctx.arcTo(x, y, x + width, y, r);
  ctx.closePath();
}

export function fill(ctx, color) {
  ctx.fillStyle = color;
  ctx.fill();
}

export function stroke(ctx, color, width = 1) {
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.stroke();
}

export function oval(ctx, x, y, width, height) {
  ctx.beginPath();
  ctx.ellipse(x, y, width / 2, height / 2, 0, 0, Math.PI * 2);
}

export function polygon(ctx, points) {
  ctx.beginPath();
  for (const [x, y] of points) ctx.lineTo(x, y);
  ctx.closePath();
}

// ---- 카드 ----

/** 무늬를 도형으로 그립니다. 글자로 쓰면 휴대폰에 따라 그림 문자로 바뀝니다. */
export function drawSuit(ctx, suit, x, y, size, color) {
  const r = size / 4;
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(r, r);
  ctx.beginPath();
  const circle = (dx, dy, radius = 1) => {
    ctx.moveTo(dx + radius, dy);
    ctx.arc(dx, dy, radius, 0, Math.PI * 2);
  };
  const shape = (...points) => {
    ctx.moveTo(...points[0]);
    for (const point of points.slice(1)) ctx.lineTo(...point);
    ctx.closePath();
  };
  if (suit === "♦") {
    shape([0, -2], [1.5, 0], [0, 2], [-1.5, 0]);
  } else if (suit === "♥") {
    circle(-0.92, -0.7);
    circle(0.92, -0.7);
    shape([-1.8, -0.25], [0, -0.9], [1.8, -0.25], [0, 1.9]);
  } else {
    shape([-0.8, 2], [0, 0.2], [0.8, 2]); // 줄기
    if (suit === "♠") {
      circle(-0.92, 0.45);
      circle(0.92, 0.45);
      shape([-1.8, 0.05], [0, -2], [1.8, 0.05]);
      circle(0, 0.2, 0.6); // 도형 사이의 빈틈을 메웁니다.
    } else {
      circle(0, -0.95);
      circle(-1, 0.45);
      circle(1, 0.45);
      circle(0, 0.1, 0.6);
    }
  }
  fill(ctx, color);
  ctx.restore();
}

/** (x, y)는 카드의 왼쪽 위입니다. card가 null이면 뒷면을 그립니다. */
export function drawCard(ctx, card, x, y, width, height) {
  const radius = width / 9;
  box(ctx, x, y, width, height, radius);
  fill(ctx, WHITE);
  if (card === null) {
    const edge = width > 40 ? 3 : 1.5;
    box(ctx, x + edge, y + edge, width - edge * 2, height - edge * 2, radius);
    fill(ctx, "#344e8c");
    drawSuit(ctx, "♦", x + width / 2, y + height / 2, width * 0.55, "#607cbe");
    return;
  }
  stroke(ctx, "#bec2c8");
  const color = card.suit === "♥" || card.suit === "♦" ? RED : INK;
  const size = width * 0.5;
  const options = { size, color, bold: true, align: "left" };
  write(ctx, card.name.slice(0, -1), x + width * 0.07, y + size * 0.62, options);
  drawSuit(ctx, card.suit, x + width * 0.6, y + height * 0.68, width * 0.55, color);
}

// ---- 칩 ----

// [칩 하나의 금액, 색, 이만큼 쌓이면 더 큰 칩으로 넘어감]
// 작은 칩부터 채우므로 금액이 커지면 칩 수도 늘어나기만 합니다.
const KINDS = [
  [50, [226, 229, 234], 6],
  [100, [204, 60, 60], 7],
  [500, [56, 108, 208], 10],
  [1000, [232, 174, 54], 10],
  [5000, [122, 78, 180], 100],
];

/** 금액을 { color, count } 목록으로 바꿉니다. 비싼 칩부터입니다.
 *
 * 정확한 금액은 글자로 보여 주므로, 끝수는 가까운 쪽으로 맞춥니다.
 */
export function countChips(amount) {
  const found = [];
  let left = amount;
  for (const [value, color, limit] of KINDS) {
    if (left <= 0) break;
    let count = Math.min(Math.floor(left / value + 0.5), limit);
    if (!found.length) count = Math.max(count, 1); // 아주 적어도 하나는 보입니다.
    if (count) found.push({ color, count });
    left -= count * value;
  }
  return found.reverse();
}

export const thickness = (width) => Math.max(width < 15 ? 2 : 3, Math.floor(width / 6));

/** 비스듬히 내려다본 윗면의 높이. */
const topHeight = (width) => Math.round(width * 0.38);

const chipImages = new Map(); // 같은 칩을 매번 새로 그리지 않도록 기억해 둡니다.

function chipImage(color, width, zoom) {
  const key = `${color}|${width}|${zoom}`;
  if (!chipImages.has(key)) chipImages.set(key, paintChip(color, width, zoom));
  return chipImages.get(key);
}

function paintChip(color, width, zoom) {
  const side = thickness(width);
  const top = topHeight(width);
  const image = document.createElement("canvas");
  image.width = Math.ceil(width * zoom);
  image.height = Math.ceil((top + side) * zoom);
  const ctx = image.getContext("2d");
  ctx.scale(zoom, zoom);
  const middle = width / 2;
  const shade = `rgb(${color.map((part) => Math.floor(part * 0.62))})`;
  const mark = Math.min(...color) < 200 ? "#f6f7fa" : "#4668b0";

  // 옆면. 줄무늬는 옆면 모양 안에만 남깁니다.
  ctx.save();
  ctx.beginPath();
  ctx.ellipse(middle, top / 2 + side, middle, top / 2, 0, 0, Math.PI);
  ctx.lineTo(0, top / 2);
  ctx.lineTo(width, top / 2);
  ctx.closePath();
  ctx.clip();
  ctx.fillStyle = shade;
  ctx.fillRect(0, 0, width, top + side);
  ctx.fillStyle = mark;
  for (const left of [0.1, 0.42, 0.74]) ctx.fillRect(width * left, 0, width * 0.16, top + side);
  ctx.restore();

  // 윗면
  oval(ctx, middle, top / 2, width, top);
  fill(ctx, `rgb(${color})`);
  oval(ctx, middle, top / 2, width - 0.6, top - 0.6);
  stroke(ctx, shade, 0.6);
  oval(ctx, middle, top / 2, width * 0.66, top * 0.66);
  stroke(ctx, mark, Math.min(width / 24, 1));
  return image;
}

/** (x, y)는 칩 바닥의 가운데입니다. */
export function drawChip(ctx, color, x, y, width) {
  const { a, b } = ctx.getTransform();
  const zoom = Math.ceil(Math.hypot(a, b) * 4) / 4;
  const height = topHeight(width) + thickness(width);
  ctx.drawImage(chipImage(color, width, zoom), x - width / 2, y - height, width, height);
}

/** amount만큼 쌓은 칩 더미를 그리고 그 너비를 돌려줍니다.
 *
 * (x, y)는 바닥의 가운데, room은 더미가 차지해도 되는 너비입니다.
 */
export function drawPile(ctx, amount, x, y, width, room) {
  if (amount <= 0) return 0;
  const columns = countChips(amount);
  let gap = width + 1;
  if (columns.length > 1) {
    gap = Math.min(gap, (room - width) / (columns.length - 1)); // 좁으면 겹쳐 놓습니다.
  }
  const all = gap * (columns.length - 1) + width;
  for (const [index, { color, count }] of columns.entries()) {
    const left = x - all / 2 + width / 2 + index * gap;
    for (let level = 0; level < count; level++) {
      const lean = width < 15 ? 0 : [0, 1, 0, -1, 0][level % 5]; // 손으로 쌓은 것처럼 어긋나게
      drawChip(ctx, color, left + lean, y - level * thickness(width), width);
    }
  }
  return all;
}
