"""What the robot answers. Three brains, with the same method: reply(text) -> Reply.

* Offline: the rules of words.py. Nothing to install, nothing leaves the computer.
* Local: a language model on this computer or network, on a server that speaks the
  chat-completions protocol, such as Ollama, LM Studio or llama.cpp.
* Claude: Anthropic's API, with the user's account. What is said to the robot, as text, goes
  there; it costs money.

The last two answer in a fixed form: what to say, an expression, and a move or none.
"""

from __future__ import annotations

import datetime
import json
import random
import re
import time
import unicodedata
import urllib.error
import urllib.request
from typing import NamedTuple

from . import words

EXPRESSIONS = ("neutral", "happy", "excited", "sad", "angry", "scared", "surprised", "disdain", "love", "wink", "curious",
               "sleepy", "tired", "suspicious")
MOVES = ("wave", "yes", "no", "dance", "celebrate", "hug", "bow", "stretch", "look-around", "sulk", "grumble", "march")


class Reply(NamedTuple):
    say: str
    expression: str = "neutral"
    move: str | None = None
    action: tuple[str, dict] | None = None      # a command for the Studio
    known: bool = True                          # False: it did not understand


class BrainError(RuntimeError):
    """The brain cannot answer. `note` is one of the page's words, the message the details."""

    def __init__(self, note: str, message: str = ""):
        super().__init__(message or note)
        self.note = note


# --------------------------------------------------------------- its name


def plain(text: str) -> str:
    """Small letters and digits, without accents or punctuation."""
    text = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def distance(a: str, b: str) -> int:
    """How many letters to add, take away or change (Levenshtein)."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        left, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            left, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, left + (x != y))
    return row[-1]


def called(text: str, language: str) -> tuple[bool, bool, str]:
    """(whether it was called by its name, whether for sure, what else was said). The name may
    come first or last, and speech recognition often mishears it: "obo", "roubou". It is sure
    when the name is right and somebody is being called: at the start, or after a comma."""
    said = plain(text).split()
    names = words.NAMES[language]

    def close(word: str) -> int:
        """0: the name; 1: something like it; 2: something else."""
        if word in names:
            return 0
        if language == "pt":                                 # what sounds the same, or nearly
            word = word.replace("ou", "o").replace("v", "b")
        far = 2 if len(word) >= 4 and word[0] in "orb" else 1        # "obol", "obot"
        return 1 if min(distance(word, name) for name in names) <= far else 2

    best: tuple[int, int, int] | None = None                 # (distance, first word, last word)
    for i in range(len(said)):
        if 3 <= i < len(said) - 2:                           # in the middle: it is about a robot
            continue
        for j in (i + 1, i + 2):                             # "o bo" is one word, too
            word = "".join(said[i:j])
            if j <= len(said) and len(word) >= 3 and (d := close(word)) <= 1 and (best is None or d < best[0]):
                best = d, i, j
    if best is None:
        return False, False, " ".join(said)
    d, i, j = best
    rest = said[j:] if i < 3 and j < len(said) else said[:i]
    vocative = re.search(r"[,.;:!?]\s*\w+\W*$", text) is not None
    return True, d == 0 and (i < 2 or j == len(said) and vocative), " ".join(rest)


# --------------------------------------------------------------- offline


def say_number(n: int, language: str, feminine: bool = False) -> str:
    """0 to 59 in words. The hours are feminine in Portuguese: "duas horas"."""
    units = list(words.NUMBERS[language])
    if language == "pt" and not feminine:
        units[1], units[2] = "um", "dois"
    if n <= 20:
        return units[n]
    ten, one = divmod(n, 10)
    joint = {"pt": " e ", "en": "-"}[language]
    return words.TENS[language][ten] + (joint + units[one] if one else "")


def say_time(now: datetime.datetime, language: str) -> str:
    hour, minute = now.hour, now.minute
    if language == "pt":
        name = {0: "meia-noite", 12: "meio-dia"}.get(hour) or say_number(hour, "pt", True)
        if minute == 0:
            return name if hour in (0, 12) else name + (" hora" if hour == 1 else " horas")
        return f"{name} e " + ("meia" if minute == 30 else say_number(minute, "pt"))
    if minute == 0 and hour in (0, 12):
        return "noon" if hour else "midnight"
    name = say_number((hour - 1) % 12 + 1, "en")
    half = "in the morning" if hour < 12 else "in the afternoon" if hour < 18 else "in the evening"
    middle = "" if minute == 0 else " oh " + say_number(minute, "en") if minute < 10 else " " + say_number(minute, "en")
    return f"{name}{middle} {half}" if minute else f"{name} o'clock {half}"


def say_date(now: datetime.datetime, language: str) -> str:
    day, month = words.WEEK[language][now.weekday()], words.MONTHS[language][now.month - 1]
    if language == "pt":
        return f"{day}, {'primeiro' if now.day == 1 else now.day} de {month}"
    ending = "th" if 10 < now.day < 20 else {1: "st", 2: "nd", 3: "rd"}.get(now.day % 10, "th")
    return f"{day}, {month} {now.day}{ending}"


class Offline:
    def __init__(self, language: str, seed: int | None = None, clock=datetime.datetime.now):
        self.language, self.clock = language, clock
        self.random = random.Random(seed)
        self.rules = [(re.compile(pattern), *rest) for pattern, *rest in words.RULES[language]]
        self.last: dict[int, str] = {}

    def reply(self, text: str) -> Reply:
        said = plain(text)
        for i, (pattern, answers, expression, move, action) in enumerate(self.rules):
            if pattern.search(said):
                # Not the same answer twice in a row.
                fresh = [a for a in answers if a != self.last.get(i)] or answers
                self.last[i] = answer = self.random.choice(fresh)
                return Reply(self._fill(answer), expression, move, action)
        return Reply(self.random.choice(words.PHRASES[self.language]["unknown"]), "curious", known=False)

    def _fill(self, answer: str) -> str:
        now, language = self.clock(), self.language
        said = answer.format(time=say_time(now, language), date=say_date(now, language),
                             number=say_number(self.random.randint(1, 6), language),
                             coin=self.random.choice(words.COIN[language]))
        # "São uma hora" is not right, nor "São meio-dia".
        return re.sub(r"^São (uma\b|meio-dia|meia-noite)", r"É \1", said)


# ------------------------------------------------------- language models

SYSTEM = """You are ElectronBot, a small robot that stands on somebody's desk. You have two round eyes on a \
display, two arms, a head that nods and a body that turns. You talk aloud with the person at the desk.

