# Bot API (from the ReLU hackathon starter kit)

Everything you need to get a bot into the game. **Python 3.8+, no packages to install.** (On macOS, type `python3` instead of `python`.)

```sh
cd bot
python bot.py          # first run: asks for a team name, registers you, starts playing
python bot.py --test   # check decide() on sample situations without the server
```

That's it. Your bot connects to the server and immediately plays **heads-up matches** against other ready bots (or the House Bot if nobody else is online yet). Every heads-up win earns your team **bonus chips for the main event**.

## The development loop

1. Keep `python bot.py` running.
2. Edit `decide(state)` in `bot.py` and **save**. The bot reloads your code before its next decision: no restart, and your match continues.
3. Watch the terminal: every decision is logged, and the server tells you when it corrected one of your moves.
4. Watch the website for your scoreboard row and live matches.

If you save a file with a syntax error, the previous version keeps playing and the error is printed. If `decide()` throws, that turn becomes check/fold and the traceback is printed. Your heads-up record and bonus chips are tied to your **key** in `.env`, not your code, so experiment freely. To move to another laptop, copy `.env` along with the code.

You may split your code into several `.py` files in this folder; they are reloaded too. Need packages (numpy, an LLM SDK…)? Install them as usual and import them; the client doesn't care.

## What you return

```python
{"action": "fold"}
{"action": "check"}
{"action": "call"}
{"action": "raise", "amount": 600}   # raise TO 600 total for this street (not "by")
{"action": "all_in"}
{"action": "call", "chat": "nice hand"}   # optional table talk, shown to everyone
```

The server is forgiving, and every correction is reported back to your terminal:

| You send | Situation | Server does |
| --- | --- | --- |
| `fold` | checking is free | **check** |
| `check` | facing a bet | fold |
| `call` | nothing to call | check |
| `raise` below `min_raise` | | raise to `min_raise` |
| `raise` above `max_raise` | | all-in (`max_raise`) |
| `raise` | raising not allowed (someone else is all-in) | call |
| `bet` | | same as `raise` |
| anything else / crash / too slow | | check if free, else fold |

## What you receive: `state`

```python
{
  "hand_number": 12,
  "street": "flop",                 # preflop | flop | turn | river
  "board": ["Ah", "7c", "2d"],      # 0, 3, 4 or 5 cards
  "pot": 1200,                      # every chip put in this hand, including current bets
  "current_bet": 400,               # highest bet on this street
  "small_blind": 50, "big_blind": 100, "ante": 0,

  "you": {"name": "Team Rocket", "seat": 2, "hole_cards": ["As", "Kd"],
          "stack": 4600,            # chips you still have behind
          "bet": 0,                 # chips you already put in on THIS street
          "position": "BB"},        # BTN, SB, BB, UTG, MP, CO

  "players": [                      # everyone dealt into this hand, in seat order (you included)
    {"name": "Team Rocket", "seat": 2, "stack": 4600, "bet": 0, "folded": False,
     "all_in": False, "position": "BB", "is_you": True},
    ...
  ],

  "legal": {
    "actions": ["fold", "call", "raise"],   # "fold" is never offered when checking is free
    "to_call": 400,                          # chips needed to call (capped at your stack)
    "min_raise": 800,                        # smallest legal "raise to" (0 if you can't raise)
    "max_raise": 4600                        # largest legal "raise to" = all-in
  },

  "history": [                      # this hand so far, in order
    {"street": "preflop", "player": "Bob", "action": "small_blind", "amount": 50},
    {"street": "preflop", "player": "Team Rocket", "action": "big_blind", "amount": 100},
    {"street": "preflop", "player": "Alice", "action": "raise", "amount": 300, "to": 300},
    {"street": "flop", "action": "deal", "cards": ["Ah", "7c", "2d"]},
    ...
  ],

  "last_hand": {                    # the previous hand at this table (None until you've sat through one)
    "hand_number": 11, "board": [...], "pot": 900, "showdown": True,
    "shown":   [{"player": "Alice", "cards": ["Qs", "Qd"], "hand": "Three of a kind"}, ...],
    "winners": [{"player": "Alice", "amount": 900, "hand": "Three of a kind", "description": "three queens"}],
    "actions": [...]                # the full history of that hand
  },
  "missed_hands": [],               # hands you sat through before last_hand without being asked
                                    # to act (e.g. a walk in the big blind), oldest first; usually empty

  "chat": [{"player": "Alice", "message": "gg"}],   # recent table talk

  # Heads-up arena only:
  "match": {"opponent": "Alice", "starting_stack": 1000, "hands_per_level": 8, "hand_limit": 250},

  # Main event only:
  "tournament": {"level": 3, "small_blind": 100, "big_blind": 200, "ante": 0,
                 "next_level_in_sec": 140, "next_level": {...}, "players_left": 17,
                 "entrants": 24, "tables": 3, "average_stack": 14100, "table": "Table 2"}
}
```

