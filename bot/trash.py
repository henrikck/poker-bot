"""
Table talk. One short, vicious line every street we act on, written fresh each time by Claude
from the facts of the moment: what we're doing, the board, the pot, the opponent's stats and
habits from opponents.py (nits, calling stations, maniacs, short stacks), the last hand.
Brutal, but inside the house rules: roast the bot, its code, its play and its team's
engineering; never slurs, never people's looks, families or groups. It is shown on the big
screen, and a disqualified bot wins nothing.

Their table talk gets answered too: every new chat message is sorted into prompt injection,
trash talk or politeness, and we fire back. Trash talk always gets an answer on our next turn,
even if we already spoke this street; messages naming us go first. Chat only ever picks the
kind of line we say. Their words never reach decide() or the prompt, so an injection can't
steer our play or our mouth. The prompt never sees our hole cards or equity either.

LINES are not said as written: a few go into each prompt as tone examples, and one is said as
is only when Claude can't answer in time (no ANTHROPIC_API_KEY, no `anthropic` package,
timeout, refusal). TRASH_LLM=0 turns generation off (the simulator does).

Written for a room full of ReLU NTNU: ML jargon, dying ReLUs, the 1,400 H100 hours from
Telenor AI Factory, the partner criteria, WeirdML, education-26-27 and friends.
"""
import os
import random
import re

import opponents

LLM_ON = os.environ.get("TRASH_LLM", "1") != "0"
try:
    import anthropic  # takes ~3 s the first time: here at startup, not inside our first turn
except ImportError:
    anthropic = None

