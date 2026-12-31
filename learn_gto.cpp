// 균형 전략(GTO)을 계산합니다. 게임을 하는 데는 필요 없고, 결과는 gto.txt에 있습니다.
//
//   cl /O2 /std:c++20 /EHsc /utf-8 learn_gto.cpp        Visual Studio의 C++ 도구로 만들기
//   learn_gto train 1200 gto.bin                        1200초 동안 계산
//   learn_gto check gto.bin 6 60                        6명일 때 얼마나 이용당하는지 60초 동안 재기
//   learn_gto export gto.bin gto.txt                   게임이 읽을 표로 바꾸기
//   learn_gto samples 2000 samples.txt                  gto_ai.py와 똑같이 보는지 비교할 장면
//
// 방법은 몬테카를로 CFR입니다. 2~10명이 스스로 치면서, 결정마다 "다른 행동을 했다면 얼마나
// 더 벌었을까"(후회)를 쌓고 후회가 큰 행동을 더 자주 고릅니다. 이렇게 고른 비율을 처음부터
// 끝까지 평균하면 서로 더 고칠 것이 없는 균형에 가까워집니다.
//
// 진짜 홀덤은 상황이 너무 많아서, 비슷한 패와 비슷한 상황은 묶고 벳 크기도 몇 가지만 씁니다.
// 그래서 결과는 균형의 근사입니다. 묶는 방법은 gto_ai.py, docs/js/gto_ai.js와 같아야 합니다.

#define NOMINMAX
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#include <algorithm>
#include <atomic>
#include <bit>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <thread>
#include <unordered_map>
#include <vector>

using std::max;
using std::min;

constexpr int BB = 100, SB = 50, UNIT = 100, MOST = 10;
constexpr int THREADS = 12;

// 행동: 폴드, 콜(체크), 작은 벳(프리플랍과 벳 뒤에는 보통 레이즈), 큰 벳, 올인
enum { FOLD, CALL, SMALL, BIG, ALLIN, ACTIONS };

// ---- 난수 ----

struct Rng {
    uint64_t s;
    // 번호를 한 번 섞어서 시작합니다. 그러지 않으면 이웃한 번호끼리 같은 수가 한 칸씩 밀려 나옵니다.
    explicit Rng(uint64_t seed) : s((seed + 1) * 0xD1342543DE82EF95ull) { s = next(); }
    uint64_t next() {
        uint64_t z = (s += 0x9E3779B97F4A7C15ull);
        z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
        z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
        return z ^ (z >> 31);
    }
    double real() { return (next() >> 11) * (1.0 / 9007199254740992.0); }
    int below(int n) { return (int)(real() * n); }
};

// ---- 카드. 0~51이고, 13으로 나눈 나머지가 숫자(0은 2, 12는 A), 몫이 무늬입니다. ----

struct Cards {
    uint32_t suit[4] = {};
    void add(int card) { suit[card / 13] |= 1u << (card % 13); }
};

uint32_t top_bits(uint32_t mask, int count) {
    uint32_t kept = 0;
    while (count-- && mask) {
        uint32_t bit = std::bit_floor(mask);
        kept |= bit;
        mask ^= bit;
    }
    return kept;
}

int straight_high(uint32_t ranks) {
    uint32_t wheel = (ranks << 1) | (ranks >> 12 & 1);  // A는 1로도 씁니다.
    uint32_t run = wheel & wheel >> 1 & wheel >> 2 & wheel >> 3 & wheel >> 4;
    return run ? std::bit_width(run) : 0;
}

uint32_t score(const Cards& c) {
    const uint32_t *s = c.suit, all = s[0] | s[1] | s[2] | s[3];
    auto make = [](uint32_t kind, uint32_t main, uint32_t rest) { return kind << 28 | main << 13 | rest; };
    for (int i = 0; i < 4; i++)
        if (std::popcount(s[i]) >= 5) {
            int high = straight_high(s[i]);
            return high ? make(8, high, 0) : make(5, 0, top_bits(s[i], 5));
        }
    uint32_t four = s[0] & s[1] & s[2] & s[3];
    uint32_t odd = s[0] ^ s[1] ^ s[2] ^ s[3];
    uint32_t three = ((s[0] & s[1] & (s[2] | s[3])) | (s[2] & s[3] & (s[0] | s[1]))) & ~four;
    uint32_t two = all & ~odd & ~four;
    if (four) return make(7, four, top_bits(all & ~four, 1));
    if (three) {
        uint32_t best = std::bit_floor(three), pair = two | (three ^ best);
        if (pair) return make(6, best, std::bit_floor(pair));
    }
    if (int high = straight_high(all)) return make(4, high, 0);
    if (three) return make(3, three, top_bits(all & ~three, 2));
    if (std::popcount(two) >= 2) {
        uint32_t best = top_bits(two, 2);
        return make(2, best, top_bits(all & ~best, 1));
    }
    if (two) return make(1, two, top_bits(all & ~two, 3));
    return make(0, 0, top_bits(all, 5));
}

// ---- 상황에 번호 붙이기. gto_ai.py와 똑같아야 합니다. ----

