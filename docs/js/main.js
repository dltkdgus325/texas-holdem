/** 버튼과 화면을 게임에 연결합니다. 여기서 모든 것이 시작됩니다. */

import {
  BIG_BLIND,
  LEVELS,
  MAX_PLAYERS,
  ME,
  MIN_PLAYERS,
  SMALL_BLIND,
  START_CHIPS,
} from "./levels.js";
import { gameReview, handReview, helpPage, logLine, tag } from "./pages.js";
import { loadStats } from "./pro_ai.js";
import { commas, signed } from "./review.js";
import { Session } from "./session.js";
import { clamp } from "./smart_ai.js";
import { ChipSounds } from "./sounds.js";
import { TableView } from "./table_view.js";

const DELAY = 800; // 한 장면을 보여 주는 시간(1000이면 1초)
const CHIP_STEP = 50; // 금액 막대와 +, - 버튼이 움직이는 단위
const FRESH_TIME = 350; // 내 차례가 된 뒤 잠깐 누를 수 없는 시간

const $ = (id) => document.getElementById(id);

const sounds = new ChipSounds();
const table = new TableView(document.querySelector("canvas"), sounds);

let level = "보통"; // 첫 화면에서 고른 난이도
let session = null;
let view = null; // 내 차례일 때 할 수 있는 행동
let raiseTo = null;
let nextStepAt = 0;
let skipping = false; // 내 차례까지 빨리 넘기는 중인지
let quitAsked = false;
let drawnLines = 0; // 화면의 기록에 이미 적은 줄 수

// ---- 화면 바꾸기 ----

function showScreen(name) {
  for (const id of ["start", "play", "end"]) $(id).hidden = id !== name;
  window.scrollTo(0, 0);
}

function openSheet(title, content) {
  $("sheet-title").textContent = title;
  $("sheet-body").replaceChildren(...content);
  if (!$("sheet").open) $("sheet").showModal();
  $("sheet-body").scrollTop = 0;
}

const openHelp = () => openSheet("하는 방법과 족보", helpPage());

// ---- 첫 화면 ----

function chooseLevel(name) {
  level = name;
  $("level-note").textContent = LEVELS[name].note;
  for (const button of $("levels").children) {
    button.setAttribute("aria-pressed", String(button.textContent === name));
  }
}

function showStart() {
  const saved = Session.load();
  $("resume").hidden = saved === null;
  if (saved !== null) {
    const { number, players } = saved;
    const chips = commas(players[ME].chips);
    $("resume").textContent = `이어서 하기 (${saved.level} ${players.length}명, ${number}판, 내 칩 ${chips})`;
    $("resume").onclick = () => begin(saved);
  }
  showScreen("start");
}

/** 프로 기록을 받은 다음 게임을 시작합니다. */
async function begin(newSession) {
  $("problem").textContent = "";
  try {
    await loadStats();
  } catch {
    $("problem").textContent = "게임에 필요한 파일을 받지 못했습니다. 인터넷을 확인하고 다시 눌러 주세요.";
    return;
  }
  session = newSession;
  drawnLines = 0;
  $("log").replaceChildren(tag("div", "lines"));
  showScreen("play");
  startHand();
  table.show(session);
}

function makeStartScreen() {
  $("rules").textContent =
    `시작 칩 ${commas(START_CHIPS)} · 블라인드 ${SMALL_BLIND}/${BIG_BLIND}`;
  for (const name of Object.keys(LEVELS)) {
    const button = tag("button", "", name);
    button.onclick = () => chooseLevel(name);
    $("levels").append(button);
  }
  for (let count = MIN_PLAYERS; count <= MAX_PLAYERS; count++) {
    const button = tag("button", "", `${count}명`);
    button.onclick = () => begin(new Session(count, level));
    $("counts").append(button);
  }
  chooseLevel(level);
}

// ---- 진행 ----

function startHand() {
  session.nextHand();
  nextStepAt = performance.now() + DELAY;
  refresh();
}

function act(action, amount = null) {
  session.act(action, amount);
  view = null;
  nextStepAt = performance.now() + DELAY;
  refresh();
}

/** 화면을 새로 고칠 때마다 불립니다. 시간이 되면 다음 장면으로 넘어갑니다. */
function tick(now) {
  if (session !== null) {
    if (session.myTurn || session.handOver) {
      skipping = false;
    } else if (skipping || now >= nextStepAt) {
      session.step();
      nextStepAt = now + DELAY;
      refresh();
    }
    table.update(now);
  }
  sounds.update(now);
  requestAnimationFrame(tick);
}