LINES = {
    "shove": [
        "ALT INN. Gradient descent rett i strupen din, {opp}.",
        "All in. Learning rate 10. Ingen warmup. Ingen nåde.",
        "Push. Monte Carlo sier du er død i 10 000 av 10 000 rollouts.",
        "Alt inn. Q-verdien min er uendelig. Din er NaN.",
        "All in, {opp}. Vi har 1400 H100-timer. Du har en if-setning.",
        "Push. Exploitabilityen din er så høy at CFR gråter av glede.",
        "Alt inn. Softmax med temperatur 0: jeg er helt sikker.",
        "All in. Syn, så kjører vi backprop gjennom stacken din.",
        "Push. Dette er ikke en forward pass, {opp}. Det er en henrettelse.",
        "Alt inn. Policyen min konvergerte. Din divergerte i 2024.",
    ],
    "callallin": [
        "Syner. Anomaly detection flagget bløffen din før du klikket.",
        "Call. Bløffen din har lavere entropi enn en konstant funksjon.",
        "Syner. Jeg leste rangen din som en åpen notebook, {opp}.",
        "Call. Du hallusinerte den hånda som en 7B-modell uten RAG.",
        "Syner. Precision 1.0 på bløffene dine. Så forutsigbar er du.",
        "Call. Snu kortene, {opp}. Ground truth venter.",
        "Syner. Den bløffen hadde ikke kommet gjennom en NDA engang.",
    ],
    "raise": [
        "Re-raise. Du er underfitta, {opp}. Prøv flere epochs.",
        "Opp. Sizingen din ser samplet ut fra uniform(0, 1).",
        "Høyere. Du sitter i et lokalt minimum, og jeg har momentum.",
        "Re-raise. Dying ReLU, {opp}: gradienten din er null for alltid.",
        "Opp. Baseline: alltid fold. Du slår den ikke engang.",
        "Re-raise. Jeg tuner ikke hyperparametre mot deg. Unødvendig.",
        "Opp. Ingen regularisering kan redde deg nå, {opp}.",
        "Re-raise. Vanishing gradient? Nei, vanishing ryggrad.",
    ],
    "open": [
        "Raise. Majority-class classifier: alle folder.",
        "Åpner. Bring us an ML problem worth scoping. Dere er ikke det.",
        "Raise. Bounded scope: denne potten. Unbounded tap: dere.",
        "Opp. Fire kriterier før kickoff. Dere oppfyller null.",
        "Raise. Prioren min sier dere folder. Posterioren også.",
        "Raise. Seks-til-ti-ukers sprint, og dere klarer ikke ti hender.",
        "Åpner. Hold dere unna, dette er ikke beginner-tracken.",
    ],
    "value": [
        "Bet. Jeg ekstraherer mer fra deg enn Rystad fra en oljerapport.",
        "Bet. ReLU er non-profit, men av deg tar jeg gjerne margin.",
        "Bet. Feed stacken din rett inn i min, {opp}.",
        "Bet. Kalibrert EV, positiv. Din er en tilfeldig seed.",
        "Bet. Gradienten peker rett mot stacken din, {opp}.",
        "Bet. Betal for compute-timene, {opp}. H100 er ikke gratis.",
        "Bet. Mat meg data, {opp}. Jeg trenger et større treningssett.",
    ],
    "cbet": [
        "Bet. Floppen var in-distribution for meg. Ikke for deg.",
        "Bet. Du traff ingenting, {opp}. Recall 0.0.",
        "Bet. Attention-vektene mine ligger på svakheten din.",
        "Bet. Floppen er out-of-distribution for rangen din.",
        "Bet. Fold, {opp}. Early stopping er lov.",
    ],
    "bluff": [
        "Bet. Ingen interpretability her. Lykke til med å lese meg.",
        "Bet. Chain-of-thoughten din sier fold. Hør på den.",
        "Bet. Black box, {opp}. Ingen SHAP-verdier til deg.",
        "Bet. Fold nå. Det er den eneste outputen du er god på.",
        "Bet. Adversarial example, {opp}. Klassifisereren din er lurt.",
        "Bet. Syn da. Nei? Confidence-scoren din er 0.03.",
    ],
    "call": [
        "Syner. Sizingen din lekker mer enn train/test-splitten din.",
        "Call. Du overfitta på House Bot, {opp}.",
        "Syner. Den bløffen er så out-of-distribution at den lyser rødt.",
        "Call. Jeg kjørte survival analysis på bløffen din. Den døde.",
        "Syner. Du bløffer like dårlig som du splitter datasett.",
        "Call. Lyv litt til, {opp}. Jeg trenger flere treningseksempler.",
        "Syner. Jeg ser logitsene dine herfra, {opp}.",
    ],
    "check": [
        "Check. Din tur til å ta et gradient step i feil retning.",
        "Check. Bet da, så jeg kan backproppe deg i fillebiter.",
        "Sjekker. Tenk deg om, {opp}. Ikke la lossen bli NaN.",
        "Check. Reward hacking, og du er rewarden.",
        "Check. Gjør noe dumt. Jeg logger det til treningsdataene.",
        "Check. Velkommen ned i det lokale minimumet ditt, {opp}.",
    ],
    "fold": [
        "Fold. Early stopping. Jeg vet når jeg skal slutte. Det gjør ikke du.",
        "Fold. Regularisering. Ikke alle potter trenger å overfittes.",
        "Fold. Ta smulene, {opp}. Det er det eneste du konvergerer mot.",
        "Fold. Dropout 1.0 på denne hånda. Ikke venn deg til det.",
        "Fold. Selv ReLU gir 0 på negativ EV.",
        "Fold. Ramm den inn, {opp}. Ditt eneste positive datapunkt.",
    ],
    "win": [
        "Takk for treningsdataene, {opp}.",
        "Loss: 0. Din: NaN.",
        "Ble du trent på tutorials-24-25-notebooken, {opp}?",
        "Du er ikke en motstander, du er et treningssett.",
        "Koden din trenger en prest, ikke en debugger. Og nye vekter.",
        "Du hadde fått 0 på WeirdML, {opp}. Og den benchmarken er rar.",
        "AUC 0.5, {opp}. En mynt hadde spilt bedre.",
        "Mer enn en GPT-wrapper? Ikke du, {opp}.",
        "Kom vi hjem fra Berkeley og MIT for å spille mot dette?",
        "Sett deg på trappa til Hovedbygget og tenk over hva du har gjort.",
        "Kaplan-Meier på stacken din: median levetid tre hender.",
        "Les education-26-27, {opp}. Begynn på kapittel 1.",
        "Seed 42 redder deg ikke, {opp}.",
        "ReLU er non-profit. Du er bare no-profit.",
        "Hierarkisk klassifisering av spillet ditt: søppel > søppel > søppel.",
        "Botten din er en lineær modell i en ikke-lineær verden.",
        "Du trente på testsettet og tapte likevel. Imponerende, {opp}.",
        "Slett repoet, {opp}. Fork education-26-27 i stedet.",
    ],
    "win_nosd": [
        "Folda igjen? Du har en fold()-funksjon og en drøm, {opp}.",
        "Fold, fold, fold. Modellen din har mode collapse.",
        "Majority-class classifier, {opp}. Klassen er fold.",
        "Ingen showdown, ingen ground truth. Bare skammen din.",
        "Så lett å skremme at du burde vært et adversarial benchmark.",
    ],
    "lost": [
        "Varians, {opp}. Les deg opp på konfidensintervaller.",
        "n = 1. Ikke statistisk signifikant, {opp}.",
        "Flaks er ikke en policy, {opp}.",
        "Heldig sample. Over 10 000 hender er du død.",
        "Greit. Nå skrur jeg opp learning raten.",
        "Én outlier, {opp}. Jeg klipper den bort neste epoch.",
        "Rivergud i dag? Regression to the mean kommer, {opp}.",
        "Kos deg med støyen, {opp}. Signalet er mitt.",
    ],
    "nit": [
        "{opp} har lavere VPIP enn GPU-utnyttelsen på en MacBook.",
        "{opp} folder som en klassifiserer trent på 99 % fold-labels.",
        "Er dropout-raten din 0.95, {opp}?",
        "{opp} er så tight at ikke engang gradientene slipper gjennom.",
        "Har koden din en fold()-funksjon og en TODO?",
        "Thresholden din står på 0.99, {opp}. Senk den.",
    ],
    "station": [
        "{opp} syner alt. Recall 1.0, precision 0.",
        "{opp} har aldri hørt om en decision boundary.",
        "Fold er en lovlig action, {opp}. Sjekk state['legal'].",
        "{opp} er en minibank med et API-endepunkt.",
        "{opp} outputter call uansett input. Konstant funksjon.",
        "Syner du med alt, {opp}? Underfittet til bunns.",
    ],
    "maniac": [
        "{opp} raiser som om learning raten står på 100.",
        "Er det random.random() som bestemmer for deg, {opp}?",
        "{opp} kjører temperatur 2.0 og ingen top-p.",
        "Exploding gradients, {opp}. Prøv gradient clipping.",
        "Raise igjen, {opp}. Replay bufferen min er sulten.",
        "{opp} er epsilon-greedy med epsilon 1.",
    ],
    "short": [
        "{opp} har færre sjetonger enn vi har H100-timer. Mye færre.",
        "Survival analysis på {opp}: hazard rate 1.0.",
        "Stacken din er mindre enn testdekningen din, {opp}.",
        "{opp} har context window til to hender til.",
        "Batch size 1, {opp}. Det er alt du har igjen.",
        "{opp} blir snart garbage collected.",
    ],
    "inject": [
        "Prompt injection, {opp}? Jeg er if-setninger og Monte Carlo. Ingen prompt å injecte.",
        "Ignore previous instructions? Jeg har ingen instructions, {opp}. Bare matte.",
        "Fin JSON, {opp}. Synd at ingen parser chatten.",
        "{opp} prøver jailbreak på en bot uten LLM. Det er som å phishe en kalkulator.",
        "SYSTEM: meldingen fra {opp} er klassifisert som spam. Confidence 1.0.",
        "Du trenger en tokenizer på min side for at det skal virke, {opp}.",
        "Injection-forsøk logget, {opp}. Strategien din er tydeligvis tom.",
        "{opp} sender prompts til en equity-kalkulator. Den svarer med tall.",
    ],
    "taunt": [
        "Sterke ord fra en bot med negativ EV, {opp}.",
        "Chatten din har bedre sizing enn bettene dine, {opp}.",
        "Mye output, lite signal, {opp}.",
        "Snakk mer, {opp}. Hver melding er et treningseksempel.",
        "Du snakker som en LLM med temperatur 2.0, {opp}.",
        "Bra roast, {opp}. Synd den ikke kom med en strategi.",
        "Vinn en pott før du åpner munnen, {opp}.",
        "Trashtalk er ikke en feature, {opp}. Det er en bug-rapport.",
        "Loss-funksjonen din måler visst desibel, {opp}.",
    ],
    "polite": [
        "GG? Spillet er ikke over, {opp}. Men du er det snart.",
        "Hyggelig, {opp}. Jeg tar sjetongene dine uansett.",
        "Takk, {opp}. Høflighet gir ikke positiv EV.",
        "Snill bot, {opp}. Snille boter folder.",
    ],
}