struct View {
    int street, position, seats, opponents, to_call, pot, bet, chips, at_risk, raises;
    int raiser, lead;         // 없으면 -1
    int opener, opened;       // 프리플랍에서 맨 처음 레이즈한 자리와 레이즈 횟수
    bool last, can_raise;
    int min_raise, max_raise;
};

int step(double value, std::initializer_list<double> edges) {
    int found = 0;
    for (double edge : edges) found += value >= edge;
    return found;
}

constexpr int STACKS = 5, HANDS = 169, SPOTS0 = 20, SPOTS1 = 120, SPOTS2 = 144, SPOTS3 = 36;
constexpr int PRE = (SPOTS0 + SPOTS1 + SPOTS2 + SPOTS3) * STACKS * HANDS;
constexpr int BUCKETS = 30, POTS = 8, POST = POTS * 3 * 3 * 2 * 3 * 5 * 9 * BUCKETS;
constexpr int KEYS = PRE + POST;

// 뒤에 남은 사람 수로 본 자리. 0 빅블라인드, 1 스몰블라인드, 2 버튼, ... 7 이상은 7.
// 둘이서 칠 때는 8이 버튼, 9가 빅블라인드입니다.
int seat_class(int position, int seats) {
    if (seats == 2) return position == 0 ? 8 : 9;
    if (position == seats - 1) return 1;
    if (position == seats - 2) return 0;
    return min(position + 2, 7);
}

int hand_class(int a, int b) {
    int x = a % 13, y = b % 13, high = max(x, y), low = min(x, y);
    return a / 13 == b / 13 ? high * 13 + low : low * 13 + high;
}

// 레이즈가 나온 자리. 0 맨 앞자리, 1 버튼 세 칸 앞, 2 버튼 가까이, 3 버튼, 4 블라인드
int area(int seat) {
    if (seat == 8 || seat == 2) return 3;
    if (seat == 9 || seat < 2) return 4;
    return seat < 5 ? 2 : seat == 5 ? 1 : 0;
}

int before_flop_spot(const View& v) {
    int seat = seat_class(v.position, v.seats);
    int behind = seat == 8 ? 1 : seat == 9 ? 0 : seat < 2 ? seat : v.position + 2;
    double odds = double(v.to_call) / (v.pot + v.to_call);
    if (v.raises == 0) return seat * 2 + (v.opponents > behind);
    bool in_position = v.position < v.raiser;
    int raiser = seat_class(v.raiser, v.seats);
    if (v.raises == 1) {
        int me = seat >= 8 ? 3 : seat == 0 ? 2 : seat == 1 ? 1 : 0;
        int crowd = v.opponents - 1 > behind;
        int size = step(double(v.bet + v.to_call) / BB, {2.6, 4.6});
        return SPOTS0 + ((me * 5 + area(raiser)) * 2 + crowd) * 3 + size;
    }
    int raised = v.bet > BB, price = step(odds, {0.3, 0.38});
    if (v.raises == 2) {
        // 내가 처음 레이즈했으면 내 자리, 아니면 다시 레이즈한 사람의 자리. 뒤쪽일수록 넓게 겨룹니다.
        int where = v.seats == 2 ? 5 : area(raised ? seat : raiser);
        return SPOTS0 + SPOTS1 + (((where * 2 + raised) * 2 + in_position) * 2 + (v.opponents > 1)) * 3 + price;
    }
    int where = v.seats == 2 ? 2 : seat < 4 && raiser < 4;
    return SPOTS0 + SPOTS1 + SPOTS2 + ((where * 2 + raised) * 2 + in_position) * 3 + price;
}

double stack_to_pot(const View& v) { return double(v.at_risk - v.to_call) / (v.pot + v.to_call); }

int after_flop_spot(const View& v) {
    int lead = v.lead < 0 ? 0 : v.lead == v.position ? 1 : 2;
    int facing = 0;
    if (v.to_call > 0) {
        double odds = double(v.to_call) / (v.pot + v.to_call);
        facing = 1 + step(odds, {0.23, 0.31, 0.37}) + 4 * (v.raises > 1);
    }
    // 프리플랍에서 누가 팟을 키웠는지에 따라 패의 넓이가 다릅니다.
    // 0 둘이서 칠 때, 1 버튼과 블라인드가 연 팟, 2 버튼 가까이에서 연 팟, 3 앞자리가 연 팟
    int from = v.opener < 0 ? 4 : area(seat_class(v.opener, v.seats));
    int spot = v.seats == 2 ? 0 : from > 2 ? 1 : from == 2 ? 2 : 3;
    spot = spot * 2 + (v.opened > 1);
    spot = spot * 3 + v.street - 1;
    spot = spot * 3 + min(v.opponents, 3) - 1;
    spot = spot * 2 + v.last;
    spot = spot * 3 + lead;
    spot = spot * 5 + step(stack_to_pot(v), {0.6, 1.5, 3.5, 8});
    return spot * 9 + facing;
}

// 블라인드가 아닌데 레이즈 없이 콜만 하고 맨 처음 들어오는 것(림프)은 전략에서 뺍니다.
// 알려진 GTO에 없고, 넣으면 배워야 할 상황만 늘어납니다.
bool first_limp(const View& v) {
    return v.street == 0 && v.raises == 0 && v.to_call > 0 && v.can_raise && v.seats > 2 &&
           v.position < v.seats - 2 && v.opponents == v.position + 2;
}

