"""AI끼리 대결시키고 통계를 냅니다.

python analyze.py                 성향 7가지의 대결
python analyze.py 참여율           참여율만 서로 다른 AI 7명의 대결
python analyze.py 공격성           공격성만 다른 대결
python analyze.py 블러프           블러프만 다른 대결
python analyze.py 프로             실제 프로 기록을 따라 치는 AI와 성향 7가지의 대결
python analyze.py GTO              GTO와 프로 AI와 성향 7가지의 대결
python analyze.py 참여율 70000     판 수를 직접 정하기 (많을수록 정확하고 오래 걸림)
"""

import os
import random
import sys
import time
from collections import Counter
from multiprocessing import Pool
from typing import NamedTuple

from cards import Deck
from game import Hand, Player
from gto_ai import GTO, make_ai
from play import BET_UNIT, pad
from pro_ai import PRO
from smart_ai import PERSONALITIES, Personality

START_CHIPS = 10_000
SMALL_BLIND, BIG_BLIND = 50, 100
SAMPLES = 150  # 많은 판을 돌리려고 실제 게임(1000번)보다 승률을 대충 계산합니다.
DEFAULT_HANDS = 42_000

# 실험마다 숫자 하나만 바꾸고 나머지는 "균형"에 가깝게 고정합니다.
EXPERIMENTS = {
    "참여율": [
        Personality(f"참여율 {value:.0%}", value, 0.55, 0.10)
        for value in (0.10, 0.18, 0.26, 0.34, 0.42, 0.50, 0.60)
    ],
    "공격성": [
        Personality(f"공격성 {value:.0%}", 0.26, value, 0.10)
        for value in (0.0, 0.15, 0.30, 0.45, 0.60, 0.80, 1.0)
    ],
    "블러프": [
        Personality(f"블러프 {value:.0%}", 0.26, 0.55, value)
        for value in (0.0, 0.05, 0.10, 0.20, 0.35, 0.50, 0.80)
    ],
}
LINEUPS = {
    "성향": PERSONALITIES,
    **EXPERIMENTS,
    "프로": [PRO, *PERSONALITIES],
    "GTO": [GTO, PRO, *PERSONALITIES],
}


# ---- 대결 ----


def play_hand(ais, deck_seed):
    """한 판을 치고 자리마다 (번 칩, 한 일)을 돌려줍니다. 버튼은 0번 자리입니다."""
    players = [Player(str(seat), START_CHIPS) for seat in range(len(ais))]
    hand = Hand(players, 0, SMALL_BLIND, BIG_BLIND, Deck(deck_seed), BET_UNIT)
    did = [Counter() for _ in ais]

    while hand.turn is not None:
        seat = hand.turn
        view = hand.view()
        action, raise_to = ais[seat].decide(view)
        if not view.board:
            if action in ("call", "raise"):
                did[seat]["참여"] = 1
            if action == "raise":
                did[seat]["프리플랍 레이즈"] = 1
        else:
            did[seat][action] += 1
            if view.to_call > 0:
                did[seat]["벳을 받음"] += 1
        hand.act(action, raise_to)

    profits = [player.chips - START_CHIPS for player in players]
    if sum(profits) != 0:
        raise AssertionError(f"칩 총량이 달라졌습니다. 카드 번호 {deck_seed}")
    for seat, player in enumerate(players):
        did[seat]["판"] = 1
        if hand.shown and not player.folded:
            did[seat]["쇼다운"] = 1
            did[seat]["참여한 쇼다운"] = did[seat]["참여"]
            did[seat]["쇼다운 승리"] = int(profits[seat] > 0)
            did[seat]["쇼다운 수익"] = profits[seat]
        else:
            did[seat]["그 외 수익"] = profits[seat]
    return profits, did


def play_group(job):
    """같은 카드로, 자리만 한 칸씩 옮기며 인원수만큼 되풀이합니다.

    모든 AI가 같은 자리와 같은 카드를 한 번씩 받으므로 카드 운이 많이 사라집니다.
    """
    personalities, group = job
    count = len(personalities)
    rng = random.Random(group)
    order = rng.sample(range(count), count)  # 누구 옆에 앉는지도 묶음마다 바꿉니다.
    ais = [make_ai(personality, rng, SAMPLES) for personality in personalities]

    totals = [0] * count
    did = [Counter() for _ in personalities]
    for shift in range(count):
        seated = [order[(seat + shift) % count] for seat in range(count)]
        profits, actions = play_hand([ais[index] for index in seated], group)
        for seat, index in enumerate(seated):
            totals[index] += profits[seat]
            did[index].update(actions[seat])
    return totals, did


