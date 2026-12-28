"""프로 선수들의 기록에서 pro_stats.json을 만듭니다.

python learn_pro.py phh-dataset-main.zip

기록: https://github.com/uoftcprg/phh-dataset (data/pluribus, 1만 판)
프로 선수 5명이 AI "플루리버스"와 친 판이며, 플루리버스가 한 행동은 배우지 않습니다.
기록 전체로 표를 만들기 전에, 80%로만 배워 나머지 20%를 얼마나 맞히는지도 보여 줍니다.
"""

import json
import os
import random
import re
import sys
import zipfile
from ast import literal_eval
from collections import Counter, defaultdict
from multiprocessing import Pool
from typing import NamedTuple, Optional

from cards import Card
from equity import starting_hand_rank, win_rate
from game import Hand, Player, View
from pro_ai import STATS_FILE, after_flop_key, before_flop_key, look_up, size_key, text

MACHINE = "Pluribus"
SAMPLES = 400
BLEND = 5  # 비슷한 기록이 이보다 적으면 더 넓은 상황의 평균을 더 많이 믿습니다.
ACTIONS = ("fold", "call", "raise")
_RANKS = {**{str(rank): rank for rank in range(2, 10)}, "T": 10, "J": 11, "Q": 12, "K": 13, "A": 14}
_SUITS = {"s": "♠", "h": "♥", "d": "♦", "c": "♣"}


class Choice(NamedTuple):
    """프로 한 명이 한 번 내린 결정."""

    group: str  # 같은 날 이어서 친 묶음
    player: str
    view: View
    key: tuple
    action: str  # 체크는 call로 셉니다.
    raise_to: Optional[int]


# ---- 기록 읽기 ----


def read_hands(file):
    """압축 파일에서 (이름, 내용) 목록을 읽습니다. 압축은 풀지 않습니다."""
    hands = []
    with zipfile.ZipFile(file) as archive:
        for name in archive.namelist():
            if "/data/pluribus/" in name and name.endswith(".phh"):
                lines = archive.read(name).decode().splitlines()
                fields = dict(line.split(" = ", 1) for line in lines if " = " in line)
                wanted = ("players", "actions", "finishing_stacks", "starting_stacks")
                hands.append((name, {key: literal_eval(fields[key]) for key in wanted}))
    return hands


def to_cards(letters):
    """"AhTd"를 카드 두 장으로 바꿉니다."""
    return [Card(_RANKS[r], _SUITS[s]) for r, s in zip(letters[::2], letters[1::2])]


class _FixedDeck:
    """기록에 적힌 순서대로 카드를 주는 덱."""

    def __init__(self, cards):
        self.cards = cards

    def deal(self, count):
        dealt, self.cards = self.cards[:count], self.cards[count:]
        return dealt


def replay(record):
    """기록된 판을 우리 게임의 규칙으로 다시 진행합니다. 끝난 Hand를 돌려줍니다."""
    actions = [action.split() for action in record["actions"]]
    cards = [c for a in actions if a[:2] == ["d", "dh"] for c in to_cards(a[3])]
    cards += [c for a in actions if a[:2] == ["d", "db"] for c in to_cards(a[2])]
    players = [Player(n, c) for n, c in zip(record["players"], record["starting_stacks"])]
    hand = Hand(players, len(players) - 1, 50, 100, _FixedDeck(cards))

    for who, what, *rest in actions:
        if who == "d" or what == "sm":  # 카드 나누기와 공개는 게임이 알아서 합니다.
            continue
        if hand.turn != int(who[1:]) - 1:
            raise ValueError("기록과 차례가 다릅니다.")
        if what == "f":
            hand.act("fold")
        elif what == "cc":
            hand.act("call" if hand.view().to_call > 0 else "check")
        else:
            hand.act("raise", int(rest[0]))
    return hand


