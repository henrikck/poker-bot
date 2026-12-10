"""
Local No-Limit Hold'em simulator: test the bot without the server.

    python sim/simulate.py hu 30          30 heads-up matches against each test bot (arena format)
    python sim/simulate.py ring 10        10 single-table tournaments, our bot vs a mixed field

States, history entries and move corrections mimic the server (see docs/BOT_API.md).
"""
import os
import random
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bot"))
sys.path.insert(0, HERE)
os.environ.setdefault("BOT_TIME_SCALE", "0.08")
os.environ.setdefault("TRASH_LLM", "0")  # no API calls (or bills) for thousands of simulated hands
os.environ.setdefault("BOT_STATS_FILE", os.path.join(tempfile.gettempdir(), "sim_opponent_stats.json"))

import bot  # noqa: E402
import testbots  # noqa: E402
from poker_utils import DECK, evaluate, hand_name  # noqa: E402

if "SIM_NEVER_FOLD" in os.environ and hasattr(bot, "NEVER_FOLD"):
    bot.NEVER_FOLD = os.environ["SIM_NEVER_FOLD"] == "1"


class Seat:
    def __init__(self, name, fn, stack):
        self.name, self.fn, self.stack = name, fn, stack
        self.pending, self.last_hand = [], None

    def reset(self):
        self.hole, self.bet, self.total = [], 0, 0
        self.folded, self.all_in = False, False


def positions(n):
    if n == 2:
        return ["BTN", "BB"]
    labels = ["BTN", "SB", "BB"] + ["UTG", "MP", "MP", "MP", "MP", "CO"][:max(0, n - 4)] + (["CO"] if n > 3 else [])
    return labels[:n]


