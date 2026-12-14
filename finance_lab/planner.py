"""A plain-language conversation that sets up one simulated agent with informed consent.

The lab's own rules run the conversation: they decide what is still unknown, read the
person's answers, and write the final consent summary. A local AI model (Ollama on this
Mac) is optional. It may answer questions in plain words and help read an answer the rules
could not understand; anything it reads is checked against the same rules and is always
pointed out so the person can correct it. The AI can never create an agent, change limits
or write the consent summary.
"""
from datetime import datetime
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import urllib.request

from finance_lab.household import money, parse_spoken_amount

STEPS = ("markets", "risk", "capital", "loss", "source", "benefits")
# Reviewed and kept by the project director on 2026-12-10.
RISK = {  # loss limit percent, share of money at work at once
    "careful": (Decimal(10), Decimal(25)),
    "balanced": (Decimal(25), Decimal(50)),
    "adventurous": (Decimal(50), Decimal(100)),
}
MARKETS = {
    "both": ("hybrid", "trades Bitcoin and prediction contracts"),
    "prediction": ("prediction-informed", "trades prediction contracts only"),
    "bitcoin": ("crypto-informed", "trades Bitcoin only"),
}
MIN_CAPITAL, MAX_CAPITAL = Decimal(1), Decimal(100000)
CONFIRM = re.compile(r"\bi\s+(do\s+)?understand\b", re.I)
OLLAMA = "http://127.0.0.1:11434"
MODEL_PREFERENCE = ("qwen2.5:7b", "qwen3.5:4b", "qwen3:8b", "llama3.1:8b", "qwen3:4b", "gemma3:4b",
                    "qwen3:0.6b")

QUESTIONS = {
    "markets": ("Which markets should your agent work in? You can say Bitcoin, prediction markets, or both. "
                "Whichever you choose, it reads both markets to make its decisions. If you are not sure, ask "
                "me to explain."),
    "risk": "",  # written from RISK below, so the explanation always matches the settings
    "capital": ("How much pretend money should it start with? Practising with an amount you might really use "
                "one day makes the results easier to judge. For example, say 25 dollars."),
    "loss": ("What is the most it may lose before it stops itself? Say a dollar amount or a percent. "
             "From your answer about risk, I suggest {pct} percent, which is {amount}. Say yes to accept that."),
    "source": ("Should it practise on made-up practice data right now, or on live public prices recorded over "
               "time? Practice shows how it works in seconds. Live is the real experiment and takes days. "
               "Say practice or live."),
    "benefits": ("Last question, and you can skip it. Do you receive SSI, SSDI or Medicaid, or have an ABLE "
                 "account? This stays on your Mac and only changes the warnings I give you. You could say "
                 "SSI and Medicaid, none, or skip."),
}

FACTS = {
    "simulation": ("Everything here uses pretend money. No account is connected, nothing is bought or sold, "
                   "and no order is ever sent anywhere. The lab records real public prices only to test ideas "
                   "honestly."),
    "prediction": ("A prediction market lets people trade on yes-or-no questions. This lab watches Kalshi's "
                   "Bitcoin questions, such as: will Bitcoin be above 90,000 dollars at 5 PM? A YES contract "
                   "pays 1 dollar if the answer is yes and nothing if it is no. Its price, say 40 cents, is "
                   "roughly the market's guess at the chance: 40 percent."),
    "bitcoin": ("Bitcoin is a digital currency whose price moves all day, every day. The lab watches "
                "Coinbase's public Bitcoin price. Pretend Bitcoin can be bought in tiny fractions."),
    "strategy": ("The agent uses a fair value strategy. From how much Bitcoin's price has been swinging, it "
                 "estimates the chance that a prediction contract pays out, and compares that with the "
                 "contract's price. It trades only when the gap is bigger than the fees plus a safety margin. "
                 "Each decision is saved with its reasons, so you can always ask why it acted. This is an idea "
                 "being tested, not a proven way to make money. Most trading ideas lose money after costs."),
    "fees": ("The agent pays costs like a real trader: Kalshi's fee, which is largest near even odds, about "
             "1.75 cents per contract at 50 cents; Coinbase's 0.6 percent; and the gap between buying and "
             "selling prices. Costs are the main reason trading ideas fail."),
    "loss": ("The loss limit is a stop. When the agent's pretend money falls to that level, it pauses itself "
             "and keeps what it holds, so you can review it. It is checked at each new price, so a sudden "
             "move can take it a little past the limit. A single prediction contract can lose its whole "
             "cost if the answer is no."),
    "risk": "",  # written from RISK below
    "source": ("Practice data is a made-up four-hour series that runs in seconds. It shows how the agent "
               "behaves but says nothing about real markets. Live uses real public prices, one observation at "
               "a time, so results build up over days. Turn on the background recorder, Command-B, to collect "
               "them while the app is closed."),
    "control": ("To tell skill from luck, compare an agent with a coin-flip control that pays the same costs. "
                "Start Comparison, Shift-Command-N, sets that up. About 30 trades or more are needed before a "
                "result means anything."),
    "benefits": ("If you receive SSI, money you own on the first of each month counts toward a 2,000 dollar "
                 "limit, including trading and crypto accounts. Pretend money never counts. SSDI is not "
                 "limited by savings. The Household window has a full benefits check."),
    "consent": ("Before any agent starts, I read back exactly what it will do, what it costs and how it can "
                "lose, and you confirm by saying I understand. You can pause it any time with Command-K, or "
                "stop everything with Command-period."),
}


