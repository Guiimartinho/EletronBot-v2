"""The robot in Home Assistant: what it is told of the robot and what its orders do, with a real
Studio and a real broker (Mosquitto where there is one, and a small one of the tests' own)."""
import asyncio
import io
import json
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("paho.mqtt.client")
import paho.mqtt.client as mqtt  # noqa: E402
from aiohttp import web  # noqa: E402
from ebstudio.engine import Engine  # noqa: E402
from ebstudio.link import PythonLink  # noqa: E402
from ebstudio.moves import Library, Move  # noqa: E402
from ebstudio.reflexes import REFLEXES  # noqa: E402
from ebstudio.server import WEB, Studio  # noqa: E402
from PIL import Image  # noqa: E402
from small_broker import SmallBroker, matches  # noqa: E402

import ebhome.__main__ as program  # noqa: E402
from ebhome import words  # noqa: E402
from ebhome.bridge import Bridge, Broker, Refused, address, forget  # noqa: E402
from ebhome.robot import EVENTS, JOINTS, Robot  # noqa: E402

ROOT = Path(program.__file__).resolve().parents[1]
INFO = {"version": "1.0", "joints": {name: {"min": -10, "max": 90} for name in JOINTS}, "expressions": ["neutral", "happy", "asleep"],
        "moves": [{"name": "wave", "title": "Wave", "own": False}, {"name": "no", "title": "No", "own": False},
                  {"name": "wave-2", "title": "Acenar", "own": True}]}
STATE = {"robot": {"connected": True, "emulated": True}, "motors": True, "expression": "happy", "color": None, "picture": False,
         "move": None, "trouble": {}, "senses": None, "target": dict.fromkeys(JOINTS, 0.0)}
CONFIG = "homeassistant/device/electronbot/config"