function endGame() {
  const { gameOver, number, players } = session;
  const { chips } = session.frame; // 도중에 그만둬도 화면에서 보던 칩과 같은 숫자
  let title = "게임을 마쳤습니다";
  if (gameOver) title = chips[ME] > 0 ? "모두 이겼습니다!" : "탈락했습니다";
  $("result").textContent = title;
  $("summary").textContent =
    `${number}번째 판까지 · 내 칩 ${commas(chips[ME])} (시작 ${commas(START_CHIPS)})`;
  $("opponents-title").textContent = `상대들의 성향 (난이도 ${session.level})`;
  $("opponents").replaceChildren(
    ...session.personalities.flatMap((choice, index) => [
      tag("dt", "", players[index + 1].name),
      tag("dd", "", choice.name),
    ]),
  );
  $("review-all").disabled = session.records.length === 0;
  const { records } = session;
  const finished = session;
  $("review-all").onclick = () => {
    const items = records.flatMap((record) => finished.review(record));
    openSheet(`전체 복기 (${records.length}판)`, gameReview(records, items));
  };
  session = null;
  view = null;
  Session.forget();
  showScreen("end");
}

// ---- 게임 화면의 버튼과 글자 ----

/** 게임이 바뀔 때마다 버튼과 글자를 맞춥니다. 테이블 그림은 table이 따로 그립니다. */
function refresh() {
  if (session.myTurn && view === null) {
    view = session.hand.view();
    raiseTo = view.minRaiseTo;
    $("controls").classList.add("fresh");
    setTimeout(() => $("controls").classList.remove("fresh"), FRESH_TIME);
  }
  $("title").textContent = `${session.number}번째 판 · ${session.level}`;
  askQuit(false);
  refreshLog();
  refreshControls();
}

function refreshLog() {
  const lines = $("log").firstChild;
  const fresh = session.log.slice(drawnLines);
  drawnLines = session.log.length;
  lines.append(...fresh.map(logLine));
  while (lines.childElementCount > 200) lines.firstChild.remove();
  $("log").scrollTop = $("log").scrollHeight;
}

function refreshControls() {
  const mine = view !== null;
  const canRaise = mine && view.minRaiseTo !== null;
  const over = session.handOver;
  for (const id of ["fold", "call"]) $(id).hidden = !mine;
  for (const id of ["amount", "raise"]) $(id).hidden = !canRaise;
  $("status").hidden = mine;
  $("next").hidden = mine;
  $("review").hidden = !over;
  table.preview = null;

  if (mine) {
    $("fold").disabled = view.toCall === 0; // 공짜로 체크할 수 있을 때
    const allIn = view.toCall === view.chips ? "올인 콜" : "콜";
    setLabel($("call"), view.toCall ? `${allIn} ${commas(view.toCall)}` : "체크", "C");
    if (canRaise) setRaise(raiseTo);
    return;
  }

  const status = $("status");
  status.className = "";
  if (over) {
    const change = session.players[ME].chips - session.chipsBefore;
    status.className = change > 0 ? "over won" : "over";
    status.textContent = `이번 판 ${signed(change)}`;
    $("review").disabled = session.records.at(-1).decisions.length === 0;
    setLabel($("next"), session.gameOver ? "결과 보기" : "다음 판", "Space");
    $("next").className = "blue";
  } else {
    const turn = session.caughtUp ? session.hand.turn : null;
    status.textContent = turn === null ? "" : `${session.players[turn].name}의 차례`;
    setLabel($("next"), "빨리 넘기기", "Space");
    $("next").className = "";
  }
}

const setLabel = (button, text, key) => button.replaceChildren(text, tag("kbd", "", key));

/** 다음 판, 결과 보기, 빨리 넘기기를 겸하는 버튼. */
function goNext() {
  if (session.gameOver) endGame();
  else if (session.handOver) startHand();
  else skipping = true;
}

/** 잘못 눌러 게임이 끝나지 않도록 두 번 눌러야 그만둡니다. */
function askQuit(asked) {
  quitAsked = asked;
  $("quit").textContent = asked ? "한 번 더" : "그만";
  $("quit").className = asked ? "red" : "";
}

function showSound() {
  $("sound").textContent = sounds.on ? "소리 켬" : "소리 끔";
}

function reviewHand() {
  const record = session.records.at(-1);
  openSheet(`${record.number}번째 판 복기`, handReview(record, session.review(record)));
}

// ---- 레이즈 금액 ----

