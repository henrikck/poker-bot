"""
YOUR POKER BOT. The only thing you need to edit is decide().

    python bot.py          play (first run registers your team and saves your key to .env)
    python bot.py --test   try decide() on sample situations, no server needed

While the bot is running, just SAVE this file: the new code is loaded automatically
before the next decision. Your heads-up record and bonus chips belong to your key,
not to the code, so experiment freely.
"""
from poker_client import run
from poker_utils import equity, pot_odds


def decide(state):
    """
    Called every time it is your turn. Return ONE of:

        {"action": "fold"}
        {"action": "check"}
        {"action": "call"}
        {"action": "raise", "amount": 600}   # amount = your TOTAL bet for this street ("raise to")
        {"action": "all_in"}

    Mistakes are forgiven: fold when checking is free becomes check, raise amounts
    are clamped into the legal range, a crash becomes check/fold. Answer within
    the time limit (state comes with ~10 s in heads-up, ~15 s in the main event).

    The most useful fields (see README.md for everything):

        state["you"]["hole_cards"]  ['As', 'Kd']          your two cards
        state["board"]              ['Ah', '7c', '2d']    community cards ([] preflop)
        state["street"]             'preflop' | 'flop' | 'turn' | 'river'
        state["pot"]                1200                  all chips bet this hand
        state["you"]["stack"]       4800                  your chips not yet bet
        state["legal"]              {'actions': ['fold', 'call', 'raise'],
                                     'to_call': 200, 'min_raise': 600, 'max_raise': 5000}
        state["players"]            everyone at the table: name, stack, bet, folded, position...
        state["history"]            every action so far this hand
        state["last_hand"]          the previous hand's result, incl. cards shown at showdown
    """
    legal = state["legal"]
    me = state["you"]
    to_call = legal["to_call"]
    pot = state["pot"]
    opponents = sum(1 for p in state["players"] if not p["folded"] and not p["is_you"])

    # 1. How likely am I to win against random hands? (0.0 - 1.0)
    win_chance = equity(me["hole_cards"], state["board"], opponents, iterations=300)

    # 2. Strong hand: bet or raise about the size of the pot.
    strong = min(0.75, 2.0 / (opponents + 1))
    if win_chance > strong and "raise" in legal["actions"]:
        return {"action": "raise", "amount": state["current_bet"] + pot}

    # 3. Checking is free: never fold.
    if to_call == 0:
        return {"action": "check"}

    # 4. Call when my chance to win beats the price I'm being offered.
    if win_chance > pot_odds(to_call, pot):
        return {"action": "call"}

    return {"action": "fold"}


if __name__ == "__main__":
    run(decide)