def until(true, seconds=10.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = true()
        if found:
            return found
        time.sleep(0.02)
    return None


# ------------------------------------------------------------ the device


def test_the_words_are_the_pages():
    text = (WEB / "js/i18n.js").read_text(encoding="utf-8")
    for language in ("en", "pt"):
        part = text[text.index(f"  {language}: {{"):]
        for group, mine in (("face", words.EXPRESSIONS), ("move", words.MOVES)):
            block = re.search(rf"{group}: \{{(.*?)\}}", part, re.S).group(1)
            assert dict(re.findall(r"'?([\w-]+)'?: '([^']*)'", block)) == mine[language]
        assert set(words.ENTITIES[language]) == set(Robot(INFO, language=language).device()["components"])
        assert set(words.CONNECTED[language]) == {"usb", "emulated", "none"}
    assert set(EVENTS) == set(REFLEXES)


def test_the_device():
    device = Robot(INFO, "robot2", "pt").device()
    assert device["device"]["identifiers"] == ["robot2"] and device["availability_topic"] == "robot2/status"
    entities = device["components"]
    assert len({e["unique_id"] for e in entities.values()}) == len(entities)
    for key, entity in entities.items():
        assert entity["default_entity_id"] == f"{entity['platform']}.robot2_{key}" and entity["name"]
        for name in ("state_topic", "image_topic"):
            assert entity.get(name, f"robot2/{key}") == f"robot2/{key}"
        assert entity.get("command_topic", f"robot2/{key}/set") == f"robot2/{key}/set"
    assert entities["expression"]["options"] == ["Neutro", "Feliz", "Dormindo"]
    # One of the user's has the name of another: they are told apart.
    assert entities["move"]["options"] == ["Parado", "Acenar", "Não", "Acenar (wave-2)"]
    assert (entities["head"]["min"], entities["head"]["max"], entities["head"]["unit_of_measurement"]) == (-10, 90, "°")


def test_what_it_shows():
    robot = Robot(INFO, language="en")
    shows = robot.shows(STATE)
    assert (shows["expression"], shows["move"], shows["motors"]) == ("Happy", "Still", "ON")
    assert (shows["robot"], shows["trouble"], shows["held"]) == ("Emulated", "OFF", "OFF")
    assert json.loads(shows["eyes"]) == {"state": "ON", "color_mode": "rgb", "brightness": 255, "color": {"r": 255, "g": 255, "b": 255}}
    shows = robot.shows({**STATE, "expression": "asleep", "color": "#804000", "motors": False, "trouble": {"head": "blocked"},
                         "move": {"name": "wave"}, "robot": {"connected": False, "emulated": False},
                         "senses": {"event": "picked_up", "count": 1, "held": True}})
    assert (shows["move"], shows["motors"], shows["robot"], shows["trouble"], shows["held"]) == ("Wave", "OFF", "No robot", "ON", "ON")
    assert json.loads(shows["trouble/joints"]) == {"head": "blocked"}
    assert json.loads(shows["eyes"]) == {"state": "OFF", "color_mode": "rgb", "brightness": 128, "color": {"r": 255, "g": 128, "b": 0}}
    # A move that has no name here, such as one that another program made up.
    assert robot.shows({**STATE, "move": {"name": "notice"}})["move"] == "Still"


@pytest.mark.parametrize("key, text, wanted", [
    ("message", "O almoço está pronto", ("card", {"seconds": 8.0, "text": "O almoço está pronto"})),
    ("message", '{"text": "Porta", "icon": "bell", "seconds": 3}', ("card", {"text": "Porta", "icon": "bell", "seconds": 3})),
    ("expression", "Feliz", ("face", {"expression": "happy"})),
    ("expression", "happy", ("face", {"expression": "happy"})),
    ("move", "acenar", ("play", {"name": "wave"})),
    ("move", "Acenar (wave-2)", ("play", {"name": "wave-2"})),
    ("move", "Parado", ("stop", {})),
    ("move", "stop", ("stop", {})),
    ("head", "12.0", ("joints", {"head": 12.0})),
    ("center", "PRESS", ("center", {})),
    ("motors", "OFF", ("motors", {"on": False})),
    ("eyes", '{"state": "OFF"}', ("face", {"expression": "asleep"})),
    ("eyes", '{"state": "ON"}', ("face", {})),
    ("eyes", '{"state": "ON", "color": {"r": 255, "g": 0, "b": 0}}', ("face", {"color": "#ff0000"})),
    ("eyes", '{"state": "ON", "color": {"r": 255, "g": 255, "b": 255}}', ("face", {"color": None})),
    ("eyes", '{"state": "ON", "brightness": 51}', ("face", {"color": "#333333"})),
    ("do/play", '{"name": "wave", "loop": true}', ("play", {"name": "wave", "loop": True})),
    ("do/center", "", ("center", {})),
])
def test_orders(key, text, wanted):
    assert Robot(INFO).order(key, text, STATE) == wanted


def test_the_eyes_as_a_light():
    robot = Robot(INFO)
    asleep = {**STATE, "expression": "asleep", "color": "#804000"}
    assert robot.order("eyes", '{"state": "ON"}', asleep) == ("face", {"expression": "neutral"})
    # Brighter, of the same colour; and another colour, as bright.
    assert robot.order("eyes", '{"state": "ON", "brightness": 255}', asleep)[1] == {"expression": "neutral", "color": "#ff8000"}
    assert robot.order("eyes", '{"state": "ON", "color": {"r": 0, "g": 0, "b": 255}}', asleep)[1]["color"] == "#000080"


@pytest.mark.parametrize("key, text", [
    ("expression", "bored"), ("move", "jump"), ("head", "up"), ("motors", "yes"), ("eyes", "[1]"), ("message", "{x"), ("do/play", "[]"),
    ("do/app", '{"name": "mimic", "on": true}'), ("do/door", '{"on": true}'), ("do/robot", '{"where": "usb"}'), ("nothing", "")])
def test_wrong_orders(key, text):
    with pytest.raises(ValueError):
        Robot(INFO).order(key, text, STATE)


def test_the_brokers_address():
    assert address("homeassistant.local") == ("homeassistant.local", 1883, False)
    assert address("10.0.0.2:1999") == ("10.0.0.2", 1999, False)
    assert address("mqtt://box") == ("box", 1883, False) and address("mqtts://box") == ("box", 8883, True)
    for wrong in ("http://box", "", "mqtt://"):
        with pytest.raises(ValueError):
            address(wrong)


# ---------------------------------------------- a Studio, a broker, a home


class RealStudio:
    """The Studio's server on a thread, with an emulated robot; it can go away and come back."""

    def __init__(self, folder):
        self.engine = Engine("loopback", opener=lambda where, library: PythonLink())
        self.library = Library(folder)
        self.port = free_port()
        self.engine.start()
        self.start()

    def start(self):
        ready = threading.Event()

        async def serve():
            self.loop, self.end = asyncio.get_running_loop(), asyncio.Event()
            runner = web.AppRunner(Studio(self.engine, self.library).app())
            await runner.setup()
            await web.TCPSite(runner, "127.0.0.1", self.port).start()
            ready.set()
            await self.end.wait()
            await runner.cleanup()

        self.thread = threading.Thread(target=lambda: asyncio.run(serve()), daemon=True)
        self.thread.start()
        assert ready.wait(10)

    def stop(self):
        self.loop.call_soon_threadsafe(self.end.set)
        self.thread.join(15)


class Mosquitto:
    def __init__(self, folder, port):
        self.port = port
        (folder / "m.conf").write_text(f"listener {port} 127.0.0.1\nallow_anonymous true\n")
        self.process = subprocess.Popen([shutil.which("mosquitto"), "-c", str(folder / "m.conf")], stderr=subprocess.DEVNULL)

        def answers():
            with socket.socket() as s:
                return s.connect_ex(("127.0.0.1", port)) == 0
        assert until(answers)

    def close(self):
        self.process.terminate()
        self.process.wait(10)


class House:
    """A client that hears all that the broker has, as Home Assistant does."""

    def __init__(self, port):
        self.heard: dict[str, bytes] = {}
        self.count: dict[str, int] = {}
        ready = threading.Event()
        self.client = c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)

        def message(client, userdata, m):
            self.count[m.topic] = self.count.get(m.topic, 0) + 1
            self.heard[m.topic] = m.payload
        c.on_message = message
        c.on_connect = lambda *a: c.subscribe("#", 1)
        c.on_subscribe = lambda *a: ready.set()
        c.connect("127.0.0.1", port)
        c.loop_start()
        assert ready.wait(10)

    def __getitem__(self, topic):
        return self.heard.get(topic, b"").decode("utf-8", "replace")

    def ask(self, topic, text, **more):
        self.client.publish(topic, text, qos=1, **more).wait_for_publish(5)

    def close(self):
        self.client.disconnect()
        self.client.loop_stop()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(params=["small", "mosquitto"])
