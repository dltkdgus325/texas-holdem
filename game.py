"""노리밋 텍사스 홀덤 진행.

화면과 AI는 여기에 없습니다. 바깥에서는 이렇게만 쓰면 됩니다.

    hand = table.new_hand()
    while hand.turn is not None:      # 누군가 행동할 차례인 동안
        view = hand.view()            # 차례인 사람이 볼 수 있는 정보
        hand.act("call")              # fold, check, call, raise 중 하나
"""

from math import floor
from typing import NamedTuple, Optional

from cards import Deck
from hands import best_hand, hand_name
from pots import split_pots

STREETS = {0: "프리플랍", 3: "플랍", 4: "턴", 5: "리버"}  # 바닥 카드 수로 구분


class Player:
    def __init__(self, name, chips):
        self.name = name
        self.chips = chips
        self.reset([])

    def reset(self, cards):
        self.cards = cards
        self.folded = not cards  # 카드를 못 받았으면(칩이 없으면) 쉬는 사람
        self.bet = 0  # 이번 베팅 라운드에 낸 칩
        self.total = 0  # 이번 판 전체에 낸 칩
        self.acted_at = None  # 마지막으로 행동했을 때의 베팅 금액

    @property
    def can_act(self):
        """폴드도 올인도 하지 않아 아직 행동할 수 있는지."""
        return not self.folded and self.chips > 0

    def pay(self, amount):
        amount = min(amount, self.chips)
        self.chips -= amount
        self.bet += amount
        self.total += amount


class View(NamedTuple):
    """차례인 사람에게 보여 주는 정보. 상대의 카드는 들어 있지 않습니다."""

    cards: tuple
    board: tuple
    chips: int
    pot: int
    opponents: int  # 폴드하지 않은 상대 수
    to_call: int  # 콜에 필요한 칩. 0이면 체크할 수 있습니다.
    min_raise_to: Optional[int]  # 레이즈할 수 없으면 None
    max_raise_to: Optional[int]  # 이 금액이 올인입니다.
    bet: int  # 내가 이번 라운드에 이미 낸 칩
    big_blind: int
    raises: int  # 이번 라운드에 나온 벳과 레이즈 횟수
    # 자리는 버튼까지 남은 칸 수입니다. 0이 버튼, 1이 그 앞자리이고,
    # 스몰블라인드는 seats - 1, 빅블라인드는 seats - 2입니다. (둘만 남으면 0과 1)
    position: int = 0
    seats: int = 6  # 이번 판에 카드를 받은 사람 수
    raiser: Optional[int] = None  # 이번 판에서 마지막으로 레이즈한 사람의 자리
    last: bool = False  # 플랍부터, 남은 사람 중 내가 마지막에 행동하는지
    unit: int = 1  # 벳과 레이즈 금액의 단위. 올인은 예외입니다.
    lead: Optional[int] = None  # 지난 라운드까지 마지막으로 레이즈한 사람의 자리
    at_risk: Optional[int] = None  # 내 칩 가운데 남은 상대가 맞출 수 있는 만큼
    opener: Optional[int] = None  # 프리플랍에서 맨 처음 레이즈한 사람의 자리
    opened: int = 0  # 프리플랍에서 나온 레이즈 횟수


def fit_raise(view, amount):
    """금액을 베팅 단위에 맞추고, 낼 수 있는 범위 안으로 넣습니다."""
    amount = floor(amount / view.unit + 0.5) * view.unit
    return min(max(amount, view.min_raise_to), view.max_raise_to)


class Decision(NamedTuple):
    """누가 무엇을 보고 어떻게 행동했는지. 나중에 복기할 때 씁니다."""

    seat: int
    view: View
    action: str
    raise_to: Optional[int]


class Frame(NamedTuple):
    """기록 한 줄이 남은 순간의 테이블 모습.

    올인이 나오면 카드 공개부터 칩 나누기까지 한꺼번에 계산되므로,
    화면은 이 장면들을 하나씩 넘기며 보여 줍니다.
    """

    text: str
    seat: Optional[int]  # 행동한 자리. 카드가 깔리는 장면 등에서는 None
    label: str  # 자리 옆에 붙일 짧은 말. 예: "콜 300"
    board: tuple
    pot: int
    chips: tuple
    bets: tuple
    folded: tuple
    shown: tuple  # 쇼다운에서 카드를 공개한 자리
    winners: tuple  # 팟을 받은 자리


