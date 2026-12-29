"""승률과 팟 오즈로 판단하는 AI.

성향 숫자 세 개만 바꾸면 다른 스타일의 상대가 됩니다.
"""

from math import sqrt
from typing import NamedTuple

from equity import pot_odds, starting_hand_rank, win_rate


class Personality(NamedTuple):
    name: str
    looseness: float  # 참여율. 0.25면 시작 패 상위 25%로 참여합니다.
    aggression: float  # 공격성. 좋은 패일 때 콜이나 체크 대신 레이즈할 확률
    bluff: float  # 블러프. 약한 패로 벳할 확률(상대가 한 명일 때)


PERSONALITIES = [
    Personality("바위 (아주 좋은 패만 참여)", 0.12, 0.45, 0.02),
    Personality("신중한 콜러 (적게 참여, 주로 콜)", 0.20, 0.20, 0.03),
    Personality("정석 (적게 참여, 강하게 벳)", 0.22, 0.75, 0.12),
    Personality("균형", 0.28, 0.55, 0.10),
    Personality("공격수 (많이 참여, 강하게 벳)", 0.38, 0.80, 0.25),
    Personality("구경꾼 (많이 참여, 주로 콜)", 0.50, 0.12, 0.03),
    Personality("폭주 (거의 다 참여, 계속 벳)", 0.60, 0.90, 0.40),
]

# 난이도마다 앉는 상대. analyze.py로 재 보니 많이 따라오기만 하면 가장 많이 잃고,
# 적게 참여해 강하게 벳하면 가장 많이 벌었습니다.
EASY = [
    Personality("구경꾼 (많이 참여, 주로 콜)", 0.50, 0.12, 0.03),
    Personality("느긋한 콜러 (많이 참여, 벳은 가끔)", 0.55, 0.09, 0.02),
    Personality("호기심쟁이 (거의 다 참여, 벳은 드묾)", 0.60, 0.06, 0.01),
]
HARD = [
    Personality("정석 (적게 참여, 강하게 벳)", 0.22, 0.75, 0.12),
    Personality("단단한 정석 (더 적게 참여, 강하게 벳)", 0.18, 0.75, 0.10),
    Personality("날 선 정석 (조금 더 참여, 더 강하게 벳)", 0.25, 0.80, 0.15),
]


# ---- 판단 기준. 복기(review.py)도 플랍부터는 같은 승률 기준을 씁니다. ----


def play_range(view, looseness):
    """참여할 시작 패의 범위. 0.12면 상위 12%까지입니다.

    콜 금액이 클수록 더 좋은 패만 고릅니다. 4BB면 범위가 절반이 됩니다.
    """
    if view.seats < 6:
        # 상대가 적으면 누군가 더 좋은 패를 들었을 가능성도 작아 그만큼 넓게 참여합니다.
        # 정석(0.22)이라면 셋일 때 0.46, 둘일 때 0.71이 됩니다.
        looseness = 1 - (1 - looseness) ** (5 / (view.seats - 1))
    return looseness / sqrt(max(1, view.to_call / view.big_blind))


def needed_win_rate(view, looseness):
    """팟 오즈에 여유를 둔, 실제로 콜하는 기준.

    win_rate는 상대 패를 완전히 무작위로 봅니다. 하지만 벳한 상대는 보통
    그보다 강하므로 더 높은 승률을 요구합니다. 벳에 레이즈가 돌아왔다면 더욱
    그렇습니다. 참여율이 높은 성향일수록 여유를 적게 둡니다.
    """
    caution = 1.8 - looseness
    need = pot_odds(view) * caution * (1 + 0.5 * _reraises(view))
    return min(need, 0.92)  # 최고 수준의 패로는 언제나 콜할 수 있게 합니다.


def strong_win_rate(view):
    """벳이나 레이즈를 할 만한 강한 패의 기준.

    상대가 많으면 평균 승률이 낮으므로 기준도 낮아지고, 상대가 크게 걸거나
    레이즈가 거듭되면 기준이 높아집니다. 둘이서 먼저 벳할 때는 65%입니다.
    """
    average = 1 / (view.opponents + 1)
    height = 0.3 + pot_odds(view) + 0.2 * _reraises(view)
    return average + (1 - average) * min(height, 0.95)


def _reraises(view):
    """첫 벳 뒤에 레이즈가 몇 번 더 나왔는지."""
    return max(0, view.raises - 1)


class SmartAI:
    def __init__(self, personality, rng, samples=1000):
        self.personality = personality
        self.rng = rng
        self.samples = samples  # 클수록 승률이 정확하지만 느립니다.
        self.reason = ""  # 방금 왜 그렇게 했는지. 공부용 체험판에서만 보여 줍니다.

    def decide(self, view):
        """(행동, 레이즈 금액)을 돌려줍니다."""
        if view.board:
            return self._after_flop(view)
        return self._before_flop(view)

    def _before_flop(self, view):
        """시작 패가 상위 몇 %인지로 참여할지 정합니다."""
        me = self.personality
        rank = starting_hand_rank(view.cards)

        limit = play_range(view, me.looseness)
        # 이미 레이즈가 나왔다면 그중에서도 좋은 패로만 다시 레이즈합니다.
        raise_limit = limit * 0.3 if view.raises > 0 else limit
        self.reason = f"시작 패 상위 {rank:.1%}, 참여 범위 {limit:.1%}"

        if rank <= raise_limit and self._chance(me.aggression):
            return self._raise(view)
        if view.to_call == 0:
            return "check", None
        if rank <= limit:
            return "call", None

        # 범위 밖이라도 팟에 비해 아주 싸면 승률을 보고 따라갑니다.
        if pot_odds(view) < 0.15:
            win = self._win_rate(view)
            need = needed_win_rate(view, me.looseness)
            self.reason += f", 승률 {win:.0%}, 필요 {need:.0%}"
            if win >= need:
                return "call", None
        return "fold", None

    def _after_flop(self, view):
        """승률을 필요한 승률과 비교합니다."""
        me = self.personality
        win = self._win_rate(view)
        need = needed_win_rate(view, me.looseness)
        strong = strong_win_rate(view)
        self.reason = f"승률 {win:.0%}, 콜 필요 {need:.0%}, 레이즈 기준 {strong:.0%}"

        if win >= strong and self._chance(me.aggression):
            return self._raise(view)
        if view.to_call == 0:
            if win < strong and self._chance(me.bluff / view.opponents):
                self.reason += ", 기준보다 약하지만 벳(블러프)"
                return self._raise(view)
            return "check", None
        if win >= need:
            return "call", None
        return "fold", None

    def _win_rate(self, view):
        return win_rate(view.cards, view.board, view.opponents, self.samples, self.rng)

    def _raise(self, view):
        """팟의 40~100%를 얹습니다. 레이즈할 수 없으면 콜이나 체크를 합니다."""
        if view.min_raise_to is None:
            return ("call" if view.to_call > 0 else "check"), None
        # 패의 세기와 상관없이 크기를 정해, 금액으로 패를 들키지 않게 합니다.
        size = self.rng.uniform(0.4, 1.0) * (view.pot + view.to_call)
        raise_to = int(view.bet + view.to_call + size)
        return "raise", min(max(raise_to, view.min_raise_to), view.max_raise_to)

    def _chance(self, probability):
        return self.rng.random() < probability