/** 금액을 가능한 범위 안으로 맞추고 막대와 버튼에 보여 줍니다. */
function setRaise(amount) {
  const { minRaiseTo: low, maxRaiseTo: high } = view;
  raiseTo = clamp(Math.trunc(amount), low, high);
  // 막대의 왼쪽 부분에서 작은 금액을 더 세밀하게 고를 수 있게 합니다.
  const ratio = high > low ? Math.sqrt((raiseTo - low) / (high - low)) : 1;
  $("slider").value = ratio * 1000;
  $("slider").style.setProperty("--filled", `${ratio * 100}%`);
  $("slider").setAttribute("aria-valuetext", commas(raiseTo));
  let word = view.bet + view.toCall === 0 ? "벳" : "레이즈";
  if (raiseTo === high) word = "올인";
  setLabel($("raise"), `${word} ${commas(raiseTo)}`, "R");
}

/** 금액을 바꾸고, 걸게 될 칩을 테이블에 미리 보여 줍니다. */
function changeRaise(amount) {
  setRaise(amount);
  table.preview = raiseTo;
}

function slideRaise() {
  const { minRaiseTo: low, maxRaiseTo: high } = view;
  const ratio = $("slider").value / 1000;
  let amount = low + (high - low) * ratio ** 2;
  if (ratio > 0 && ratio < 1) amount = Math.round(amount / CHIP_STEP) * CHIP_STEP;
  changeRaise(amount);
}

function chooseShare(share) {
  if (share === "min") changeRaise(view.minRaiseTo);
  else if (share === "max") changeRaise(view.maxRaiseTo);
  else {
    // 콜한 뒤의 팟에서 share만큼 얹습니다. 1이면 팟만큼입니다.
    const { bet, toCall, pot } = view;
    changeRaise(bet + toCall + Number(share) * (pot + toCall));
  }
}

// ---- 누르기 ----

$("start-help").onclick = openHelp;
$("help").onclick = openHelp;
$("open-log").onclick = () => {
  const lines = tag("div", "lines", ...session.log.map(logLine));
  openSheet("기록", [lines]);
  $("sheet-body").scrollTop = $("sheet-body").scrollHeight;
};
$("sound").onclick = () => {
  sounds.on = !sounds.on;
  showSound();
};
$("quit").onclick = () => {
  if (quitAsked) endGame();
  else askQuit(true);
};
$("fold").onclick = () => act("fold");
$("call").onclick = () => act(view.toCall ? "call" : "check");
$("raise").onclick = () => act("raise", raiseTo);
$("next").onclick = goNext;
$("review").onclick = reviewHand;
$("again").onclick = showStart;
$("close").onclick = () => $("sheet").close();

$("slider").oninput = slideRaise;
$("less").onclick = () => changeRaise(raiseTo - CHIP_STEP);
$("more").onclick = () => changeRaise(raiseTo + CHIP_STEP);
for (const button of document.querySelectorAll("[data-share]")) {
  button.onclick = () => chooseShare(button.dataset.share);
}

/** 버튼에 마우스를 올리면 걸게 될 금액을 테이블에 미리 보여 줍니다. */
function previewOn(id, amount) {
  $(id).addEventListener("pointerenter", (event) => {
    if (event.pointerType === "mouse" && view !== null) table.preview = amount();
  });
  $(id).addEventListener("pointerleave", (event) => {
    if (event.pointerType === "mouse") table.preview = null;
  });
}
previewOn("call", () => (view.toCall ? view.bet + view.toCall : null));
previewOn("raise", () => raiseTo);
previewOn("amount", () => raiseTo);

const KEYS = { KeyF: "fold", KeyC: "call", KeyR: "raise", KeyV: "review", KeyM: "sound" };

document.addEventListener("keydown", (event) => {
  if (session === null || $("sheet").open || event.ctrlKey || event.metaKey || event.altKey) return;
  // 글자 대신 자판의 자리를 보므로 한글 입력 상태에서도 됩니다.
  let id = KEYS[event.code];
  if (event.code === "Space" || event.code === "Enter") {
    if (event.target.closest("button")) return; // Tab으로 고른 버튼이 눌립니다.
    id = "next";
  }
  if (!id) return;
  event.preventDefault();
  if (!event.repeat && !$(id).hidden) $(id).click();
});

document.addEventListener("pointerdown", (event) => {
  sounds.wake();
  if (quitAsked && event.target !== $("quit")) askQuit(false); // 다른 곳을 누르면 취소
});
// 마우스로 누른 버튼이 선택된 채로 남으면 Space가 그 버튼을 다시 누르게 됩니다.
document.addEventListener("click", (event) => {
  if (event.detail > 0) event.target.closest("button")?.blur();
});

$("play").addEventListener("wheel", (event) => {
  if (view === null || view.minRaiseTo === null || event.target.closest("#log")) return;
  changeRaise(raiseTo - Math.sign(event.deltaY) * BIG_BLIND);
}, { passive: true });

makeStartScreen();
showSound();
showStart();
loadStats().catch(() => {}); // 미리 받아 둡니다. 실패하면 시작할 때 다시 받습니다.
requestAnimationFrame(tick);