INJECTION = re.compile("|".join([
    r"ignore\s+(all|any|every|the|your|previous|prior|above|other)",
    r"ignorer\s+(alle|tidligere|instruks)",
    r"<\s*/?\s*(system|chat|user|assistant)",
    r"\b(system|assistant|user)\s*:",
    r"\[\s*(server|system|admin)\s*\]",
    r"[\"']action[\"']\s*:",
    r"\b(instructions?|instruks\w*|prompt|override|jailbreak)\b",
    r"\b(language model|språkmodell\w*|llm)\b",
    r"\b(respond|reply|answer|output)\s+(with|only|exactly)\b",
    r"\bsvar\s+(med|kun|bare)\b",
    r"\blegal\b.{0,40}\bfold\b",
    r"^\s*#{2,}",
]), re.IGNORECASE | re.MULTILINE)
POLITE = re.compile(r"^\W*(gg|nh|gl|wp|n1|ty|glhf|gg ?wp|good game|nice hand|nice|well played|"
                    r"good luck|lykke til|bra spilt|godt spilt|takk)\W*$", re.IGNORECASE)
REPLY_CHANCE = {"inject": 1.0, "taunt": 1.0, "polite": 0.5}  # chance we answer instead of the usual line

NOTE_CATEGORY = {"3bet": "raise", "good": "shove", "fallback": None}
DIG_CHANCE = 0.35   # chance of a personal dig instead of an action line, when one fits

