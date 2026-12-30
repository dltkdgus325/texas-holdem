"""저장된 기록으로 내 행동을 복기합니다.

python review.py          가장 최근 게임을 판마다 자세히
python review.py 전체     지금까지 모든 게임의 습관과 아쉬운 결정

평가는 그때 내가 볼 수 있던 정보만으로 합니다. 이겼는지 졌는지는 보지 않습니다.
좋은 결정도 질 수 있고, 나쁜 결정도 이길 수 있기 때문입니다.
"""

import random
import sys
from math import prod
from typing import NamedTuple, Optional

import history
from equity import pot_odds, starting_hand_rank
from pro_ai import before_flop_key, load_stats, look_up, place
from ranges import likely_hands, win_rate_against

GOOD, UNSURE, BAD = "좋음", "애매", "아쉬움"
STREETS = {0: "프리플랍", 3: "플랍", 4: "턴", 5: "리버"}

# 프리플랍은 같은 자리에서 프로들이 한 행동과 비교합니다. 이만큼 자주 하면 좋은 행동,
# 이보다 드물면 아쉬운 행동으로 봅니다.
OFTEN, RARELY = 0.35, 0.10

# 플랍부터는 상대의 행동을 보고 패를 좁혀 승률을 구하고(ranges.py), 아래 기준과 비교합니다.
# 네 난이도의 AI끼리 2만 판을 치게 해서, 실제로 칩을 벌기 시작한 승률로 정했습니다.
# 콜한 뒤에도 벳이 더 나올 수 있으면 승률이 팟 오즈보다 이만큼 높아야 이득입니다.
CHEAP_CALL, MORE_BETS = 0.03, 0.10  # 프리플랍의 아주 싼 콜, 플랍과 턴의 콜
BET_FROM, RAISE_FROM = 0.60, 0.70  # 먼저 벳할 만한 승률, 상대의 벳에 레이즈할 만한 승률

# 습관의 기준. 7만 판을 돌렸을 때 가장 많이 번 "정석" 성향이 플랍 뒤에 벳하는 비율과
# 벳에 폴드하는 비율입니다.
BETS, BET_FOLDS = 0.30, 0.36
# 상대 한 명이 플랍부터 벳에 폴드하는 비율. 난이도마다 (둘이서 칠 때, 여럿이서 칠 때)를
# 수만 판 돌려 쟀습니다.
FOLDS = {
    "쉬움": (0.30, 0.50),
    "보통": (0.40, 0.30),
    "어려움": (0.45, 0.30),
    "프로": (0.60, 0.50),
}
MIN_HANDS = 30  # 이보다 적게 쳤으면 습관을 평가하지 않습니다.
SAMPLES = 2000

NOTE = (
    "프리플랍은 프로 기록과 비교하고, 플랍부터는 상대의 행동으로 패를 짐작해 승률을 구합니다. "
    "참고 기준이며, 유일한 정답은 아닙니다."
)
PLACES = {"0": "버튼", "SB": "스몰블라인드", "BB": "빅블라인드"}


class Feedback(NamedTuple):
    number: int  # 몇 번째 판
    street: str
    cards: str  # 그때 보이던 카드. 예: 내 카드 K♦ 9♦   바닥 5♠ K♣ 3♥
    situation: str  # 예: 버튼, 팟 474, 콜 324, 상대 3명
    action: str  # 내가 한 행동
    numbers: str  # 판단에 쓴 숫자
    level: str  # GOOD, UNSURE, BAD
    comment: str
    amount: int  # 걸려 있던 칩. 중요한 결정부터 보여 줄 때 씁니다.


# ---- 결정 하나 평가하기 ----


def review_hand(record):
    """한 판에서 내가 한 결정을 차례로 평가합니다."""
    # 난이도가 생기기 전의 기록에는 상대가 프로 AI인지만 적혀 있습니다.
    difficulty = record.get("level") or ("프로" if record.get("pro") else "보통")
    return [_review(record["number"], d, difficulty) for d in record["decisions"]]


def _review(number, decision, difficulty):
    view = history.to_view(decision)
    folds = FOLDS[difficulty][view.seats > 2]
    action, raise_to = decision["action"], decision["raise_to"]
    judge = _judge_after_flop if view.board else _judge_before_flop
    numbers, level, comment = judge(view, decision, folds)

    added = 0  # 이 행동으로 낸 칩
    if action == "call":
        added = view.to_call
    elif action == "raise":
        added = raise_to - view.bet
        size = (added - view.to_call) / (view.pot + view.to_call)
        if level == GOOD and size > 2.5:
            level = UNSURE
            comment = (
                f"들어갈 만한 패지만 팟의 {size:.0f}배를 얹었습니다. "
                "너무 크면 약한 패는 다 폴드하고 센 패만 남습니다."
            )

    bet = f"콜 {view.to_call:,}" if view.to_call else "낼 칩 없음"
    situation = f"팟 {view.pot:,}, {bet}, 상대 {view.opponents}명"
    if not view.board and "position" in decision:
        situation = f"{_place_text(view)}, {situation}"
    return Feedback(
        number=number,
        street=STREETS[len(view.board)],
        cards=_cards_text(decision),
        situation=situation,
        action=_action_text(view, action, raise_to, added),
        numbers=numbers,
        level=level,
        comment=comment,
        amount=added or view.pot,
    )