# ---- 통계 ----


class Result(NamedTuple):
    name: str
    profit: float  # 100판당 번 빅블라인드(BB)
    error: float  # 오차. 진짜 값은 95% 확률로 profit ± error 안에 있습니다.
    did: Counter


def mean_and_error(values):
    """평균과 95% 오차 범위."""
    count = len(values)
    mean = sum(values) / count
    variance = sum((value - mean) ** 2 for value in values) / (count - 1)
    return mean, 1.96 * (variance / count) ** 0.5


def compete(personalities, hands, pool=None):
    """대결을 돌리고 AI마다 Result를 돌려줍니다."""
    count = len(personalities)
    jobs = [(personalities, group) for group in range(max(2, hands // count))]
    run = pool.imap_unordered(play_group, jobs, chunksize=20) if pool else map(play_group, jobs)

    group_profits = [[] for _ in personalities]
    did = [Counter() for _ in personalities]
    for totals, actions in run:
        for index in range(count):
            # 한 묶음에서 count판을 쳤으므로 100판당 BB로 바꿉니다.
            group_profits[index].append(totals[index] / BIG_BLIND / count * 100)
            did[index].update(actions[index])

    return [
        Result(personality.name.split(" (")[0], *mean_and_error(group_profits[index]), did[index])
        for index, personality in enumerate(personalities)
    ]


def percent(part, whole):
    return f"{part / whole:.0%}" if whole else "-"


def show_table(header, rows):
    widths = [14] + [17] * (len(header) - 1)
    for row in [header, *rows]:
        print("".join(pad(cell, width) for cell, width in zip(row, widths)).rstrip())


def show_results(results):
    ranked = sorted(results, key=lambda result: result.profit, reverse=True)

    print("\n[성적] 100판당 번 빅블라인드(BB)")
    rows = []
    for result in ranked:
        did = result.did
        per_100 = 100 / BIG_BLIND / did["판"]
        rows.append(
            (
                result.name,
                f"{result.profit:+.0f} ± {result.error:.0f}",
                f"{did['쇼다운 수익'] * per_100:+.0f}",
                f"{did['그 외 수익'] * per_100:+.0f}",
                percent(did["쇼다운 승리"], did["쇼다운"]),
            )
        )
    show_table(("이름", "전체 수익", "쇼다운 수익", "그 외 수익", "쇼다운 승률"), rows)

    print("\n[습관]")
    rows = []
    for result in ranked:
        did = result.did
        rows.append(
            (
                result.name,
                percent(did["참여"], did["판"]),
                percent(did["프리플랍 레이즈"], did["판"]),
                percent(did["raise"], did["raise"] + did["check"] + did["call"] + did["fold"]),
                percent(did["fold"], did["벳을 받음"]),
                percent(did["참여한 쇼다운"], did["참여"]),
            )
        )
    show_table(
        ("이름", "참여", "프리플랍 레이즈", "플랍 후 벳", "벳에 폴드", "참여 후 쇼다운"), rows
    )


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    words = sys.argv[1:]
    hands = int(words.pop()) if words and words[-1].isdecimal() else DEFAULT_HANDS
    title = words[0] if words else "성향"
    if title not in LINEUPS:
        sys.exit(f"{', '.join(LINEUPS)} 중에서 골라 주세요. 예: python analyze.py 참여율")
    personalities = LINEUPS[title]

    workers = max(1, (os.cpu_count() or 2) // 2)  # 컴퓨터가 느려지지 않게 절반만 씁니다.
    print(f"{title} 대결: 약 {hands:,}판을 돌립니다. 잠시 기다려 주세요.")
    start = time.perf_counter()
    with Pool(workers) as pool:
        results = compete(personalities, hands, pool)
    print(f"{results[0].did['판']:,}판, {time.perf_counter() - start:.0f}초")
    show_results(results)


if __name__ == "__main__":
    main()
