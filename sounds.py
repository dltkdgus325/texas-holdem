"""칩 부딪히는 소리. 소리 파일 없이 계산해서 만듭니다."""

import math
import random
from array import array

import pygame

RATE = 44_100  # 1초를 이만큼 잘게 나눠 소리의 높낮이를 적습니다.
VOLUME = 0.5  # 전체 크기. 0이면 들리지 않고 1이 가장 큽니다.

# 칩에서 나는 여러 높이의 소리. (높이, 크기, 사라지는 데 걸리는 초)
TONES = ((1300, 0.35, 0.012), (2900, 1.0, 0.010), (4700, 0.7, 0.007), (7300, 0.45, 0.004))


def make_clack(rng):
    """칩 두 개가 부딪히는 짧은 소리. 부를 때마다 조금씩 다릅니다."""
    pitch = rng.uniform(0.9, 1.12)

    def hit(seconds):
        """부딪힌 지 seconds초 뒤의 소리."""
        if seconds < 0:
            return 0
        ring = sum(
            size * math.exp(-seconds / fade) * math.sin(2 * math.pi * tone * pitch * seconds)
            for tone, size, fade in TONES
        )
        return ring + rng.uniform(-1, 1) * math.exp(-seconds / 0.0012)  # 부딪히는 순간의 잡음

    # 단단한 칩은 한 번 더 살짝 튀므로 조금 뒤에 작은 소리를 더합니다.
    again = rng.uniform(0.011, 0.018)
    times = [step / RATE for step in range(int(RATE * 0.07))]
    wave = [hit(time) + 0.35 * hit(time - again) for time in times]
    loudest = max(map(abs, wave))
    return array("h", (int(value / loudest * 26_000) for value in wave))


class ChipSounds:
    """정해진 때에 칩 소리를 냅니다. 스피커가 없으면 조용히 넘어갑니다."""

    def __init__(self):
        self.on = True
        self.waiting = []  # (소리 낼 시각, 크기)
        self.clacks = []
        self.random = random.Random()  # 카드를 섞는 순서와는 상관없습니다.
        if pygame.mixer.get_init():
            pygame.mixer.set_num_channels(16)
            rng = random.Random(1)
            self.clacks = [pygame.mixer.Sound(buffer=make_clack(rng)) for _ in range(6)]

    def knock(self, time, size=1.0):
        """time에 소리를 내도록 예약합니다."""
        self.waiting.append((time, size))

    def pour(self, time, count):
        """칩 여러 개가 차르륵 놓이는 소리."""
        for index in range(min(count, 7)):
            self.knock(time + index * 34 + self.random.uniform(0, 12), 0.6 - index * 0.05)

    def update(self, now):
        due = [size for time, size in self.waiting if time <= now]
        self.waiting = [(time, size) for time, size in self.waiting if time > now]
        if self.on:
            for size in due:
                self.play(size)

    def play(self, size):
        if self.clacks:
            clack = self.random.choice(self.clacks)
            channel = clack.play()
            if channel is not None:  # 한꺼번에 너무 많은 소리가 나면 건너뜁니다.
                channel.set_volume(VOLUME * size * self.random.uniform(0.8, 1))


def prepare():
    """창을 띄우기 전에 부릅니다. 버튼을 누르면 바로 소리가 나도록 짧게 끊어 보냅니다."""
    try:
        pygame.mixer.init(RATE, -16, 1, 512, allowedchanges=0)
    except pygame.error:
        pass  # 소리를 낼 수 없는 컴퓨터에서도 게임은 됩니다.