int round_unit(double amount) { return (int)std::floor(amount / UNIT + 0.5) * UNIT; }

// 고를 수 있는 행동과 그 금액. stretch는 계산할 때 벳 크기를 조금씩 바꿔 보는 배율입니다.
struct Choice {
    bool ok[ACTIONS] = {};    // 규칙으로 할 수 있는 행동
    bool good[ACTIONS] = {};  // 그중 전략에 넣을 행동
    int to[ACTIONS] = {};
};

Choice all_choices(const View& v, double stretch) {
    Choice c;
    c.ok[FOLD] = v.to_call > 0;
    c.ok[CALL] = true;
    if (!v.can_raise) return c;
    int current = v.bet + v.to_call, after_call = v.pot + v.to_call;
    double room = v.at_risk - v.to_call;  // 콜한 뒤에 더 걸 수 있는 칩
    auto offer = [&](int action, double to, double limit) {
        int amount = min(max(round_unit(to), v.min_raise), v.max_raise);
        if (amount - current >= limit) return;  // 남은 칩을 거의 다 거는 크기면 올인만 씁니다.
        c.ok[action] = true;
        c.to[action] = amount;
    };
    bool shove;
    if (v.street == 0) {
        double stack = double(v.at_risk + v.bet) / BB, to = 0;
        double dead = max(0.0, v.pot - 1.5 * BB - (v.raises ? current : 0));  // 콜한 사람들의 칩
        if (v.raises == 0) to = 3 * BB + dead;
        if (v.raises == 1) to = (v.position < v.raiser ? 3 : 4) * current + dead;
        if (v.raises == 2) to = 2.3 * current;
        if (v.raises < 3) offer(SMALL, to * stretch, 0.4 * (v.at_risk + v.bet) - current);
        shove = v.raises >= 2 || stack <= (v.raises ? 40 : 25);
    } else {
        if (v.to_call == 0) {
            offer(SMALL, current + after_call * stretch / 3, 0.6 * room);
            offer(BIG, current + after_call * stretch * 0.75, 0.6 * room);
        } else if (v.raises < 4) {
            offer(SMALL, current + after_call * stretch * 0.5, 0.6 * room);
        }
        shove = stack_to_pot(v) <= 2;
    }
    if (shove) {
        c.ok[ALLIN] = true;
        int most = (v.bet + v.at_risk + UNIT - 1) / UNIT * UNIT;  // 상대가 맞출 수 있는 만큼만
        c.to[ALLIN] = min(max(most, v.min_raise), v.max_raise);
    }
    return c;
}

Choice choices(const View& v, double stretch) {
    Choice c = all_choices(v, stretch);
    std::copy(c.ok, c.ok + ACTIONS, c.good);
    if (first_limp(v)) c.good[CALL] = false;
    return c;
}

// ---- 한 판. 0번부터 플랍 뒤에 행동하는 순서이고 마지막이 버튼입니다. 규칙은 game.py와 같습니다. ----

struct Hand {
    int n, street = 0, turn = -1, current, min_raise = BB, raises = 0, raiser = -1, lead = -1;
    int opener = -1, opened = 0;
    int chips[MOST], bet[MOST] = {}, total[MOST] = {}, acted[MOST];
    bool folded[MOST] = {};