class Hand:
    """한 판."""

    def __init__(self, players, button, small_blind, big_blind, deck, unit=1):
        self.players = players
        self.unit = unit
        self.button = button
        self.big_blind = big_blind
        self.deck = deck
        self.board = []
        self.log = []
        self.frames = []
        self.decisions = []
        self.start_chips = [player.chips for player in players]
        self.shown = []
        self.results = []  # (팟 금액, 이긴 자리들)
        self.turn = None  # 행동할 자리 번호. None이면 판이 끝난 것입니다.

        for player in players:
            player.reset(deck.deal(2) if player.chips > 0 else [])
        # 카드를 받은 자리들. 스몰블라인드부터 세어 버튼이 마지막입니다.
        self.order = [seat for seat in self._seats_after(button) if seat in self._live()]
        self.raiser = None  # 마지막으로 레이즈한 자리
        self.lead = None  # 지난 라운드까지 마지막으로 레이즈한 자리
        self.opener = None  # 프리플랍에서 맨 처음 레이즈한 자리
        self.opened = 0  # 프리플랍에서 나온 레이즈 횟수

        # 둘만 남으면 버튼이 스몰블라인드를 냅니다.
        heads_up = len(self._live()) == 2
        small = button if heads_up else self._next_live(button)
        big = self._next_live(small)
        self._post_blind(small, small_blind, "스몰블라인드")
        self._post_blind(big, big_blind, "빅블라인드")

        # 빅블라인드가 칩이 모자라 덜 냈어도 콜 금액은 그대로입니다.
        self.current_bet = big_blind
        self.min_raise = big_blind
        self.raises = 0
        self._continue_from(big)

    # ---- 바깥에서 쓰는 기능 ----

    @property
    def pot(self):
        return sum(player.total for player in self.players)

    def view(self):
        me = self.players[self.turn]
        to_call = self._to_call(me)
        min_raise_to = max_raise_to = None
        if self._may_raise(me):
            max_raise_to = me.bet + me.chips
            lowest = -(-(self.current_bet + self.min_raise) // self.unit) * self.unit  # 올림
            min_raise_to = min(lowest, max_raise_to)
        return View(
            cards=tuple(me.cards),
            board=tuple(self.board),
            chips=me.chips,
            pot=self.pot,
            opponents=len(self._live()) - 1,
            to_call=to_call,
            min_raise_to=min_raise_to,
            max_raise_to=max_raise_to,
            bet=me.bet,
            big_blind=self.big_blind,
            raises=self.raises,
            position=self._position(self.turn),
            seats=len(self.order),
            raiser=None if self.raiser is None else self._position(self.raiser),
            last=self.turn == [s for s in self.order if not self.players[s].folded][-1],
            unit=self.unit,
            lead=None if self.lead is None else self._position(self.lead),
            at_risk=self._at_risk(me),
            opener=None if self.opener is None else self._position(self.opener),
            opened=self.opened,
        )

    def act(self, action, raise_to=None):
        """차례인 사람이 행동합니다.

        raise_to는 더 얹는 칩이 아니라 이번 라운드에 낸 칩의 합계입니다.
        예: 100을 낸 상태에서 raise_to=300이면 200을 더 냅니다.
        """
        if self.turn is None:
            raise ValueError("이미 끝난 판입니다.")
        me = self.players[self.turn]
        view = self.view()

        if action == "fold":
            if view.to_call == 0:
                raise ValueError("공짜로 체크할 수 있을 때는 폴드하지 않습니다.")
            me.folded = True
            text = "폴드"
        elif action == "check":
            if view.to_call > 0:
                raise ValueError("낼 칩이 있어서 체크할 수 없습니다.")
            text = "체크"
        elif action == "call":
            if view.to_call == 0:
                raise ValueError("콜할 베팅이 없습니다.")
            me.pay(view.to_call)
            text = f"콜 {view.to_call}"
        elif action == "raise":
            if view.min_raise_to is None:
                raise ValueError("지금은 레이즈할 수 없습니다.")
            if raise_to is None or not view.min_raise_to <= raise_to <= view.max_raise_to:
                raise ValueError(
                    f"{view.min_raise_to}~{view.max_raise_to} 사이로 정해야 합니다."
                )
            if raise_to % self.unit and raise_to != view.max_raise_to:
                raise ValueError(f"올인이 아니면 {self.unit} 단위로 걸어야 합니다.")
            text = f"벳 {raise_to}" if self.current_bet == 0 else f"레이즈 {raise_to}"
            me.pay(raise_to - me.bet)
            # 다음 레이즈는 직전 레이즈 폭 이상이어야 합니다.
            # 칩이 모자란 올인은 그 폭을 줄이지 않습니다.
            self.min_raise = max(self.min_raise, raise_to - self.current_bet)
            self.current_bet = raise_to
            self.raises += 1
            self.raiser = self.turn
            if not self.board:
                self.opened += 1
                if self.opener is None:
                    self.opener = self.turn
        else:
            raise ValueError(f"모르는 행동입니다: {action}")

        me.acted_at = self.current_bet
        self.decisions.append(Decision(self.turn, view, action, raise_to))
        all_in = " (올인)" if me.chips == 0 and action in ("call", "raise") else ""
        self._record_seat(self.turn, text + all_in)
        self._continue_from(self.turn)

    # ---- 자리와 베팅 계산 ----

    def _live(self):
        """폴드하지 않은 자리 번호."""
        return [seat for seat, player in enumerate(self.players) if not player.folded]

    def _seats_after(self, seat):
        """seat 다음 자리부터 시계 방향으로 한 바퀴. seat 자신이 마지막입니다."""
        count = len(self.players)
        return [(seat + step) % count for step in range(1, count + 1)]

    def _position(self, seat):
        return len(self.order) - 1 - self.order.index(seat)

    def _next_live(self, seat):
        return next(s for s in self._seats_after(seat) if not self.players[s].folded)

    def _others_can_act(self, me):
        return any(player.can_act for player in self.players if player is not me)

    def _to_call(self, me):
        target = self.current_bet
        if not self._others_can_act(me):
            # 남은 상대가 모두 올인이면 상대가 낸 만큼만 맞추면 됩니다.
            bets = [p.bet for p in self.players if p is not me and not p.folded]
            target = min(target, max(bets))
        return min(max(target - me.bet, 0), me.chips)

    def _at_risk(self, me):
        """상대가 맞출 수 없는 칩은 걸어도 돌아오므로, 실제로 잃을 수 있는 칩만 셉니다."""
        most = max(p.bet + p.chips for p in self.players if p is not me and not p.folded)
        return min(max(most - me.bet, 0), me.chips)

    def _may_raise(self, me):
        if not self._others_can_act(me) or me.chips <= self._to_call(me):
            return False
        # 이미 행동한 사람은 그 뒤로 제대로 된 레이즈가 나왔을 때만 다시 레이즈합니다.
        # 칩이 모자란 올인 때문에 차례가 돌아왔다면 콜이나 폴드만 됩니다.
        return me.acted_at is None or self.current_bet - me.acted_at >= self.min_raise

    def _needs_action(self, me):
        if not me.can_act:
            return False
        if self._to_call(me) > 0:
            return True
        # 낼 칩이 없어도 아직 행동 전이면 차례를 줍니다. 빅블라인드가 그런 경우입니다.
        return me.acted_at is None and self._others_can_act(me)

    # ---- 기록 ----

    def _record_seat(self, seat, label):
        self._record(f"{self.players[seat].name}: {label}", seat, label)

    def _record(self, text, seat=None, label=""):
        self.log.append(text)
        self.frames.append(
            Frame(
                text=text,
                seat=seat,
                label=label,
                board=tuple(self.board),
                pot=self.pot - sum(amount for amount, _ in self.results),
                chips=tuple(player.chips for player in self.players),
                bets=tuple(player.bet for player in self.players),
                folded=tuple(player.folded for player in self.players),
                shown=tuple(self.shown),
                winners=tuple(seat for _, seats in self.results for seat in seats),
            )
        )

    # ---- 진행 ----

    def _post_blind(self, seat, amount, label):
        player = self.players[seat]
        player.pay(amount)
        self._record_seat(seat, f"{label} {player.bet}")

    def _continue_from(self, seat):
        """seat 다음 차례를 찾습니다. 없으면 다음 카드를 깔거나 판을 끝냅니다."""
        while True:
            self.turn = None
            if len(self._live()) > 1:
                for candidate in self._seats_after(seat):
                    if self._needs_action(self.players[candidate]):
                        self.turn = candidate
                        return

            self._return_uncalled_bet()
            if len(self._live()) == 1 or len(self.board) == 5:
                self._pay_winners()
                return
            self._deal_street()
            seat = self.button  # 플랍부터는 버튼 다음 사람이 먼저 행동합니다.

    def _return_uncalled_bet(self):
        """아무도 맞추지 못한 칩은 낸 사람에게 돌려줍니다."""
        top = max(self.players, key=lambda player: player.total)
        second = max(p.total for p in self.players if p is not top)
        extra = top.total - second
        if extra > 0:
            top.chips += extra
            top.total -= extra
            top.bet -= extra
            self._record(f"{top.name}: 콜 받지 못한 {extra} 돌려받음")

    def _deal_street(self):
        self.board += self.deck.deal(1 if self.board else 3)
        for player in self.players:
            player.bet = 0
            player.acted_at = None
        self.current_bet = 0
        self.min_raise = self.big_blind
        self.raises = 0
        self.lead = self.raiser
        cards = " ".join(map(str, self.board))
        self._record(f"--- {STREETS[len(self.board)]}: {cards} (팟 {self.pot})")

    def _pay_winners(self):
        live = self._live()
        scores = {}
        if len(live) > 1:
            self._record("--- 쇼다운")
            for seat in live:
                player = self.players[seat]
                scores[seat] = best_hand(player.cards + self.board)[0]
                cards = " ".join(map(str, player.cards))
                name = hand_name(scores[seat])
                self.shown.append(seat)
                self._record(f"{player.name}: {cards} ({name})", seat, name)
        else:
            scores[live[0]] = 0  # 혼자 남았으면 카드를 비교할 필요가 없습니다.

        pots = split_pots([player.total for player in self.players], live)
        for number, pot in enumerate(pots):
            top = max(scores[seat] for seat in pot.seats)
            # 버튼 다음 자리부터 세어, 나누고 남은 칩은 앞사람부터 한 개씩 받습니다.
            winners = [
                seat
                for seat in self._seats_after(self.button)
                if seat in pot.seats and scores[seat] == top
            ]
            share, left_over = divmod(pot.amount, len(winners))
            for order, seat in enumerate(winners):
                self.players[seat].chips += share + (1 if order < left_over else 0)

            self.results.append((pot.amount, winners))
            label = "메인팟" if number == 0 else f"사이드팟{number}"
            names = ", ".join(self.players[seat].name for seat in winners)
            self._record(f"{label} {pot.amount} -> {names}")


class Table:
    """여러 판을 이어서 진행하는 테이블. 칩을 다 잃은 사람은 쉬게 됩니다.

    unit은 벳과 레이즈 금액의 단위입니다. 100이면 300은 되고 250은 안 됩니다.
    """

    def __init__(self, players, small_blind, big_blind, unit=1):
        self.players = players
        self.small_blind = small_blind
        self.big_blind = big_blind
        self.unit = unit
        self.button = None

    def new_hand(self, seed=None):
        """버튼을 다음 사람에게 옮기고 새 판을 시작합니다."""
        count = len(self.players)
        start = -1 if self.button is None else self.button
        seats = [(start + step) % count for step in range(1, count + 1)]
        self.button = next(seat for seat in seats if self.players[seat].chips > 0)
        return Hand(
            self.players,
            self.button,
            self.small_blind,
            self.big_blind,
            Deck(seed),
            self.unit,
        )

    @property
    def is_over(self):
        return sum(player.chips > 0 for player in self.players) < 2
