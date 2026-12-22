"""Between the Studio and an MQTT broker: tells what the robot does, and does what is asked."""

from __future__ import annotations

import json
import queue
import secrets
import threading
import time
from urllib.parse import quote, urlsplit

from .robot import EVENTS, JOINTS, Robot

DISCOVERY = "homeassistant"     # where Home Assistant looks for devices


class Refused(RuntimeError):
    """The broker does not take this user or this password."""


def address(text: str) -> tuple[str, int, bool]:
    """(host, port, whether it is encrypted) from "host", "host:port", "mqtt://..." or "mqtts://..."."""
    parts = urlsplit(text if "://" in text else f"mqtt://{text}")
    if parts.scheme not in ("mqtt", "mqtts") or not parts.hostname:
        raise ValueError(f"not a broker's address: {text!r}")
    secure = parts.scheme == "mqtts"
    return parts.hostname, parts.port or (8883 if secure else 1883), secure


class Broker:
    """A connection to the broker, which comes back by itself when it is lost. `heard` gets
    ("connected",), ("lost",) and ("message", topic, text)."""

    def __init__(self, where: str, user: str | None = None, password: str | None = None, topic: str = "electronbot"):
        import paho.mqtt.client as mqtt
        self.host, self.port, secure = address(where)
        self.topic, self.heard = topic, queue.Queue()
        self.answer: queue.Queue = queue.Queue()
        self.client = c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{topic}-{secrets.token_hex(4)}")
        if user:
            c.username_pw_set(user, password or None)
        if secure:
            c.tls_set()
        c.reconnect_delay_set(1, 30)
        # What the broker says of the robot when this program is gone without a word.
        c.will_set(f"{topic}/status", "offline", qos=1, retain=True)
        c.on_connect, c.on_disconnect, c.on_message = self._on_connect, self._on_disconnect, self._on_message

    def open(self, seconds: float = 10.0) -> None:
        """Connect. OSError when nobody answers there, and Refused when it does not let in."""
        self.client.connect(self.host, self.port, keepalive=30)
        self.client.loop_start()
        try:
            answer = self.answer.get(timeout=seconds)
        except queue.Empty:
            answer = OSError(f"{self.host}:{self.port} does not answer as an MQTT broker")
        if answer is not None:
            self.client.loop_stop()
            raise answer

    def _on_connect(self, client, userdata, flags, reason, properties) -> None:
        if reason.is_failure:
            self.answer.put(Refused(str(reason)))
            return
        client.subscribe([(f"{self.topic}/+/set", 1), (f"{self.topic}/do/+", 1), (f"{DISCOVERY}/status", 1)])
        self.answer.put(None)
        self.heard.put(("connected",))

    def _on_disconnect(self, client, userdata, flags, reason, properties) -> None:
        self.heard.put(("lost",))

    def _on_message(self, client, userdata, message) -> None:
        # An order that the broker kept is an old one: only new ones count.
        if not message.retain or message.topic == f"{DISCOVERY}/status":
            self.heard.put(("message", message.topic, message.payload.decode("utf-8", "replace")))

    def tell(self, topic: str, message: str | bytes, keep: bool = True) -> None:
        """The broker keeps it, for who comes later, unless it is something that has just happened."""
        self.client.publish(topic, message, qos=1, retain=keep)

    def close(self) -> None:
        """Leave, after what was told has got there."""
        try:
            self.client.publish(f"{self.topic}/status", "offline", qos=1, retain=True).wait_for_publish(2)
        except (RuntimeError, ValueError):          # the broker is not there: its will says it
            pass
        self.client.disconnect()
        self.client.loop_stop()