def broker(request, tmp_path):
    if request.param == "mosquitto" and not shutil.which("mosquitto"):
        pytest.skip("there is no Mosquitto")
    it = SmallBroker() if request.param == "small" else Mosquitto(tmp_path, free_port())
    yield it
    it.close()


@pytest.fixture
def studio(tmp_path):
    it = RealStudio(tmp_path / "moves")
    yield it
    if it.thread.is_alive():
        it.stop()
    it.engine.stop()


@pytest.fixture
def home(studio, broker):
    """(the Studio, what the house hears, the notes for the page), with the bridge running."""
    house, notes, ended = House(broker.port), [], threading.Event()
    connection = Broker(f"127.0.0.1:{broker.port}")
    connection.open()
    bridge = Bridge(program.Client(f"http://127.0.0.1:{studio.port}"), connection, "pt", notes.append)
    thread = threading.Thread(target=program.run, args=(bridge, ended), daemon=True)
    thread.start()
    yield studio, house, notes
    ended.set()
    thread.join(10)
    connection.close()
    assert until(lambda: house["electronbot/status"] == "offline")
    house.close()


def green(png):
    image = Image.open(io.BytesIO(png)).convert("RGB")
    (_, red), (_, green), _ = image.getextrema()
    return green > 200 and red < 60