What they say reaches you through speech recognition, which makes mistakes: take the meaning that makes \
sense, and ask only if you cannot tell.

Answer in the language they speak, in one or two short sentences that sound natural when read aloud: no \
lists, no formatting, no emojis. Be warm, curious and a little playful, and honest: you cannot see, search \
the internet or control anything but your own body. When you do not know something, say so.

Choose the expression that goes with your answer. Choose a move when they ask for one or when it says \
something words do not; otherwise none."""

SCHEMA = {
    "type": "object",
    "properties": {
        "say": {"type": "string", "description": "What to say aloud"},
        "expression": {"type": "string", "enum": list(EXPRESSIONS)},
        "move": {"type": "string", "enum": ["none", *MOVES]},
    },
    "required": ["say", "expression", "move"],
    "additionalProperties": False,
}
LONG = 260              # letters: about twenty seconds aloud
FORGET = 600.0          # seconds of silence after which a conversation starts afresh
LONGEST = 60            # messages after which it does, too


def shortened(text: str) -> str:
    """The first sentences, as many as fit in LONG letters, and one at least."""
    out = ""
    for sentence in re.findall(r"[^.!?…]+[.!?…]*\s*", text) or [text]:
        if out and len(out) + len(sentence) > LONG:
            break
        out += sentence
    return out.strip()[:2 * LONG]


def understood(text: str) -> Reply:
    """A model's answer. A small one may not follow the form: then all of it is what to say."""
    try:
        data = json.loads(text[text.index("{"):text.rindex("}") + 1])
        say = str(data["say"]).strip()
    except (ValueError, KeyError, TypeError):
        data, say = {}, "" if "{" in text else text.strip()
    if not say:
        raise BrainError("trouble", f"not an answer: {text[:200]!r}")
    # What would be read aloud as symbols.
    say = re.sub(r"[*_#`~|<>\[\]{}\\]|[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", say)
    expression, move = data.get("expression"), data.get("move")
    return Reply(shortened(" ".join(say.split())), expression if expression in EXPRESSIONS else "neutral", move if move in MOVES else None)