def _place_text(view):
    return PLACES.get(place(view.position, view.seats), f"버튼 {view.position}칸 앞")


def _cards_text(decision):
    text = "내 카드 " + " ".join(decision["cards"])
    if decision["board"]:
        text += "   바닥 " + " ".join(decision["board"])
    return text


def _action_text(view, action, raise_to, added):
    if action == "raise":
        word = "벳" if view.bet + view.to_call == 0 else "레이즈"
        text = f"{word} {raise_to:,}"
    elif action == "call":
        text = f"콜 {added:,}"
    else:
        text = {"fold": "폴드", "check": "체크"}[action]
    return text + (" (올인)" if added == view.chips else "")


def pro_shares(decision):
    """비슷한 상황에서 프로들이 폴드, 콜(체크), 레이즈한 비율."""
    view = history.to_view(decision)
    seat = place(view.position, view.seats)
    if view.raises == 0 and seat != "BB":
        # 프로 기록에는 레이즈 없이 콜만 하고 들어온 사람이 드뭅니다. 그런 사람이 있으면
        # 이겨야 할 상대가 그만큼 많으므로, 한 명마다 한 칸 앞자리로 여깁니다.
        callers = view.opponents - (1 if seat == "SB" else view.position + 2)
        if callers > 0:
            spot = callers if seat == "SB" else view.position + callers
            view = view._replace(position=spot, seats=spot + 3)

    key = before_flop_key(view, starting_hand_rank(view.cards))
    if "position" not in decision:
        key = key[:3]  # 예전 기록에는 자리가 없으므로 모든 자리의 평균을 봅니다.
    fold, call, raise_ = look_up(load_stats()["행동"], key)
    if view.min_raise_to is None:  # 레이즈할 수 없으면 콜이 가장 센 행동입니다.
        return fold, call + raise_, 0
    return fold, call, raise_


def _judge_before_flop(view, decision, _):
    action = decision["action"]
    fold, call, raise_ = pro_shares(decision)
    passive = "콜" if view.to_call else "체크"
    shares = sorted(((fold, "폴드"), (call, passive), (raise_, "레이즈")), reverse=True)
    numbers = f"시작 패 상위 {_percent(starting_hand_rank(view.cards))}, 프로 기록: "
    numbers += ", ".join(f"{name} {share:.0%}" for share, name in shares if share >= 0.01)

    if action == "fold":
        if fold >= OFTEN:
            return numbers, GOOD, "프로들도 이 상황에서 자주 버리는 패입니다."
        if fold >= RARELY:
            return numbers, UNSURE, "프로들은 들어갈 때가 더 많은 패입니다."
        return numbers, BAD, "프로들은 거의 버리지 않는 패입니다. 폴드하기에는 아깝습니다."

    if action == "check":
        if call >= OFTEN:
            return numbers, GOOD, "공짜로 플랍을 봤습니다."
        return numbers, UNSURE, "좋은 패이니 레이즈로 팟을 키워 볼 만했습니다."

    if action == "raise":
        if raise_ >= OFTEN:
            return numbers, GOOD, "프로들도 이 상황에서 자주 레이즈하는 패입니다."
        if raise_ >= RARELY:
            return numbers, UNSURE, "프로들은 가끔만 레이즈하는 패입니다."
        if call >= OFTEN:
            advice = "콜이 무난합니다." if view.to_call else "체크가 무난합니다."
            return numbers, UNSURE, f"레이즈하기에는 살짝 모자란 패입니다. {advice}"
        return numbers, BAD, "레이즈하기에는 약한 패입니다. 폴드가 무난합니다."

    if call >= OFTEN:
        return numbers, GOOD, "프로들도 이 상황에서 자주 콜하는 패입니다."
    if raise_ >= OFTEN:
        return numbers, UNSURE, "들어갈 패는 맞습니다. 콜보다 레이즈가 보통 더 낫습니다."
    if pot_odds(view) < 0.15:
        win, need = _win_rate(view, decision), _needed_win_rate(view)
        if win >= need:
            numbers += f", 승률 {_percent(win)}, 콜 기준 {_percent(need)}"
            return numbers, GOOD, "패는 약하지만 팟에 비해 아주 싸서 볼 만합니다."
    if call + raise_ >= RARELY:
        return numbers, UNSURE, "프로들은 폴드할 때가 더 많은 패입니다."
    return numbers, BAD, "약한 패로 따라갔습니다. 이런 콜이 쌓이면 칩이 새어 나갑니다."