class Hand:
    def __init__(self, seats, button, sb, bb, number, extra=None):
        self.seats = seats  # in seat order, all with chips
        self.n = len(seats)
        self.button, self.sb, self.bb, self.number, self.extra = button, sb, bb, number, extra or {}
        self.history, self.board = [], []
        self.pos = {}
        labels = positions(self.n)
        for i in range(self.n):
            self.pos[seats[(button + i) % self.n].name] = labels[i]

    def live(self):
        return [s for s in self.seats if not s.folded]

    def post(self, seat, amount, kind):
        amount = min(amount, seat.stack)
        seat.stack -= amount
        seat.bet += amount
        seat.total += amount
        seat.all_in = seat.stack == 0
        self.history.append({"street": "preflop", "player": seat.name, "action": kind, "amount": amount})

    def state(self, seat, legal):
        if seat.pending:
            seat.last_hand, missed = seat.pending[-1], seat.pending[:-1]
            seat.pending = []
        else:
            missed = []
        players = [{"name": s.name, "seat": i, "stack": s.stack, "bet": s.bet, "folded": s.folded,
                    "all_in": s.all_in, "position": self.pos[s.name], "is_you": s is seat}
                   for i, s in enumerate(self.seats)]
        st = {"hand_number": self.number, "street": self.street, "board": list(self.board),
              "pot": sum(s.total for s in self.seats), "current_bet": self.cur,
              "small_blind": self.sb, "big_blind": self.bb, "ante": 0,
              "you": {"name": seat.name, "seat": self.seats.index(seat), "hole_cards": list(seat.hole),
                      "stack": seat.stack, "bet": seat.bet, "position": self.pos[seat.name]},
              "players": players, "legal": legal, "history": [dict(h) for h in self.history],
              "last_hand": seat.last_hand, "missed_hands": missed, "chat": []}
        st.update(self.extra)
        return st

    def ask(self, seat, can_raise):
        to_call = min(self.cur - seat.bet, seat.stack)
        actions = (["fold", "call"] if to_call else ["check"]) + (["raise"] if can_raise else [])
        min_raise = min(self.cur + self.min_inc, seat.stack + seat.bet) if can_raise else 0
        legal = {"actions": actions, "to_call": to_call, "min_raise": min_raise,
                 "max_raise": seat.stack + seat.bet if can_raise else 0}
        started = time.time()
        try:
            a = seat.fn(self.state(seat, legal)) or {}
        except Exception as e:
            print("!!", seat.name, "crashed:", repr(e))
            a = {}
        self.think_time[seat.name] = max(self.think_time.get(seat.name, 0), time.time() - started)
        if a.get("chat"):
            self.chats.append((seat.name, a["chat"]))
        kind, amount = str(a.get("action", "check")).lower(), a.get("amount")
        if kind in ("all_in", "allin"):
            kind, amount = ("raise", seat.stack + seat.bet) if can_raise else ("call", None)
        if kind == "bet":
            kind = "raise"
        if kind not in ("fold", "check", "call", "raise"):
            kind = "check"
        if kind == "fold" and to_call == 0:
            kind = "check"
        if kind == "check" and to_call > 0:
            kind = "fold"
        if kind == "call" and to_call == 0:
            kind = "check"
        if kind == "raise" and not can_raise:
            kind = "call" if to_call else "check"
        if kind == "raise":
            try:
                amount = int(amount)
            except (TypeError, ValueError):
                amount = min_raise
            amount = max(min_raise, min(legal["max_raise"], amount))
        return kind, amount, to_call

    def betting_round(self, street):
        self.street = street
        if street == "preflop":
            first = (self.button + (1 if self.n == 2 else 3)) % self.n
        else:
            first = (self.button + 1) % self.n
            for s in self.seats:
                s.bet = 0
            self.cur, self.min_inc = 0, self.bb
        order = [self.seats[(first + i) % self.n] for i in range(self.n)]
        need = [s for s in order if not s.folded and not s.all_in]
        no_raise, acted = set(), set()
        i = 0
        while need and len(self.live()) > 1:
            s = order[i % self.n]
            i += 1
            if s not in need:
                continue
            need.remove(s)
            if s.folded or s.all_in:
                continue
            others = [o for o in order if o is not s and not o.folded and not o.all_in]
            to_call = min(self.cur - s.bet, s.stack)
            if not others and to_call == 0:
                continue
            can_raise = bool(others) and s.stack > to_call and s.name not in no_raise
            kind, amount, to_call = self.ask(s, can_raise)
            entry = {"street": street, "player": s.name}
            if kind == "fold":
                s.folded = True
                entry["action"] = "fold"
            elif kind == "check":
                entry["action"] = "check"
            elif kind == "call":
                s.stack -= to_call
                s.bet += to_call
                s.total += to_call
                s.all_in = s.stack == 0
                entry.update(action="all_in" if s.all_in else "call", amount=to_call, to=s.bet)
            else:
                added = amount - s.bet
                s.stack -= added
                s.bet = amount
                s.total += added
                s.all_in = s.stack == 0
                inc = amount - self.cur
                entry.update(action="all_in" if s.all_in else ("bet" if self.cur == 0 else "raise"),
                             amount=amount, to=amount)
                if inc >= self.min_inc:
                    self.min_inc = inc
                    no_raise = set()
                else:
                    no_raise = set(acted)
                self.cur = max(self.cur, amount)
                need = [o for o in order if o is not s and not o.folded and not o.all_in]
                acted = set()
            acted.add(s.name)
            self.history.append(entry)
        # return an uncalled bet
        bets = sorted((s.bet for s in self.seats), reverse=True)
        if len(bets) > 1 and bets[0] > bets[1]:
            top = max(self.seats, key=lambda s: s.bet)
            refund = bets[0] - bets[1]
            top.bet -= refund
            top.total -= refund
            top.stack += refund
            top.all_in = top.stack == 0 and not top.folded and top.all_in

    def play(self, deck):
        for s in self.seats:
            s.reset()
            s.hole = [deck.pop(), deck.pop()]
        self.cur, self.min_inc, self.street = self.bb, self.bb, "preflop"
        self.think_time, self.chats = {}, []
        sb_i = self.button if self.n == 2 else (self.button + 1) % self.n
        bb_i = (sb_i + 1) % self.n
        self.post(self.seats[sb_i], self.sb, "small_blind")
        self.post(self.seats[bb_i], self.bb, "big_blind")
        self.betting_round("preflop")
        for street, count in (("flop", 3), ("turn", 1), ("river", 1)):
            if len(self.live()) < 2:
                break
            cards = [deck.pop() for _ in range(count)]
            self.board += cards
            self.history.append({"street": street, "action": "deal", "cards": cards})
            if sum(1 for s in self.live() if not s.all_in) >= 2:
                self.betting_round(street)
            else:
                self.street = street
        return self.award()

    def award(self):
        pot = sum(s.total for s in self.seats)
        live = self.live()
        winners, shown = {}, []
        showdown = len(live) > 1
        if not showdown:
            winners[live[0].name] = pot
            live[0].stack += pot
        else:
            scores = {s.name: evaluate(s.hole + self.board) for s in live}
            shown = [{"player": s.name, "cards": s.hole, "hand": hand_name(s.hole + self.board)} for s in live]
            prev = 0
            levels = sorted(set(s.total for s in live))
            for lv in levels:
                part = sum(min(s.total, lv) - min(s.total, prev) for s in self.seats)
                elig = [s for s in live if s.total >= lv]
                best = max(scores[s.name] for s in elig)
                ws = [s for s in elig if scores[s.name] == best]
                for k, w in enumerate(ws):
                    share = part // len(ws) + (part % len(ws) if k == 0 else 0)
                    w.stack += share
                    winners[w.name] = winners.get(w.name, 0) + share
                prev = lv
            extra = sum(max(0, s.total - prev) for s in self.seats)
            if extra:
                ws[0].stack += extra
                winners[ws[0].name] = winners.get(ws[0].name, 0) + extra
        record = {"hand_number": self.number, "board": list(self.board), "pot": pot, "showdown": showdown,
                  "shown": shown, "winners": [{"player": k, "amount": v} for k, v in winners.items()],
                  "actions": self.history}
        for s in self.seats:
            s.pending.append(record)
        return record


