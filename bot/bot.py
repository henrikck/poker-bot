"""
YOUR POKER BOT. decide() is called every time it is your turn.

    python bot.py          play (first run registers your team and saves your key to .env)
    python bot.py --test   try decide() on sample situations, no server needed

Strategy:
  * preflop: hands ranked by equity; position-aware open ranges, Nash-like push/fold
    when stacks are short, 3-bet/call/fold by equity against the raiser's estimated range
  * postflop: Monte Carlo equity against each opponent's range, narrowed by their
    actions this hand (bets mean strength, calls mean something) and their habits
  * opponents.py keeps stats on every player (VPIP, PFR, all-in rate, fold-to-bet,
    cards shown) and widens/narrows their ranges accordingly: maniacs get called
    lighter, calling stations never get bluffed, folders get bluffed
  * trash.py does the talking: one short roast every street
"""
import os
import random
import traceback

import opponents
import trash
from hands import equity_vs, hand_key, percentile, push_fraction, top_range
from poker_client import run
from poker_utils import equity, pot_odds

TIME_SCALE = float(os.environ.get("BOT_TIME_SCALE", "1"))
NEVER_FOLD = False  # True turns every fold into a call (sim: 23% vs equity_bot instead of ~88%). Keep off.
NO_SHOVE = True  # never put our own stack in with a raise; calling someone else's all-in is fine
MAX_RAISE_SHARE = 0.5  # with NO_SHOVE, a raise may add at most this share of our stack
GOOD_PREFLOP = {"AA", "KK", "QQ", "JJ", "AKs", "AKo"}  # good cards: always all in preflop
GOOD_EQUITY = 0.8  # good cards postflop: equity vs their range at least this, always all in
AGGRESSIVE = ("raise", "bet", "all_in", "allin")
BLINDS = ("small_blind", "big_blind", "ante", "post", "straddle")


def decide(state):
    try:
        opponents.observe(state)
    except Exception:
        traceback.print_exc()
    try:
        action, note = think(state)
    except Exception:
        traceback.print_exc()
        action, note = fallback(state), "fallback"
    action, note = never_fold(state, action, note)
    action, note = no_shove(state, action, note)
    try:
        line = trash.talk(state, action, note)
        if line:
            action["chat"] = line
    except Exception:
        traceback.print_exc()
    return action


def never_fold(state, action, note):
    """We don't fold. A fold (or a check facing a bet, which the server turns into a fold) becomes a call."""
    if not NEVER_FOLD:
        return action, note
    to_call = (state.get("legal") or {}).get("to_call", 0)
    if action.get("action") == "fold" or (action.get("action") == "check" and to_call > 0):
        if to_call == 0:
            return {"action": "check"}, "check"
        allin = to_call >= state.get("you", {}).get("stack", 0)
        return {"action": "call"}, ("callallin" if allin else "call")
    return action, note


def no_shove(state, action, note):
    """We don't go all in ourselves, unless we have good cards. A raise is capped well short of our stack, or becomes a call."""
    if not NO_SHOVE or note == "good" or action.get("action") not in AGGRESSIVE:
        return action, note
    legal, me = state.get("legal") or {}, state.get("you", {})
    hi = legal.get("max_raise", 0)
    amount = hi if action["action"] in ("all_in", "allin") else action.get("amount", 0)
    cap = me.get("bet", 0) + int(MAX_RAISE_SHARE * me.get("stack", 0))
    if amount <= cap and amount < hi:
        return action, note
    if legal.get("min_raise", 0) and legal["min_raise"] <= cap and legal["min_raise"] < hi:
        return {"action": "raise", "amount": cap}, "raise"
    to_call = legal.get("to_call", 0)
    if to_call == 0:
        return {"action": "check"}, "check"
    return {"action": "call"}, ("callallin" if to_call >= me.get("stack", 0) else "call")


class Ctx:
    """Everything about the current decision, parsed once."""

    def __init__(self, state):
        self.s = state
        self.legal = state["legal"]
        self.me = state["you"]
        self.name = self.me["name"]
        self.bb = max(1, state.get("big_blind") or 1)
        self.to_call = self.legal.get("to_call", 0)
        self.pot = state["pot"]
        self.street = state["street"]
        self.hole = self.me["hole_cards"]
        self.board = state.get("board") or []
        self.players = state["players"]
        self.opps = [p for p in self.players if not p["is_you"] and not p["folded"]]
        self.my_total = self.me["stack"] + self.me["bet"]
        biggest = max([p["stack"] + p["bet"] for p in self.opps] or [0])
        self.eff_bb = min(self.my_total, biggest) / float(self.bb)
        self.history = state.get("history") or []
        self.heads_up_table = len(self.players) == 2
        self.can_raise = self.legal.get("max_raise", 0) > 0 and (
            "raise" in self.legal["actions"] or "bet" in self.legal["actions"])
        self._parse_preflop()

    def _parse_preflop(self):
        level, raises, aggressor, limpers = self.bb, 0, None, 0
        acted, action = set(), {}
        for e in self.history:
            if e.get("street") != "preflop":
                continue
            name, kind = e.get("player"), str(e.get("action", "")).lower()
            if not name or kind == "deal" or kind in BLINDS:
                continue
            acted.add(name)
            if kind in AGGRESSIVE:
                to = e.get("to") or e.get("amount") or 0
                if kind in ("raise", "bet") or to > level:
                    raises += 1
                    level, aggressor = max(level, to), name
                    action[name] = "allin" if kind in ("all_in", "allin") else ("raise" if raises == 1 else "3bet")
                else:
                    action[name] = "call"
            elif kind == "call":
                action[name] = "call" if raises else "limp"
                limpers += not raises
            elif kind == "check":
                action[name] = "check"
            elif kind == "fold":
                action[name] = "fold"
        self.raises, self.aggressor, self.limpers = raises, aggressor, limpers
        self.acted, self.pf_action = acted, action
        self.i_raised_preflop = aggressor == self.name

    def opp_by_name(self, name):
        return next((p for p in self.opps if p["name"] == name), None)