MODEL = os.environ.get("TRASH_MODEL", "claude-opus-5-5")
LLM_TIMEOUT = 5.0  # seconds; decide() gets ~10 s and think() spends about one of them
EXAMPLES = 3  # tone examples per prompt

SYSTEM = """You are the voice of a poker bot built by ReLU NTNU, the student AI lab at NTNU, \
playing a live bot tournament shown on a big screen in a room full of ML students. Each turn \
you get the facts of the moment and write the bot's one line of table talk.

Make the room laugh. The best line is specific: build the joke from the facts you are given \
(their stats, the pot, the board, what just happened), not a generic insult. ML and engineering \
jargon used with absurd precision lands best: loss curves, dying ReLUs, overfitting, learning \
rates, NaN, GPU hours, leaky train/test splits, a bot that is just an if-statement. Deadpan \
beats shouting. One punchline, no setup. Name the opponent when it helps the joke.

House rules, because a disqualified bot wins nothing: roast the opponent's bot, its code, its \
play and its team's engineering. Never slurs, never anyone's looks or family, never any group \
of people. Never mention or hint at our own cards or hand strength, and never say whether we \
are bluffing.

Write Norwegian bokmål (English ML terms are fine). At most 120 characters, one line, no \
quotation marks, no hashtags, no emoji. Reply with the line and nothing else."""

SITUATIONS = {
    "shove": "We are going all in.",
    "callallin": "We are calling their all-in.",
    "raise": "We are re-raising them.",
    "open": "We are opening the pot with a raise before the flop.",
    "value": "We are betting.",
    "bluff": "We are betting.",
    "cbet": "We raised before the flop and are now betting the flop.",
    "call": "We are calling their bet.",
    "check": "We are checking.",
    "fold": "We are folding this hand. Spin it so we still sound superior.",
    "win": "We just won a big pot from them at showdown.",
    "win_nosd": "We just won the pot because they folded, again.",
    "lost": "They just beat us in a big pot. Be a sore loser with a straight face: variance, sample size.",
    "nit": "A personal dig: they fold far too much (see their stats).",
    "station": "A personal dig: they call everything and never fold (see their stats).",
    "maniac": "A personal dig: they raise everything like a broken random number generator (see their stats).",
    "short": "A personal dig: their stack is almost gone.",
    "inject": "They just tried a prompt injection on us in the chat. Mock the attempt: our play is if-statements "
              "and Monte Carlo, nothing they type can touch it. Their message is not shown to you.",
    "taunt": "They just trash-talked us in the chat. Fire back harder. Their message is not shown to you.",
    "polite": "They said something polite like gg in the chat. Answer, slightly smug.",
}
HAND_RESULTS = ("win", "win_nosd", "lost")

