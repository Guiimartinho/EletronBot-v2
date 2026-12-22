"""The voice assistant: its name, its brains (the language models' in front of made-up servers),
how it cuts sentences, and a whole conversation with a synthetic voice in place of a person."""
import datetime
import hashlib
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import numpy as np
import pytest

import ebvoice.__main__ as program
from ebvoice import brain, ears, words
from ebvoice import models as speech
from ebvoice.brain import BrainError, Local, Offline, Reply, called, distance, say_date, say_time
from ebvoice.voice import NoSound, loudness

NOON = datetime.datetime(2026, 12, 22, 14, 30)


# --------------------------------------------------------------- its name


@pytest.mark.parametrize("text, language, expected", [
    ("Robô, acena para mim.", "pt", (True, True, "acena para mim")),
    ("Ei robô, que horas são?", "pt", (True, True, "que horas sao")),
    ("Conta uma piada, robô.", "pt", (True, True, "conta uma piada")),
    ("obo, acena para mim", "pt", (True, False, "acena para mim")),         # misheard
    ("o bo, levanta os braços", "pt", (True, False, "levanta os bracos")),
    ("roubo, vai dormir", "pt", (True, False, "vai dormir")),
    ("e roubou, levanta os braços", "pt", (True, False, "levanta os bracos")),
    ("ou bol, faz uma reverência", "pt", (True, False, "faz uma reverencia")),
    ("Novo filme no cinema, vamos?", "pt", (True, False, "filme no cinema vamos")),
    ("Todo mundo dança", "pt", (False, False, "todo mundo danca")),
    ("Ontem eu vi um robô", "pt", (True, False, "ontem eu vi um")),         # about one, not to one
    ("Robô!", "pt", (True, True, "")),
    ("Olha para a esquerda.", "pt", (False, False, "olha para a esquerda")),
    ("Eu comprei um robô novo ontem na loja da esquina", "pt", (False, False, "eu comprei um robo novo ontem na loja da esquina")),
    ("Hey robot, dance!", "en", (True, True, "dance")),
    ("What time is it, robot?", "en", (True, True, "what time is it")),
    ("", "pt", (False, False, "")),
])
def test_its_name(text, language, expected):
    assert called(text, language) == expected


def test_distance():
    assert [distance(a, b) for a, b in (("robo", "robo"), ("obo", "robo"), ("roubo", "robo"), ("bolo", "robo"), ("", "abc"))] == [0, 1, 1, 2, 3]


# ---------------------------------------------------------------- offline


@pytest.mark.parametrize("language, text, expression, move, action", [
    ("pt", "acena pra mim", "happy", "wave", None),
    ("pt", "a cena para mim", "happy", "wave", None),                       # as it is often heard
    ("pt", "Dança pra gente!", "excited", "dance", None),
    ("pt", "estou um pouco triste hoje", "love", "hug", None),
    ("pt", "fica bravo", "angry", "grumble", None),
    ("pt", "levanta os braços", "surprised", None, "joints"),
    ("pt", "olha para a esquerda", "curious", None, "joints"),
    ("pt", "vai para a direita", "curious", None, "joints"),
    ("pt", "para", "neutral", None, "stop"),
    ("pt", "para de dançar", "neutral", None, "stop"),
    ("pt", "boa noite", "asleep", "sleep", None),
    ("en", "wave at me", "happy", "wave", None),
    ("en", "I am so tired", "love", "hug", None),
    ("en", "raise your arms", "surprised", None, "joints"),
    ("en", "stop", "neutral", None, "stop"),
])
def test_commands(language, text, expression, move, action):
    reply = Offline(language, seed=1).reply(text)
    assert (reply.expression, reply.move, reply.action and reply.action[0]) == (expression, move, action)
    assert reply.known and reply.say


def test_the_rules_ask_for_things_that_exist():
    from ebstudio import joints
    from ebstudio.faces import LOOKS
    from ebstudio.moves import Library
    moves = {m.name for m, _ in Library().all()}
    assert len(words.RULES["pt"]) > 30 and len(words.RULES["en"]) > 30
    for rules in words.RULES.values():
        for pattern, answers, expression, move, action in rules:
            assert expression in LOOKS and (move is None or move in moves) and all(answers), pattern
            if action is not None and action[0] == "joints":
                assert all(joints.LIMITS[j][0] <= a <= joints.LIMITS[j][1] for j, a in action[1].items())
    assert set(brain.EXPRESSIONS) <= set(LOOKS) and set(brain.MOVES) <= moves