def test_the_robot_in_a_house(home):
    studio, house, notes = home
    state = studio.engine.state
    device = json.loads(until(lambda: house[CONFIG]))
    assert set(device["components"]) == set(words.ENTITIES["pt"])
    assert until(lambda: house["electronbot/status"] == "online" and house["electronbot/right_roll"] == "0")
    assert (house["electronbot/expression"], house["electronbot/move"], house["electronbot/motors"]) == ("Neutro", "Parado", "ON")
    assert notes == ["at_home"]
    picture = until(lambda: house.heard.get("electronbot/display"))
    assert Image.open(io.BytesIO(picture)).size == (240, 240)

    house.ask("electronbot/expression/set", "Feliz")
    assert until(lambda: house["electronbot/expression"] == "Feliz") and state()["expression"] == "happy"
    assert until(lambda: house.heard["electronbot/display"] != picture)
    house.ask("electronbot/eyes/set", '{"state": "ON", "color": {"r": 0, "g": 255, "b": 0}}')
    assert until(lambda: json.loads(house["electronbot/eyes"])["color"] == {"r": 0, "g": 255, "b": 0})
    assert until(lambda: green(house.heard["electronbot/display"]))
    # A joint is told at once when it was asked from here, and stays in its range.
    start = time.monotonic()
    house.ask("electronbot/body/set", "35")
    assert until(lambda: house["electronbot/body"] == "35") and time.monotonic() - start < 1.5
    house.ask("electronbot/head/set", "99")
    assert until(lambda: house["electronbot/head"] == "15")
    house.ask("electronbot/center/set", "PRESS")
    assert until(lambda: house["electronbot/body"] == "0")
    house.ask("electronbot/move/set", "Acenar")
    assert until(lambda: house["electronbot/move"] == "Acenar") and state()["move"]["name"] == "wave"
    house.ask("electronbot/move/set", "Parado")
    assert until(lambda: house["electronbot/move"] == "Parado")
    house.ask("electronbot/message/set", "O almoço está pronto")
    assert until(lambda: state()["picture"])
    house.ask("electronbot/do/clear", "")
    assert until(lambda: not state()["picture"])
    house.ask("electronbot/motors/set", "OFF")
    assert until(lambda: house["electronbot/motors"] == "OFF") and not state()["motors"]
    house.ask("electronbot/do/motors", '{"on": true}')
    assert until(lambda: state()["motors"])
    # What is wrong, or not allowed, changes nothing and breaks nothing.
    for topic, text in (("expression/set", "bored"), ("head/set", "nan"), ("do/app", '{"name": "mimic", "on": true}'), ("eyes/set", "{")):
        house.ask(f"electronbot/{topic}", text)
    house.ask("electronbot/expression/set", "sad")
    assert until(lambda: house["electronbot/expression"] == "Triste")


def test_what_the_robot_notices(home, broker):
    studio, house, _ = home
    assert until(lambda: house["electronbot/held"] == "OFF")
    for number, (event, held) in enumerate((("wave", "OFF"), ("wave", "OFF"), ("picked_up", "ON"), ("put_down", "OFF")), 1):
        studio.engine.notice(event)
        assert until(lambda: house.count.get("electronbot/noticed") == number), event
        assert json.loads(house["electronbot/noticed"]) == {"event_type": event}
        assert until(lambda: house["electronbot/held"] == held)
    # It is something that happened, not how the robot is: who comes later does not hear of it.
    late = House(broker.port)
    assert until(lambda: late["electronbot/held"] == "OFF")
    assert "electronbot/noticed" not in late.heard
    late.close()


