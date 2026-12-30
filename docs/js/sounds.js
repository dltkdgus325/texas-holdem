/** 칩 부딪히는 소리. 소리 파일 없이 계산해서 만듭니다. (sounds.py) */

import { Rng } from "./rng.js";

const VOLUME = 0.5; // 전체 크기. 0이면 들리지 않고 1이 가장 큽니다.

// 칩에서 나는 여러 높이의 소리. [높이, 크기, 사라지는 데 걸리는 초]
const TONES = [
  [1300, 0.35, 0.012],
  [2900, 1.0, 0.01],
  [4700, 0.7, 0.007],
  [7300, 0.45, 0.004],
];

/** 칩 두 개가 부딪히는 짧은 소리. 부를 때마다 조금씩 다릅니다. */
function makeClack(context, rng) {
  const pitch = rng.uniform(0.9, 1.12);
  /** 부딪힌 지 seconds초 뒤의 소리. */
  const hit = (seconds) => {
    if (seconds < 0) return 0;
    let ring = rng.uniform(-1, 1) * Math.exp(-seconds / 0.0012); // 부딪히는 순간의 잡음
    for (const [tone, size, fade] of TONES) {
      ring += size * Math.exp(-seconds / fade) * Math.sin(2 * Math.PI * tone * pitch * seconds);
    }
    return ring;
  };

  // 단단한 칩은 한 번 더 살짝 튀므로 조금 뒤에 작은 소리를 더합니다.
  const again = rng.uniform(0.011, 0.018);
  const rate = context.sampleRate; // 1초를 이만큼 잘게 나눠 소리의 높낮이를 적습니다.
  const wave = Float32Array.from({ length: Math.floor(rate * 0.07) }, (_, step) => {
    const time = step / rate;
    return hit(time) + 0.35 * hit(time - again);
  });
  const loudest = wave.reduce((most, value) => Math.max(most, Math.abs(value)), 0);
  const sound = context.createBuffer(1, wave.length, rate);
  sound.copyToChannel(wave.map((value) => (value / loudest) * 0.8), 0);
  return sound;
}

/** 정해진 때에 칩 소리를 냅니다. 소리를 낼 수 없으면 조용히 넘어갑니다. */
export class ChipSounds {
  constructor() {
    this.on = true;
    this.waiting = []; // { time, size }
    this.clacks = [];
    this.context = null;
    this.rng = new Rng();
  }

  /** 브라우저는 화면을 한 번 누른 뒤에만 소리를 허락하므로, 누를 때마다 부릅니다. */
  wake() {
    if (this.context === null) {
      const Context = window.AudioContext ?? window.webkitAudioContext;
      if (!Context) return;
      this.context = new Context();
      this.clacks = Array.from({ length: 6 }, () => makeClack(this.context, this.rng));
    }
    if (this.context.state !== "running") this.context.resume().catch(() => {});
  }

  /** time에 소리를 내도록 예약합니다. */
  knock(time, size = 1) {
    this.waiting.push({ time, size });
  }

  /** 칩 여러 개가 차르륵 놓이는 소리. */
  pour(time, count) {
    for (let index = 0; index < Math.min(count, 7); index++) {
      this.knock(time + index * 34 + this.rng.uniform(0, 12), 0.6 - index * 0.05);
    }
  }

  update(now) {
    const due = this.waiting.filter(({ time }) => time <= now);
    if (!due.length) return;
    this.waiting = this.waiting.filter(({ time }) => time > now);
    // 다른 앱을 보고 돌아온 경우처럼 한참 지난 소리는 내지 않습니다.
    for (const { time, size } of due) if (now - time < 200) this.play(size);
  }

  play(size) {
    if (!this.on || this.context?.state !== "running") return;
    const source = this.context.createBufferSource();
    source.buffer = this.rng.choice(this.clacks);
    const volume = this.context.createGain();
    volume.gain.value = VOLUME * size * this.rng.uniform(0.8, 1);
    source.connect(volume).connect(this.context.destination);
    source.start();
  }
}