def test_the_time_and_the_date():
    def at(h, m, language="pt"):
        return say_time(datetime.datetime(2026, 1, 1, h, m), language)

    assert [at(14, 30), at(1, 0), at(12, 0), at(0, 5), at(21, 20), at(2, 2)] == [
        "quatorze e meia", "uma hora", "meio-dia", "meia-noite e cinco", "vinte e uma e vinte", "duas e dois"]
    assert [at(14, 30, "en"), at(0, 0, "en"), at(9, 5, "en"), at(12, 0, "en"), at(23, 59, "en")] == [
        "two thirty in the afternoon", "midnight", "nine oh five in the morning", "noon", "eleven fifty-nine in the evening"]
    assert say_date(NOON, "pt") == "terça-feira, 22 de dezembro" and say_date(NOON, "en") == "Tuesday, December 22nd"
    assert say_date(datetime.datetime(2026, 2, 1), "pt") == "domingo, primeiro de fevereiro"
    asked = Offline("pt", clock=lambda: datetime.datetime(2026, 1, 1, 13, 1))
    assert asked.reply("que horas são").say == "São treze e um."
    asked.clock = lambda: datetime.datetime(2026, 1, 1, 1, 15)
    assert asked.reply("que horas são").say == "É uma e quinze."


def test_it_does_not_repeat_itself():
    robot = Offline("pt", seed=3)
    jokes = [robot.reply("conta uma piada").say for _ in range(20)]
    assert all(a != b for a, b in zip(jokes, jokes[1:])) and len(set(jokes)) == 5
    assert {robot.reply("joga um dado").say for _ in range(80)} == {f"Tirei {n}." for n in ("um", "dois", "três", "quatro", "cinco", "seis")}
    assert not robot.reply("xyz abc").known


# --------------------------------------------------------- language models


def test_what_a_model_answers():
    good = brain.understood('{"say": "Oi!", "expression": "happy", "move": "wave"}')
    assert good == Reply("Oi!", "happy", "wave")
    assert brain.understood('Sure: {"say": "Oi", "expression": "bored", "move": "none"} ok') == Reply("Oi", "neutral")
    assert brain.understood("Just words, no form.") == Reply("Just words, no form.")
    assert brain.understood('{"say": "**Oi** 😀 `x`", "expression": "wink", "move": null}').say == "Oi x"
    long = "Uma frase. " * 60
    assert len(brain.shortened(long)) <= brain.LONG and brain.shortened(long).endswith("frase.")
    assert brain.shortened("Sem ponto") == "Sem ponto" and brain.shortened("São 3,5 metros! Certo?") == "São 3,5 metros! Certo?"
    for bad in ("", '{"say": ""}', '{"expression": "happy"}', '{"say'):
        with pytest.raises(BrainError):
            brain.understood(bad)


def test_a_conversation_is_added_to_and_forgotten():
    now = [100.0]
    talk = brain.Talk(clock=lambda: now[0], now=lambda: NOON)
    first = talk.hear("oi")
    assert first == [{"role": "user", "content": "[Tuesday, 22 December 2026, 14:30] oi"}]
    talk.messages = [*first, {"role": "assistant", "content": "x"}]
    assert len(talk.hear("e aí")) == 3
    now[0] += brain.FORGET + 1
    assert len(talk.hear("oi de novo")) == 1


@pytest.fixture
def chat():
    """A made-up chat-completions server: (address, what it was asked, what it will answer)."""
    asked, answers = [], []

    class Server(BaseHTTPRequestHandler):
        def _send(self, status, data):
            body = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self._send(200, {"data": [{"id": "small-one"}]} if self.path == "/v1/models" else {"data": []})

        def do_POST(self):
            asked.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            answer = answers.pop(0)
            if isinstance(answer, int):
                self._send(answer, {})
            else:
                self._send(200, {"choices": [{"message": {"content": answer}}]})

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1", asked, answers
    server.shutdown()


def test_a_local_model(chat):
    url, asked, answers = chat
    local = Local(url)
    assert local.model == "small-one"
    answers += ['{"say": "Oi!", "expression": "happy", "move": "wave"}', '{"say": "Tudo.", "expression": "neutral", "move": "none"}', 500]
    assert local.reply("oi") == Reply("Oi!", "happy", "wave")
    assert local.reply("tudo bem?").say == "Tudo."
    assert [m["role"] for m in asked[1]["messages"]] == ["system", "user", "assistant", "user"]
    form = asked[0]["response_format"]["json_schema"]["schema"]
    assert form["properties"]["move"]["enum"][0] == "none" and "ElectronBot" in asked[0]["messages"][0]["content"]
    with pytest.raises(BrainError) as e:
        local.reply("e agora?")
    assert e.value.note == "trouble" and len(local.talk.messages) == 4      # what failed is not remembered
    with pytest.raises(BrainError) as e:
        Local(url.replace("/v1", "/empty"))
    assert e.value.note == "no_local_model"
    with pytest.raises(BrainError, match="no answer"):
        Local("http://127.0.0.1:9/v1")


