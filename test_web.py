"""웹 버전(docs 폴더)이 이 게임과 똑같이 움직이는지 확인. 실행: python -m unittest test_web

여기서 문제와 답을 만들고, 화면 없이 켠 브라우저가 웹 버전의 코드로 풀어 봅니다.
푸는 쪽은 test_web.js입니다. Edge나 Chrome이 없으면 건너뜁니다.
"""

import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import suppress
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from itertools import combinations
from pathlib import Path
from unittest.mock import patch

import history
import play
import review
from cards import Deck
from equity import ALL_CARDS, starting_hand_rank, win_rate
from game import Hand, Player
from gto_ai import GtoAI
from hands import best_hand, hand_name
from pro_ai import PRO, ProAI
from random_ai import RandomAI
from ranges import likely_hands, win_rate_against
from smart_ai import PERSONALITIES, SmartAI

HERE = Path(__file__).parent
WAIT = 90  # 브라우저를 기다리는 시간(초)
PAGE = b"""<!doctype html><meta charset="utf-8"><title>check</title>
<script type="module" src="/test_web.js"></script>"""


def find_browser():
    folders = [os.environ.get(name) for name in ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData")]
    for folder in filter(None, folders):
        for app in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
            if (Path(folder) / app).exists():
                return str(Path(folder) / app)
    return next(filter(None, map(shutil.which, ("google-chrome", "chromium", "microsoft-edge"))), None)


# ---- 문제와 답 만들기 ----


class GivenNumbers:
    """정해 둔 숫자를 차례로 내놓습니다. 웹 버전의 Rng와 같은 방법으로 고릅니다."""

    def __init__(self, numbers):
        self.numbers = iter(numbers)

    def random(self):
        return next(self.numbers)

    def uniform(self, low, high):
        return low + (high - low) * self.random()

    def choice(self, items):
        return items[int(self.random() * len(items))]

    def choices(self, items, weights):
        pick, passed = self.random() * sum(weights), 0
        for item, weight in zip(items, weights):
            passed += weight
            if pick < passed:
                return [item]
        return [items[-1]]


def names(cards):
    return [str(card) for card in cards]


def known_win(cards, board, *_):
    """진짜 승률 대신 쓰는 값. 웹 버전도 같은 방법으로 정합니다."""
    total = sum(card.rank * (index + 3) for index, card in enumerate([*cards, *board]))
    return total % 101 / 100


def view_dict(view):
    return {**view._asdict(), "cards": names(view.cards), "board": names(view.board)}


def score_cases(rng):
    cases = []
    for _ in range(4000):
        cards = rng.sample(ALL_CARDS, rng.randint(5, 7))
        category, ranks = score = best_hand(cards)[0]
        # 같은 숫자를 한 번만 적으므로, 비교에 쓰는 숫자까지만 맞춰 봅니다.
        cases.append([names(cards), category, ranks, hand_name(score)])
    return cases


def tie_everyone(deck, dealt):
    """바닥에 10-J-Q-K-A가 깔리게 바꿔, 끝까지 남은 사람이 모두 비기게 합니다."""
    cards = deck.cards
    for index, name in enumerate(("10♠", "J♥", "Q♦", "K♣", "A♠")):
        spot = len(cards) - 1 - dealt - index  # 덱은 뒤에서부터 뽑습니다.
        other = names(cards).index(name)
        cards[spot], cards[other] = cards[other], cards[spot]


def play_hands(rng):
    """무작위 AI와 보통 AI를 섞어 여러 판을 치고 모든 장면을 적습니다."""
    hands, views, records = [], [], []
    for number in range(400):
        count = 2 + number % 9
        chips = [rng.choice([0, 31, 100, 997, 2_500, 10_000, 10_000]) for _ in range(count)]
        chips[0] = chips[0] or 5_000
        chips[1] = chips[1] or 5_000
        button = rng.choice([seat for seat in range(count) if chips[seat]])
        deck = Deck(rng.random())
        if number % 4 == 0:
            tie_everyone(deck, 2 * sum(amount > 0 for amount in chips))
        order = names(deck.cards)
        unit = rng.choice((1, play.BET_UNIT))
        people = [Player(f"컴퓨터{s}", c) for s, c in enumerate(chips)]
        hand = Hand(people, button, 50, 100, deck, unit)
        ais = [
            SmartAI(rng.choice(PERSONALITIES), rng, 20) if rng.random() < 0.6 else RandomAI(rng)
            for _ in range(count)
        ]
        while hand.turn is not None:
            hand.act(*ais[hand.turn].decide(hand.view()))
        level = rng.choice(list(play.LEVELS))
        record = history.hand_record(hand, 0, number + 1, 0, level)
        records.append(record)
        hands.append(
            {
                "chips": chips,
                "button": button,
                "unit": unit,
                "deck": order,
                "actions": [[d.action, d.raise_to] for d in hand.decisions],
                "others": [decision["others"] for decision in record["decisions"]],
                "views": [view_dict(d.view) for d in hand.decisions],
                "frames": [
                    {**f._asdict(), "board": names(f.board)} for f in hand.frames
                ],
            }
        )
        views += [d.view for d in hand.decisions]
    return hands, views, records


def ai_cases(views, rng):
    cases = []
    for index in range(4000):
        view = rng.choice(views)
        numbers = [round(rng.random(), 6) for _ in range(4)]
        personality = rng.choice([PRO, *PERSONALITIES])
        if personality == PRO:
            ai = ProAI(GivenNumbers(numbers))
        else:
            ai = SmartAI(personality, GivenNumbers(numbers))
        action = ai.decide(view)
        cases.append([view_dict(view), personality.name, numbers, list(action)])
    return cases


def gto_cases(views, rng):
    cases = []
    for view in rng.sample(views, 1500):
        number = round(rng.random(), 6)
        cases.append([view_dict(view), number, list(GtoAI(GivenNumbers([number])).decide(view))])
    return cases


def range_cases(records, rng):
    """상대의 행동으로 좁힌 패의 무게와 승률."""
    decisions = [decision for record in records for decision in record["decisions"]]
    cases = []
    for number, decision in enumerate(rng.sample(decisions, 30)):
        view, gto = history.to_view(decision), number % 2 == 0
        seen = [
            likely_hands(view.cards, view.board, actions, view.seats, gto)
            for actions in decision["others"]
        ]
        cases.append(
            {
                **{name: decision[name] for name in ("cards", "board", "others", "seats")},
                "gto": gto,
                "weights": [weights for _, weights in seen],
                "win": win_rate_against(view.cards, view.board, seen, 8000, rng),
            }
        )
    return cases


def review_cases(records):
    return {
        "records": records,
        "items": [
            [[*item._replace(cards="")] for item in review.review_hand(record)]
            for record in records
        ],
        "habits": [
            {
                "start": start,
                "lines": review.habit_lines(records[start : start + 40]),
                "advice": review.advice(records[start : start + 40]),
            }
            for start in range(0, len(records) - 10, 13)
        ],
    }


def make_cases():
    rng = random.Random(20)
    hands, views, records = play_hands(rng)
    with (
        patch("smart_ai.win_rate", known_win),
        patch("pro_ai.win_rate", known_win),
        patch("review.win_rate_against", known_win),
    ):
        decisions, reviews = ai_cases(views, rng), review_cases(records)
    # 같은 숫자 조합과 무늬가 같은지만 다르면 되므로 1326가지를 모두 해 볼 필요는 없습니다.
    pairs = [pair for pair in combinations(ALL_CARDS, 2) if pair[0].suit == "♠"]
    odds = []
    for opponents in (1, 2, 5, 9):
        for shown in (0, 3, 4, 5):
            cards = rng.sample(ALL_CARDS, 2 + shown)
            mine, board = cards[:2], cards[2:]
            answer = win_rate(mine, board, opponents, 8000, rng)
            odds.append([names(mine), names(board), opponents, answer])
    return {
        "scores": score_cases(rng),
        "ranks": [[names(pair), starting_hand_rank(pair)] for pair in pairs],
        "hands": hands,
        "decisions": decisions,
        "gto": gto_cases(views, rng),
        "reviews": reviews,
        "ranges": range_cases(records, rng),
        "odds": odds,
        "levels": {
            level: {
                "note": note,
                "opponents": [
                    {k: v for k, v in choice._asdict().items() if v is not None}
                    for choice in choices
                ],
            }
            for level, (note, choices) in play.LEVELS.items()
        },
        "settings": [
            play.ME,
            play.START_CHIPS,
            play.SMALL_BLIND,
            play.BIG_BLIND,
            play.BET_UNIT,
            play.FIRST_LEVEL,
            play.MIN_PLAYERS,
            play.MAX_PLAYERS,
        ],
    }


# ---- 브라우저에게 풀게 하기 ----


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, cases, results, done, **kwargs):
        self.cases, self.results, self.done = cases, results, done
        super().__init__(*args, directory=str(HERE), **kwargs)

    def do_GET(self):
        if self.path == "/check":
            self.reply(PAGE, "text/html")
        elif self.path == "/cases":
            self.reply(self.cases, "application/json")
        else:
            super().do_GET()

    def do_POST(self):
        size = int(self.headers["Content-Length"])
        self.results.update(json.loads(self.rfile.read(size)))
        self.reply(b"", "text/plain")
        self.done.set()

    def reply(self, body, kind):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