class Bridge:
    """Call step() many times a second."""

    EVERY = 0.25            # seconds between two looks at the robot
    REST = 2.0              # a joint is told when it has been still for so long, not at each step of a dance
    MOVES = 10.0            # and between two looks at which moves there are
    SETTLE = 0.6            # what is on the display is told so long after it changes

    def __init__(self, studio, broker, language: str = "pt", say=print, clock=time.monotonic):
        self.studio, self.broker, self.language, self.say, self.clock = studio, broker, language, say, clock
        self.topic = broker.topic
        self.robot: Robot | None = None
        self.state: dict = {}
        self.told: dict[str, str | bytes] = {}
        self.device = ""
        self.look_at = self.info_at = 0.0
        self.pose, self.still_since, self.asked = None, 0.0, False
        self.events: int | None = None              # how many things the robot had noticed
        self.shown, self.shown_at = None, None

    def step(self) -> None:
        now = self.clock()
        try:
            while not self.broker.heard.empty():
                self._hear(*self.broker.heard.get())
            if now >= self.look_at:
                self.look_at = now + self.EVERY
                self._look(now)
        except OSError:                             # the Studio is not there: until it comes back
            self.look_at = now + 2.0
            self.robot = None
            self._tell("status", "offline")

    # ------------------------------------------------------------ orders

    def _hear(self, what: str, topic: str = "", text: str = "") -> None:
        if what == "lost":
            self.say("connecting")
        elif what == "connected":
            self.say("at_home")
            self._again()
        elif topic == f"{DISCOVERY}/status":
            if text == "online":                    # Home Assistant has just started
                self._again()
        else:
            self._obey(topic.removeprefix(f"{self.topic}/").removesuffix("/set"), text)

    def _obey(self, key: str, text: str) -> None:
        if self.robot is None:
            return
        try:
            command, args = self.robot.order(key, text, self.state)
            self.studio.call(command, **args)
        except OSError:
            raise
        except (ValueError, KeyError, TypeError, RuntimeError) as e:        # a wrong message, or the Studio refused it
            print(f"{key}: {e}", flush=True)
        self.asked = True                           # say at once how it is now
        self.look_at = 0.0

    # ------------------------------------------------------------- state

    def _again(self) -> None:
        """Say everything again."""
        self.told.clear()
        self.device, self.shown = "", None
        self.info_at = 0.0

    def _tell(self, key: str, message: str | bytes) -> None:
        if self.told.get(key) != message:
            self.told[key] = message
            self.broker.tell(f"{self.topic}/{key}", message)

    def _look(self, now: float) -> None:
        self.state = state = self.studio.state()
        if self.robot is None or now >= self.info_at:
            self.info_at = now + self.MOVES
            self.robot = Robot(self.studio.info(), self.topic, self.language)
            device = json.dumps(self.robot.device(), ensure_ascii=False)
            if device != self.device:
                self.device = device
                self.broker.tell(f"{DISCOVERY}/device/{self.topic}/config", device)
        self._tell("status", "online")
        for key, message in self.robot.shows(state).items():
            self._tell(key, message)
        self._look_at_senses(state["senses"])
        self._look_at_joints(state, now)
        self._look_at_display(state, now)

    def _look_at_senses(self, senses: dict | None) -> None:
        before, self.events = self.events, senses and senses["count"]
        if before is not None and self.events not in (before, None) and senses["event"] in EVENTS:
            self.broker.tell(f"{self.topic}/noticed", json.dumps({"event_type": senses["event"]}), keep=False)

    def _look_at_joints(self, state: dict, now: float) -> None:
        if state["target"] != self.pose:
            self.pose, self.still_since = state["target"], now
        if self.asked or now - self.still_since >= self.REST or JOINTS[0] not in self.told:
            self.asked = False
            for joint in JOINTS:
                self._tell(joint, str(round(state["target"][joint])))

    def _look_at_display(self, state: dict, now: float) -> None:
        shown = (state["picture"], state["expression"], state["color"])
        if shown != self.shown:
            self.shown, self.shown_at = shown, now
        elif self.shown_at is not None and now - self.shown_at >= self.SETTLE:
            self.shown_at = None
            # A picture as it is; the eyes open, not in the middle of a blink.
            color = "" if state["color"] is None else f"?color={quote(state['color'])}"
            self._tell("display", self.studio.request(
                "GET", "/api/face.png" if state["picture"] else f"/api/expressions/{state['expression']}.png{color}"))


def forget(broker: Broker) -> None:
    """Take the robot out of Home Assistant, and all that the broker keeps of it."""
    for key in ("status", "message", "expression", "move", "eyes", "display", *JOINTS, "held", "motors", "robot", "trouble",
                "trouble/joints"):
        broker.tell(f"{broker.topic}/{key}", b"")
    broker.client.publish(f"{DISCOVERY}/device/{broker.topic}/config", b"", qos=1, retain=True).wait_for_publish(5)


def run(bridge: Bridge, ended: threading.Event) -> None:
    while not ended.wait(0.03):
        bridge.step()