def _risk_words():
    def level(name):
        loss, exposure = RISK[name]
        return f"{name.capitalize()}: up to {exposure:g} percent at work at once, stop after losing {loss:g} percent."
    return " ".join(level(name) for name in RISK)


QUESTIONS["risk"] = ("How do you feel about risk? Say careful, balanced or adventurous. " + _risk_words()
                     + " There is no wrong answer.")
FACTS["risk"] = ("Risk here means how much of the money is put to work at once, and how far it may fall before "
                 "stopping. " + _risk_words())

TOPIC_WORDS = [
    ("simulation", r"real money|pretend|fake money|simulat|safe|is this real|account"),
    ("prediction", r"prediction|kalshi|contract|event|yes.or.no|bet"),
    ("strategy", r"strategy|fair value|how does it (work|decide)|decide|why did|how it works|algorithm|bot"),
    ("fees", r"fee|cost|commission|spread|charge"),
    ("loss", r"loss|lose|stop|limit|worst"),
    ("risk", r"risk|careful|balanced|adventurous|aggressive"),
    ("source", r"practice|live|recorder|data"),
    ("control", r"luck|random|coin|control|compare|skill"),
    ("benefits", r"ssi|ssdi|benefit|medicaid|able"),
    ("bitcoin", r"bitcoin|btc|crypto"),
    ("consent", r"consent|confirm|understand|pause|undo"),
]
STEP_TOPIC = {"markets": "prediction", "risk": "risk", "capital": "simulation", "loss": "loss",
              "source": "source", "benefits": "benefits"}
HELP_WORDS = re.compile(r"^(what|why|how|explain|tell me|can you|could you|help|is it|is this|does|do you)\b|"
                        r"\b(explain|don'?t understand|not sure|confused|what does|what is|what's|meaning)\b", re.I)


def now():
    return datetime.now().isoformat(timespec="seconds")


# --- Reading answers with the lab's own rules ---------------------------------------

def read_markets(text):
    t = text.lower()
    if re.search(r"\b(both|either|all|everything|hybrid|mix)\b", t):
        return "both"
    btc = bool(re.search(r"bitcoin|\bbtc\b|crypto|\bcoin", t))
    event = bool(re.search(r"prediction|kalshi|event|contract|\bbet", t))
    if btc and event:
        return "both"
    return "bitcoin" if btc else "prediction" if event else None


def read_risk(text):
    t = text.lower()
    found = set()
    if re.search(r"careful|cautious|nervous|worried|scared|anxious|afraid|safe|\blow\b|conservative|"
                 r"small|little|gentle|slow|minimal", t):
        found.add("careful")
    if re.search(r"balanced|middle|medium|moderate|in between|average|normal|some risk", t):
        found.add("balanced")
    if re.search(r"adventurous|aggressive|\bhigh\b|bold|risky|brave|big|maximum|lots|a lot", t):
        found.add("adventurous")
    if re.search(r"\bnot (very |too )?(careful|cautious)\b", t):
        found.discard("careful")
    return found.pop() if len(found) == 1 else None