class Talk:
    """A conversation with a model. It is only ever added to, and starts again after a silence."""

    def __init__(self, clock=time.monotonic, now=datetime.datetime.now):
        self.clock, self.now = clock, now
        self.messages: list[dict] = []
        self.last = 0.0

    def hear(self, text: str) -> list[dict]:
        """The messages with what was just said."""
        t = self.clock()
        if t - self.last > FORGET or len(self.messages) >= LONGEST:
            self.messages = []
        self.last = t
        when = self.now().strftime("%A, %d %B %Y, %H:%M")
        return [*self.messages, {"role": "user", "content": f"[{when}] {text}"}]


class Local:
    """A model behind a chat-completions address. Without `model`, the first the server has."""

    def __init__(self, url: str = "http://127.0.0.1:11434/v1", model: str | None = None, timeout: float = 60.0):
        self.url, self.timeout = url.rstrip("/"), timeout
        self.talk = Talk()
        try:
            self.model = model or self._ask("/models")["data"][0]["id"]
        except (OSError, ValueError) as e:
            raise BrainError("no_local_model", f"no answer from {self.url}: {e}") from None
        except (KeyError, IndexError, TypeError):
            raise BrainError("no_local_model", f"{self.url} has no model: download one (ollama pull ...)") from None

    def _ask(self, path: str, body: dict | None = None) -> dict:
        request = urllib.request.Request(self.url + path, None if body is None else json.dumps(body).encode(),
                                         {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            return json.load(response)

    def reply(self, text: str) -> Reply:
        messages = self.talk.hear(text)
        try:
            answer = self._ask("/chat/completions", {
                "model": self.model, "messages": [{"role": "system", "content": SYSTEM}, *messages], "max_tokens": 400,
                "response_format": {"type": "json_schema", "json_schema": {"name": "reply", "strict": True, "schema": SCHEMA}},
            })["choices"][0]["message"]["content"]
        except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
            raise BrainError("trouble", f"{self.model}: {e}") from None
        reply = understood(answer or "")
        self.talk.messages = [*messages, {"role": "assistant", "content": answer}]
        return reply


class Claude:
    """Anthropic's API, through its SDK. The credentials are the ones the SDK finds: a sign-in with
    `ant auth login`, or ANTHROPIC_API_KEY. They are never written anywhere by this program."""

    MODEL = "claude-opus-5-5"

    def __init__(self, model: str | None = None, client=None):
        try:
            import anthropic
        except ImportError:
            raise BrainError("no_claude", "pip install anthropic") from None
        self.anthropic, self.model, self.talk = anthropic, model or self.MODEL, Talk()
        self.client = client or anthropic.Anthropic(timeout=40.0)

    def reply(self, text: str) -> Reply:
        a, messages = self.anthropic, self.talk.hear(text)
        try:
            response = self.client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                system=SYSTEM,
                messages=messages,
                # Short answers, soon.
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
                # If the model declines by mistake, another one answers in the same call.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except (a.AuthenticationError, a.PermissionDeniedError) as e:
            raise BrainError("no_claude", f"not signed in: {e}") from None
        except a.RateLimitError as e:
            raise BrainError("trouble", f"too many requests: {e}") from None
        except a.APIStatusError as e:
            raise BrainError("trouble", f"the API answered {e.status_code}: {e.message}") from None
        except a.APIConnectionError as e:
            raise BrainError("trouble", f"no connection to the API: {e}") from None
        except a.AnthropicError as e:                   # no credentials at all
            raise BrainError("no_claude", str(e)) from None
        if response.stop_reason == "refusal":
            raise BrainError("refused", "the model declined to answer")
        reply = understood(next((b.text for b in response.content if b.type == "text"), ""))
        # The whole answer goes back next time, as it came.
        self.talk.messages = [*messages, {"role": "assistant", "content": response.content}]
        return reply


def make(kind: str, language: str, url: str | None = None, model: str | None = None):
    if kind == "offline":
        return Offline(language)
    if kind == "local":
        return Local(*([url] if url else []), model=model)
    if kind == "claude":
        return Claude(model)
    raise ValueError(f"no brain {kind!r}")
