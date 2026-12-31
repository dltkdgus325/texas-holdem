"""글자로 된 화면에서 직접 플레이합니다.

python play.py            6명이서 GTO 난이도로 시작
python play.py 8          8명이서 시작 (2~10명)
python play.py 8 어려움    난이도 정하기 (쉬움, 보통, 어려움, 프로, GTO)
python play.py 6 7        7번 게임 (카드를 섞은 순서가 항상 같음)
"""

import random
import sys
import time
from typing import NamedTuple
from unicodedata import east_asian_width

import history
from game import Player, Table
from gto_ai import GTO, make_ai
from pro_ai import PRO
from smart_ai import EASY, HARD, PERSONALITIES

ME = 0  # 내 자리 번호
START_CHIPS = 10_000  # 100BB
SMALL_BLIND, BIG_BLIND = 50, 100
BET_UNIT = 100  # 벳과 레이즈는 100, 200, 300처럼 100 단위로 겁니다.
DELAY = 0.4  # 한 줄씩 보여 주는 간격(초)
SAMPLES = 1000  # AI가 승률을 구할 때 카드를 깔아 보는 횟수

MIN_PLAYERS, MAX_PLAYERS = 2, 10  # 나를 포함한 인원


class Level(NamedTuple):
    note: str
    opponents: list  # 이 가운데서 뽑아 앉힙니다.


LEVELS = {
    "쉬움": Level("약한 패로도 많이 들어오고 벳은 드문 상대들입니다.", EASY),
    "보통": Level("성향이 제각각인 상대들입니다. 게임이 끝나면 공개합니다.", PERSONALITIES),
    "어려움": Level("좋은 패를 골라 강하게 벳하는 상대들입니다.", HARD),
    "프로": Level("실제 프로 선수들의 1만 판 기록을 따라 치는 상대들입니다.", [PRO]),
    "GTO": Level("균형 전략을 계산해 치는 상대들입니다. 약점을 찾기 어렵습니다.", [GTO]),
}
FIRST_LEVEL = "GTO"  # 따로 고르지 않았을 때의 난이도

HELP = """\
  c        체크 또는 콜
  f        폴드
  r 600    600으로 벳 또는 레이즈 (더 얹는 칩이 아니라 이번 라운드에 낸 칩의 합계, 100 단위)
  a        올인
  q        게임 그만하기
  콜, 체크, 폴드, 레이즈 600, 올인, 그만처럼 한글로 써도 됩니다."""

# 한글 입력 상태에서 같은 자판을 눌러도 알아듣습니다. 예: c 자리는 ㅊ
WORDS = {
    "c": "c", "ㅊ": "c",
    "f": "fold", "ㄹ": "fold", "폴드": "fold",
    "r": "raise", "ㄱ": "raise", "레이즈": "raise", "벳": "raise",
    "a": "all-in", "ㅁ": "all-in", "올인": "all-in",
    "q": "quit", "ㅂ": "quit", "그만": "quit",
    "체크": "check", "콜": "call",
}  # fmt: skip


class Quit(Exception):
    """플레이어가 그만하기를 골랐습니다."""


def parse_command(text, view):
    """입력한 글자를 (행동, 레이즈 금액)으로 바꿉니다.

    규칙에 맞는지는 game.py가 판단합니다. 여기서는 무슨 뜻인지만 알아냅니다.
    """
    text = text.strip().lower().replace(",", "")
    word = text.rstrip("0123456789 ")
    amount = text[len(word):].strip()
    command = WORDS.get(word)

    if command == "quit":
        raise Quit
    if command == "raise":
        if not amount.isdecimal():
            raise ValueError("금액도 함께 적어 주세요. 예: r 600")
        return "raise", int(amount)
    if command is None or amount:
        raise ValueError(f"무슨 뜻인지 모르겠어요. 이렇게 입력해 주세요.\n{HELP}")
    if command == "c":
        return ("call" if view.to_call > 0 else "check"), None
    if command == "all-in":
        if view.to_call == view.chips:  # 가진 칩을 다 내야 콜이 되는 경우
            return "call", None
        return "raise", view.max_raise_to
    return command, None


def pad(text, width):
    """한글은 두 칸을 차지하므로 그만큼 계산해 줄을 맞춥니다."""
    used = sum(2 if east_asian_width(letter) in "WF" else 1 for letter in text)
    return text + " " * (width - used)


def show_cards(cards):
    return " ".join(map(str, cards)) or "아직 없음"


def show_table(hand, view):
    print(f"\n  바닥: {show_cards(view.board)}   팟: {view.pot}")
    for seat, player in enumerate(hand.players):
        if not player.cards:  # 이미 탈락한 사람
            continue
        if player.folded:
            state = "폴드"
        elif player.chips == 0:
            state = "올인"
        else:
            state = f"칩 {player.chips}"
        bet = f"이번 라운드 {player.bet}" if player.bet else ""
        button = "(버튼)" if seat == hand.button else ""
        print(f"    {pad(player.name, 9)}{pad(state, 11)}{pad(bet, 18)}{button}".rstrip())
    print(f"  내 카드: {show_cards(view.cards)}")