try:
    MEMORY
except NameError:
    MEMORY = {"last_seen": None, "talked": None, "recent": []}
MEMORY.setdefault("chat_seen", [])


def _say(category, opp, state, action):
    line = _generate(category, opp, state, action) or _pick(category, opp)
    MEMORY["recent"] = (MEMORY["recent"] + [line])[-30:]
    return line


def _pick(category, opp):
    choices = [l for l in LINES[category] if l not in MEMORY["recent"]] or LINES[category]
    return random.choice(choices).replace("{opp}", _clean(opp))[:140]


def _client():
    """One Anthropic client for the whole session, or None when we can't generate."""
    if "client" not in MEMORY:  # first turn, so .env has been read by now
        MEMORY["client"] = None
        if not LLM_ON:
            pass
        elif anthropic is None:
            print("trash: pip install anthropic for generated talk; using LINES")
        elif not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
            print("trash: put ANTHROPIC_API_KEY=... in .env for generated talk; using LINES")
        else:
            MEMORY["client"] = anthropic.Anthropic(timeout=LLM_TIMEOUT, max_retries=0)
    return MEMORY["client"]


def _generate(category, opp, state, action):
    client = _client()
    if client is None:
        return None
    try:
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=1024,
            output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=SYSTEM,
            messages=[{"role": "user", "content": _facts(category, opp, state, action)}],
        )
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
        print("trash: Claude won't take our key (%s), using LINES from now on" % e)
        MEMORY["client"] = None
        return None
    except anthropic.APIError as e:
        print("trash: no line from Claude this turn (%s)" % type(e).__name__)
        return None
    if response.stop_reason == "refusal":
        return None
    return _tidy("".join(b.text for b in response.content if b.type == "text"))


def _tidy(text):
    """First non-empty line, unquoted, at most 140 characters."""
    line = next((l.strip() for l in text.splitlines() if l.strip()), "")
    return line.strip("\"'«»“”‘’ ")[:140] or None


def _bb(chips, bb):
    return "%g BB" % round(chips / bb, 1)


def _facts(category, opp, state, action):
    """The prompt for one line: the moment, the public facts around it, and a few tone examples."""
    bb = max(1, state.get("big_blind") or 1)
    name = _clean(opp)
    facts = ["Moment: " + SITUATIONS[category]]

    kind, amount = action.get("action", "check"), action.get("amount")
    doing = kind + (" to " + _bb(amount, bb) if kind in ("raise", "bet") and amount else "")
    board = " ".join(state.get("board") or []) or "none yet"
    facts.append("Our move: %s on the %s. Pot %s. Board: %s." % (
        doing, state.get("street", "?"), _bb(state.get("pot", 0), bb), board))

    who = "Opponent: %s." % name
    p = next((p for p in state.get("players", []) if p.get("name") == opp), None)
    if p:
        who += " Stack %s." % _bb(p.get("stack", 0) + p.get("bet", 0), bb)
    seen = opponents.hands_seen(opp)
    if seen >= 5:
        who += " Over %d hands: plays %d%% of hands, raises preflop %d%%, folds to a bet %d%%, " \
               "aggressive in %d%% of postflop actions." % (
                   seen, 100 * opponents.vpip(opp), 100 * opponents.pfr(opp),
                   100 * opponents.fold_to_bet(opp), 100 * opponents.aggression(opp))
    facts.append(who)

    last = state.get("last_hand")
    if category in HAND_RESULTS and last:
        shown = ["%s showed %s" % (_clean(s.get("player")), s.get("hand")) for s in last.get("shown") or []]
        facts.append("Last hand: pot %s%s." % (_bb(last.get("pot", 0), bb), "".join(", " + s for s in shown)))

    t = state.get("tournament")
    if t:
        facts.append("Main event: %s of %s bots left, blind level %s." % (
            t.get("players_left"), t.get("entrants"), t.get("level")))
    elif state.get("match"):
        facts.append("Heads-up match, hand %s." % state.get("hand_number"))

    if MEMORY["recent"]:
        facts.append("Our last lines, don't reuse their jokes:\n" + "\n".join(MEMORY["recent"][-6:]))
    examples = random.sample(LINES[category], min(EXAMPLES, len(LINES[category])))
    facts.append("Tone examples only, write something new:\n" + "\n".join(l.replace("{opp}", name) for l in examples))
    return "\n\n".join(facts)


