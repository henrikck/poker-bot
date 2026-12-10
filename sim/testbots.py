"""Opponents for the simulator: the kinds of bots a hackathon field is full of."""
import random

from poker_utils import equity, pot_odds


def all_in(state):
    """The starter bot."""
    return {"action": "all_in"}


def station(state):
    """Never folds, never raises."""
    return {"action": "call"}


def maniac(state):
    legal = state["legal"]
    if random.random() < 0.6 and legal["max_raise"]:
        return {"action": "raise", "amount": legal["min_raise"] + random.random() * state["pot"]}
    return {"action": "call"}


def randomish(state):
    return random.choice([{"action": "fold"}, {"action": "call"}, {"action": "call"},
                          {"action": "raise", "amount": state["legal"]["min_raise"]}])


def equity_bot(state):
    """What a decent team writes in an hour: equity vs random hands against pot odds."""
    legal, me = state["legal"], state["you"]
    opps = sum(1 for p in state["players"] if not p["folded"] and not p["is_you"])
    eq = equity(me["hole_cards"], state["board"], max(1, opps), 250)
    if eq > 0.75 and legal["max_raise"]:
        return {"action": "raise", "amount": max(legal["min_raise"], state["pot"])}
    if eq > 0.6 and legal["max_raise"] and legal["to_call"] == 0:
        return {"action": "raise", "amount": max(legal["min_raise"], state["pot"] // 2)}
    if legal["to_call"] == 0:
        return {"action": "check"}
    return {"action": "call"} if eq > pot_odds(legal["to_call"], state["pot"]) else {"action": "fold"}


def nit(state):
    """Only plays premium hands, but plays them hard."""
    ranks = sorted("23456789TJQKA".index(c[0]) for c in state["you"]["hole_cards"])
    legal = state["legal"]
    premium = ranks[0] == ranks[1] and ranks[0] >= 7 or ranks[0] >= 10
    if state["street"] == "preflop":
        if premium:
            return {"action": "raise", "amount": legal["min_raise"] * 2}
        return {"action": "check"} if legal["to_call"] == 0 else {"action": "fold"}
    eq = equity(state["you"]["hole_cards"], state["board"], 1, 200)
    if eq > 0.7:
        return {"action": "raise", "amount": state["pot"]}
    if legal["to_call"] == 0:
        return {"action": "check"}
    return {"action": "call"} if eq > 0.5 else {"action": "fold"}


BOTS = {"all_in": all_in, "station": station, "maniac": maniac, "random": randomish,
        "equity_bot": equity_bot, "nit": nit}
