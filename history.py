"""친 판을 파일에 남기고 다시 읽습니다.

게임 하나가 "기록" 폴더의 파일 하나가 되고, 판 하나가 파일의 한 줄이 됩니다.
상대가 공개하지 않은 카드는 저장하지 않습니다.
"""

import json
import sys
from datetime import datetime
from pathlib import Path

from cards import RANK_NAMES, Card
from game import View

# exe는 켤 때마다 임시 폴더에 풀렸다가 지워지므로, 기록은 exe 파일 옆에 남깁니다.
_IS_EXE = getattr(sys, "frozen", False)
FOLDER = Path(sys.executable if _IS_EXE else __file__).parent / "기록"
_RANKS = {name: rank for rank, name in RANK_NAMES.items()}


def new_file(folder=FOLDER):
    """새 게임의 파일 이름. 이름순으로 늘어놓으면 시간순이 됩니다."""
    return Path(folder) / f"{datetime.now():%Y-%m-%d_%H%M%S}.jsonl"


def hand_record(hand, me, number, seed, level="보통"):
    """끝난 판에서 복기에 필요한 것만 뽑습니다. me는 내 자리 번호, level은 난이도입니다."""
    player = hand.players[me]
    others = _others_before(hand, me)
    return {
        "time": f"{datetime.now():%Y-%m-%d %H:%M:%S}",
        "seed": seed,
        "level": level,
        "players": len(hand.players),
        "number": number,
        "cards": [str(card) for card in player.cards],
        "board": [str(card) for card in hand.board],
        "profit": player.chips - hand.start_chips[me],
        "chips": player.chips,
        "showdown": me in hand.shown,
        "log": hand.log,
        "decisions": [
            {
                **decision.view._asdict(),
                "cards": [str(card) for card in decision.view.cards],
                "board": [str(card) for card in decision.view.board],
                "action": decision.action,
                "raise_to": decision.raise_to,
                "others": seen,
            }
            for decision, seen in others
        ],
    }


def _others_before(hand, me):
    """내 결정마다, 그때 남아 있던 상대들이 그 판에서 한 행동을 붙여 돌려줍니다.

    행동은 [바닥 카드 수, 행동, 그 전에 나온 벳과 레이즈 횟수]입니다. 복기할 때 상대의
    패를 짐작하는 데 씁니다.
    """
    done = {seat: [] for seat in hand.order if seat != me}
    found = []
    for decision in hand.decisions:
        if decision.seat == me:
            found.append((decision, [list(actions) for actions in done.values()]))
        elif decision.action == "fold":
            del done[decision.seat]
        else:
            view = decision.view
            done[decision.seat].append([len(view.board), decision.action, view.raises])
    return found


def save(file, record):
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("a", encoding="utf-8") as output:
        output.write(json.dumps(record, ensure_ascii=False) + "\n")


def load(file):
    with Path(file).open(encoding="utf-8") as lines:
        return [json.loads(line) for line in lines if line.strip()]


def files(folder=FOLDER):
    """저장된 게임들. 오래된 것부터입니다."""
    return sorted(Path(folder).glob("*.jsonl"))


def to_card(text):
    """"K♦"를 카드로 바꿉니다."""
    rank = text[:-1]
    return Card(_RANKS.get(rank) or int(rank), text[-1])


def to_view(decision):
    """저장된 결정에서 그때 보이던 정보를 되살립니다."""
    # 예전 기록에 없는 정보는 View의 기본값을 쓰거나, 아는 것에서 짐작합니다.
    fields = {name: decision[name] for name in View._fields if name in decision}
    fields["cards"] = tuple(map(to_card, decision["cards"]))
    fields["board"] = tuple(map(to_card, decision["board"]))
    view = View(**fields)
    if view.raises > 0 and view.raiser is None:
        view = view._replace(raiser=view.position + 1)
    if view.at_risk is None:
        lead = view.raiser if view.board and view.raises == 0 else None
        view = view._replace(at_risk=view.chips, lead=lead)
    if "opened" not in decision:
        # 다른 사람이 프리플랍에서 한 행동을 보면 그때까지 나온 레이즈 횟수를 압니다.
        before = [act for actions in decision.get("others", []) for act in actions if act[0] == 0]
        opened = max((raises + (action == "raise") for _, action, raises in before), default=0)
        view = view._replace(opener=view.raiser if opened else None, opened=opened)
    return view