    Hand(int n, const int* stacks) : n(n), current(BB) {
        for (int i = 0; i < n; i++) chips[i] = stacks[i], acted[i] = -1;
        int small = n == 2 ? 1 : 0, big = n == 2 ? 0 : 1;
        pay(small, SB);
        pay(big, BB);
        go_on(big);
    }
    void pay(int i, int amount) {
        amount = min(amount, chips[i]);
        chips[i] -= amount, bet[i] += amount, total[i] += amount;
    }
    int pot() const {
        int sum = 0;
        for (int i = 0; i < n; i++) sum += total[i];
        return sum;
    }
    int live() const {
        int count = 0;
        for (int i = 0; i < n; i++) count += !folded[i];
        return count;
    }
    bool others_can_act(int me) const {
        for (int i = 0; i < n; i++)
            if (i != me && !folded[i] && chips[i] > 0) return true;
        return false;
    }
    int to_call(int me) const {
        int target = current;
        if (!others_can_act(me)) {
            int most = 0;
            for (int i = 0; i < n; i++)
                if (i != me && !folded[i]) most = max(most, bet[i]);
            target = min(target, most);
        }
        return min(max(target - bet[me], 0), chips[me]);
    }
    bool may_raise(int me) const {
        if (!others_can_act(me) || chips[me] <= to_call(me)) return false;
        return acted[me] < 0 || current - acted[me] >= min_raise;
    }
    View view() const {
        int me = turn;
        View v{};
        v.street = street, v.position = n - 1 - me, v.seats = n, v.opponents = live() - 1;
        v.to_call = to_call(me), v.pot = pot(), v.bet = bet[me], v.chips = chips[me], v.raises = raises;
        v.raiser = raiser < 0 ? -1 : n - 1 - raiser, v.lead = lead < 0 ? -1 : n - 1 - lead;
        v.opener = opener < 0 ? -1 : n - 1 - opener, v.opened = opened;
        v.last = true;
        int most = 0;
        for (int i = 0; i < n; i++)
            if (i != me && !folded[i]) {
                most = max(most, bet[i] + chips[i]);
                if (i > me) v.last = false;
            }
        v.at_risk = min(max(most - bet[me], 0), chips[me]);
        v.can_raise = may_raise(me);
        if (v.can_raise) {
            v.max_raise = bet[me] + chips[me];
            v.min_raise = min((current + min_raise + UNIT - 1) / UNIT * UNIT, v.max_raise);
        }
        return v;
    }
    void act(int action, int to) {
        int me = turn;
        if (action == FOLD) folded[me] = true;
        else if (action == CALL) pay(me, to_call(me));
        else {
            pay(me, to - bet[me]);
            min_raise = max(min_raise, to - current);
            current = to, raises++, raiser = me;
            if (street == 0) opened++, opener = opener < 0 ? me : opener;
        }
        acted[me] = current;
        go_on(me);
    }
    void go_on(int seat) {
        while (true) {
            turn = -1;
            if (live() > 1)
                for (int k = 1; k <= n; k++) {
                    int i = (seat + k) % n;
                    if (folded[i] || chips[i] == 0) continue;
                    if (to_call(i) > 0 || (acted[i] < 0 && others_can_act(i))) { turn = i; return; }
                }
            if (live() == 1 || street == 3) return;
            street++;
            for (int i = 0; i < n; i++) bet[i] = 0, acted[i] = -1;
            current = 0, min_raise = BB, raises = 0, lead = raiser;
            seat = n - 1;
        }
    }
    // 끝난 뒤 me가 번 칩. power는 자리마다 패의 세기입니다. 큰 쪽이 이깁니다.
    double profit(int me, const uint32_t* power) const {
        double won = 0;
        if (!folded[me]) {
            int floor = 0;
            while (true) {
                int level = 1 << 30;
                for (int i = 0; i < n; i++)
                    if (!folded[i] && total[i] > floor) level = min(level, total[i]);
                if (level == 1 << 30 || total[me] < level) break;
                int amount = 0, best = 0, same = 0;
                uint32_t top = 0;
                for (int i = 0; i < n; i++) {
                    amount += min(total[i], level) - min(total[i], floor);
                    if (!folded[i] && total[i] >= level) {
                        best++;
                        if (power[i] > top) top = power[i], same = 1;
                        else if (power[i] == top) same++;
                    }
                }
                if (best == 1) won += amount;
                else if (power[me] == top) won += double(amount) / same;
                floor = level;
            }
            // 가장 많이 건 사람의 콜 받지 못한 칩은 위에서 혼자 겨루는 팟으로 돌아옵니다.
        }
        return (won - total[me]) / BB;
    }
};

// ---- 패의 세기. 무늬만 바꾼 바닥은 같은 바닥이라 15만 가지뿐이므로 모두 미리 세어 둡니다. ----

constexpr int PAIRS = 1326;

int pair_index(int a, int b) { return a < b ? b * (b - 1) / 2 + a : a * (a - 1) / 2 + b; }

template <class Work>
void share_out(int count, Work work) {
    std::atomic<int> next = 0;
    std::vector<std::thread> threads;
    for (int i = 0; i < THREADS; i++)
        threads.emplace_back([&] {
            for (int k; (k = next++) < count;) work(k);
        });
    for (auto& t : threads) t.join();
}

// 0 없음, 1 숫자 하나로 되는 스트레이트, 2 플러시나 양쪽으로 열린 스트레이트
int draw(const Cards& board, int a, int b) {
    Cards all = board;
    all.add(a), all.add(b);
    if (std::popcount(all.suit[a / 13]) == 4 || std::popcount(all.suit[b / 13]) == 4) return 2;
    uint32_t table = 0, mine = 0;
    for (int i = 0; i < 4; i++) table |= board.suit[i], mine |= all.suit[i];
    if (straight_high(mine)) return 0;
    int outs = 0;
    for (int r = 0; r < 13; r++) outs += straight_high(mine | 1u << r) && !straight_high(table | 1u << r);
    return min(outs, 2);
}

struct Strength {
    std::unordered_map<uint64_t, int> index;
    std::vector<Cards> boards;
    std::vector<uint8_t> bucket;