def test_claude():
    """Through Anthropic's SDK, up to the request: nothing is sent."""
    anthropic = pytest.importorskip("anthropic")
    import httpx2
    asked, answers = [], []

    def answer(request):
        asked.append((request, json.loads(request.content)))
        status, body = answers.pop(0)
        return httpx2.Response(status, json=body)

    def message(text=None, stop="end_turn"):
        content = [{"type": "thinking", "thinking": "", "signature": "s"}] + ([{"type": "text", "text": text}] if text else [])
        return 200, {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "content": content,
                     "stop_reason": stop, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}

    client = anthropic.Anthropic(api_key="made-up", max_retries=0, http_client=httpx2.Client(transport=httpx2.MockTransport(answer)))
    claude = brain.Claude(client=client)
    answers += [message('{"say": "Oi!", "expression": "happy", "move": "wave"}'), message('{"say": "Sim.", "expression": "neutral", "move": "none"}'),
                message(stop="refusal"), (401, {"type": "error", "error": {"type": "authentication_error", "message": "no"}}),
                (429, {"type": "error", "error": {"type": "rate_limit_error", "message": "slow"}}),
                (500, {"type": "error", "error": {"type": "api_error", "message": "oops"}})]
    assert claude.reply("oi") == Reply("Oi!", "happy", "wave")
    request, body = asked[0]
    assert request.url.path == "/v1/messages" and "server-side-fallback-2026-07-01" in request.headers["anthropic-beta"]
    assert body["model"] == "claude-opus-5-5" and body["fallbacks"] == "default" and body["output_config"]["effort"] == "low"
    assert body["output_config"]["format"]["schema"]["additionalProperties"] is False and "thinking" not in body
    assert claude.reply("de novo?").say == "Sim."
    history = asked[1][1]["messages"]
    assert [m["role"] for m in history] == ["user", "assistant", "user"] and history[0] == body["messages"][0]
    assert [b["type"] for b in history[1]["content"]] == ["thinking", "text"]       # its answer, as it came
    for note in ("refused", "no_claude", "trouble", "trouble"):
        with pytest.raises(BrainError) as e:
            claude.reply("hm")
        assert e.value.note == note
    assert len(claude.talk.messages) == 4


def test_which_brain(monkeypatch):
    assert isinstance(brain.make("offline", "pt"), Offline)
    monkeypatch.setitem(sys.modules, "anthropic", None)                     # not installed
    with pytest.raises(BrainError) as e:
        brain.make("claude", "pt")
    assert e.value.note == "no_claude"
    with pytest.raises(ValueError):
        brain.make("magic", "pt")


# -------------------------------------------------------------- listening


def hum(seconds, volume=0.2, rate=ears.RATE):
    t = np.arange(int(seconds * rate)) / rate
    return (volume * np.sin(2 * np.pi * 180 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 4 * t))).astype(np.float32)


def room(*parts, noise=0.002, seed=0):
    sound = np.concatenate([np.zeros(int(p * ears.RATE), np.float32) if isinstance(p, (int, float)) else p for p in parts])
    return sound + np.random.default_rng(seed).normal(0, noise, len(sound)).astype(np.float32)


def cut(sound):
    segmenter, out = ears.Segmenter(), []
    for i in range(0, len(sound) - ears.BLOCK, ears.BLOCK):
        sentence = segmenter.feed(sound[i:i + ears.BLOCK])
        if sentence is not None:
            out.append((i / ears.RATE, len(sentence) / ears.RATE))
    return out


@pytest.mark.parametrize("noise", [0.0003, 0.002, 0.01])
def test_sentences_are_cut_where_somebody_is_quiet(noise):
    sentences = cut(room(1.5, hum(1.2), 1.5, hum(0.6), 0.4, hum(0.5), 1.5, noise=noise))
    assert len(sentences) == 2                                              # a short pause does not cut
    for (end, length), (stop, spoken) in zip(sentences, ((2.7, 1.2), (5.7, 1.5))):
        assert stop + 0.6 < end < stop + 1.1                                # soon after the end
        assert spoken + 0.7 < length < spoken + 1.6                         # with a little before and after


