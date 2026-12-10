"""
Hand strength, ranges and equity against ranges. Pure Python.

    hand_key(["As", "Kd"])            -> "AKo"
    percentile(hole, multiway)        -> share of starting hands at least this good (AA ~ 0.005, 72o ~ 1.0)
    top_range(fraction)               -> the best `fraction` of all 1326 starting combos
    push_fraction(depth_bb, behind)   -> how wide to shove preflop (Nash-like push/fold)
    strength_class(hole, board)       -> 0 air, 1 weak pair/draw, 2 top pair/overpair/strong draw, 3 two pair+
    equity_vs(hole, board, opponents) -> win chance vs opponents holding given ranges (Monte Carlo, time-boxed)
"""
import random
import time
from collections import Counter

from poker_utils import DECK, RANK_VALUE, SUITS, evaluate
from preflop_table import EQUITY


def hand_key(hole):
    (r1, s1), (r2, s2) = hole[0], hole[1]
    if RANK_VALUE[r1] < RANK_VALUE[r2]:
        r1, r2 = r2, r1
    if r1 == r2:
        return r1 + r2
    return r1 + r2 + ("s" if s1 == s2 else "o")


def _combos(key):
    r1, r2 = key[0], key[1]
    if len(key) == 2:
        return [(r1 + a, r2 + b) for i, a in enumerate(SUITS) for b in SUITS[i + 1:]]
    if key[2] == "s":
        return [(r1 + s, r2 + s) for s in SUITS]
    return [(r1 + a, r2 + b) for a in SUITS for b in SUITS if a != b]


COMBOS = {key: _combos(key) for key in EQUITY}


def _rank_order(column):
    order = sorted(EQUITY, key=lambda k: -EQUITY[k][column])
    pct, combos, seen = {}, [], 0
    for key in order:
        seen += len(COMBOS[key])
        pct[key] = seen / 1326.0
        combos.extend(COMBOS[key])
    return pct, combos


PCT_HU, ORDER_HU = _rank_order(0)
PCT_MW, ORDER_MW = _rank_order(1)
ALL_COMBOS = ORDER_HU


def percentile(hole, multiway=False):
    return (PCT_MW if multiway else PCT_HU)[hand_key(hole)]


def top_range(fraction):
    n = max(12, min(1326, int(round(fraction * 1326))))
    return ORDER_HU[:n]


def push_fraction(depth_bb, behind=1):
    """Share of hands to shove with `behind` players left to act. Roughly Nash for heads-up."""
    base = min(1.0, 0.12 + 4.5 / max(depth_bb, 0.5))
    return base ** (1 + 0.7 * (max(1, behind) - 1))


def _straight_draw(values):
    vals = set(values)
    if 14 in vals:
        vals.add(1)
    return any(len(vals.intersection(range(low, low + 5))) >= 4 for low in range(1, 11))


def strength_class(hole, board):
    cards = list(hole) + list(board)
    cat = evaluate(cards)[0]
    counts = sorted(Counter(c[0] for c in board).values(), reverse=True)
    if counts[0] >= 3:
        board_cat = 3
    elif counts[0] == 2 and len(counts) > 1 and counts[1] == 2:
        board_cat = 2
    else:
        board_cat = 1 if counts[0] == 2 else 0
    if cat >= 4:
        if len(board) == 5 and evaluate(board)[0] >= cat:
            return 1  # the board plays
        return 3
    if cat == 3 and board_cat < 3:
        return 3
    if cat == 2 and board_cat == 0:
        return 3
    hv = [RANK_VALUE[c[0]] for c in hole]
    bv = [RANK_VALUE[c[0]] for c in board]
    high = max(bv)
    if hv[0] == hv[1]:
        made = 2 if hv[0] > high else 1
    elif high in hv:
        made = 2
    elif hv[0] in bv or hv[1] in bv:
        made = 1
    else:
        made = 0
    if len(board) < 5 and made < 2:
        suits = Counter(c[1] for c in cards)
        flush_draw = any(n == 4 and (hole[0][1] == s or hole[1][1] == s) for s, n in suits.items())
        straight_draw = _straight_draw(hv + bv) and not _straight_draw(bv)
        made = min(2, made + int(flush_draw) + int(straight_draw))
    return made


def _source(opp, board, known):
    combos = [c for c in opp.get("range") or ALL_COMBOS if c[0] not in known and c[1] not in known]
    if not combos:
        combos = [c for c in ALL_COMBOS if c[0] not in known and c[1] not in known]
    need = opp.get("need", 0) if board else 0
    if not need:
        return combos, combos, 1.0
    strong, weak = [], []
    for c in combos:
        (strong if strength_class(c, board) >= need else weak).append(c)
    if not strong:
        return weak, weak, 1.0
    if not weak:
        return strong, strong, 1.0
    w_weak = len(weak) * opp.get("bluff", 0.3)
    return strong, weak, len(strong) / (len(strong) + w_weak)


def equity_vs(hole, board, opponents, budget=0.5, max_iter=6000):
    """
    Chance that `hole` wins at showdown (ties count half) against `opponents`, a list of
    {"range": [combos], "need": 0-3, "bluff": 0-1}. Hands below strength_class `need` on this
    board stay in an opponent's range only with probability `bluff`.
    """
    hole, board = list(hole), list(board)
    known = set(hole) | set(board)
    sources = [_source(opp, board, known) for opp in opponents] or [(ALL_COMBOS, ALL_COMBOS, 1.0)]
    deck = [c for c in DECK if c not in known]
    missing = 5 - len(board)
    wins, n, tries = 0.0, 0, 0
    deadline = time.time() + budget
    while n < max_iter and tries < max_iter * 3 and (n < 150 or time.time() < deadline):
        tries += 1
        used, hands = set(), []
        for strong, weak, p_strong in sources:
            pool = strong if random.random() < p_strong else weak
            for _ in range(8):
                c = random.choice(pool)
                if c[0] not in used and c[1] not in used:
                    break
            else:
                break
            used.update(c)
            hands.append(c)
        if len(hands) != len(sources):
            continue
        drawn = [c for c in random.sample(deck, missing + 2 * len(hands)) if c not in used][:missing]
        full = board + drawn
        mine = evaluate(hole + full)
        best = max(evaluate(list(h) + full) for h in hands)
        wins += 1.0 if mine > best else (0.5 if mine == best else 0.0)
        n += 1
    return wins / n if n else 0.5
