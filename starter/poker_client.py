"""
Connects your decide() function to the poker server. You should not need to edit this file.

What it does:
  * reads POKER_SERVER and POKER_KEY from .env (registers you on first run)
  * asks the server for work (long-polling: your laptop needs no open ports)
  * calls decide(state) on your turn and sends the answer back
  * reloads your bot automatically every time you save a .py file in this folder
  * survives crashes in your code (the turn becomes check/fold) and network blips
"""
import importlib
import importlib.util
import inspect
import json
import os
import random
import socket
import ssl
import sys
import time
import traceback
import urllib.error
import urllib.request
import uuid

DEFAULT_SERVER = "https://ailab-poker.fly.dev"
CLIENT_VERSION = "py-1"

try:
    sys.stdout.reconfigure(errors="replace")  # never crash on odd characters in a Windows console
except Exception:
    pass


class ServerError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _ssl_context():
    try:
        import certifi  # optional; fixes missing certificates on some Python installs
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


SSL = _ssl_context()


def load_env(path):
    """Minimal .env reader: KEY=VALUE lines. Real environment variables win."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def save_env_value(path, key, value):
    lines = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            lines = [l for l in f.read().splitlines() if not l.strip().startswith(key + "=")]
    lines.append(key + "=" + value)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


class Api:
    def __init__(self, server, key=None):
        self.server = server.rstrip("/")
        self.key = key

    def call(self, method, path, body=None, timeout=15):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json", "User-Agent": "poker-starter/" + CLIENT_VERSION}
        if self.key:
            headers["Authorization"] = "Bearer " + self.key
        request = urllib.request.Request(self.server + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout, context=SSL) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                message = json.loads(e.read().decode("utf-8")).get("error", str(e))
            except Exception:
                message = str(e)
            raise ServerError(e.code, message)


def _explain_network_error(error):
    text = str(error)
    if "CERTIFICATE_VERIFY_FAILED" in text:
        return ("SSL certificate problem. On macOS run 'Install Certificates.command' in your Python "
                "folder (Applications/Python 3.x), or: pip install certifi")
    return text


def register(api, env_path):
    print("\nNo POKER_KEY found - let's register your bot on " + api.server)
    try:
        info = api.call("GET", "/api/info")
    except Exception as e:
        sys.exit("Could not reach the server: " + _explain_network_error(e))
    if not info.get("registrationOpen", True):
        sys.exit("Registration is closed. Ask an organizer for your key and put POKER_KEY=... in .env")
    while True:
        name = input("Team / bot name (2-24 characters): ").strip()
        code = input("Join code (announced in the room): ").strip() if info.get("joinCodeRequired") else ""
        try:
            result = api.call("POST", "/api/register", {"name": name, "joinCode": code})
            break
        except ServerError as e:
            print("  " + str(e))
    save_env_value(env_path, "POKER_KEY", result["key"])
    print("Registered as '%s'. Your key was saved to %s - keep it secret, keep it safe." % (result["name"], env_path))
    print("(Moving to another laptop? Copy the .env file.)\n")
    return result["key"]


def _cards(cards):
    return " ".join(cards) if cards else "-"


def _describe_action(action):
    a = action.get("action")
    if a == "raise":
        return "raise to %s" % action.get("amount")
    return str(a)


class Reloader:
    """Reload the strategy whenever a .py file next to it changes."""

    def __init__(self, strategy_file, decide):
        self.file = os.path.abspath(strategy_file)
        self.folder = os.path.dirname(self.file)
        self.decide = decide
        self.count = 0
        self.mtimes = self._scan()

    def _scan(self):
        result = {}
        for name in os.listdir(self.folder):
            if name.endswith(".py") and name != "poker_client.py":
                try:
                    result[name] = os.path.getmtime(os.path.join(self.folder, name))
                except OSError:
                    pass
        return result

    def check(self):
        now = self._scan()
        if now == self.mtimes:
            return self.decide
        self.mtimes = now
        try:
            for module in list(sys.modules.values()):
                path = getattr(module, "__file__", None)
                if path and os.path.dirname(os.path.abspath(path)) == self.folder \
                        and module.__name__ not in ("__main__", "poker_client") and not module.__name__.startswith("_reloaded_"):
                    importlib.reload(module)
            self.count += 1
            spec = importlib.util.spec_from_file_location("_reloaded_%d" % self.count, self.file)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            self.decide = module.decide
            print("\n>>> Reloaded %s - new code is live from the next decision.\n" % os.path.basename(self.file))
        except Exception:
            print("\n!!! Your code has an error, keeping the previous version running:")
            traceback.print_exc()
            print()
        return self.decide


def _call_decide(decide, state):
    started = time.time()
    try:
        action = decide(state)
        if isinstance(action, str):
            action = {"action": action}
        if not isinstance(action, dict) or "action" not in action:
            raise ValueError("decide() must return a dict like {'action': 'call'}, got %r" % (action,))
        error = None
    except Exception:
        error = traceback.format_exc()
        action = {"action": "check"}  # the server turns this into a fold if checking isn't possible
    return action, error, (time.time() - started) * 1000


def handle_turn(api, decide, msg, verbose):
    state = msg["state"]
    action, error, ms = _call_decide(decide, state)
    if error:
        print("!!! decide() crashed - sending check/fold. Traceback:\n" + error)
    body = dict(action)
    body["turn_id"] = msg["turn_id"]
    try:
        result = api.call("POST", "/api/bot/act", body, timeout=10)
    except Exception as e:
        print("!!! Could not send action: %s" % _explain_network_error(e))
        return
    where = "vs %s" % state["match"]["opponent"] if state.get("match") else state.get("tournament", {}).get("table", "")
    you = state["you"]
    line = "[%s] #%s %-7s %s | %-14s | pot %-6s to call %-5s -> %s (%d ms)" % (
        where, state["hand_number"], state["street"], _cards(you["hole_cards"]), _cards(state["board"]),
        state["pot"], state["legal"]["to_call"], _describe_action(result.get("applied") or action), ms)
    if verbose:
        print(line)
    if ms > msg.get("timeout_ms", 10000) * 0.8:
        print("  ! decide() took %d ms; the limit is %d ms. Slow turns become check/fold." % (ms, msg.get("timeout_ms", 0)))
    if result.get("note"):
        print("  ! server corrected your move: " + result["note"])
    if not result.get("ok"):
        print("  ! " + str(result.get("error")))


def self_test(decide):
    """Run decide() on a few made-up situations, without the server."""
    from poker_utils import DECK
    print("Self-test: calling decide() on sample situations...\n")
    scenarios = [
        ("preflop, you are big blind, everyone limped (checking is free)", "preflop", 0, 4, 0),
        ("preflop, facing a raise", "preflop", 300, 3, 0),
        ("flop, checked to you", "flop", 0, 2, 3),
        ("turn, facing a pot-sized bet", "turn", 800, 2, 4),
        ("river, facing all-in", "river", 4000, 2, 5),
    ]
    ok = True
    for title, street, to_call, players, board_n in scenarios:
        deck = DECK[:]
        random.shuffle(deck)
        hole, board = deck[:2], deck[2:2 + board_n]
        stack = 5000
        can_raise = to_call < stack
        legal = {"actions": (["fold", "call"] if to_call else ["check"]) + (["raise"] if can_raise else []),
                 "to_call": min(to_call, stack), "min_raise": max(200, to_call * 2) if can_raise else 0,
                 "max_raise": stack if can_raise else 0}
        others = [{"name": "Opponent %d" % i, "seat": i, "stack": 5000, "bet": to_call, "folded": False,
                   "all_in": False, "position": "MP", "is_you": False} for i in range(1, players)]
        state = {
            "hand_number": 1, "street": street, "board": board, "pot": 300 + to_call * 2, "current_bet": to_call,
            "small_blind": 50, "big_blind": 100, "ante": 0,
            "you": {"name": "You", "seat": 0, "hole_cards": hole, "stack": stack, "bet": 0, "position": "BB"},
            "players": [{"name": "You", "seat": 0, "stack": stack, "bet": 0, "folded": False, "all_in": False,
                         "position": "BB", "is_you": True}] + others,
            "legal": legal, "history": [], "last_hand": None, "missed_hands": [], "chat": [],
            "match": {"opponent": "Opponent 1", "starting_stack": 1000, "hands_per_level": 8, "hand_limit": 250},
        }
        action, error, ms = _call_decide(decide, state)
        verdict = "ok"
        a = str(action.get("action", "")).lower()
        if error:
            verdict, ok = "CRASHED", False
        elif a == "fold" and "check" in legal["actions"]:
            verdict = "folds when checking is free (server will check instead)"
        elif a == "raise" and not (legal["min_raise"] <= action.get("amount", -1) <= legal["max_raise"]):
            verdict = "raise amount outside [%s, %s] (server will clamp)" % (legal["min_raise"], legal["max_raise"])
        elif a not in ("fold", "check", "call", "raise", "bet", "all_in", "allin"):
            verdict, ok = "UNKNOWN ACTION", False
        print("  %-62s %s | %-14s -> %-14s %4d ms  %s" % (title, _cards(hole), _cards(board), _describe_action(action), ms, verdict))
        if error:
            print(error)
    print("\nAll good - run 'python bot.py' to play." if ok else "\nFix the errors above, then run again.")


def run(decide):
    strategy_file = inspect.getsourcefile(decide)
    folder = os.path.dirname(os.path.abspath(strategy_file))
    env_path = os.path.join(folder, ".env")
    load_env(env_path)
    if "--test" in sys.argv:
        return self_test(decide)
    verbose = "--quiet" not in sys.argv
    api = Api(os.environ.get("POKER_SERVER") or DEFAULT_SERVER)
    api.key = os.environ.get("POKER_KEY") or register(api, env_path)
    try:
        me = api.call("GET", "/api/me")
    except ServerError as e:
        sys.exit("Server says: %s" % e)
    except Exception as e:
        sys.exit("Could not reach %s: %s" % (api.server, _explain_network_error(e)))
    a = me["arena"]
    print("Connected to %s as '%s'  (heads-up record %d-%d, bonus chips %d)" % (api.server, me["name"], a["wins"], a["losses"], a["bonus"]))
    print("Waiting for games. Edit and save your bot any time - it reloads automatically. Ctrl+C to stop.\n")
    session = uuid.uuid4().hex
    reloader = Reloader(strategy_file, decide)
    failures = 0
    while True:
        decide = reloader.check()
        try:
            msg = api.call("POST", "/api/bot/poll", {"session": session, "client": "python " + sys.version.split()[0]}, timeout=40)
            if failures:
                print("Reconnected.")
            failures = 0
        except KeyboardInterrupt:
            raise
        except ServerError as e:
            if e.status in (401, 403):
                sys.exit("Server says: %s" % e)
            failures += 1
            print("Server error (%s): %s - retrying" % (e.status, e))
            time.sleep(min(10, failures * 2))
            continue
        except (urllib.error.URLError, socket.timeout, ConnectionError, OSError) as e:
            failures += 1
            if failures == 1 or failures % 10 == 0:
                print("Connection problem (%s) - retrying..." % _explain_network_error(e))
            time.sleep(min(10, failures))
            continue
        kind = msg.get("type")
        if kind == "action_request":
            handle_turn(api, decide, msg, verbose)
        elif kind == "notice":
            for text in msg.get("messages", []):
                print("\n*** " + text + "\n")
        elif kind == "replaced":
            sys.exit(msg.get("message", "Another bot connected with this key."))


if __name__ == "__main__":
    print("Run your bot with:  python bot.py")