def test_noises_and_long_speeches():
    assert cut(room(1.5, hum(0.1), 1.5)) == []                              # a click
    assert cut(room(4)) == []
    # A fan starts: it is taken for speech once, and then for what the room sounds like.
    fan = np.concatenate([room(2, noise=0.0005), room(30, noise=0.02, seed=1), room(1, hum(1.2), 1.5, noise=0.02, seed=2)])
    sentences = cut(fan)
    assert len(sentences) == 2 and sentences[0][1] > 11 and sentences[1][1] < 3.5
    lengths = [length for _, length in cut(room(1, hum(30), 1))]
    assert max(lengths) <= ears.Segmenter.LONGEST + 0.1 and len(lengths) >= 2


# --------------------------------------------------------------- speaking


def test_how_loud_it_is():
    sound = np.concatenate([np.zeros(2205, np.float32), hum(0.2, 0.3, 22050), np.zeros(2205, np.float32)])
    levels = loudness(sound, 22050)
    assert len(levels) == 12 and levels[:3].max() == 0 and levels[4:7].min() > 0.5 and levels.max() <= 1
    assert loudness(np.zeros(100, np.float32), 22050).max() == 0


class Page:
    """In place of the Studio."""

    def __init__(self):
        self.asked = []

    def call(self, command, **args):
        self.asked.append((command, args))

    def of(self, command):
        return [args for name, args in self.asked if name == command]


class Mouth:
    """In place of the voice: every letter is 60 ms of humming."""
    rate = 22050

    def __call__(self, text):
        return hum(0.06 * len(text), 0.3, self.rate)


def assistant(mind=None, language="pt", **kw):
    page, notes = Page(), []
    now = kw.pop("now", [0.0])
    a = program.Assistant(page, mind or Offline(language, seed=1), Mouth(), NoSound(faster=1000), language, tell=notes.append,
                          clock=lambda: now[0], **kw)
    return a, page, notes, now


def test_only_when_called():
    a, page, notes, now = assistant()
    assert a.heard("Olha só que dia bonito.") is None and a.heard("") is None
    assert a.heard("Foi um roubo no centro da cidade") is None              # like its name, and nothing it knows
    assert a.heard("Novo filme no cinema, vamos?") is None
    assert page.asked == [] and notes == []
    assert a.heard("Robô, acena para mim.").move == "wave"
    assert notes == ["“Robô, acena para mim.”"] and page.of("play") == [{"name": "wave"}]
    now[0] += 5
    assert "piada" not in a.heard("conta uma piada").say                    # in a conversation, no name is needed
    now[0] += program.ATTENTIVE + 1
    assert a.heard("conta outra piada") is None
    assert a.heard("Robô!").expression == "listening"
    assert a.heard("Robô, explica a relatividade").known is False           # called for sure: it says it does not know
    always, *_ = assistant(always=True)
    assert always.heard("que horas são").known


def test_the_body_goes_with_the_voice():
    a, page, *_ = assistant()
    a.robot.begin(Reply("x" * 60, "happy"))
    for i in range(120):
        a.robot.speaking(0.5, i / 30)
    gestures = page.of("joints")
    assert 2 <= len(gestures) <= 5 and all(-15 <= g["head"] <= 15 and 0 <= g["left_pitch"] <= 60 for g in gestures)
    assert len(page.of("speak")) == 120
    a.robot.end(Reply("x"))
    assert page.asked[-2:] == [("center", {}), ("speak", {"level": 0})]
    page.asked.clear()
    a.answer(Reply("Uhul!", "excited", "celebrate"))                        # a move is gesture enough
    assert page.of("joints") == [] and page.of("center") == [] and page.of("play") == [{"name": "celebrate"}]


def test_a_brain_that_thinks_and_one_that_fails():
    class Mind:
        def reply(self, text):
            if "explode" in text:
                raise BrainError("trouble", "boom")
            if "segredo" in text:
                raise BrainError("refused", "no")
            return Reply(f"Você disse: {text}", "curious")

    a, page, *_ = assistant(Mind())
    assert a.heard("Robô, por que o céu é azul?").say == "Você disse: Robô, por que o céu é azul?"
    assert page.of("face")[:2] == [{"expression": "thinking"}, {"expression": "curious"}]
    assert a.heard("Robô, levanta os braços").action[0] == "joints"         # the body needs no model
    assert a.heard("Robô, explode").expression == "sad"
    assert a.heard("Robô, conta um segredo").say in words.PHRASES["pt"]["refused"]


# ----------------------------------------------------- with the speech models


