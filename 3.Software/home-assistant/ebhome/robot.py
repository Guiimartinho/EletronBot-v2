"""The robot as Home Assistant sees it: a device with its entities, what each one shows, and
what the Studio is asked when somebody uses one.

Each entity has a name of its own, `KEY`: it shows the message at TOPIC/KEY and takes orders at
TOPIC/KEY/set.
"""

from __future__ import annotations

import json

from .words import CONNECTED, ENTITIES, EXPRESSIONS, MOVES, STILL

JOINTS = ("head", "body", "left_pitch", "left_roll", "right_pitch", "right_roll")
ICONS = {"message": "mdi:message-text", "expression": "mdi:emoticon-outline", "move": "mdi:motion-play", "eyes": "mdi:eye",
         "display": "mdi:robot-happy-outline", "center": "mdi:human-handsdown", "motors": "mdi:engine", "robot": "mdi:usb",
         "head": "mdi:head", "body": "mdi:rotate-360", "left_pitch": "mdi:arm-flex-outline", "right_pitch": "mdi:arm-flex-outline",
         "left_roll": "mdi:arrow-expand-horizontal", "right_roll": "mdi:arrow-expand-horizontal",
         "noticed": "mdi:hand-wave-outline", "held": "mdi:hand-front-right-outline"}
# What the robot notices, as the Studio names it (../../studio/ebstudio/reflexes.py).
EVENTS = ("wave", "left", "right", "up", "down", "near", "away", "clockwise", "counterclockwise", "picked_up", "put_down", "shaken")
# What TOPIC/do/COMMAND takes, of the Studio's API. Nothing that starts a program on the
# computer or lets others in.
COMMANDS = ("joints", "center", "stop", "face", "speak", "card", "clear", "play", "pause", "seek", "motors")
MESSAGE_SECONDS = 8.0


def _labels(names, words: dict[str, str]) -> dict[str, str]:
    """{name: what to call it}, each different from the others."""
    out: dict[str, str] = {}
    for name, title in names:
        label = words.get(name, title)
        out[name] = label if label not in out.values() else f"{label} ({name})"
    return out


def _find(labels: dict[str, str], text: str, what: str) -> str:
    """The name of something from its name or its label, in any case."""
    wanted = text.strip().casefold()
    for name, label in labels.items():
        if wanted in (name.casefold(), label.casefold()):
            return name
    raise ValueError(f"no {what} {text!r} (there are: {', '.join(labels)})")


def _object(text: str) -> dict:
    data = json.loads(text) if text.strip() else {}
    if not isinstance(data, dict):
        raise ValueError("it takes a JSON object")
    return data