def read_capital(text):
    amount = parse_spoken_amount(text)
    if amount is None or not MIN_CAPITAL <= amount <= MAX_CAPITAL:
        return None
    return amount


def read_loss(text, capital, suggested):
    t = text.lower()
    found = re.search(r"(\d+(?:\.\d+)?)\s*(%|percent|per cent)", t)
    if found:
        pct = Decimal(found.group(1))
        return pct if 0 < pct <= 100 else None
    if re.search(r"\b(yes|yeah|yep|sure|ok|okay|fine|sounds good|accept|that works|agreed|go with that)\b", t):
        return suggested
    amount = parse_spoken_amount(t)
    if amount is not None and 0 < amount <= capital:
        return (amount / capital * 100).quantize(Decimal("0.01"))
    return None


def read_source(text):
    t = text.lower()
    practice = bool(re.search(r"practi[cs]e|fake|made.up|test|right now|demo|offline|quick", t))
    live = bool(re.search(r"\blive\b|real prices|public|actual|recorded|over time|real data|the experiment", t))
    if practice == live:
        return None
    return "fixture" if practice else "live"


def read_benefits(text):
    t = text.lower()
    if re.search(r"\b(skip|none|no|nope|neither|nothing|prefer not|rather not|pass)\b", t) and not re.search(
            r"\bssi\b|ssdi|medicaid|\bable\b", t):
        return {"ssi": False, "ssdi": False, "medicaid": False, "able": False}
    found = {"ssi": bool(re.search(r"\bssi\b|supplemental security", t)),
             "ssdi": bool(re.search(r"\bssdi\b|disability insurance|social security disability", t)),
             "medicaid": bool(re.search(r"medicaid|medi-cal", t)),
             "able": bool(re.search(r"\bable\b( account)?", t))}
    return found if any(found.values()) else None


# --- Optional local AI ---------------------------------------------------------------