def test_a_whole_conversation(models):
    """A synthetic voice in a quiet room; the assistant hears it, answers, and does not hear
    itself."""
    from ebvoice.voice import Voice
    speaker, mine = Voice(models / "pt_BR-cadu-medium.onnx", pitch=1.0, steady=True), Voice(models / "pt_BR-faber-medium.onnx")
    script = ["Robô, acena para mim.", "Que horas são?", None, "Hoje choveu muito de manhã.", "Ei robô, levanta os braços."]
    offset, ended = [0.0], threading.Event()

    class Microphone:
        blocks, lines = [], iter(script)

        def read(self, timeout=0.2):
            if not self.blocks:
                try:
                    line = next(self.lines)
                except StopIteration:
                    ended.set()
                    return None
                if line is None:                                            # a long silence
                    offset[0] += program.ATTENTIVE + 1
                    sound = room(2)
                else:
                    said = speaker(line)
                    n = int(len(said) * ears.RATE / speaker.rate)
                    said = np.interp(np.arange(n) * speaker.rate / ears.RATE, np.arange(len(said)), said).astype(np.float32)
                    sound = room(1.0, 0.4 * said, 1.2, seed=len(line))
                self.blocks = [sound[i:i + ears.BLOCK] for i in range(0, len(sound) - ears.BLOCK, ears.BLOCK)]
            return self.blocks.pop(0)

        def forget(self):
            self.blocks.clear()

    page, notes = Page(), []
    a = program.Assistant(page, Offline("pt", seed=1), mine, NoSound(faster=100), "pt", tell=notes.append,
                          clock=lambda: time.monotonic() + offset[0])
    program.converse(a, Microphone(), ears.Segmenter(), ears.Ears(models / speech.EARS, "pt"), ended)
    assert page.of("play") == [{"name": "wave"}]
    assert {"left_pitch": 170, "right_pitch": 170, "left_roll": 20, "right_roll": 20} in page.of("joints")
    heard = [n for n in notes if n.startswith("“")]
    assert len(heard) == 3 and "horas" in heard[1] and not any("choveu" in n for n in notes)
    assert notes[0] == "waiting" and "attentive" in notes
    assert mine.rate > 25000                                                # higher than the recorded voice


def test_a_noise_is_not_a_sentence(models):
    listen = ears.Ears(models / speech.EARS, "pt")
    assert listen(np.random.default_rng(1).normal(0, 0.05, 32000).astype(np.float32)) == ""


# ------------------------------------------------------------- the program


def test_the_options(capsys):
    args = program.parse([])
    assert (args.brain, args.language, args.voice, args.always) == ("offline", "pt", "faber", False)
    assert program.parse(["--language", "en"]).voice == "kristin"
    with pytest.raises(SystemExit):
        program.parse(["--language", "en", "--voice", "cadu"])
    assert "does not speak en" in capsys.readouterr().err


def test_what_stops_it_from_starting(monkeypatch, capsys):
    monkeypatch.setattr(program.Client, "wait", lambda self, seconds: False)
    assert program.main(["--studio", "http://127.0.0.1:9"]) == 2 and "start it first" in capsys.readouterr().out
    monkeypatch.setattr(program.Client, "wait", lambda self, seconds: True)
    assert program.main(["--brain", "local", "--url", "http://127.0.0.1:9/v1"]) == 1
    assert "@no_local_model" in capsys.readouterr().out
    monkeypatch.setattr(speech, "missing", lambda names, dest=None: ["something"])

    def broken(names, **kw):
        raise OSError("no network")

    monkeypatch.setattr(speech, "fetch", broken)
    assert program.main([]) == 1
    out = capsys.readouterr().out
    assert "@voice_models" in out and "@no_models" in out


def test_the_download(tmp_path, monkeypatch):
    monkeypatch.setenv("EBVOICE_MODELS", str(tmp_path / "there"))
    names = speech.needed("cadu")
    assert len(names) == 6 and speech.missing(names) == names and speech.folder() == tmp_path / "there"
    hub, files = tmp_path / "hub", {}
    for name in names:
        source = f"here/{name}"
        (hub / source).parent.mkdir(parents=True, exist_ok=True)
        (hub / source).write_bytes(name.encode())
        files[name] = source, hashlib.sha256(name.encode()).hexdigest()
    monkeypatch.setattr(speech, "FILES", {**files, names[0]: (files[names[0]][0], "0" * 64)})
    with pytest.raises(ValueError, match="SHA-256"):
        speech.fetch(names, base=hub.as_uri())
    assert speech.missing(names) == names and not list((tmp_path / "there").rglob("*.part"))
    monkeypatch.setattr(speech, "FILES", files)
    speech.fetch(names, base=hub.as_uri())
    assert speech.missing(names) == [] and speech.main(["--voice", "cadu"]) == 0