    // 무늬를 카드가 많은 순서로 늘어놓아, 무늬만 다른 바닥이 같은 이름을 갖게 합니다.
    static uint64_t name(const Cards& board, int* place) {
        int order[4] = {0, 1, 2, 3};
        std::stable_sort(order, order + 4, [&](int x, int y) { return board.suit[x] > board.suit[y]; });
        uint64_t key = 0;
        for (int i = 0; i < 4; i++) key = key << 13 | board.suit[order[i]], place[order[i]] = i;
        return key;
    }
    void add_boards(Cards board, int from, int left) {
        if (!left) {
            for (int i = 0; i < 3; i++)
                if (board.suit[i] < board.suit[i + 1]) return;
            int place[4];
            index[name(board, place)] = (int)boards.size();
            boards.push_back(board);
            return;
        }
        for (int card = from; card < 52; card++) {
            Cards next = board;
            next.add(card);
            add_boards(next, card + 1, left - 1);
        }
    }
    Strength() {
        for (int shown : {3, 4, 5}) add_boards({}, 0, shown);
        bucket.assign(boards.size() * PAIRS, 0);
        share_out((int)boards.size(), [&](int k) { count(k); });
    }
    void count(int k) {
        const Cards& board = boards[k];
        int shown = 0;
        for (uint32_t s : board.suit) shown += std::popcount(s);
        std::vector<uint32_t> scores(PAIRS), sorted;
        for (int b = 0; b < 52; b++)
            for (int a = 0; a < b; a++) {
                Cards all = board;
                all.add(a), all.add(b);
                int cards = 0;
                for (uint32_t s : all.suit) cards += std::popcount(s);
                if (cards < shown + 2) continue;  // 바닥에 있는 카드
                sorted.push_back(scores[pair_index(a, b)] = score(all));
            }
        std::sort(sorted.begin(), sorted.end());
        for (int b = 0; b < 52; b++)
            for (int a = 0; a < b; a++) {
                uint32_t mine = scores[pair_index(a, b)];
                if (!mine) continue;
                auto [low, high] = std::equal_range(sorted.begin(), sorted.end(), mine);
                // 이 바닥에서 나보다 센 패의 비율. 비기는 패는 절반만 셉니다.
                double rank = 1 - double((low - sorted.begin()) + (high - sorted.begin())) / 2 / sorted.size();
                int found;
                if (shown == 5)
                    found = step(rank, {0.01, 0.03, 0.06, 0.10, 0.15, 0.21, 0.28, 0.36, 0.46, 0.58, 0.72, 0.86});
                else
                    found = step(rank, {0.02, 0.05, 0.09, 0.15, 0.23, 0.33, 0.45, 0.60, 0.78}) * 3 + draw(board, a, b);
                bucket[(size_t)k * PAIRS + pair_index(a, b)] = (uint8_t)found;
            }
    }
};

const Strength& strength() {
    static const Strength table;
    return table;
}

// 이 상황의 첫 번호. 여기에 패의 번호를 더합니다.
int first_key(const View& v) {
    if (v.street) return PRE + after_flop_spot(v) * BUCKETS;
    int stack = step(double(v.at_risk + v.bet) / BB, {10, 20, 40, 75});
    return (before_flop_spot(v) * STACKS + stack) * HANDS;
}

// ---- 카드 한 벌을 나눈 결과 ----

struct Deal {
    int n;
    int hole[MOST][2], board[5];
    uint32_t power[MOST];
    int row[3] = {-1, -1, -1}, place[3][4];  // 라운드마다 바닥의 번호와 무늬의 새 자리

    Deal(int n, Rng& rng) : n(n) {
        int deck[52];
        for (int i = 0; i < 52; i++) deck[i] = i;
        for (int i = 0; i < 2 * n + 5; i++) std::swap(deck[i], deck[i + rng.below(52 - i)]);
        for (int i = 0; i < n; i++) hole[i][0] = deck[2 * i], hole[i][1] = deck[2 * i + 1];
        Cards table;
        for (int i = 0; i < 5; i++) table.add(board[i] = deck[2 * n + i]);
        for (int i = 0; i < n; i++) {
            Cards all = table;
            all.add(hole[i][0]), all.add(hole[i][1]);
            power[i] = score(all);
        }
    }
    // 두 장 a, b의 등급
    int find(int a, int b, int street) {
        const Strength& known = strength();
        int s = street - 1;
        if (row[s] < 0) {
            Cards shown;
            for (int i = 0; i < street + 2; i++) shown.add(board[i]);
            row[s] = known.index.at(Strength::name(shown, place[s]));
        }
        auto moved = [&](int card) { return place[s][card / 13] * 13 + card % 13; };
        return known.bucket[(size_t)row[s] * PAIRS + pair_index(moved(a), moved(b))];
    }
    int key(const View& v, int me) {
        int a = hole[me][0], b = hole[me][1];
        return first_key(v) + (v.street ? find(a, b, v.street) : hand_class(a, b));
    }
};

// ---- 배우기 ----

struct Row {
    float value[ACTIONS];
};
using Rows = std::vector<Row>;

void match(const Row& regret, const Choice& c, double* chance) {
    double sum = 0;
    int count = 0;
    for (int a = 0; a < ACTIONS; a++) {
        chance[a] = c.good[a] && regret.value[a] > 0 ? regret.value[a] : 0;
        sum += chance[a], count += c.good[a];
    }
    for (int a = 0; a < ACTIONS; a++) chance[a] = sum > 0 ? chance[a] / sum : c.good[a] ? 1.0 / count : 0;
}

int pick(const double* chance, Rng& rng) {
    double roll = rng.real();
    int found = CALL;
    for (int a = 0; a < ACTIONS; a++)
        if (chance[a] > 0) {
            found = a;
            if ((roll -= chance[a]) < 0) break;
        }
    return found;
}

int pick_any(const Choice& c, Rng& rng) {
    while (true)
        if (int a = rng.below(ACTIONS); c.ok[a]) return a;
}