# 컴퓨터 설정에 따라 js 파일의 종류를 잘못 알리는 일이 있어 직접 정합니다.
Handler.extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript"}


class Server(ThreadingHTTPServer):
    request_queue_size = 64  # 브라우저가 파일을 한꺼번에 달라고 해도 거절하지 않게

    def handle_error(self, *args):
        # 브라우저를 끄면서 끊긴 연결은 잘못이 아니므로 알리지 않습니다.
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(*args)


def solve_in_browser(browser, cases):
    """확인한 이름마다 틀린 점들을 돌려줍니다. 빈 목록이면 모두 맞은 것입니다."""
    results, done = {}, threading.Event()
    body = json.dumps(cases, ensure_ascii=False).encode()
    handler = partial(Handler, cases=body, results=results, done=done)
    server = Server(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        command = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            f"--user-data-dir={folder}",
            f"http://127.0.0.1:{server.server_port}/check",
        ]
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            finished = done.wait(WAIT)
        finally:
            process.terminate()
            with suppress(subprocess.TimeoutExpired):  # 늦게 꺼져도 답은 이미 받았습니다.
                process.wait(10)
            server.shutdown()
            server.server_close()
    if not finished:
        raise TimeoutError("브라우저가 답을 보내지 않았습니다.")
    return results


class WebTest(unittest.TestCase):
    def test_same_as_this_game(self):
        browser = find_browser()
        if browser is None:
            self.skipTest("Edge나 Chrome이 없습니다.")
        results = solve_in_browser(browser, make_cases())
        self.assertGreaterEqual(len(results), 14, results)
        for name, wrong in results.items():
            with self.subTest(name):
                self.assertEqual(wrong, [], name)

    def test_same_pro_records(self):
        web = json.loads((HERE / "docs" / "pro_stats.json").read_text(encoding="utf-8"))
        mine = json.loads((HERE / "pro_stats.json").read_text(encoding="utf-8"))
        self.assertEqual(web, mine)

    def test_same_gto_table(self):
        self.assertEqual((HERE / "docs" / "gto.txt").read_text(), (HERE / "gto.txt").read_text())


if __name__ == "__main__":
    unittest.main()