def test_a_dance_is_not_told_step_by_step(home):
    studio, house, _ = home
    assert until(lambda: house["electronbot/body"] == "0")
    before = house.count["electronbot/body"]
    for i in range(24):                             # a step every 0.15 s
        studio.engine.set_joints({"body": 20 if i % 2 else -20}, soft=True)
        time.sleep(0.15)
    assert house.count["electronbot/body"] == before
    assert until(lambda: house["electronbot/body"] == "20", 5)          # the end of it


def test_it_comes_back(home):
    studio, house, _ = home
    again = (CONFIG, "electronbot/status", "electronbot/motors", "electronbot/head")
    assert until(lambda: house["electronbot/status"] == "online" and all(t in house.count for t in again))
    # Home Assistant starts again: it is told everything again.
    before = dict(house.count)
    house.ask("homeassistant/status", "online")
    assert until(lambda: all(house.count[t] > before[t] for t in again))
    # A new move of the user's is another option.
    studio.library.save(Move.from_dict({"title": "Meu", "keys": [{"t": 0, "joints": {"head": 0}}, {"t": 1, "joints": {"head": 5}}]}))
    house.ask("homeassistant/status", "online")
    assert until(lambda: "Meu" in json.loads(house[CONFIG])["components"]["move"]["options"])
    # The Studio is closed, and opened again.
    studio.stop()
    assert until(lambda: house["electronbot/status"] == "offline")
    house.ask("electronbot/motors/set", "OFF")                          # nobody is there to do it
    studio.start()
    assert until(lambda: house["electronbot/status"] == "online")
    assert studio.engine.state()["motors"]


def test_an_old_order_is_not_done(studio, broker):
    house = House(broker.port)
    house.ask("electronbot/expression/set", "Bravo", retain=True)       # somebody told the broker to keep it
    connection = Broker(f"127.0.0.1:{broker.port}")
    connection.open()
    bridge = Bridge(program.Client(f"http://127.0.0.1:{studio.port}"), connection)
    for _ in range(40):
        bridge.step()
        time.sleep(0.02)
    assert studio.engine.state()["expression"] == "neutral"
    # Gone without a word: the broker says it.
    connection.client.loop_stop()
    connection.client.socket().shutdown(socket.SHUT_RDWR)
    assert until(lambda: house["electronbot/status"] == "offline")
    # And taken out of the house, nothing of it is kept.
    connection = Broker(f"127.0.0.1:{broker.port}")
    connection.open()
    forget(connection)
    connection.client.disconnect()
    connection.client.loop_stop()
    house.ask("electronbot/expression/set", "", retain=True)
    house.close()
    late = House(broker.port)
    time.sleep(0.3)
    assert not [t for t in late.heard if t.startswith(("electronbot", "homeassistant"))]
    late.close()


def test_the_broker_goes_and_comes_back(studio):
    first = SmallBroker()
    notes, ended = [], threading.Event()
    connection = Broker(f"127.0.0.1:{first.port}")
    connection.client.reconnect_delay_set(1, 1)
    connection.open()
    bridge = Bridge(program.Client(f"http://127.0.0.1:{studio.port}"), connection, "en", notes.append)
    thread = threading.Thread(target=program.run, args=(bridge, ended), daemon=True)
    thread.start()
    assert until(lambda: first.kept.get("electronbot/motors") == b"ON")
    first.close()
    assert until(lambda: notes[-1] == "connecting")
    second = SmallBroker(port=first.port)
    try:
        assert until(lambda: second.kept.get("electronbot/motors") == b"ON", 15) and notes == ["at_home", "connecting", "at_home"]
        assert CONFIG in second.kept
    finally:
        ended.set()
        thread.join(10)
        connection.close()
        second.close()