def show_choices(view):
    if view.to_call == 0:
        choices = ["[c] 체크"]
    else:
        all_in = " (올인)" if view.to_call == view.chips else ""
        choices = [f"[c] 콜 {view.to_call}{all_in}", "[f] 폴드"]
    if view.min_raise_to is not None:
        choices += [f"[r 금액] {view.min_raise_to}~{view.max_raise_to}", "[a] 올인"]
    print("  " + "   ".join(choices))


def my_turn(hand):
    """올바른 행동을 입력할 때까지 물어봅니다."""
    view = hand.view()
    show_table(hand, view)
    while True:
        show_choices(view)
        try:
            hand.act(*parse_command(input("  > "), view))
            print()
            return
        except ValueError as error:
            print(f"  {error}")


def play_hand(hand, ais, delay):
    shown = 0
    while True:
        for line in hand.log[shown:]:
            print(line)
            time.sleep(delay)
        shown = len(hand.log)

        if hand.turn is None:
            return
        if hand.turn == ME:
            my_turn(hand)
        else:
            hand.act(*ais[hand.turn].decide(hand.view()))


def make_ais(count, seed, level=FIRST_LEVEL):
    """자리 번호마다 난이도에 맞는 AI를 앉힙니다."""
    choices = LEVELS[level].opponents
    rng = random.Random(f"{seed}-성향")
    personalities = []
    while len(personalities) < count - 1:  # 성향이 모자라면 처음부터 다시 뽑습니다.
        more = min(len(choices), count - 1 - len(personalities))
        personalities += rng.sample(choices, more)
    return {
        seat: make_ai(personality, random.Random(f"{seed}-AI{seat}"), SAMPLES)
        for seat, personality in enumerate(personalities, start=1)
    }


def play_game(count, seed, delay=DELAY, file=None, level=FIRST_LEVEL):
    """게임을 진행하고, 끝나면 상대들의 성향을 공개합니다.

    file을 정하면 끝난 판을 그 파일에 기록합니다.
    """
    ais = make_ais(count, seed, level)
    try:
        play_until_over(count, seed, ais, delay, file, level)
    except (Quit, KeyboardInterrupt, EOFError):
        print("\n게임을 마칩니다.")

    print("\n상대들의 성향은 이랬습니다.")
    for seat, ai in ais.items():
        print(f"  컴퓨터{seat}: {ai.personality.name}")
    if file is not None and file.exists():
        print("\n내 행동을 복기하려면: python review.py")


def play_until_over(count, seed, ais, delay, file=None, level=FIRST_LEVEL):
    """내가 탈락하거나 혼자 남을 때까지 진행합니다."""
    names = ["나"] + [f"컴퓨터{number}" for number in range(1, count)]
    players = [Player(name, START_CHIPS) for name in names]
    me = players[ME]
    table = Table(players, SMALL_BLIND, BIG_BLIND, BET_UNIT)

    print(f"텍사스 홀덤 {count}명, 시작 칩 {START_CHIPS}, 블라인드 {SMALL_BLIND}/{BIG_BLIND}")
    print(f"게임 번호: {seed}")
    print(f"난이도 {level}: {LEVELS[level].note}")
    print(f"\n내 차례에 입력하는 방법\n{HELP}")

    number = 0
    while me.chips > 0 and not table.is_over:
        number += 1
        before = me.chips
        print(f"\n===== {number}번째 판 =====")
        hand = table.new_hand(f"{seed}-{number}")
        play_hand(hand, ais, delay)
        if file is not None:
            history.save(file, history.hand_record(hand, ME, number, seed, level))

        print(f"\n이번 판 {me.chips - before:+}, 내 칩 {me.chips}")
        out = [p.name for p in players if p.cards and p.chips == 0]
        if out:
            print(f"탈락: {', '.join(out)}")

        if me.chips > 0 and not table.is_over:
            answer = input("Enter를 누르면 다음 판, q는 그만하기 > ")
            if WORDS.get(answer.strip().lower()) == "quit":
                raise Quit

    if me.chips > 0:
        print(f"\n{number}판 만에 모두 이겼습니다. 축하합니다!")
    else:
        print(f"\n{number}판 만에 탈락했습니다.")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    level = next((word for word in sys.argv[1:] if word in LEVELS), FIRST_LEVEL)
    numbers = [word for word in sys.argv[1:] if word not in LEVELS]
    try:
        count = int(numbers[0]) if numbers else 6
        seed = int(numbers[1]) if len(numbers) > 1 else random.randrange(10_000)
    except ValueError:
        count = 0
    if not MIN_PLAYERS <= count <= MAX_PLAYERS:
        sys.exit(
            f"인원은 {MIN_PLAYERS}~{MAX_PLAYERS} 사이 숫자로, 난이도는 {', '.join(LEVELS)} 중에서 "
            "적어 주세요. 예: python play.py 7 어려움"
        )

    play_game(count, seed, file=history.new_file(), level=level)


if __name__ == "__main__":
    main()