double stretch(Rng& rng) { return 0.75 + 0.6 * rng.real(); }

// 상대는 가끔(STRAY) 엉뚱한 행동도 합니다. 그래야 드문 상황에서 어떻게 할지도 배웁니다.
constexpr double STRAY = 0.03;
constexpr int MANY = 990;  // 바닥 다섯 장과 상대의 두 장을 뺀 45장에서 두 장을 고르는 수

// 바닥과 상대의 패를 정해 두고, me가 들 수 있는 모든 패를 한꺼번에 배웁니다.
struct Learner {
    Rows &regret, &total;  // 후회의 합, 고른 비율의 합
    const Rows* fixed;     // 있으면 배우는 사람 말고는 모두 이 전략대로 칩니다.
    Rng rng;
    Deal& deal;
    int me;

    int count = 0;
    uint8_t place[4][MANY];  // 라운드마다 패의 번호
    uint8_t beats[MANY];     // 상대들의 패 사이에서 몇 번째로 센지
    uint32_t rank[MOST];     // beats와 견줄 상대들의 순위

    void learn(const Hand& start) {
        bool used[52] = {};
        for (int card : deal.board) used[card] = true;
        std::vector<uint32_t> levels;
        for (int i = 0; i < deal.n; i++)
            if (i != me) used[deal.hole[i][0]] = used[deal.hole[i][1]] = true, levels.push_back(deal.power[i]);
        std::sort(levels.begin(), levels.end());
        levels.erase(std::unique(levels.begin(), levels.end()), levels.end());
        auto order = [&](uint32_t power) {  // 지는 상대 수의 두 배. 비기면 1을 더합니다.
            auto [low, high] = std::equal_range(levels.begin(), levels.end(), power);
            return uint32_t((low - levels.begin()) * 2 + (high - low));
        };
        for (int i = 0; i < deal.n; i++) rank[i] = i == me ? 0 : order(deal.power[i]);

        Cards board;
        for (int card : deal.board) board.add(card);
        for (int b = 0; b < 52; b++)
            for (int a = 0; a < b; a++) {
                if (used[a] || used[b]) continue;
                Cards all = board;
                all.add(a), all.add(b);
                beats[count] = (uint8_t)order(score(all));
                place[0][count] = (uint8_t)hand_class(a, b);
                for (int street = 1; street < 4; street++) place[street][count] = (uint8_t)deal.find(a, b, street);
                count++;
            }
        std::vector<float> reach(count, 1.0f), worth(count);
        walk(start, reach.data(), worth.data());
    }

    void finish_hand(const Hand& hand, float* worth) {
        double by_rank[2 * MOST];
        for (uint32_t r = 0; r < 2 * MOST; r++) {
            rank[me] = r;
            by_rank[r] = r && (hand.folded[me] || hand.live() == 1) ? by_rank[0] : hand.profit(me, rank);
        }
        for (int h = 0; h < count; h++) worth[h] = (float)by_rank[beats[h]];
    }

    // reach는 패마다 me가 여기까지 스스로 왔을 비율, worth는 패마다 앞으로 벌 칩입니다.
    void walk(Hand hand, const float* reach, float* worth) {
        View v;
        Choice c;
        double chance[ACTIONS];
        while (hand.turn >= 0 && !hand.folded[me]) {
            v = hand.view();
            c = choices(v, stretch(rng));
            if (hand.turn == me) return decide(hand, v, c, reach, worth);
            match((fixed ? *fixed : regret)[deal.key(v, hand.turn)], c, chance);
            int a = !fixed && rng.real() < STRAY ? pick_any(c, rng) : pick(chance, rng);
            hand.act(a, c.to[a]);
        }
        finish_hand(hand, worth);
    }

    void decide(const Hand& hand, const View& v, const Choice& c, const float* reach, float* worth) {
        int first = first_key(v), kinds = v.street ? BUCKETS : HANDS;
        const uint8_t* kind = place[v.street];
        double chance[HANDS][ACTIONS], gain[HANDS][ACTIONS] = {}, weight[HANDS] = {};
        for (int k = 0; k < kinds; k++) match(regret[first + k], c, chance[k]);

        std::vector<float> values(count * (ACTIONS + 1));
        float* next_reach = &values[count * ACTIONS];
        std::fill(worth, worth + count, 0.0f);
        for (int a = 0; a < ACTIONS; a++) {
            if (!c.good[a]) continue;
            float* value = &values[count * a];
            for (int h = 0; h < count; h++) next_reach[h] = reach[h] * (float)chance[kind[h]][a];
            Hand next = hand;
            next.act(a, c.to[a]);
            walk(next, next_reach, value);
            for (int h = 0; h < count; h++) worth[h] += value[h] * (float)chance[kind[h]][a];
        }
        for (int a = 0; a < ACTIONS; a++)
            if (c.good[a])
                for (int h = 0; h < count; h++) gain[kind[h]][a] += values[count * a + h] - worth[h];
        for (int h = 0; h < count; h++) weight[kind[h]] += reach[h];
        for (int k = 0; k < kinds; k++)
            for (int a = 0; a < ACTIONS; a++) {
                regret[first + k].value[a] += (float)gain[k][a];
                total[first + k].value[a] += (float)(weight[k] * chance[k][a]);
            }
    }
};