def _judge_after_flop(view, decision, folds):
    action, raise_to = decision["action"], decision["raise_to"]
    win = _win_rate(view, decision)
    odds, need = pot_odds(view), _needed_win_rate(view)
    strong = RAISE_FROM if view.to_call > 0 else BET_FROM
    numbers = f"내 승률 {_percent(win)}"
    if view.to_call > 0:
        numbers += f", 팟 오즈 {_percent(odds)}, 콜 기준 {_percent(need)}"
    else:
        numbers += f", 벳 기준 {_percent(strong)}"

    if action == "check":
        if win >= strong:
            return numbers, UNSURE, "강한 패입니다. 벳해서 팟을 키울 기회였습니다."
        return numbers, GOOD, "벳하기에는 모자란 패라 체크가 무난합니다."

    if action == "fold":
        if win >= need + 0.1:
            return numbers, BAD, "콜할 만한 승률이었는데 폴드했습니다."
        if win >= need:
            return numbers, UNSURE, "콜 기준을 조금 넘은 폴드입니다. 콜도 괜찮았습니다."
        return numbers, GOOD, "승률이 모자랄 때 잘 물러났습니다."

    if action == "call":
        if win >= strong and view.min_raise_to is not None:
            return numbers, UNSURE, "콜도 좋지만, 레이즈로 더 받아 낼 만큼 강한 패입니다."
        if win >= need:
            return numbers, GOOD, "콜 금액에 비해 승률이 충분합니다."
        if win >= odds:
            return numbers, UNSURE, (
                "팟 오즈는 넘지만 여유가 없습니다. 뒤에 벳이 더 나오면 손해 보기 쉽습니다."
            )
        return numbers, BAD, "승률이 팟 오즈보다 낮습니다. 폴드가 이득입니다."

    if win >= strong:
        return numbers, GOOD, "강한 패로 팟을 잘 키웠습니다."
    if view.to_call > 0:
        if win >= need:
            return numbers, UNSURE, "콜은 충분하지만 레이즈하기에는 살짝 모자랍니다."
        return numbers, BAD, "상대가 벳했는데 약한 패로 레이즈했습니다. 폴드가 무난합니다."
    if win >= 1 / (view.opponents + 1):
        return numbers, UNSURE, (
            "중간쯤 되는 패로 한 벳입니다. 약한 패는 폴드하고 센 패만 콜할 수 있습니다."
        )
    # 벳에 상대가 폴드하는 비율이 이보다 높아야 블러프가 이득입니다.
    size = raise_to - view.bet
    comment = f"약한 패로 한 벳입니다. 상대가 {_percent(size / (view.pot + size))} 넘게"
    comment += f" 모두 폴드해야 이득인데, 이 AI들은 한 명이 {_percent(folds)}쯤 폴드합니다."
    return numbers, (BAD if view.opponents > 1 else UNSURE), comment


def _needed_win_rate(view):
    """콜이 이득이 되는 승률."""
    # 리버이거나 누군가 올인해서 더 걸 일이 없으면 팟 오즈만 넘으면 됩니다.
    if len(view.board) == 5 or view.min_raise_to is None:
        return pot_odds(view)
    return pot_odds(view) + (MORE_BETS if view.board else CHEAP_CALL)


def _win_rate(view, decision):
    opponents = [
        likely_hands(view.cards, view.board, actions, view.seats)
        for actions in decision.get("others") or _guess_others(view)
    ]
    # 같은 상황은 언제 복기해도 같은 숫자가 나오도록 순서를 고정합니다.
    return win_rate_against(view.cards, view.board, opponents, SAMPLES, random.Random(0))


def _guess_others(view):
    """상대의 행동을 적지 않던 예전 기록에서, 알 수 있는 만큼만 되살립니다."""
    shown = len(view.board)
    others = [[(0, "call", 1)] if shown else [] for _ in range(view.opponents)]
    if view.raises > 0:
        others[0].append((shown, "raise", view.raises - 1))
    return others


def _percent(value):
    return f"{max(value, 0.01):.0%}" if value > 0 else "0%"


# ---- 습관 ----


class Habit(NamedTuple):
    name: str
    mine: Optional[float]  # 해당하는 상황이 없었으면 None
    standard: float
    source: str  # 누구와 비교하는지


