"""
Poker helpers you can use in your bot. Pure Python, no installs needed.

    evaluate(cards)                 -> comparable score tuple (higher is better), 5-7 cards
    hand_name(cards)                -> "Two pair", "Flush", ...
    equity(hole, board, opponents)  -> chance to win vs random hands (0.0-1.0), Monte Carlo
    pot_odds(to_call, pot)          -> fraction of the final pot you must put in

Cards are strings: rank + suit, e.g. "As" (ace of spades), "Td" (ten of diamonds), "2c".
Ranks: 2 3 4 5 6 7 8 9 T J Q K A    Suits: c d h s
"""
import random
from collections import Counter

RANKS = "23456789TJQKA"
SUITS = "cdhs"
DECK = [r + s for s in SUITS for r in RANKS]
RANK_VALUE = {r: i for i, r in enumerate(RANKS, start=2)}
HAND_NAMES = ["High card", "One pair", "Two pair", "Three of a kind", "Straight",
              "Flush", "Full house", "Four of a kind", "Straight flush"]


def _straight_high(desc_unique):
    """Highest straight in a descending list of unique rank values, else 0."""
    ranks = list(desc_unique) + ([1] if 14 in desc_unique else [])  # ace plays low too
    run = 1
    for i in range(1, len(ranks)):
        if ranks[i] == ranks[i - 1] - 1:
            run += 1
            if run == 5:
                return ranks[i] + 4
        else:
            run = 1
    return 0


def evaluate(cards):
    """Score the best 5-card hand out of 5-7 cards. Compare scores with < and >."""
    ranks = sorted((RANK_VALUE[c[0]] for c in cards), reverse=True)
    suit_counts = Counter(c[1] for c in cards)
    flush_suit = next((s for s, n in suit_counts.items() if n >= 5), None)
    flush_ranks = None
    if flush_suit:
        flush_ranks = sorted((RANK_VALUE[c[0]] for c in cards if c[1] == flush_suit), reverse=True)
        high = _straight_high(flush_ranks)
        if high:
            return (8, high)
    groups = sorted(Counter(ranks).items(), key=lambda g: (g[1], g[0]), reverse=True)
    top_rank, top_count = groups[0]
    if top_count == 4:
        return (7, top_rank, max(r for r in ranks if r != top_rank))
    if top_count == 3 and len(groups) > 1 and groups[1][1] >= 2:
        return (6, top_rank, groups[1][0])
    if flush_ranks:
        return (5,) + tuple(flush_ranks[:5])
    high = _straight_high(sorted(set(ranks), reverse=True))
    if high:
        return (4, high)
    if top_count == 3:
        return (3, top_rank) + tuple([r for r in ranks if r != top_rank][:2])
    if top_count == 2 and groups[1][1] == 2:
        second = groups[1][0]
        return (2, top_rank, second, max(r for r in ranks if r != top_rank and r != second))
    if top_count == 2:
        return (1, top_rank) + tuple([r for r in ranks if r != top_rank][:3])
    return (0,) + tuple(ranks[:5])


def hand_name(cards):
    """Name of the best hand, e.g. hand_name(["As", "Ad", "Kc", "Kd", "2s"]) == "Two pair"."""
    return HAND_NAMES[evaluate(cards)[0]]


def equity(hole, board=(), opponents=1, iterations=400):
    """
    Estimated probability that `hole` wins at showdown against `opponents` random hands
    (ties count as half a win). More iterations = more accurate but slower:
    400 iterations takes roughly 10-60 ms depending on opponents.
    """
    opponents = max(1, int(opponents))
    known = set(hole) | set(board)
    deck = [c for c in DECK if c not in known]
    missing = 5 - len(board)
    board = list(board)
    hole = list(hole)
    score = 0.0
    for _ in range(iterations):
        drawn = random.sample(deck, missing + 2 * opponents)
        full_board = board + drawn[:missing]
        mine = evaluate(hole + full_board)
        best = max(evaluate(drawn[missing + 2 * i: missing + 2 * i + 2] + full_board) for i in range(opponents))
        if mine > best:
            score += 1
        elif mine == best:
            score += 0.5
    return score / iterations


def pot_odds(to_call, pot):
    """The share of the final pot you pay. Calling is profitable when your equity is higher."""
    return to_call / float(pot + to_call) if to_call > 0 else 0.0


if __name__ == "__main__":
    print("AA vs 1 random hand:", round(equity(["As", "Ad"], [], 1, 2000), 3), "(exact: 0.852)")
    print("72o vs 1 random hand:", round(equity(["7c", "2d"], [], 1, 2000), 3), "(exact: 0.346)")
    print(hand_name(["As", "Ks", "Qs", "Js", "Ts", "2d", "3c"]))