// 게임에서 나오는 칩에 맞춰, 절반은 모두 100BB로 시작하고 나머지는 저마다 다릅니다.
int make_table(Rng& rng, int* stacks) {
    static const int seats[] = {2, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 6, 6, 6, 7, 8, 8, 9, 10, 10};
    int n = seats[rng.below(20)];
    bool same = rng.real() < 0.5;
    for (int i = 0; i < n; i++)
        stacks[i] = same ? 100 * BB : (int)(std::exp(std::log(4.0) + rng.real() * std::log(75.0)) * 2) * 50;
    return n;
}

// 컴퓨터가 절전 상태였던 시간은 빼고 셉니다.
double now() {
    ULONGLONG ticks;
    QueryUnbiasedInterruptTime(&ticks);
    return ticks / 1e7;
}

template <class Work>
void in_parallel(double seconds, uint64_t seed, Work work) {
    double end = now() + seconds;
    std::vector<std::thread> threads;
    for (int i = 0; i < THREADS; i++)
        threads.emplace_back([=, &work] {
            Rng rng(seed * 1000 + i);
            while (now() < end) work(rng, i);
        });
    for (auto& t : threads) t.join();
}

void save(const char* file, const Rows& regret, const Rows& total) {
    FILE* f = fopen(file, "wb");
    fwrite(regret.data(), sizeof(Row), KEYS, f), fwrite(total.data(), sizeof(Row), KEYS, f);
    fclose(f);
}

bool load(const char* file, Rows& regret, Rows& total) {
    FILE* f = fopen(file, "rb");
    if (!f) return false;
    bool ok = fread(regret.data(), sizeof(Row), KEYS, f) == KEYS && fread(total.data(), sizeof(Row), KEYS, f) == KEYS;
    fclose(f);
    return ok;
}

void train(double seconds, const char* file) {
    Rows regret(KEYS), total(KEYS);
    std::atomic<long long> hands = 0;
    strength();
    // 처음의 서툰 전략은 갈수록 적게 치도록 조금씩 줄여 가며 더합니다.
    const int rounds = 100;
    for (int round = 1; round <= rounds; round++) {
        in_parallel(seconds / rounds, round, [&](Rng& rng, int) {
            int stacks[MOST], n = make_table(rng, stacks);
            Deal deal(n, rng);
            for (int me = 0; me < n; me++)
                Learner{regret, total, nullptr, Rng(rng.next()), deal, me}.learn(Hand(n, stacks));
            hands++;
        });
        if (round < rounds)
            for (Rows* rows : {&regret, &total})
                for (Row& row : *rows)
                    for (float& value : row.value) value *= (float)std::pow(round / (round + 1.0), rows == &total ? 2 : 1);
        if (round % 20 == 0) printf("%d%%  %lld판\n", round, hands.load()), fflush(stdout), save(file, regret, total);
    }
    save(file, regret, total);
}

// 거의 못 본 상황은 비슷한 상황들을 합쳐서 채웁니다. 합친 상황의 이름을 돌려줍니다.
int similar(int key, int step) {
    if (key < PRE) {
        int hand = key % HANDS, spot = key / HANDS / STACKS;
        if (step == 1) return spot * STACKS * HANDS + hand;  // 칩의 양은 보지 않습니다.
        int first = 0;  // 레이즈 횟수만 봅니다.
        for (int more : {SPOTS0, SPOTS1, SPOTS2})
            if (spot >= first + more) first += more;
            else break;
        return first * STACKS * HANDS + hand;
    }
    int k = key - PRE, last = k % (9 * BUCKETS), place = k / (9 * BUCKETS);  // 받은 벳과 패는 늘 봅니다.
    int same = step == 1 ? place / 30 * 30 : place / 90 % 3 * 90;  // 처음에는 팟의 종류와 사람 수도 봅니다.
    return PRE + same * 9 * BUCKETS + last;
}

double sum_of(const Row& row) {
    double sum = 0;
    for (float value : row.value) sum += value;
    return sum;
}

// 게임에서 쓸 전략. 평균에서 아주 드문 행동은 잡음으로 보고 버립니다.
Rows finish(const Rows& total) {
    constexpr double ENOUGH = 30;
    Rows done = total;
    int filled = 0;
    for (int step : {1, 2}) {
        Rows wide(KEYS);
        for (int key = 0; key < KEYS; key++)
            for (int a = 0; a < ACTIONS; a++) wide[similar(key, step)].value[a] += total[key].value[a];
        for (int key = 0; key < KEYS; key++)
            if (sum_of(done[key]) < ENOUGH) done[key] = wide[similar(key, step)], filled += step == 1;
    }
    for (Row& row : done) {
        double sum = sum_of(row), kept = 0;
        for (float& value : row.value) kept += value = value >= sum * 0.03 ? value : 0;
        for (float& value : row.value) value = kept > 0 ? float(value / kept) : 0;
    }
    printf("상황 %d개 가운데 %d개는 비슷한 상황에서 채웠습니다.\n", KEYS, filled);
    return done;
}