def test_who_may_come_in():
    broker = SmallBroker("ana", "s3cret")
    try:
        for user, password in ((None, None), ("ana", "wrong"), ("eva", "s3cret")):
            with pytest.raises(Refused):
                Broker(f"127.0.0.1:{broker.port}", user, password).open()
        good = Broker(f"127.0.0.1:{broker.port}", "ana", "s3cret")
        good.open()
        good.close()
        assert broker.kept["electronbot/status"] == b"offline"
    finally:
        broker.close()
    with pytest.raises(OSError):
        Broker(f"127.0.0.1:{broker.port}").open()
    with socket.create_server(("127.0.0.1", 0)) as mute, pytest.raises(OSError, match="does not answer"):
        Broker(f"127.0.0.1:{mute.getsockname()[1]}").open(0.5)


def test_the_small_broker():
    assert matches("a/+/c", "a/b/c") and matches("a/#", "a/b/c") and matches("#", "x")
    assert not matches("a/+", "a/b/c") and not matches("a/b", "a") and not matches("a", "a/b")


def test_with_no_studio_it_waits():
    class Quiet:
        topic = "electronbot"

        def __init__(self):
            self.heard, self.said = queue.Queue(), []

        def tell(self, topic, message):
            self.said.append((topic, message))

    quiet, now = Quiet(), [0.0]
    bridge = Bridge(program.Client("http://127.0.0.1:9", timeout=0.5), quiet, clock=lambda: now[0], say=lambda note: None)
    quiet.heard.put(("connected",))
    quiet.heard.put(("message", "electronbot/motors/set", "OFF"))
    bridge.step()
    now[0] = 0.5
    bridge.step()
    assert quiet.said == [("electronbot/status", "offline")]


# --------------------------------------------------------------- program


def test_the_options(monkeypatch, capsys):
    for name in ("EB_BROKER", "EB_USER"):
        monkeypatch.delenv(name, raising=False)
    args = program.parse([])
    assert (args.broker, args.user, args.topic, args.language) == ("homeassistant.local", None, "electronbot", "pt")
    monkeypatch.setenv("EB_BROKER", "10.0.0.2")
    monkeypatch.setenv("EB_USER", "ana")
    args = program.parse(["--topic", "robot_2"])
    assert (args.broker, args.user, args.topic) == ("10.0.0.2", "ana", "robot_2")
    with pytest.raises(SystemExit):
        program.parse(["--topic", "a/b"])
    assert "--topic" in capsys.readouterr().err


def start_program(*args, **env):
    """The program as the Studio starts it."""
    return subprocess.Popen([sys.executable, "-u", str(ROOT / "home.py"), "--child", *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, env={**os.environ, **env})


def test_the_program(studio, monkeypatch):
    broker, url = SmallBroker("ana", "s3cret"), f"http://127.0.0.1:{studio.port}"
    where = {"EB_BROKER": f"127.0.0.1:{broker.port}", "EB_USER": "ana"}
    try:
        child = start_program("--studio", url, EB_PASSWORD="s3cret", **where)
        assert [child.stdout.readline().strip() for _ in range(2)] == ["@connecting", "@at_home"]
        assert until(lambda: broker.kept.get("electronbot/status") == b"online")
        child.stdin.close()                                             # the Studio ends it
        assert child.wait(15) == 0 and broker.kept["electronbot/status"] == b"offline"
        wrong = start_program("--studio", url, EB_PASSWORD="x", **where)
        assert wrong.stdout.read().split("\n")[-2] == "@broker_refused" and wrong.wait(15) == 1
        monkeypatch.setattr("ebstudio.server._is_local", lambda address: False)     # a Studio on another computer
        shut = start_program("--studio", url, EB_PASSWORD="s3cret", **where)
        assert "it needs the Studio's key (--key)" in shut.stdout.read() and shut.wait(15) == 2
        assert start_program("--forget", EB_PASSWORD="s3cret", **where).wait(20) == 0
        assert CONFIG not in broker.kept
    finally:
        broker.close()
    nobody = start_program("--studio", url, **where)
    assert nobody.stdout.read().split("\n")[-2] == "@no_broker" and nobody.wait(15) == 1