LEVELS = [(10, 20), (15, 30), (25, 50), (40, 80), (60, 120), (100, 200), (150, 300), (250, 500),
          (400, 800), (600, 1200), (1000, 2000), (2000, 4000)]


def heads_up(fn_a, fn_b, names=("ReLU Rocket", "Villain"), stack=1000, per_level=8, limit=250):
    seats = [Seat(names[0], fn_a, stack), Seat(names[1], fn_b, stack)]
    random.shuffle(seats)
    button, number, think, chats = 0, 0, 0.0, []
    while all(s.stack > 0 for s in seats) and number < limit:
        sb, bb = LEVELS[min(number // per_level, len(LEVELS) - 1)]
        number += 1
        deck = DECK[:]
        random.shuffle(deck)
        opp = {s.name: [o.name for o in seats if o is not s][0] for s in seats}
        hand = Hand(seats, button, sb, bb, number)
        hand.extra = {}
        # per-seat "match" info is the same shape for both; the opponent name differs per seat
        orig_state = hand.state
        hand.state = lambda seat, legal, _o=orig_state: dict(_o(seat, legal), match={
            "opponent": opp[seat.name], "starting_stack": stack, "hands_per_level": per_level, "hand_limit": limit})
        hand.play(deck)
        think = max(think, hand.think_time.get(names[0], 0))
        chats += [c for c in hand.chats if c[0] == names[0]]
        button = 1 - button
    winner = max(seats, key=lambda s: s.stack)
    return winner.name == names[0], number, think, chats


def ring(fns, stack=3000, per_level=12):
    seats = [Seat(name, fn, stack) for name, fn in fns]
    random.shuffle(seats)
    out, button, number = [], 0, 0
    while len(seats) > 1:
        sb, bb = LEVELS[min(number // per_level, len(LEVELS) - 1)]
        number += 1
        deck = DECK[:]
        random.shuffle(deck)
        Hand(seats, button % len(seats), sb, bb, number).play(deck)
        busted = [s for s in seats if s.stack == 0]
        out += [s.name for s in busted]
        seats = [s for s in seats if s.stack > 0]
        button += 1
    return out + [seats[0].name]  # finishing order, last = winner


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "hu"
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    random.seed(int(sys.argv[3]) if len(sys.argv) > 3 else None)
    if mode == "hu":
        only = sys.argv[4].split(",") if len(sys.argv) > 4 else list(testbots.BOTS)
        total_w = total_n = 0
        for name in only:
            wins, hands_played, worst = 0, 0, 0.0
            for _ in range(count):
                won, n, think, chats = heads_up(bot.decide, testbots.BOTS[name], names=("ReLU Rocket", name))
                wins += won
                hands_played += n
                worst = max(worst, think)
            total_w += wins
            total_n += count
            print("vs %-11s won %3d/%-3d (%3.0f%%)  avg %5.1f hands/match  slowest decision %.2fs"
                  % (name, wins, count, 100.0 * wins / count, hands_played / float(count), worst))
            sys.stdout.flush()
        print("TOTAL %d/%d (%.0f%%)" % (total_w, total_n, 100.0 * total_w / total_n))
        print("sample chat:", [c[1] for c in chats][:4])
    elif mode == "mirror":
        wins = sum(heads_up(bot.decide, testbots.BOTS["equity_bot"])[0] for _ in range(count))
        print(wins, count)
    else:
        field = [("ReLU Rocket", bot.decide)] + [(n, f) for n, f in testbots.BOTS.items()]
        places = []
        for t in range(count):
            order = ring(field)
            place = len(order) - order.index("ReLU Rocket")
            places.append(place)
            print("tournament %d: finished #%d of %d, winner %s" % (t + 1, place, len(order), order[-1]))
            sys.stdout.flush()
        print("wins %d/%d, avg place %.2f (random would be %.1f)"
              % (places.count(1), count, sum(places) / float(count), (len(field) + 1) / 2.0))


if __name__ == "__main__":
    main()