class Robot:
    def __init__(self, info: dict, topic: str = "electronbot", language: str = "pt"):
        """`info`: what the Studio's /api/info says."""
        self.info, self.topic, self.language = info, topic, language
        self.still = STILL[language]
        self.expressions = _labels(((name, name) for name in info["expressions"]), EXPRESSIONS[language])
        # Only the moves that come with the Studio have translated names.
        self.moves = _labels(((m["name"], m["title"]) for m in sorted(info["moves"], key=lambda m: m["own"])),
                             {m["name"]: MOVES[language][m["name"]] for m in info["moves"]
                              if not m["own"] and m["name"] in MOVES[language]})

    # -------------------------------------------------------- the device

    def device(self) -> dict:
        """The message that puts the robot in Home Assistant, by its MQTT discovery."""
        def entity(key: str, platform: str, state: str | None = "state_topic", takes: bool = True, **more) -> dict:
            out = {"platform": platform, "unique_id": f"{self.topic}_{key}", "default_entity_id": f"{platform}.{self.topic}_{key}",
                   "name": ENTITIES[self.language][key]}
            if key in ICONS:
                out["icon"] = ICONS[key]
            if state:
                out[state] = f"{self.topic}/{key}"
            if takes:
                out["command_topic"] = f"{self.topic}/{key}/set"
            return {**out, **more}

        entities = {
            "message": entity("message", "notify", state=None),
            "expression": entity("expression", "select", options=list(self.expressions.values())),
            "move": entity("move", "select", options=[self.still, *self.moves.values()]),
            "eyes": entity("eyes", "light", schema="json", brightness=True, supported_color_modes=["rgb"]),
            "display": entity("display", "image", state="image_topic", takes=False, content_type="image/png"),
            **{joint: entity(joint, "number", mode="slider", step=1, unit_of_measurement="°", **self.info["joints"][joint])
               for joint in JOINTS},
            "noticed": entity("noticed", "event", takes=False, event_types=list(EVENTS)),
            "held": entity("held", "binary_sensor", takes=False),
            "center": entity("center", "button", state=None),
            "motors": entity("motors", "switch", entity_category="config"),
            "robot": entity("robot", "sensor", takes=False, device_class="enum", options=list(CONNECTED[self.language].values()),
                            entity_category="diagnostic"),
            "trouble": entity("trouble", "binary_sensor", takes=False, device_class="problem", entity_category="diagnostic",
                              json_attributes_topic=f"{self.topic}/trouble/joints"),
        }
        return {
            "device": {"identifiers": [self.topic], "name": "ElectronBot", "model": "ElectronBot", "sw_version": self.info["version"]},
            "origin": {"name": "ElectronBot Studio", "sw_version": self.info["version"],
                       "support_url": "https://github.com/Guiimartinho/EletronBot-v2"},
            "availability_topic": f"{self.topic}/status",
            "components": entities,
        }

    # --------------------------------------------------------- its state

    def shows(self, state: dict) -> dict[str, str]:
        """{key: message} for what changes now and then, from the Studio's /api/state."""
        robot, move = state["robot"], state["move"]
        r, g, b = _rgb(state["color"])
        bright = max(r, g, b, 1)
        eyes = {"state": "OFF" if state["expression"] == "asleep" else "ON", "color_mode": "rgb", "brightness": bright,
                "color": dict(zip("rgb", (round(255 * c / bright) for c in (r, g, b))))}
        connected = "none" if not robot["connected"] else "emulated" if robot["emulated"] else "usb"
        return {
            "expression": self.expressions.get(state["expression"], state["expression"]),
            "move": self.moves.get(move["name"], self.still) if move else self.still,
            "eyes": json.dumps(eyes),
            "motors": "ON" if state["motors"] else "OFF",
            "held": "ON" if (state["senses"] or {}).get("held") else "OFF",
            "robot": CONNECTED[self.language][connected],
            "trouble": "ON" if state["trouble"] else "OFF",
            "trouble/joints": json.dumps(state["trouble"]),
        }

    # ------------------------------------------------------------ orders

    def order(self, key: str, text: str, state: dict) -> tuple[str, dict]:
        """(command, arguments) of the Studio's API for a message to an entity, or a
        ValueError that says what is wrong with it."""
        if key == "message":
            data = _object(text) if text.lstrip().startswith("{") else {"text": text}
            return "card", {"seconds": MESSAGE_SECONDS, **data}
        if key == "expression":
            return "face", {"expression": _find(self.expressions, text, "expression")}
        if key == "move":
            if text.strip().casefold() in (self.still.casefold(), "stop", ""):
                return "stop", {}
            return "play", {"name": _find(self.moves, text, "move")}
        if key == "eyes":
            return "face", self._eyes(_object(text), state)
        if key in JOINTS:
            return "joints", {key: float(text)}
        if key == "center":
            return "center", {}
        if key == "motors":
            if text not in ("ON", "OFF"):
                raise ValueError("it takes ON or OFF")
            return "motors", {"on": text == "ON"}
        if key.startswith("do/") and key[3:] in COMMANDS:
            return key[3:], _object(text)
        raise ValueError(f"there is no {key!r}")

    @staticmethod
    def _eyes(light: dict, state: dict) -> dict:
        """The eyes as a light: off, the robot sleeps; on, they have a colour."""
        if light.get("state") == "OFF":
            return {"expression": "asleep"}
        out: dict = {"expression": "neutral"} if state["expression"] == "asleep" else {}
        if "color" in light or "brightness" in light:
            now = _rgb(state["color"])
            color = [float(light["color"][c]) for c in "rgb"] if "color" in light else [255 * c / max(*now, 1) for c in now]
            bright = float(light.get("brightness", max(now)))
            scaled = [max(0, min(255, round(c * bright / 255))) for c in color]
            out["color"] = None if min(scaled) == 255 else "#%02x%02x%02x" % tuple(scaled)
        return out


def _rgb(color: str | None) -> tuple[int, int, int]:
    return (255, 255, 255) if color is None else tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