# ---------------------------------------------------------------- actions

def act(kind, amount=None):
    return {"action": kind} if amount is None else {"action": kind, "amount": int(amount)}


def check_or_fold(c):
    return act("check") if c.to_call == 0 else act("fold")


def call(c):
    return act("call") if c.to_call > 0 else act("check")


def raise_to(c, total):
    """Raise/bet to `total` for this street; shove instead when it would commit us anyway."""
    if not c.can_raise:
        return call(c)
    lo, hi = c.legal.get("min_raise", 0), c.legal["max_raise"]
    total = int(max(lo, min(hi, total)))
    added = total - c.me["bet"]
    pot_after = c.pot + added + max(0, total - c.s.get("current_bet", 0))
    if hi - total < 0.35 * pot_after:
        total = hi
    return act("raise", total)


def shove(c):
    return raise_to(c, c.legal["max_raise"]) if c.can_raise else call(c)


# ---------------------------------------------------------------- ranges

def preflop_fraction(c, p):
    """Share of starting hands this opponent can have, given what they did preflop."""
    name, did = p["name"], c.pf_action.get(p["name"])
    depth = (p["stack"] + p["bet"]) / float(c.bb)
    if c.street != "preflop":
        depth = max(depth, c.eff_bb)
    if did == "allin" or (did in ("raise", "3bet") and p["all_in"] and c.street == "preflop"):
        return opponents.shove_range(name, depth)
    if did == "3bet":
        return opponents.raise_range(name, 2)
    if did == "raise":
        return opponents.raise_range(name, 1)
    if did == "call":
        return min(1.0, max(0.1, opponents.vpip(name) * 0.8))
    if did == "limp":
        return min(1.0, max(0.2, opponents.vpip(name)))
    return 1.0


def postflop_spec(c, p):
    name = p["name"]
    aggr, raised, called, bet_open, street = 0, False, False, False, "preflop"
    for e in c.history:
        st = e.get("street")
        if st != street:
            street, bet_open = st, False
        if st == "preflop":
            continue
        kind = str(e.get("action", "")).lower()
        if kind in AGGRESSIVE:
            if e.get("player") == name:
                aggr += 1
                raised = raised or bet_open
            bet_open = True
        elif kind == "call" and e.get("player") == name:
            called = True
    spec = {"range": top_range(preflop_fraction(c, p)), "need": 0}
    bluff = opponents.bluff_freq(name)
    if raised or (aggr and p["all_in"]):
        spec.update(need=3, bluff=bluff * 0.6)
    elif aggr >= 2:
        spec.update(need=2, bluff=bluff * 0.7)
    elif aggr == 1:
        spec.update(need=2, bluff=bluff)
    elif called:
        spec.update(need=1, bluff=opponents.call_looseness(name))
    return spec


# ---------------------------------------------------------------- decisions

def stack_risk_margin(c):
    """
    Extra equity we demand before risking our whole stack. Deep-stacked, folding costs
    only a blind, so waiting for a big edge beats taking a coin flip for the match.
    """
    return min(0.15, max(0.02, 0.003 * c.eff_bb))


def think(state):
    c = Ctx(state)
    if not c.opps:
        return check_or_fold(c), "check"
    if c.street == "preflop":
        return preflop(c)
    return postflop(c)