class LocalAI:
    """Talks only to Ollama on this Mac. Any failure means: carry on with the lab's rules."""

    def __init__(self, model=None, host=OLLAMA, timeout=60, opener=urllib.request.urlopen):
        if not re.fullmatch(r"http://(127\.0\.0\.1|localhost):\d{2,5}", host):
            raise ValueError("The planner's AI must run on this Mac.")
        self.host, self.timeout, self.opener = host, timeout, opener
        self.model = model or os.environ.get("ACCESSIBLE_FINANCES_MODEL")

    def _call(self, path, payload=None, timeout=None):
        data = None if payload is None else json.dumps(payload).encode()
        request = urllib.request.Request(self.host + path, data=data,
                                         headers={"Content-Type": "application/json"})
        with self.opener(request, timeout=timeout or self.timeout) as response:
            return json.loads(response.read(2_000_000).decode("utf-8"))

    def choose(self):
        try:
            names = [m.get("name", "") for m in self._call("/api/tags", timeout=2).get("models", [])]
        except (OSError, ValueError):
            return None
        if self.model and self.model in names:
            return self.model
        for name in MODEL_PREFERENCE:
            if name in names:
                self.model = name
                return name
        usable = [n for n in names if not re.search(r"embed|coder|vl|vision|20b|70b", n)]
        self.model = usable[0] if usable else None
        return self.model

    def chat(self, system, user, json_mode=False):
        payload = {"model": self.model, "stream": False, "think": False,
                   "options": {"temperature": 0.2},
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if json_mode:
            payload["format"] = "json"
        reply = self._call("/api/chat", payload)
        return str(reply.get("message", {}).get("content", ""))[:4000]


EXTRACT = {
    "markets": ('{"markets": "bitcoin" or "prediction" or "both" or null}', lambda d: d.get("markets")
                if d.get("markets") in MARKETS else None),
    "risk": ('{"risk": "careful" or "balanced" or "adventurous" or null}', lambda d: d.get("risk")
             if d.get("risk") in RISK else None),
    "source": ('{"source": "practice" or "live" or null}', lambda d: {"practice": "fixture", "live": "live"}.get(
        d.get("source"))),
}


def ai_read(ai, step, text):
    """Ask the AI to read one answer. The result goes through the same allowed values."""
    if step not in EXTRACT:
        return None
    schema, check = EXTRACT[step]
    system = ("You read one answer in a conversation about setting up a pretend-money trading simulation. "
              f"Return only JSON in this form: {schema}. Use null if the answer does not clearly say.")
    try:
        data = json.loads(ai.chat(system, f"Question: {QUESTIONS[step]}\nAnswer: {text}", json_mode=True))
    except (OSError, ValueError, TypeError):
        return None
    return check(data) if isinstance(data, dict) else None


def ai_answer(ai, question, state):
    facts = "\n".join(f"- {v}" for v in FACTS.values())
    system = ("You are the plain-language helper inside Accessible Finances, a pretend-money trading lab built "
              "as a disability accommodation. Answer in at most 120 words, in short plain sentences that read "
              "well aloud, with no lists or symbols. Use only these facts:\n" + facts +
              "\nRules: never promise or predict profit; never recommend real-money trades or give personal "
              "investment advice; if the facts do not cover the question, say you are not sure and suggest a "
              "benefits counselor or the lab's records. Do not ask follow-up questions.")
    try:
        reply = ai.chat(system, f"Current plan so far: {json.dumps(state['answers'])}\nQuestion: {question}")
    except (OSError, ValueError, TypeError):
        return None
    reply = " ".join(reply.split())
    return reply or None


# --- Conversation ----------------------------------------------------------------------

def suggested_loss(answers):
    return RISK.get(answers.get("risk"), RISK["balanced"])[0]


def question_for(state):
    step = state["step"]
    if step == "review":
        return review_prompt(state)
    text = QUESTIONS[step]
    if step == "loss":
        pct = suggested_loss(state["answers"])
        capital = Decimal(state["answers"]["capital"])
        text = text.format(pct=f"{pct:g}", amount=money(capital * pct / 100))
    return text


def next_step(state):
    if state.pop("return_to_review", False):
        return "review"
    for step in STEPS:
        if step not in state["answers"]:
            return step
    return "review"


def topic_answer(text, step):
    lowered = text.lower()
    for topic, pattern in TOPIC_WORDS:
        if re.search(pattern, lowered):
            return FACTS[topic]
    return FACTS[STEP_TOPIC.get(step, "simulation")] if step in STEP_TOPIC else (
        "I can explain the simulation, prediction markets, Bitcoin, the strategy, fees, the loss limit, "
        "risk levels, practice versus live, luck versus skill, and benefits. Which would you like?")


def new_state(ai_mode="auto", profile=None):
    state = {"step": "markets", "answers": {}, "read_by": {}, "transcript": [], "ai": ai_mode,
             "model": None, "agent": None, "started": now()}
    if profile and profile.get("answered"):
        state["answers"]["benefits"] = {k: bool(profile.get(k)) for k in ("ssi", "ssdi", "medicaid", "able")}
        state["read_by"]["benefits"] = "household settings"
    return state


def opening(state, ai_model):
    lines = ["Hello. I will help you set up one practice trading agent that uses pretend money. "
             "I will ask six short questions or fewer, explain anything you ask about, and before anything "
             "starts I will read back exactly what the agent will do and how it can lose. Nothing here uses "
             "real money.",
             "You can say explain at any time, go back to change your last answer, or start over."]
    if ai_model:
        lines.append(f"A local AI model, {ai_model}, is running on this Mac and may help answer questions. "
                     "It can be wrong. The lab's own rules check everything it reads, and they write the final summary.")
    else:
        lines.append("I am using the lab's built-in rules. No AI model is involved.")
    if state["read_by"].get("benefits"):
        lines.append("I have your benefits answers from the Household settings, so I will not ask again.")
    lines.append(question_for(state))
    return "\n\n".join(lines)


def respond(state, text, ai=None):
    """Advance the conversation by one message. Returns the planner's reply."""
    text = " ".join(str(text).split())[:1000]
    if not text:
        return question_for(state)
    state["transcript"].append({"who": "you", "text": text, "at": now()})
    reply = _respond(state, text, ai)
    state["transcript"].append({"who": "planner", "text": reply, "at": now()})
    return reply


def _respond(state, text, ai):
    lowered = text.lower()
    step = state["step"]
    if state.get("agent"):
        return "This plan has already started its agent. Choose Talk with the Planner again to set up another."
    if re.search(r"\b(start over|restart|begin again|reset)\b", lowered):
        kept = {"benefits": state["answers"]["benefits"]} if state["read_by"].get("benefits") == "household settings" else {}
        state["answers"], state["read_by"] = kept, {k: "household settings" for k in kept}
        state["step"] = next_step(state)
        return "Starting over. " + question_for(state)
    if re.fullmatch(r"(go )?back|undo|change (my|that|the) last answer", lowered):
        order = [s for s in STEPS if s in state["answers"]]
        if not order:
            return "There is nothing to go back to yet. " + question_for(state)
        last = order[-1] if step == "review" or step not in order else order[max(0, order.index(step) - 1)]
        state["answers"].pop(last, None)
        state["read_by"].pop(last, None)
        state["step"] = last
        return "Okay, let's redo that. " + question_for(state)
    changing = re.search(r"\bchange (the )?(market|risk|money|amount|capital|starting|loss|limit|source|practice|live|benefit)", lowered)
    if changing and state["answers"]:
        word = changing.group(2)
        target = {"market": "markets", "risk": "risk", "money": "capital", "amount": "capital", "capital": "capital",
                  "starting": "capital", "loss": "loss", "limit": "loss", "source": "source", "practice": "source",
                  "live": "source", "benefit": "benefits"}[word]
        state["answers"].pop(target, None)
        if target == "capital":
            state["answers"].pop("loss", None)
        state["return_to_review"] = step == "review" and target != "capital"
        state["step"] = target
        return question_for(state)

    if step == "review":
        if CONFIRM.search(text):
            return "CONFIRMED"
        if HELP_WORDS.search(text) or "?" in text:
            return _explain(state, text, ai) + "\n\n" + review_prompt(state)
        return ("Nothing has started. To start this agent, say I understand, or choose Start Agent. To change "
                "something, say for example change the loss limit. " + review_prompt(state, short=True))

    asked = HELP_WORDS.search(text)
    value = None if asked else _read(state, step, text)
    if value is None and not asked and "?" not in text:
        value = _read_with_ai(state, step, text, ai)
        if value is not None:
            state["answers"][step] = value
            state["step"] = next_step(state)
            return (f"The local AI understood that as {describe(step, value)}. If that is wrong, say go back.\n\n"
                    + question_for(state))
        return ("Sorry, I did not catch that. " + question_for(state))
    if value is None:
        return _explain(state, text, ai) + "\n\n" + question_for(state)
    state["answers"][step] = value
    state["read_by"][step] = "rules"
    state["step"] = next_step(state)
    return f"Got it: {describe(step, value)}.\n\n" + question_for(state)


def _read(state, step, text):
    a = state["answers"]
    if step == "markets":
        return read_markets(text)
    if step == "risk":
        return read_risk(text)
    if step == "capital":
        amount = read_capital(text)
        return None if amount is None else str(amount)
    if step == "loss":
        pct = read_loss(text, Decimal(a["capital"]), suggested_loss(a))
        return None if pct is None else str(pct)
    if step == "source":
        return read_source(text)
    if step == "benefits":
        return read_benefits(text)
    return None


def _read_with_ai(state, step, text, ai):
    if ai is None or state["ai"] == "off":
        return None
    value = ai_read(ai, step, text)
    if value is not None:
        state["read_by"][step] = f"local AI ({ai.model})"
    return value


def _explain(state, text, ai):
    if ai is not None and state["ai"] != "off":
        answer = ai_answer(ai, text, state)
        if answer:
            return answer + f" (That answer came from the local AI, {ai.model}, and can be wrong.)"
    return topic_answer(text, state["step"])


def describe(step, value):
    if step == "markets":
        return {"both": "both markets", "prediction": "prediction markets", "bitcoin": "Bitcoin"}[value]
    if step == "risk":
        return value
    if step == "capital":
        return f"{money(value)} of pretend money"
    if step == "loss":
        return f"stop after losing {Decimal(value):g} percent"
    if step == "source":
        return "practice data" if value == "fixture" else "live public prices"
    if step == "benefits":
        names = [n.upper() if n in ("ssi", "ssdi") else n.upper() if n == "able" else n.capitalize()
                 for n, on in value.items() if on]
        return ("you receive " + " and ".join(names)) if names else "no benefits to consider"
    return str(value)


# --- Plan and consent ---------------------------------------------------------------

def plan_of(state):
    a = state["answers"]
    if any(step not in a for step in STEPS):
        return None
    cohort, does = MARKETS[a["markets"]]
    loss_pct, exposure = Decimal(a["loss"]), RISK[a["risk"]][1]
    capital = Decimal(a["capital"])
    return {"name": f"Planner: fair value, {describe('markets', a['markets'])}, {a['risk']}",
            "cohort": cohort, "does": does, "strategy": "fairvalue", "capital": str(capital),
            "max_loss_pct": str(loss_pct), "exposure_pct": str(exposure), "source": a["source"],
            "risk": a["risk"], "benefits": a["benefits"], "read_by": dict(state["read_by"])}


def consent_text(plan):
    capital, loss, exposure = Decimal(plan["capital"]), Decimal(plan["max_loss_pct"]), Decimal(plan["exposure_pct"])
    floor = capital * (1 - loss / 100)
    lines = [
        "Here is exactly what will happen. Please listen to all of it.",
        "This is a simulation. It uses pretend money. No account is connected and no order is sent anywhere.",
        f"The agent, {plan['name']}, {plan['does']}, using information from both Bitcoin and prediction "
        "markets. It estimates the chance a prediction contract pays out from how much Bitcoin's price has been "
        "swinging, and trades only when a price is off by more than the fees plus a safety margin. This is an "
        "idea being tested. It is not known to make money, and most trading ideas lose money after costs.",
        f"It starts with {money(capital)} of pretend money. At most {exposure:g} percent, "
        f"{money(capital * exposure / 100)}, is put to work at once.",
        f"Loss limit: if its money falls to {money(floor)}, a loss of {money(capital - floor)} or {loss:g} percent, "
        "it pauses itself and keeps what it holds for you to review. A sudden price move can take it a little "
        "past the limit before the next check. One prediction contract can lose its whole cost.",
        "It pays costs like a real trader: Kalshi's fee, Coinbase's 0.6 percent, and the gap between buying "
        "and selling prices.",
    ]
    if plan["source"] == "live":
        lines.append("It uses live public prices, so it only acts when a new price is recorded: press Command-R, "
                     "or turn on the background recorder with Command-B. Results take days to mean anything.")
    else:
        lines.append("It uses made-up practice data. Results show how it behaves, not how it would do in real markets.")
    b = plan["benefits"]
    if b.get("ssi"):
        lines.append("Because you receive SSI: pretend money never affects SSI. If you ever trade real money, that "
                     "money and any gains count toward SSI's 2,000 dollar limit on the first of each month.")
    elif b.get("ssdi"):
        lines.append("Because you receive SSDI: pretend money never affects SSDI. Savings do not affect SSDI, but "
                     "check with a benefits counselor before treating trading as work.")
    if b.get("medicaid") and not b.get("ssi"):
        lines.append("Medicaid limits vary by state. Pretend money never counts.")
    ai_read_steps = [step for step, who in plan["read_by"].items() if who.startswith("local AI")]
    if ai_read_steps:
        lines.append("The local AI helped read your answer about " + " and ".join(ai_read_steps) +
                     ". Please check those values above.")
    lines.append("You can pause it at any time with Command-K, or stop everything with Command-period. "
                 "To judge it fairly, compare it with a coin-flip control using Start Comparison.")
    return "\n".join(lines)


def review_prompt(state, short=False):
    plan = plan_of(state)
    if short:
        return "Say I understand to start it."
    return consent_text(plan) + "\n\nTo start this agent, say I understand, or choose Start Agent."


def consent_record(state, plan, text):
    return {"plan": plan, "consent_text": text,
            "consent_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "confirmed_at": now(), "ai_model": state.get("model"),
            "conversation": [{"who": t["who"], "text": t["text"]} for t in state["transcript"]
                             if t["who"] == "planner" or t["text"]]}


# --- Storage (isolated from personal household.sqlite3 and never in experiment exports) ---

DEFAULT_PLANNER_PATH = Path.home() / "Library/Application Support/Accessible Finances/Experiments/planner.sqlite3"


class PlannerStore:
    """Standalone SQLite store for planner sessions, isolated from household.sqlite3."""

    def __init__(self, path=DEFAULT_PLANNER_PATH):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db = sqlite3.connect(str(path), isolation_level=None, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS planner ("
            "id INTEGER PRIMARY KEY, created TEXT NOT NULL, updated TEXT NOT NULL, state TEXT NOT NULL)"
        )

    def close(self):
        self.db.close()


def _ensure_table(store):
    store.db.execute(
        "CREATE TABLE IF NOT EXISTS planner ("
        "id INTEGER PRIMARY KEY, created TEXT NOT NULL, updated TEXT NOT NULL, state TEXT NOT NULL)"
    )


def save(store, state, session_id=None):
    _ensure_table(store)
    stored = json.dumps(state, ensure_ascii=False)
    with store.db:
        if session_id is None:
            return store.db.execute("INSERT INTO planner(created, updated, state) VALUES(?,?,?)",
                                    (now(), now(), stored)).lastrowid
        store.db.execute("UPDATE planner SET updated=?, state=? WHERE id=?", (now(), stored, session_id))
    return session_id


def load(store, session_id):
    _ensure_table(store)
    row = store.db.execute("SELECT state FROM planner WHERE id=?", (session_id,)).fetchone()
    if row is None:
        raise ValueError("That planner conversation was not found. Start a new one.")
    return json.loads(row["state"])


def start(store, ai_mode="auto", ai=None, profile=None):
    if profile is None and hasattr(store, "profile"):
        profile = store.profile()
    state = new_state(ai_mode, profile)
    model = None
    if ai_mode != "off" and ai is not None:
        model = ai.choose()
    state["model"] = model
    reply = opening(state, model)
    state["transcript"].append({"who": "planner", "text": reply, "at": now()})
    session_id = save(store, state)
    return {"id": session_id, "reply": reply, "step": state["step"], "ready": False, "model": model}


def say(store, session_id, text, ai=None, lab=None):
    state = load(store, session_id)
    if ai is not None and state.get("model"):
        ai.model = state["model"]
    else:
        ai = None
    reply = respond(state, text, ai)
    result = {"id": session_id, "step": state["step"], "ready": state["step"] == "review"}
    if reply == "CONFIRMED":
        state["transcript"][-1]["text"] = "Confirmed. Starting the agent."
        save(store, state, session_id)
        if lab is None:
            return {**result, "reply": "Choose Start Agent to begin.", "confirmed": True}
        return {**result, **accept(store, lab, session_id, text), "confirmed": True}
    if state["step"] == "review" and "benefits" in state["answers"] and hasattr(store, "set_profile"):
        store.set_profile(**state["answers"]["benefits"])
    save(store, state, session_id)
    return {**result, "reply": reply}


def accept(store, lab, session_id, confirmation):
    if not CONFIRM.search(confirmation or ""):
        raise ValueError("To start the agent, confirm with the words I understand.")
    state = load(store, session_id)
    if state.get("agent"):
        raise ValueError("This plan already started its agent.")
    plan = plan_of(state)
    if plan is None:
        raise ValueError("The plan is not finished yet. Answer the remaining questions first.")
    text = consent_text(plan)
    agent = lab.create(plan["name"], plan["cohort"], plan["capital"], strategy="fairvalue", source=plan["source"],
                       exposure_pct=plan["exposure_pct"], max_loss_pct=plan["max_loss_pct"])
    record = consent_record(state, plan, text)
    with lab._transaction():
        lab._record(agent, now(), "consent", "Informed consent recorded before start.", record)
    lab.set_status(agent, "running")
    state["agent"] = agent
    state["transcript"].append({"who": "planner", "text": f"Started agent {agent}.", "at": now()})
    save(store, state, session_id)
    where = ("Switch to Live Public Prices, Command-8, to see it." if plan["source"] == "live"
             else "Switch to Practice Data, Command-7, and press Shift-Command-R to run the practice series.")
    return {"reply": f"Started agent {agent}, {plan['name']}, with your consent recorded. {where}",
            "agent": agent, "source": plan["source"], "message": f"Started agent {agent} with recorded consent."}
