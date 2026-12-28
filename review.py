"""저장된 기록으로 내 행동을 복기합니다.

python review.py          가장 최근 게임을 판마다 자세히
python review.py 전체     지금까지 모든 게임의 습관과 아쉬운 결정

평가는 그때 내가 볼 수 있던 정보만으로 합니다. 이겼는지 졌는지는 보지 않습니다.
좋은 결정도 질 수 있고, 나쁜 결정도 이길 수 있기 때문입니다.
"""

import random
import sys
from typing import NamedTuple

import history
from equity import pot_odds, starting_hand_rank, win_rate
from smart_ai import needed_win_rate, play_range, strong_win_rate

GOOD, UNSURE, BAD = "좋음", "애매", "아쉬움"
STREETS = {0: "프리플랍", 3: "플랍", 4: "턴", 5: "리버"}

# analyze.py로 7만 판을 돌렸을 때 가장 많이 번 "정석" 성향을 기준으로 삼습니다.
LOOSENESS = 0.22
STANDARD = {"참여": 0.19, "프리플랍 레이즈": 0.11, "플랍 후 벳": 0.30, "벳에 폴드": 0.36}
# 상대 한 명이 벳에 폴드하는 비율. analyze.py에서 프로 AI는 다른 AI보다 자주 폴드했습니다.
FOLDS, PRO_FOLDS = 0.35, 0.50
MIN_HANDS = 30  # 이보다 적게 쳤으면 습관을 평가하지 않습니다.
SAMPLES = 2000

NOTE = "상대 패를 모른다고 보고 계산한 참고 기준이며, 유일한 정답은 아닙니다."


class Feedback(NamedTuple):
    number: int  # 몇 번째 판
    street: str
    cards: str  # 그때 보이던 카드. 예: 내 카드 K♦ 9♦   바닥 5♠ K♣ 3♥
    situation: str  # 예: 팟 474, 콜 324, 상대 3명
    action: str  # 내가 한 행동
    numbers: str  # 판단에 쓴 숫자
    level: str  # GOOD, UNSURE, BAD
    comment: str
    amount: int  # 걸려 있던 칩. 중요한 결정부터 보여 줄 때 씁니다.


# ---- 결정 하나 평가하기 ----


def review_hand(record):
    """한 판에서 내가 한 결정을 차례로 평가합니다."""
    folds = PRO_FOLDS if record.get("pro") else FOLDS
    return [_review(record["number"], decision, folds) for decision in record["decisions"]]


def _review(number, decision, folds):
    view = history.to_view(decision)
    action, raise_to = decision["action"], decision["raise_to"]
    judge = _judge_after_flop if view.board else _judge_before_flop
    numbers, level, comment = judge(view, action, raise_to, folds)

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
    return Feedback(
        number=number,
        street=STREETS[len(view.board)],
        cards=_cards_text(decision),
        situation=f"팟 {view.pot:,}, {bet}, 상대 {view.opponents}명",
        action=_action_text(view, action, raise_to, added),
        numbers=numbers,
        level=level,
        comment=comment,
        amount=added or view.pot,
    )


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


def _judge_before_flop(view, action, *_):
    rank = starting_hand_rank(view.cards)
    limit = play_range(view, LOOSENESS)
    numbers = f"시작 패 상위 {_percent(rank)}, 권장 범위 {_percent(limit)}"
    raised = view.raises > 0

    if action == "fold":
        if rank <= limit * 0.5:
            return numbers, BAD, "충분히 좋은 패입니다. 폴드하기에는 아깝습니다."
        if rank <= limit:
            return numbers, UNSURE, "권장 범위 안의 패라 들어가 볼 만했습니다."
        return numbers, GOOD, "권장 범위 밖의 패를 잘 버렸습니다."

    if action == "check":
        if rank <= limit * 0.5:
            return numbers, UNSURE, "좋은 패이니 레이즈로 팟을 키워 볼 만했습니다."
        return numbers, GOOD, "공짜로 플랍을 봤습니다."

    if action == "raise":
        # 이미 레이즈가 나온 뒤에는 훨씬 좋은 패로만 다시 레이즈합니다.
        good = limit * 0.3 if raised else limit
        if raised:
            numbers += f" (다시 레이즈는 {_percent(good)})"
        if rank <= good:
            if raised:
                return numbers, GOOD, "다시 레이즈할 만큼 아주 좋은 패입니다."
            return numbers, GOOD, "좋은 패로 먼저 주도권을 잡았습니다."
        if rank <= (limit if raised else limit * 1.5):
            advice = "콜이 무난합니다." if raised else "조금 넓게 들어갔습니다."
            return numbers, UNSURE, f"레이즈하기에는 살짝 모자란 패입니다. {advice}"
        return numbers, BAD, "레이즈하기에는 약한 패입니다. 폴드가 무난합니다."

    if rank <= limit:
        if not raised:
            return numbers, UNSURE, "들어갈 패는 맞습니다. 콜보다 레이즈가 보통 더 낫습니다."
        return numbers, GOOD, "콜 금액에 비해 충분히 좋은 패입니다."
    if pot_odds(view) < 0.15:
        win, need = _win_rate(view), needed_win_rate(view, LOOSENESS)
        if win >= need:
            numbers += f", 승률 {_percent(win)}, 콜 기준 {_percent(need)}"
            return numbers, GOOD, "패는 약하지만 팟에 비해 아주 싸서 볼 만합니다."
    if rank <= limit * 1.5:
        return numbers, UNSURE, "권장 범위를 살짝 벗어난 콜입니다."
    return numbers, BAD, "약한 패로 따라갔습니다. 이런 콜이 쌓이면 칩이 새어 나갑니다."


