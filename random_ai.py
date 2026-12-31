"""아무렇게나 행동하는 AI. 이기려는 것이 아니라 규칙의 오류를 찾는 용도입니다."""

from game import fit_raise


class RandomAI:
    def __init__(self, rng):
        self.rng = rng

    def decide(self, view):
        """(행동, 레이즈 금액)을 돌려줍니다. 레이즈가 아니면 금액은 None입니다."""
        choices = ["check"] * 3 if view.to_call == 0 else ["fold"] * 2 + ["call"] * 3
        if view.min_raise_to is not None:
            choices += ["raise"]

        action = self.rng.choice(choices)
        if action != "raise":
            return action, None

        low, high = view.min_raise_to, view.max_raise_to
        # 최소 레이즈, 올인, 그 사이 아무 금액을 고르게 섞습니다.
        return "raise", self.rng.choice([low, high, fit_raise(view, self.rng.randint(low, high))])
