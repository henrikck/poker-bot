"""
Opponent notes. Every finished hand we see (last_hand / missed_hands) updates per-player
counters, so the bot learns who shoves everything, who never folds and who only plays aces.
Notes survive code reloads (module state is kept) and restarts (saved to opponent_stats.json).
"""
import json
import os

from hands import percentile, push_fraction

STATS_FILE = os.environ.get("BOT_STATS_FILE") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "opponent_stats.json")
AGGRESSIVE = ("raise", "bet", "all_in", "allin")
BLINDS = ("small_blind", "big_blind", "ante", "post", "straddle")
COUNTERS = ("hands", "vpip", "pfr", "pf_allin", "post_aggr", "post_passive", "faced_bet", "fold_to_bet")


def _load():
    try:
        with open(STATS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


try:
    STATS
except NameError:
    STATS = _load()
    SEEN = set()
    UNSAVED = [0]


def _player(name):
    s = STATS.get(name)
    if s is None:
        s = STATS[name] = dict.fromkeys(COUNTERS, 0)
        s["shove_pcts"], s["raise_pcts"] = [], []
    return s


def save():
    try:
        with open(STATS_FILE, "w", encoding="utf-8") as f:
            json.dump(STATS, f)
        UNSAVED[0] = 0
    except Exception:
        pass


def observe(state):
    """Learn from every finished hand in this state that we have not seen before."""
    finished = list(state.get("missed_hands") or [])
    if state.get("last_hand"):
        finished.append(state["last_hand"])
    for hand in finished:
        key = (hand.get("hand_number"), json.dumps(hand.get("actions"), sort_keys=True))
        if key in SEEN:
            continue
        SEEN.add(key)
        _record(hand, state["you"]["name"])
        UNSAVED[0] += 1
    if UNSAVED[0] >= 5:
        save()


def _record(hand, me):
    street, bet_open, bb = "preflop", False, 0
    in_hand, vpip, pfr, shoved = set(), set(), set(), set()
    for a in hand.get("actions") or []:
        if a.get("street", street) != street:
            street, bet_open = a.get("street"), False
        name, kind = a.get("player"), str(a.get("action", "")).lower()
        if kind == "big_blind":
            bb = a.get("amount") or bb
        if not name or kind == "deal" or name == me:
            continue
        in_hand.add(name)
        if kind in BLINDS:
            continue
        s = _player(name)
        if street == "preflop":
            if kind == "call" or kind in AGGRESSIVE:
                vpip.add(name)
            if kind in AGGRESSIVE:
                pfr.add(name)
                size = a.get("to") or a.get("amount") or 0
                if kind in ("all_in", "allin") or (bb and size >= 12 * bb):
                    shoved.add(name)
        else:
            if bet_open:
                s["faced_bet"] += 1
                if kind == "fold":
                    s["fold_to_bet"] += 1
            if kind in AGGRESSIVE:
                s["post_aggr"] += 1
                bet_open = True
            elif kind in ("call", "check"):
                s["post_passive"] += 1
    for name in in_hand:
        s = _player(name)
        s["hands"] += 1
        s["vpip"] += name in vpip
        s["pfr"] += name in pfr
        s["pf_allin"] += name in shoved
    for shown in hand.get("shown") or []:
        name, cards = shown.get("player"), shown.get("cards")
        if not cards or len(cards) != 2 or name == me or name not in pfr:
            continue
        s = _player(name)
        bucket = s["shove_pcts"] if name in shoved else s["raise_pcts"]
        bucket.append(round(percentile(cards), 3))
        del bucket[:-30]


def _rate(name, num, den, prior, weight=4.0):
    s = STATS.get(name)
    if not s:
        return prior
    return (s[num] + prior * weight) / (s[den] + weight)


def hands_seen(name):
    return STATS.get(name, {}).get("hands", 0)


def vpip(name):
    return _rate(name, "vpip", "hands", 0.45)


def pfr(name):
    return _rate(name, "pfr", "hands", 0.25)


def fold_to_bet(name):
    return _rate(name, "fold_to_bet", "faced_bet", 0.45)


def aggression(name):
    s = STATS.get(name) or {"post_aggr": 0, "post_passive": 0}
    return (s["post_aggr"] + 0.35 * 4) / (s["post_aggr"] + s["post_passive"] + 4.0)


def _shown_floor(name, key):
    pcts = sorted(STATS.get(name, {}).get(key) or [])
    return pcts[int(0.8 * (len(pcts) - 1))] if len(pcts) >= 2 else 0.0


def shove_rate(name):
    """How often this player shoves preflop (a soft prior towards 'rarely')."""
    return _rate(name, "pf_allin", "hands", 0.05, weight=2.0)


def shove_range(name, depth_bb):
    """Estimated share of hands this player goes all-in with preflop."""
    freq = max(_rate(name, "pf_allin", "hands", 0.05), _shown_floor(name, "shove_pcts"))
    if depth_bb <= 20:
        freq = max(freq, 0.8 * push_fraction(depth_bb, 1))
    return min(1.0, max(0.03, freq * 1.1))


def raise_range(name, level=1):
    freq = max(pfr(name), _shown_floor(name, "raise_pcts"))
    if level >= 2:
        freq *= 0.4
    return min(1.0, max(0.03, freq * 1.05))


def bluff_freq(name):
    """How often this player's bets are weak hands."""
    return min(0.85, max(0.08, 0.1 + (aggression(name) - 0.3) * 1.2))


def call_looseness(name):
    """How often this player's calls are weak hands."""
    return min(0.9, max(0.15, 1.0 - fold_to_bet(name) * 1.5))