def _judge_after_flop(view, action, raise_to, folds):
    win = _win_rate(view)
    odds, need = pot_odds(view), needed_win_rate(view, LOOSENESS)
    strong = strong_win_rate(view)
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
                "팟 오즈는 넘지만 여유가 없습니다. 벳한 상대의 패는 보통 평균보다 셉니다."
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


def _win_rate(view):
    # 같은 상황은 언제 복기해도 같은 숫자가 나오도록 순서를 고정합니다.
    return win_rate(view.cards, view.board, view.opponents, SAMPLES, random.Random(0))


def _percent(value):
    return f"{max(value, 0.01):.0%}" if value > 0 else "0%"


# ---- 습관 ----


def habits(records):
    """(이름, 내 비율, 정석 비율) 목록. 해당하는 상황이 없었으면 내 비율은 None입니다."""
    before, after = [], []  # 판마다 프리플랍에서 한 행동들, 플랍 뒤의 결정들
    for record in records:
        before.append({d["action"] for d in record["decisions"] if not d["board"]})
        after += [d for d in record["decisions"] if d["board"]]
    facing_bet = [d["action"] for d in after if d["to_call"] > 0]

    mine = {
        "참여": _share([bool(actions & {"call", "raise"}) for actions in before]),
        "프리플랍 레이즈": _share(["raise" in actions for actions in before]),
        "플랍 후 벳": _share([d["action"] == "raise" for d in after]),
        "벳에 폴드": _share([action == "fold" for action in facing_bet]),
    }
    return [(name, mine[name], standard) for name, standard in STANDARD.items()]


def _share(values):
    return sum(values) / len(values) if values else None


def advice(records):
    """습관에서 고칠 만한 점."""
    if len(records) < MIN_HANDS:
        return [f"아직 {len(records)}판이라 습관은 참고만 하세요. {MIN_HANDS}판부터 조언합니다."]
    play, preflop_raise, bet, fold = (mine for _, mine, _ in habits(records))
    tips = []
    if play > 0.30:
        tips.append("너무 많은 판에 참여합니다. 약한 시작 패를 더 버려 보세요.")
    elif play < 0.10:
        tips.append("너무 적게 참여합니다. 상위 20% 패까지는 들어가 보세요.")
    if play > 0 and preflop_raise < play * 0.35:
        tips.append("들어갈 때 콜이 많습니다. 좋은 패라면 먼저 레이즈해 보세요.")
    if bet is not None and bet < 0.15:
        tips.append("플랍 뒤에 벳이 적습니다. 강한 패일 때 팟을 더 키워 보세요.")
    if fold is not None and fold > 0.55:
        tips.append("벳에 자주 물러납니다. 팟 오즈와 승률을 비교해 보세요.")
    elif fold is not None and fold < 0.20:
        tips.append("벳을 거의 다 받아 줍니다. 승률이 모자랄 때는 폴드해 보세요.")
    return tips or ["습관은 정석에 가깝습니다. 아쉬운 결정들을 살펴보세요."]


# ---- 글자로 보여 주기 ----


def show_feedback(item):
    print(f"  [{item.level}] {item.street} - {item.situation} -> {item.action}")
    print(f"      {item.cards}")
    print(f"      {item.numbers}")
    print(f"      {item.comment}")


def habit_lines(records):
    lines = []
    for name, mine, standard in habits(records):
        shown = "아직 없음" if mine is None else f"{mine:.0%}"
        lines.append(f"{name}: {shown} (정석 {standard:.0%})")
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
