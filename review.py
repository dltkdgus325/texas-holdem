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
from gto_ai import strategy
from pro_ai import place
from ranges import likely_hands, win_rate_against

GOOD, UNSURE, BAD = "좋음", "애매", "아쉬움"
STREETS = {0: "프리플랍", 3: "플랍", 4: "턴", 5: "리버"}

# 같은 상황에서 GTO(균형 전략)가 고르는 비율과 비교합니다. 이만큼 자주 하면 좋은 행동,
# 이보다 드물면 아쉬운 행동으로 봅니다.
OFTEN, RARELY = 0.35, 0.10
MIN_HANDS = 30  # 이보다 적게 쳤으면 습관을 평가하지 않습니다.
SAMPLES = 2000

NOTE = (
    "같은 상황에서 GTO(균형 전략)가 고르는 비율과 비교합니다. 비슷한 상황을 묶어 계산한 "
    "근사이고, 승률은 상대의 행동으로 패를 짐작해 구합니다."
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
    gto = record.get("level") == "GTO"  # 상대들이 GTO AI인지
    return [_review(record["number"], decision, gto) for decision in record["decisions"]]


def _review(number, decision, gto):
    view = history.to_view(decision)
    action, raise_to = decision["action"], decision["raise_to"]
    numbers, level, comment = _judge(view, decision, gto)
    added = {"call": view.to_call, "raise": (raise_to or 0) - view.bet}.get(action, 0)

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


def gto_shares(view):
    """이 상황에서 GTO가 폴드, 콜(체크), 레이즈(벳)하는 비율."""
    fold = stay = more = 0
    for (action, _), share in strategy(view):
        if action == "fold":
            fold += share
        elif action == "raise":
            more += share
        else:
            stay += share
    return fold, stay, more


def _judge(view, decision, gto):
    """(판단에 쓴 숫자, 평가, 이유)를 돌려줍니다."""
    action, raise_to = decision["action"], decision["raise_to"]
    words = _words(view)
    shares = dict(zip(words, gto_shares(view)))
    mine = words[{"fold": 0, "raise": 2}.get(action, 1)]  # 내가 한 행동의 이름
    best = max(words, key=shares.get)

    numbers = "GTO: " + ", ".join(_strategy_text(view))
    if view.board:
        win = _win_rate(view, decision, gto)
        numbers += f" / 내 승률 {_percent(win)}"
        if view.to_call > 0:
            numbers += f", 팟 오즈 {_percent(pot_odds(view))}"
    else:
        win = None
        numbers += f" / 시작 패 상위 {_percent(starting_hand_rank(view.cards))}"

    share = shares[mine]
    if share >= OFTEN:
        often = "거의 항상" if share >= 0.9 else "자주"
        most = _biggest_raise(view)
        if action == "raise" and raise_to > 2 * most:
            return numbers, UNSURE, (
                f"{mine}할 만한 패지만 GTO는 커도 {most:,}쯤 겁니다. "
                "너무 크면 약한 패는 다 폴드하고 센 패만 남습니다."
            )
        comment = f"GTO도 이 상황에서 {often} {mine}하는 패입니다."
        level = GOOD
    elif share >= RARELY:
        comment = f"GTO도 가끔 {mine}하지만, {best}할 때가 더 많은 패입니다."
        level = UNSURE
    else:
        comment = f"GTO는 거의 {mine}하지 않는 패입니다. 보통 {best}합니다."
        level = BAD
    return numbers, level, f"{comment} {_reason(view, action, words.index(best), level, win)}".strip()


def _words(view):
    """이 상황에서 폴드, 콜, 레이즈를 부르는 이름."""
    bet = "벳" if view.bet + view.to_call == 0 else "레이즈"
    return "폴드", "콜" if view.to_call else "체크", bet


def _strategy_text(view):
    """GTO의 행동과 비율을 자주 하는 것부터. 예: 벳 600(62%), 체크(38%)"""
    words = dict(zip(("fold", "call", "raise"), _words(view)), check="체크")
    found = {}  # 팟이 작으면 작은 벳과 큰 벳의 금액이 같을 수 있어 이름이 같으면 더합니다.
    for (action, amount), share in strategy(view):
        name = words[action]
        if action == "raise":
            name = "올인" if amount >= view.bet + view.at_risk else f"{name} {amount:,}"
        found[name] = found.get(name, 0) + share
    order = sorted(found.items(), key=lambda item: -item[1])
    return [f"{name}({share:.0%})" for name, share in order if share >= 0.01]


def _biggest_raise(view):
    """GTO가 이 상황에서 쓰는 가장 큰 금액."""
    return max((c[1] for c, share in strategy(view) if c[0] == "raise" and share), default=0)


def _reason(view, action, best, level, win):
    """숫자로 알 수 있는 이유 한마디. best는 GTO가 가장 자주 하는 행동(0 폴드, 1 콜, 2 레이즈)."""
    if win is None:  # 프리플랍은 승률보다 자리와 패의 순위가 중요합니다.
        if action == "call" and best == 2 and level != GOOD:
            return "들어갈 패라면 콜보다 먼저 레이즈하는 쪽이 낫습니다."
        return ""
    if action == "raise":
        if level == GOOD and win < 0.4:
            return "약한 패로 하는 벳(블러프)도 섞어야 센 패로 벳할 때 콜을 받습니다."
        if level != GOOD and win >= 0.4:
            return "약한 패는 폴드하고 센 패만 콜하기 쉽습니다."
        return ""
    if level == GOOD:
        return ""
    if best == 2:
        if win >= 0.6:
            return "팟을 키울 기회였습니다."
        return f"블러프로 {_words(view)[2]}하기 좋은 자리였습니다."
    if view.to_call and best == 0 and _percent(win) == _percent(pot_odds(view)):
        return "승률이 팟 오즈와 비슷해 콜해도 남는 것이 없습니다."
    if action == "fold" and win >= pot_odds(view):
        return "승률이 팟 오즈보다 높습니다."
    if action == "call" and best == 0:
        if win < pot_odds(view):
            return "승률이 팟 오즈보다 낮습니다."
        return "팟 오즈는 넘지만, 뒤에 벳이 더 나오면 손해 보기 쉽습니다."
    return ""


def _win_rate(view, decision, gto):
    opponents = [
        likely_hands(view.cards, view.board, actions, view.seats, gto)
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
    gto: Optional[float]  # 같은 상황에서 GTO라면 어땠을지


def habits(records):
    """내 습관과, 내가 받은 패와 자리에서 GTO라면 어땠을지.

    같은 상황끼리 비교하므로, 좋은 패가 적게 온 날에는 기준도 함께 낮아집니다.
    """
    played, raised, bets, folds = [], [], [], []  # (내가 했는지, GTO가 하는 비율)
    for record in records:
        before = [d for d in record["decisions"] if not d["board"]]
        actions = {d["action"] for d in before}
        shares = [gto_shares(history.to_view(d)) for d in before]
        enter = 0  # 첫 결정에서 폴드도 체크도 하지 않아야 참여한 것입니다.
        if before:
            _, stay, more = shares[0]
            enter = more + (stay if before[0]["to_call"] else 0)
        played.append((bool(actions & {"call", "raise"}), enter))
        raised.append(("raise" in actions, 1 - prod(1 - more for *_, more in shares)))

        for decision in record["decisions"]:
            if decision["board"]:
                fold, _, more = gto_shares(history.to_view(decision))
                bets.append((decision["action"] == "raise", more))
                if decision["to_call"] > 0:
                    folds.append((decision["action"] == "fold", fold))

    named = {"참여": played, "프리플랍 레이즈": raised, "플랍 후 벳": bets, "벳에 폴드": folds}
    return [Habit(name, *map(_share, zip(*pairs) if pairs else ((), ()))) for name, pairs in named.items()]


def _share(values):
    return sum(values) / len(values) if values else None


def advice(records):
    """습관에서 고칠 만한 점."""
    if len(records) < MIN_HANDS:
        return [f"아직 {len(records)}판이라 습관은 참고만 하세요. {MIN_HANDS}판부터 조언합니다."]
    play, preflop_raise, bet, fold = habits(records)
    tips = []
    if play.mine > play.gto + 0.10:
        tips.append("GTO보다 많은 판에 참여합니다. 약한 시작 패를 더 버려 보세요.")
    elif play.mine < play.gto - 0.10:
        tips.append("GTO보다 적게 참여합니다. 버튼에 가까울수록 더 넓게 들어가 보세요.")
    if play.mine > 0 and preflop_raise.mine < preflop_raise.gto * 0.5:
        tips.append("들어갈 때 콜이 많습니다. 좋은 패라면 먼저 레이즈해 보세요.")
    if bet.mine is not None and bet.mine < bet.gto - 0.12:
        tips.append("플랍 뒤에 벳이 적습니다. 강한 패일 때 팟을 더 키워 보세요.")
    elif bet.mine is not None and bet.mine > bet.gto + 0.15:
        tips.append("플랍 뒤에 벳이 많습니다. 어중간한 패는 체크해 보세요.")
    if fold.mine is not None and fold.mine > fold.gto + 0.15:
        tips.append("벳에 자주 물러납니다. 팟 오즈와 승률을 비교해 보세요.")
    elif fold.mine is not None and fold.mine < fold.gto - 0.15:
        tips.append("벳을 너무 많이 받아 줍니다. 승률이 모자랄 때는 폴드해 보세요.")
    return tips or ["습관은 GTO에 가깝습니다. 아쉬운 결정들을 살펴보세요."]


# ---- 글자로 보여 주기 ----


def show_feedback(item):
    print(f"  [{item.level}] {item.street} - {item.situation} -> {item.action}")
    print(f"      {item.cards}")
    print(f"      {item.numbers}")
    print(f"      {item.comment}")


def habit_lines(records):
    lines = []
    for name, mine, gto in habits(records):
        lines.append(f"{name}: 아직 없음" if mine is None else f"{name}: {mine:.0%} (GTO {gto:.0%})")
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