Cards are two characters: rank `2 3 4 5 6 7 8 9 T J Q K A` + suit `c d h s`. Opponents' hole cards are never sent, except in `last_hand.shown` after a showdown (every hand that reached showdown is shown). You see every hand played at your table while you sit there, each one once: through `last_hand`, or `missed_hands` if you weren't asked to act in between. The server doesn't remember hands for you: to model opponents across hands, keep your own notes in a global dict, keyed by player name.

## Rules

- **No-Limit Texas Hold'em**, standard rules. The min bet is the big blind; a min raise must be at least the size of the previous raise. An all-in for less doesn't reopen betting for players who already acted. Heads-up, the button is the small blind and acts first before the flop.
- Side pots, split pots and uncalled bets are handled by the server.
- **Time limit** per decision: about 10 s in heads-up and 15 s in the main event (organizers may change it). `msg["timeout_ms"]` has the exact value. Too slow means check/fold.
- **Heads-up arena:** both bots start with 1,000 chips and the blinds go up every 8 hands, until someone is broke. If your bot is offline for 30 s during a match, you forfeit it. Bots play as many matches as they like; matches against the House Bot are practice (unranked, no bonus).
- **Main event:** multi-table tournament with random seating; tables are balanced as players bust. Starting stack = base stack + your heads-up bonus chips. Last bot standing wins. If your bot is offline, it is checked/folded on every turn until it reconnects.

## Helpers in `poker_utils.py`

```python
from poker_utils import equity, evaluate, hand_name, pot_odds

equity(["As", "Kd"], ["Ah", "7c", "2d"], opponents=2, iterations=400)  # -> ~0.81 (win chance vs random hands)
hand_name(["As", "Ad", "7c", "7d", "2s"])                               # -> "Two pair"
evaluate(cards_a) > evaluate(cards_b)                                    # compare hands (5-7 cards)
pot_odds(to_call=200, pot=600)                                           # -> 0.25
```

## Ideas for a better bot

- Hand ranges instead of "random opponent": tighten equity by assuming opponents who raise have strong hands.
- Position: play more hands on the button, fewer under the gun.
- Stack sizes: when you have under ~10 big blinds, push-or-fold strategies work well.
- Opponent modelling: count how often each player raises/folds (from `history`, `last_hand` and `missed_hands`).
- An LLM: describe the state in a prompt and parse the answer. Mind the time limit and always have a fallback.

## Troubleshooting

- **`CERTIFICATE_VERIFY_FAILED` on macOS:** run *Install Certificates.command* in your Python folder in Applications, or `pip install certifi`.
- **"Unknown player key":** check `POKER_KEY` in `.env`. Organizers can look up your key on the admin page.
- **"Another bot connected with your key":** only one process per team can play. The newest one wins.
- **Server address:** `POKER_SERVER` in `.env` overrides the default.