def habits(records):
    """내 습관과 비교할 기준.

    프리플랍은 내가 받은 패와 자리에서 프로라면 어땠을지와 비교합니다. 그래서 좋은 패가
    적게 온 날에는 기준도 함께 낮아집니다.
    """
    played, raised, pro_played, pro_raised, after = [], [], [], [], []
    for record in records:
        before = [d for d in record["decisions"] if not d["board"]]
        actions = {d["action"] for d in before}
        played.append(bool(actions & {"call", "raise"}))
        raised.append("raise" in actions)

        shares = [pro_shares(d) for d in before]
        # 첫 결정에서 폴드도 체크도 하지 않아야 참여한 것입니다.
        first = before[0]["to_call"] if before else 0
        pro_played.append((shares[0][2] + (shares[0][1] if first else 0)) if before else 0)
        pro_raised.append(1 - prod(1 - share[2] for share in shares))
        after += [d for d in record["decisions"] if d["board"]]
    facing_bet = [d["action"] for d in after if d["to_call"] > 0]

    return [
        Habit("참여", _share(played), _share(pro_played), "프로"),
        Habit("프리플랍 레이즈", _share(raised), _share(pro_raised), "프로"),
        Habit("플랍 후 벳", _share([d["action"] == "raise" for d in after]), BETS, "정석"),
        Habit("벳에 폴드", _share([a == "fold" for a in facing_bet]), BET_FOLDS, "정석"),
    ]


def _share(values):
    return sum(values) / len(values) if values else None


def advice(records):
    """습관에서 고칠 만한 점."""
    if len(records) < MIN_HANDS:
        return [f"아직 {len(records)}판이라 습관은 참고만 하세요. {MIN_HANDS}판부터 조언합니다."]
    found = habits(records)
    play, preflop_raise, bet, fold = (habit.mine for habit in found)
    pro_play = found[0].standard
    tips = []
    if play > pro_play + 0.10:
        tips.append("프로보다 많은 판에 참여합니다. 약한 시작 패를 더 버려 보세요.")
    elif play < pro_play - 0.10:
        tips.append("프로보다 적게 참여합니다. 버튼에 가까울수록 더 넓게 들어가 보세요.")
    if play > 0 and preflop_raise < play * 0.35:
        tips.append("들어갈 때 콜이 많습니다. 좋은 패라면 먼저 레이즈해 보세요.")
    if bet is not None and bet < 0.15:
        tips.append("플랍 뒤에 벳이 적습니다. 강한 패일 때 팟을 더 키워 보세요.")
    if fold is not None and fold > 0.55:
        tips.append("벳에 자주 물러납니다. 팟 오즈와 승률을 비교해 보세요.")
    elif fold is not None and fold < 0.20:
        tips.append("벳을 거의 다 받아 줍니다. 승률이 모자랄 때는 폴드해 보세요.")
    return tips or ["습관은 기준에 가깝습니다. 아쉬운 결정들을 살펴보세요."]


# ---- 글자로 보여 주기 ----


def show_feedback(item):
    print(f"  [{item.level}] {item.street} - {item.situation} -> {item.action}")
    print(f"      {item.cards}")
    print(f"      {item.numbers}")
    print(f"      {item.comment}")


def habit_lines(records):
    lines = []
    for name, mine, standard, source in habits(records):
        shown = "아직 없음" if mine is None else f"{mine:.0%}"
        lines.append(f"{name}: {shown} ({source} {standard:.0%})")
    return lines


def worst_first(items):
    """아쉬운 결정만, 걸린 칩이 큰 것부터."""
    return sorted((i for i in items if i.level == BAD), key=lambda i: -i.amount)


def show_habits(records):
    print(f"\n===== 습관 ({len(records)}판) =====")
    for line in habit_lines(records):
        print(f"  {line}")
    for tip in advice(records):
        print(f"  * {tip}")


def show_hand(record):
    cards, board = " ".join(record["cards"]), " ".join(record["board"]) or "없음"
    print(f"\n===== {record['number']}번째 판: {record['profit']:+,} =====")
    print(f"  내 카드 {cards}, 바닥 {board}")
    for item in review_hand(record):
        show_feedback(item)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    files = history.files()
    if not files:
        sys.exit("아직 기록이 없습니다. 게임을 한 판 이상 끝내면 저장됩니다.")

    if sys.argv[1:] == ["전체"]:
        records = [record for file in files for record in history.load(file)]
        print(f"게임 {len(files)}번, {len(records)}판, 합계 {sum(r['profit'] for r in records):+,}")
        worst = worst_first(i for record in records for i in review_hand(record))
        print(f"\n===== 아쉬운 결정 {len(worst)}개 중 큰 것부터 =====")
        for item in worst[:10]:
            print(f"  ({item.number}번째 판)")
            show_feedback(item)
    else:
        records = history.load(files[-1])
        print(f"기록 파일: {files[-1].name}")
        for record in records:
            show_hand(record)
    show_habits(records)
    print(f"\n{NOTE}")


if __name__ == "__main__":
    main()