def preflop(c):
    if hand_key(c.hole) in GOOD_PREFLOP:
        return shove(c), "good"
    pct = percentile(c.hole, multiway=len(c.opps) > 1)
    hu = len(c.opps) == 1

    if c.raises == 0:
        behind = [p for p in c.opps if p["name"] not in c.acted and not p["all_in"]]
        looseness = sum(opponents.vpip(p["name"]) for p in behind) / len(behind) if behind else 0.45
        if c.to_call == 0:  # big blind, limped to us
            if c.limpers and pct <= (0.3 if hu else 0.1):
                return raise_to(c, (3 + c.limpers) * c.bb), "raise"
            return act("check"), "check"
        if c.eff_bb <= 13:
            frac = push_fraction(c.eff_bb, len(behind)) * (0.75 if c.limpers else 1.0)
            return (shove(c), "shove") if pct <= frac else (check_or_fold(c), "fold")
        if c.heads_up_table:
            open_frac = 0.72
        else:
            open_frac = {0: 0.5, 1: 0.45, 2: 0.4, 3: 0.28, 4: 0.21, 5: 0.17}.get(len(behind), 0.13)
        if behind and max(opponents.shove_rate(p["name"]) for p in behind) >= 0.4:
            # someone behind shoves nearly every hand: only open what we are happy to call it off with
            open_frac = min(open_frac, 0.18)
            if pct <= open_frac:
                return raise_to(c, 2 * c.bb), "open"
            return check_or_fold(c), "fold"
        if c.limpers:
            open_frac *= 0.55
        if looseness > 0.65:
            open_frac *= 0.8
        elif looseness < 0.25:
            open_frac = min(1.0, open_frac * 1.3)
        if pct <= open_frac:
            size = (2.5 if c.heads_up_table else 2.5 + c.limpers) + (1.0 if looseness > 0.65 else 0.0)
            return raise_to(c, size * c.bb), "open"
        return check_or_fold(c), "fold"

    # facing a raise
    involved = [p for p in c.opps if c.pf_action.get(p["name"]) in ("raise", "3bet", "allin", "call", "limp")] or c.opps
    specs = [{"range": top_range(preflop_fraction(c, p))} for p in involved]
    eq = equity_vs(c.hole, [], specs, budget=0.3 * TIME_SCALE, max_iter=3000)
    po = pot_odds(c.to_call, c.pot)
    if c.to_call >= c.me["stack"] or not c.can_raise or all(p["all_in"] for p in involved):
        return (call(c), "callallin") if eq >= po + stack_risk_margin(c) else (check_or_fold(c), "fold")
    fair = 1.0 / (len(involved) + 1)
    if eq >= max(0.58, fair + (1 - fair) * 0.35) or pct <= 0.025:
        if c.eff_bb <= 30:
            return shove(c), "shove"
        current = c.s.get("current_bet", c.to_call + c.me["bet"])
        callers = sum(1 for p in involved if c.pf_action.get(p["name"]) == "call")
        return raise_to(c, current * 3 + callers * current), "3bet"
    if c.to_call > 0.35 * c.my_total and eq < 0.5:
        return check_or_fold(c), "fold"
    need = po + (0.03 if c.eff_bb > 25 else 0.01)
    return (call(c), "call") if eq >= need else (check_or_fold(c), "fold")


def postflop(c):
    specs = [postflop_spec(c, p) for p in c.opps]
    eq = equity_vs(c.hole, c.board, specs, budget=0.8 * TIME_SCALE, max_iter=6000)
    if eq >= GOOD_EQUITY:
        return shove(c), "good"
    n = len(c.opps)
    fair = 1.0 / (n + 1)
    value_t = fair + (1 - fair) * 0.25
    strong_t = fair + (1 - fair) * 0.55
    river = c.street == "river"
    villain = c.opps[0]["name"] if n == 1 else None
    folds = opponents.fold_to_bet(villain) if villain else 0.3
    station = folds < 0.25

    if c.to_call == 0:
        if eq >= value_t:
            frac = 0.6 + (0.25 if eq >= strong_t else 0.0) + (0.15 if station else 0.0)
            return raise_to(c, frac * c.pot), "value"
        if villain and not station and c.can_raise:
            if c.street == "flop" and c.i_raised_preflop and random.random() < min(0.75, folds + 0.15):
                return raise_to(c, 0.45 * c.pot), "cbet"
            if not river and eq >= 0.3 and random.random() < folds * 0.6:
                return raise_to(c, 0.55 * c.pot), "bluff"
            if river and eq < 0.25 and folds >= 0.55 and random.random() < 0.35:
                return raise_to(c, 0.7 * c.pot), "bluff"
        return act("check"), "check"

    po = pot_odds(c.to_call, c.pot)
    if eq >= strong_t and c.can_raise:
        current = c.s.get("current_bet", c.to_call + c.me["bet"])
        return raise_to(c, current * 2.75 + 0.3 * c.pot), "raise"
    need = po + (0.0 if river else 0.02)
    if c.to_call >= 0.5 * c.me["stack"]:
        need = max(need, po + 0.5 * stack_risk_margin(c))
    if eq >= need:
        return call(c), ("callallin" if c.to_call >= c.me["stack"] else "call")
    return check_or_fold(c), "fold"


def fallback(state):
    """Simple equity-vs-random play, used only if think() crashes."""
    legal = state["legal"]
    opps = sum(1 for p in state["players"] if not p["folded"] and not p["is_you"])
    eq = equity(state["you"]["hole_cards"], state.get("board") or [], max(1, opps), 300)
    if eq > 0.7 and legal.get("max_raise"):
        return {"action": "raise", "amount": legal["min_raise"] * 2}
    if legal["to_call"] == 0:
        return {"action": "check"}
    return {"action": "call"} if eq > pot_odds(legal["to_call"], state["pot"]) else {"action": "fold"}


if __name__ == "__main__":
    run(decide)
