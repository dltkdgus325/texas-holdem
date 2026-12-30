/** 무작위로 고르기. 확인할 때는 random에 정해진 순서로 숫자를 주는 함수를 넣습니다. */
export class Rng {
  constructor(random = Math.random) {
    this.random = random; // 0 이상 1 미만의 숫자를 돌려주는 함수
  }

  chance(probability) {
    return this.random() < probability;
  }

  uniform(low, high) {
    return low + (high - low) * this.random();
  }

  choice(items) {
    return items[Math.floor(this.random() * items.length)];
  }

  /** 비중(weights)이 클수록 자주 나오게 하나를 고릅니다. */
  weighted(items, weights) {
    const pick = this.random() * weights.reduce((sum, weight) => sum + weight, 0);
    let passed = 0;
    for (const [index, weight] of weights.entries()) {
      passed += weight;
      if (pick < passed) return items[index];
    }
    return items.at(-1);
  }

  /** items의 앞쪽 count개를 무작위로 채웁니다. count를 안 적으면 전부 섞습니다. */
  shuffle(items, count = items.length) {
    for (let index = 0; index < count; index++) {
      const other = index + Math.floor(this.random() * (items.length - index));
      [items[index], items[other]] = [items[other], items[index]];
    }
    return items;
  }
}
