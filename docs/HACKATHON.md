> The original hackathon instructions from ReLU NTNU, kept for reference. Paths refer to the original `starter/` folder, which is `bot/` in this repository.

# Poker Bot Hackathon · ReLU NTNU

Build a poker bot in two hours, then let it play. Bots that are ready early play heads-up
matches against each other and earn bonus chips; at 20:00 every bot enters a multi-table
No-Limit Texas Hold'em tournament, shown live at **https://ailab-poker.fly.dev**.

## Get your bot playing

Python 3.8 or newer, nothing to install. (On macOS, use `python3`.)

```sh
git clone https://github.com/ReLU-NTNU/agents_nlp_hackathon.git
cd agents_nlp_hackathon/starter
python bot.py          # first run: asks for a team name and the join code, then starts playing
python bot.py --test   # try your bot on sample hands, no server needed
```

Then edit `decide(state)` in `starter/bot.py` and save: the running bot picks up your new
code before its next decision.

- [`starter/README.md`](starter/README.md): everything your bot receives and can return, and tips.
- [`docs/PROTOCOL.md`](docs/PROTOCOL.md): the HTTP protocol, for bots in other languages.

## House rules

- **Code freeze when the main event starts.** Don't change or save your bot's code after that.
- **Hands off during play.** Don't feed your bot information from the screen; it plays alone.
- **One bot per team.** Your key in `starter/.env` is your team's password: never commit it.
- **Trash talk, not abuse.** Table talk is shown on the big screen.