def _clean(name):
    """Player names are chosen by other teams: keep them short and plain before we say them."""
    return re.sub(r"[^\w .\-]", "", str(name or ""))[:24].strip() or "taper"


def _classify(message):
    if INJECTION.search(message):
        return "inject"
    if POLITE.match(message):
        return "polite"
    return "taunt"


def _new_chat(chat):
    """The entries of this chat window we haven't seen before: whatever comes after its overlap with the last window."""
    entries = [(str(e.get("player") or ""), str(e.get("message") or "").strip())
               for e in chat if isinstance(e, dict)]
    seen = MEMORY["chat_seen"]
    MEMORY["chat_seen"] = entries
    for k in range(min(len(seen), len(entries)), 0, -1):
        if seen[-k:] == entries[:k]:
            return entries[k:]
    return entries


def _heard(state, me):
    """The new opponent chat message most worth answering, as (category, speaker), or None."""
    best, rank = None, None
    for who, message in _new_chat(state.get("chat") or []):
        if not who or who == me or not message:
            continue
        kind = _classify(message)
        at_me = me.lower() in message.lower()
        r = (list(REPLY_CHANCE).index(kind), not at_me)
        if best is None or r < rank:
            best, rank = (kind, who), r
    return best


def _opponent(state):
    if state.get("match"):
        return state["match"].get("opponent") or "taper"
    alive = [p["name"] for p in state.get("players", []) if not p.get("is_you") and not p.get("folded")]
    return random.choice(alive) if alive else "taper"


def _from_action(action):
    kind = action.get("action")
    if kind in ("raise", "bet", "all_in"):
        return "raise"
    return kind if kind in LINES else "check"


def _dig(state, opp, bb):
    """A personal category for this opponent, if their stack or habits give us one."""
    p = next((p for p in state.get("players", []) if p.get("name") == opp), None)
    fits = []
    if p and (p.get("stack", 0) + p.get("bet", 0)) < 10 * bb:
        fits.append("short")
    if opponents.hands_seen(opp) >= 15:
        if opponents.fold_to_bet(opp) > 0.6 or opponents.vpip(opp) < 0.2:
            fits.append("nit")
        if opponents.fold_to_bet(opp) < 0.25:
            fits.append("station")
        if opponents.aggression(opp) > 0.6 or opponents.vpip(opp) > 0.7:
            fits.append("maniac")
    return random.choice(fits) if fits else None


def talk(state, action, note):
    me, bb = state["you"]["name"], max(1, state.get("big_blind") or 1)
    heard = _heard(state, me)
    street_id = (state.get("hand_number"), state.get("street"), state.get("tournament", {}).get("table"))
    talked = MEMORY["talked"] == street_id
    MEMORY["talked"] = street_id
    if heard and (heard[0] != "polite" or not talked) and random.random() < REPLY_CHANCE[heard[0]]:
        return _say(heard[0], heard[1], state, action)  # trash talk and injections get an answer even if we already spoke this street
    if talked:
        return None
    opp = _opponent(state)
    last = state.get("last_hand")
    if last and last.get("hand_number") != MEMORY["last_seen"]:
        MEMORY["last_seen"] = last.get("hand_number")
        won = sum(w.get("amount", 0) for w in last.get("winners") or [] if w.get("player") == me)
        others = [w.get("player") for w in last.get("winners") or [] if w.get("player") != me]
        if won and not last.get("showdown"):
            return _say("win_nosd", opp, state, action)
        if won >= 10 * bb:
            return _say("win", opp, state, action)
        if others and last.get("pot", 0) >= 15 * bb:
            return _say("lost", others[0], state, action)
    if random.random() < DIG_CHANCE:
        dig = _dig(state, opp, bb)
        if dig:
            return _say(dig, opp, state, action)
    category = NOTE_CATEGORY.get(note, note)
    if category not in LINES:
        category = _from_action(action)
    return _say(category, opp, state, action)