def read_choices(job):
    """한 판에서 프로들이 내린 결정을 모읍니다."""
    name, record = job
    rng = random.Random(name)
    group = re.sub(r"\D", "", name.split("/")[-2])
    choices = []
    for seat, view, action, raise_to in replay(record).decisions:
        player = record["players"][seat]
        if player == MACHINE:
            continue
        if view.board:
            key = after_flop_key(view, win_rate(view.cards, view.board, 1, SAMPLES, rng))
        else:
            key = before_flop_key(view, starting_hand_rank(view.cards))
        action = "call" if action == "check" else action
        choices.append(Choice(group, player, view, key, action, raise_to))
    return choices


# ---- 표 만들기 ----


def make_stats(choices):
    counts = defaultdict(Counter)
    sizes = defaultdict(list)
    for choice in choices:
        for length in range(1, len(choice.key) + 1):
            counts[choice.key[:length]][choice.action] += 1
        if choice.action == "raise":
            view = choice.view
            added = choice.raise_to - view.bet - view.to_call
            sizes[size_key(view)].append(added / (view.pot + view.to_call))

    table = {}
    for key in sorted(counts, key=len):  # 넓은 상황부터 채웁니다.
        seen = counts[key]
        total = sum(seen.values())
        if len(key) > 1 and total < 3:
            continue  # 너무 드문 상황은 적지 않습니다. 찾을 때 넓은 상황을 쓰게 됩니다.
        wider = table.get(key[:-1])
        if wider is None:
            table[key] = [seen[action] / total for action in ACTIONS]
        else:
            table[key] = [
                (seen[action] + BLEND * share) / (total + BLEND)
                for action, share in zip(ACTIONS, wider)
            ]
    return {
        "행동": {text(key): [round(share, 3) for share in row] for key, row in table.items()},
        "크기": {
            text(key): [round(sorted(row)[int(len(row) * step / 40)], 2) for step in range(1, 40, 2)]
            for key, row in sizes.items()
        },
    }


def save(stats, file=STATS_FILE):
    """한 줄에 상황 하나씩 적습니다."""
    parts = []
    for title, table in stats.items():
        rows = ",\n".join(f"{json.dumps(k, ensure_ascii=False)}: {v}" for k, v in table.items())
        parts.append(f'"{title}": {{\n{rows}\n}}')
    file.write_text("{\n" + ",\n".join(parts) + "\n}\n", encoding="utf-8")


def match_rate(stats, choices):
    """프로가 실제로 한 행동을 AI도 고를 확률의 평균."""
    chances = [
        look_up(stats["행동"], choice.key)[ACTIONS.index(choice.action)] for choice in choices
    ]
    return sum(chances) / len(chances)


def check(choices):
    """기록의 80%로만 배워, 배우지 않은 20%에서 프로와 같은 행동을 하는지 봅니다."""
    groups = sorted({choice.group for choice in choices})
    hidden = set(random.Random(1).sample(groups, len(groups) // 5))
    stats = make_stats([choice for choice in choices if choice.group not in hidden])
    test = [choice for choice in choices if choice.group in hidden]
    print("배우지 않은 기록에서 프로와 같은 행동을 할 확률")
    for title, street in (("프리플랍", False), ("플랍부터", True)):
        part = [choice for choice in test if bool(choice.view.board) == street]
        print(f"  {title}: {match_rate(stats, part):.0%} (결정 {len(part):,}개)")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2:
        sys.exit("사용법: python learn_pro.py phh-dataset-main.zip")
    hands = read_hands(sys.argv[1])
    print(f"{len(hands):,}판을 읽었습니다. 결정마다 승률을 계산합니다. 1분쯤 걸립니다.")
    with Pool(max(1, (os.cpu_count() or 2) // 2)) as pool:
        choices = [c for found in pool.imap(read_choices, hands, chunksize=50) for c in found]
    print(f"프로들의 결정 {len(choices):,}개를 모았습니다.")

    check(choices)
    stats = make_stats(choices)
    save(stats)
    print(f"{STATS_FILE.name}에 상황 {len(stats['행동']):,}가지를 적었습니다.")


if __name__ == "__main__":
    main()