// 모두가 이 전략으로 칠 때, 한 사람만 이 전략을 이용하도록 새로 배우면 얼마나 더 버는지 잽니다.
void check(const char* file, int n, double seconds) {
    Rows regret(KEYS), total(KEYS);
    if (!load(file, regret, total)) return (void)puts("파일이 없습니다.");
    Rows plan = finish(total), own(KEYS), unused(KEYS);
    strength();
    int stacks[MOST];
    std::fill(stacks, stacks + n, 100 * BB);
    in_parallel(seconds * 0.7, 777, [&](Rng& rng, int) {
        Deal deal(n, rng);
        for (int me = 0; me < n; me++)
            Learner{own, unused, &plan, Rng(rng.next()), deal, me}.learn(Hand(n, stacks));
    });
    struct Sum { double gain = 0, square = 0; long long count = 0; char pad[40]; };
    std::vector<Sum> sums(THREADS);
    in_parallel(seconds * 0.3, 888, [&](Rng& rng, int id) {
        Deal deal(n, rng);
        double gain = 0;
        for (int me = 0; me < n; me++)
            for (int smart = 0; smart < 2; smart++) {
                Hand hand(n, stacks);
                while (hand.turn >= 0 && !hand.folded[me]) {
                    View v = hand.view();
                    Choice c = choices(v, stretch(rng));
                    double chance[ACTIONS];
                    int key = deal.key(v, hand.turn);
                    if (smart && hand.turn == me) {  // 배운 것 가운데 가장 좋은 행동만 합니다.
                        int best = CALL;
                        for (int a = 0; a < ACTIONS; a++)
                            if (c.good[a] && (!c.good[best] || own[key].value[a] > own[key].value[best])) best = a;
                        hand.act(best, c.to[best]);
                        continue;
                    }
                    match(plan[key], c, chance);
                    int a = pick(chance, rng);
                    hand.act(a, c.to[a]);
                }
                gain += (smart ? 1 : -1) * hand.profit(me, deal.power) / n;
            }
        sums[id].gain += gain, sums[id].square += gain * gain, sums[id].count++;
    });
    double gain = 0, square = 0;
    long long count = 0;
    for (auto& s : sums) gain += s.gain, square += s.square, count += s.count;
    gain /= count;
    printf("%d명: 이 전략만 노려서 배운 상대가 100판에 %.1fBB 더 법니다. (오차 %.1f, %lld판)\n", n, gain * 100,
           std::sqrt((square / count - gain * gain) / count) * 100, count);
}

// 상황마다 다섯 행동의 비율을 0~35로 바꿔 글자 하나씩(0~9, a~z) 씁니다.
void write_table(const char* file, const char* out) {
    Rows regret(KEYS), total(KEYS);
    if (!load(file, regret, total)) return (void)puts("파일이 없습니다.");
    std::string text;
    for (const Row& row : finish(total))
        for (float value : row.value) text += "0123456789abcdefghijklmnopqrstuvwxyz"[(int)(value * 35 + 0.5)];
    FILE* f = fopen(out, "wb");
    fwrite(text.data(), 1, text.size(), f);
    fclose(f);
}

// 아무렇게나 친 판의 장면마다 상황 번호와 고를 수 있는 금액을 적습니다.
void samples(int count, const char* out) {
    FILE* f = fopen(out, "wb");
    Rng rng(4242);
    for (int i = 0; i < count; i++) {
        int stacks[MOST], n = make_table(rng, stacks);
        Deal deal(n, rng);
        Hand hand(n, stacks);
        fprintf(f, "%d", n);
        for (int k = 0; k < n; k++) fprintf(f, " %d %d %d", stacks[k], deal.hole[k][0], deal.hole[k][1]);
        for (int card : deal.board) fprintf(f, " %d", card);
        fprintf(f, "\n");
        while (hand.turn >= 0) {
            View v = hand.view();
            Choice c = choices(v, 1), used = choices(v, stretch(rng));
            int a = rng.real() < 0.6 ? (int)CALL : pick_any(used, rng);
            fprintf(f, " %d", deal.key(v, hand.turn));
            for (int k = 0; k < ACTIONS; k++) fprintf(f, " %d", c.ok[k] ? c.to[k] : -1);
            fprintf(f, " %d %d\n", a, used.to[a]);
            hand.act(a, used.to[a]);
        }
        fprintf(f, "=");
        for (int k = 0; k < n; k++) fprintf(f, " %.4f", hand.profit(k, deal.power));
        fprintf(f, "\n");
    }
    fclose(f);
}

int main(int argc, char** argv) {
    SetConsoleOutputCP(CP_UTF8);
    SetPriorityClass(GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS);  // 다른 일을 방해하지 않게
    std::string mode = argc > 1 ? argv[1] : "";
    if (mode == "train" && argc == 4) train(atof(argv[2]), argv[3]);
    else if (mode == "check" && argc == 5) check(argv[2], atoi(argv[3]), atof(argv[4]));
    else if (mode == "export" && argc == 4) write_table(argv[2], argv[3]);
    else if (mode == "samples" && argc == 4) samples(atoi(argv[2]), argv[3]);
    else puts("train 초 파일 | check 파일 인원 초 | export 파일 gto.txt | samples 판수 파일");
}
