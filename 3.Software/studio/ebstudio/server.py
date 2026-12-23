"""The Studio's page, and its API: HTTP and a WebSocket, for the page and for any other
program (reference: ../README.md).

Who may use it: a program or a browser on this computer. Another device needs the door open
(door.py) and its key, and even so cannot start programs here, such as those that use the
camera or the microphone. A web site open in the same browser gets nothing, since its
requests carry its own Origin or Host.
"""

from __future__ import annotations

import asyncio
import hmac
import io
import ipaddress
import json
import logging
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import WSMsgType, web
from PIL import Image

from . import __version__, clips, joints
from .apps import Apps
from .door import Door
from .engine import Engine
from .faces import LOOKS, Face
from .link import Refused
from .moves import Library, Move, MoveError
from .reflexes import REFLEXES

log = logging.getLogger("ebstudio")

WEB = Path(__file__).with_name("web")
LOCAL_NAMES = {"localhost", "127.0.0.1", "::1"}
MAX_UPLOAD = 24 * 1024 * 1024
MAX_CLIP = 512 * 1024 * 1024        # a telephone's videos are large
COOKIE = "ebstudio_key"
HERE_ONLY = {"app", "door"}         # commands for this computer only
# Everything the page uses comes from the Studio itself.
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; "
                               "connect-src 'self' ws: wss: blob:; frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-cache",
}


class Studio:
    def __init__(self, engine: Engine, library: Library, door: Door | None = None, apps: Apps | None = None):
        self.engine, self.library, self.door, self.apps = engine, library, door or Door(0), apps or Apps()
        self.clients: dict[web.WebSocketResponse, bool] = {}        # and whether each is on this computer
        self.fresh: asyncio.Condition | None = None
        self.png: tuple[int, bytes] = (-1, b"")
        self.portraits: dict[str, bytes] = {}
        self.moves_changed = self.clips_changed = 0
        self.sending = threading.Lock()                             # something is on its way to the robot:
        self.going = ""                                             # a "clip" or a "firmware"
        self.closing = threading.Event()
        self.preview: tuple[int, bytes] = (0, b"")
        engine.reacts = self.apps.settings.of("senses").get("react") != "off"
        self.commands = {
            "robot": lambda a: engine.connect(_text(a, "where")),
            "motors": lambda a: engine.set_motors(bool(a.get("on"))),
            "joints": lambda a: engine.set_joints({k: v for k, v in a.items() if k != "soft"}, a.get("soft") is True),
            "center": lambda a: engine.center(),
            "face": self._face,
            "speak": lambda a: engine.speak(_number(a, "level")),
            "clear": lambda a: engine.clear_picture(),
            "card": self._card,
            "play": self._play,
            "pause": lambda a: engine.pause(a.get("on", True)),
            "seek": lambda a: engine.seek(_number(a, "t")),
            "stop": lambda a: engine.stop_move(),
            "record": self._record,
            "react": self._react,
            "notice": lambda a: engine.notice(_text(a, "event")),
            "app": self._app,
        }

    # --------------------------------------------------------- commands

    async def command(self, name: str, args: dict, here: bool):
        """Run a command of the API; the result, or an exception that says what is wrong.
        `here`: whether it comes from this computer."""
        if name in HERE_ONLY and not here:
            raise ValueError("only on the Studio's own computer")
        if name == "door":
            return await self._open_or_close(args)
        run = self.commands.get(name)
        if run is None:
            raise ValueError(f"no command {name!r} (there are: {', '.join([*self.commands, 'door'])})")
        if name == "app":                   # it may wait for a program to end
            return await _aside(run, args)
        return run(args)

    async def _open_or_close(self, a: dict) -> None:
        if _boolean(a, "on"):
            await self.door.open()
            return
        await self.door.close()
        for ws, here in list(self.clients.items()):
            if not here:                    # who was in goes out
                await ws.close(code=1008, message=b"the door is closed")

    def _face(self, a: dict) -> None:
        seconds = _number(a, "seconds") if a.get("seconds") is not None else None
        if "color" in a:
            self.engine.set_color(a["color"])
        if "look" in a:
            try:
                x, y = (float(v) for v in a["look"])
            except (TypeError, ValueError):
                raise ValueError("`look` is a list of two numbers, -1 to 1") from None
            self.engine.look(x, y)
        if "expression" in a:
            self.engine.show(_text(a, "expression"), seconds)

    def _card(self, a: dict) -> None:
        known = {k: str(a[k]) for k in ("text", "title", "icon", "color") if a.get(k) is not None}
        if not known.keys() & {"text", "title", "icon"}:
            raise ValueError("a card has a `text`, a `title` or an `icon`")
        self.engine.show_card(_number(a, "seconds") if a.get("seconds") is not None else 5.0, **known)

    def _play(self, a: dict) -> None:
        move = Move.from_dict(a["move"]) if "move" in a else self._find(_text(a, "name"))
        self.engine.play(move, a.get("loop"), _number(a, "t") if "t" in a else 0.0)

    def _record(self, a: dict) -> dict | None:
        move = self.engine.record(bool(a.get("on")), str(a.get("title") or ""))
        return None if move is None else move.to_dict()

    def _react(self, a: dict) -> None:
        self.engine.reacts = on = _boolean(a, "on")
        self.apps.settings.put("senses", {"react": "on" if on else "off"})

    def _app(self, a: dict) -> None:
        chosen = {k: v for k, v in a.items() if k not in ("name", "on")}
        self.apps.switch(_text(a, "name"), bool(a.get("on")), chosen)

    def state(self, here: bool, host: str = "") -> dict:
        """The robot's state and, for this computer only, what goes on around it. `clip`: how
        much of one has gone to the robot's card, while one is on its way. `update`: the same of
        a new firmware, and its version. `host`: the name by which it was asked for."""
        going, sent = self.going, self.engine.sending() or 0.0
        return {**self.engine.state(), "clip": sent if going == "clip" else None,
                "update": {"version": self.engine.updating, "sent": sent} if going == "firmware" else None,
                "here": here, "apps": self.apps.state() if here else {}, "door": self._way_in(here, host)}

    def _way_in(self, here: bool, host: str) -> str:
        """The address, with its key, that lets one more device in; "" when the page has none to
        show. A device that is in knows it: it gets back the one that it came by."""
        if here or not self.door.url:
            return self.door.url
        return self.door.at(host) if self.door.always else ""

    def _find(self, name: str) -> Move:
        try:
            return self.library.get(name)
        except KeyError:
            raise ValueError(f"no move {name!r}") from None

    def info(self, here: bool) -> dict:
        return {"version": __version__,
                "joints": {name: {"min": joints.LIMITS[name][0], "max": joints.LIMITS[name][1]}
                           for name in joints.NAMES},
                "expressions": list(LOOKS), "moves": self.moves(), "apps": self.apps.info() if here else []}

    def moves(self) -> list[dict]:
        return [{"name": m.name, "title": m.title, "duration": m.duration, "loop": m.loop, "own": own}
                for m, own in self.library.all()]

    # ----------------------------------------------------------- the app

    def app(self) -> web.Application:
        app = web.Application(middlewares=[self._guard], client_max_size=MAX_UPLOAD)
        app.add_routes([
            web.get("/", self._index),
            web.get("/api/info", self._info),
            web.get("/api/state", self._state),
            web.get("/api/face.png", self._face_png),
            web.get("/api/expressions/{name}.png", self._expression),
            web.get("/api/door.svg", self._door_svg),
            web.get("/api/ws", self._socket),
            web.post("/api/picture", self._picture),
            web.post("/api/preview", self._preview),
            web.get("/api/moves", self._moves),
            web.get("/api/moves/{name}", self._move_get),
            web.put("/api/moves/{name}", self._move_put),
            web.delete("/api/moves/{name}", self._move_delete),
            web.get("/api/clips", self._clips),
            web.post("/api/clips", self._clip_add),
            web.delete("/api/clips/{name}", self._clip_delete),
            web.post("/api/firmware", self._firmware),
            web.post("/api/{command}", self._post),
            web.static("/web", WEB),
        ])
        app.on_startup.append(self._startup)
        app.on_shutdown.append(self._shutdown)
        return app

    async def _startup(self, app) -> None:
        self.fresh = asyncio.Condition()
        loop = asyncio.get_running_loop()

        async def wake():
            async with self.fresh:
                self.fresh.notify_all()

        def on_frame():                     # on the engine's thread
            try:
                asyncio.run_coroutine_threadsafe(wake(), loop)
            except RuntimeError:            # the server is closing
                pass

        self.engine.on_frame = on_frame

    async def _shutdown(self, app) -> None:
        self.engine.on_frame = None
        self.closing.set()
        for ws in list(self.clients):
            await ws.close(code=1001, message=b"the Studio is closing")
        await _aside(self.apps.close)

    # ------------------------------------------------------ who may use it

    def _allowed(self, request: web.Request) -> bool:
        origin = request.headers.get("Origin")
        if origin is not None and urlsplit(origin).netloc.lower() != request.host.lower():
            return False                    # another web site, or a page from nowhere ("null")
        if _here(request):
            return True
        if not self.door.url:
            return False
        given = (request.query.get("key") or request.cookies.get(COOKIE)
                 or request.headers.get("Authorization", "").removeprefix("Bearer "))
        return hmac.compare_digest(given.encode(), self.door.key.encode())

    @web.middleware
    async def _guard(self, request: web.Request, handler):
        if not self._allowed(request):
            return _json({"error": "not allowed: it needs the Studio's key"}, 403)
        if request.path.startswith("/api/"):
            self.engine.attend()
        try:
            response = await handler(request)
        except web.HTTPException as e:
            if e.status < 400:
                raise
            return _json({"error": e.text or e.reason}, e.status)
        except Refused as e:
            return _json({"error": str(e), "note": e.note}, 400)
        except (ValueError, MoveError) as e:
            return _json({"error": str(e)}, 400)
        if not response.prepared:
            response.headers.update(HEADERS)
            if self.door.url and request.query.get("key") == self.door.key:
                response.set_cookie(COOKIE, self.door.key, httponly=True, samesite="Strict", max_age=30 * 86400)
        return response

    # --------------------------------------------------------------- HTTP

    async def _index(self, request) -> web.StreamResponse:
        return web.FileResponse(WEB / "index.html")

    async def _info(self, request) -> web.Response:
        return _json(self.info(_here(request)))

    async def _state(self, request) -> web.Response:
        return _json(self.state(_here(request), request.host))

    async def _post(self, request) -> web.Response:
        result = await self.command(request.match_info["command"], await _body(request), _here(request))
        return _json({"ok": True, "result": result})

    async def _picture(self, request) -> web.Response:
        data = await request.read()
        seconds = float(request.query["seconds"]) if "seconds" in request.query else None
        # Decoding a long animation takes a moment: not on the server's thread.
        await _aside(self.engine.show_picture, data, seconds)
        return _json({"ok": True})

    async def _preview(self, request) -> web.Response:
        """What a camera sees, from the program that looks through it, for the pages on this
        computer only."""
        data = await request.read()
        if not data.startswith(b"\xff\xd8"):
            raise ValueError("the preview is a JPEG")
        self.preview = self.preview[0] + 1, data
        return _json({"ok": True})

    async def _face_png(self, request) -> web.Response:
        return web.Response(body=self._png(), content_type="image/png")

    async def _expression(self, request) -> web.Response:
        """A still picture of an expression, for the page's buttons; maybe with `?color=`."""
        name, color = request.match_info["name"], request.query.get("color")
        if name not in LOOKS:
            raise web.HTTPNotFound(text=f"no expression {name!r}")
        png = self.portraits.get(name) if color is None else None
        if png is None:
            png = _encode(Face.portrait(name, color))
            if color is None:
                self.portraits[name] = png
        return web.Response(body=png, content_type="image/png")

    async def _door_svg(self, request) -> web.Response:
        url = self._way_in(_here(request), request.host)
        if not url:
            raise web.HTTPNotFound(text="the door is closed")
        return web.Response(body=self.door.svg(url), content_type="image/svg+xml")

    async def _moves(self, request) -> web.Response:
        return _json(self.moves())

    async def _move_get(self, request) -> web.Response:
        return _json(self._find(request.match_info["name"]).to_dict())

    async def _move_put(self, request) -> web.Response:
        move = Move.from_dict({**await _body(request), "name": request.match_info["name"]})
        self.library.save(move)
        self.moves_changed += 1
        return _json(move.to_dict())

    async def _move_delete(self, request) -> web.Response:
        try:
            self.library.delete(request.match_info["name"])
        except KeyError:
            raise web.HTTPNotFound(text="no such move of yours") from None
        self.moves_changed += 1
        return _json({"ok": True})

    async def _clips(self, request) -> web.Response:
        return _json(await _aside(self.engine.card))

    async def _clip_add(self, request) -> web.Response:
        """Put a clip on the robot's card, from the picture, the animation, the video or the
        clip in the body; without one, from what the display shows."""
        event, title = request.query.get("event") or None, request.query.get("title", "")
        if event is not None and event not in REFLEXES:
            raise ValueError(f"it does not notice {event!r} (it does: {', '.join(REFLEXES)})")
        with tempfile.TemporaryDirectory(prefix="ebstudio-", ignore_cleanup_errors=True) as folder:
            path, size = Path(folder) / "file", 0
            with path.open("wb") as file:
                async for piece in request.content.iter_chunked(1 << 20):
                    size += len(piece)
                    if size > MAX_CLIP:
                        raise web.HTTPRequestEntityTooLarge(MAX_CLIP, size, text="the file is too large")
                    file.write(piece)
            return _json({"name": await _aside(self._keep, path, bool(size), event, title)})

    @contextmanager
    def _on_its_way(self, what: str):
        """One thing at a time goes to the robot, and not on the server's thread: it may take
        minutes."""
        with self.sending:
            if self.closing.is_set():
                raise ValueError("the Studio is closing")
            self.going = what
            try:
                yield
            finally:
                self.going = ""

    def _keep(self, path: Path, given: bool, event: str | None, title: str) -> str:
        with self._on_its_way("clip"):
            clip = b""
            if not given:
                clip = self.engine.showing()
                if not clips.is_clip(clip):         # the file of a picture
                    path.write_bytes(clip)
            if not clips.is_clip(clip):
                clip = clips.from_file(path, self.closing)
            name = self.engine.keep(clip, event, title, show=given)
        self.clips_changed += 1
        return name

    async def _clip_delete(self, request) -> web.Response:
        await _aside(self.engine.forget, request.match_info["name"])
        self.clips_changed += 1
        return _json({"ok": True})

    async def _firmware(self, request) -> web.Response:
        """Put a new firmware in the robot, from the file in the body; the version it runs then.
        Another device does not: whoever changes that changes the robot for good."""
        if not _here(request):
            raise ValueError("only on the Studio's own computer")
        return _json({"version": await _aside(self._update, await request.read())})

    def _update(self, data: bytes) -> str:
        with self._on_its_way("firmware"):
            return self.engine.update(data)

    def _png(self) -> bytes:
        """The display's image, encoded once per frame however many are watching."""
        frame, image = self.engine.display()
        if self.png[0] != frame:
            self.png = frame, _encode(image)
        return self.png[1]

    # ---------------------------------------------------------- WebSocket

    async def _socket(self, request) -> web.StreamResponse:
        """Out: {"type": "info"}, then {"type": "state"} and the display as a PNG at every
        frame, a camera's preview as a JPEG, and {"type": "moves"} or {"type": "clips"} when they change.
        In: {"do": COMMAND, ...}, with an optional "id" that comes back in {"type": "done"}."""
        ws = web.WebSocketResponse(heartbeat=20, max_msg_size=4 * 1024 * 1024)
        await ws.prepare(request)
        here = _here(request)
        await ws.send_json({"type": "info", **self.info(here)})
        self.clients[ws] = here
        self.engine.watching = len(self.clients)
        sender = asyncio.ensure_future(self._send_frames(ws, here, request.host))
        try:
            async for message in ws:
                if message.type is WSMsgType.TEXT:
                    await self._answer(ws, message.data, here)
        finally:
            sender.cancel()
            self.clients.pop(ws, None)
            self.engine.watching = len(self.clients)
            self.engine.attend()
        return ws

    async def _answer(self, ws, text: str, here: bool) -> None:
        reply = {"type": "done"}
        try:
            args = json.loads(text)
            if not isinstance(args, dict):
                raise ValueError("a message is a JSON object")
            reply["id"] = args.pop("id", None)
            reply["result"] = await self.command(str(args.pop("do", "")), args, here)
        except (ValueError, MoveError) as e:
            reply["error"] = str(e)
        if reply.get("id") is not None or "error" in reply:
            await ws.send_json(reply)

    async def _send_frames(self, ws, here: bool, host: str) -> None:
        """The newest frame each time. One that reads slowly misses some, and delays nobody.
        A camera's picture stays on this computer (`here`)."""
        shown, moves, kept, preview = b"", self.moves_changed, self.clips_changed, self.preview[0]
        try:
            while not ws.closed:
                async with self.fresh:
                    await self.fresh.wait()
                await ws.send_json({"type": "state", **self.state(here, host)})
                png = self._png()
                if png != shown:
                    shown = png
                    await ws.send_bytes(png)
                if here and preview != self.preview[0]:
                    preview = self.preview[0]
                    await ws.send_bytes(self.preview[1])
                if moves != self.moves_changed:
                    moves = self.moves_changed
                    await ws.send_json({"type": "moves", "moves": self.moves()})
                if kept != self.clips_changed:
                    kept = self.clips_changed
                    await ws.send_json({"type": "clips"})
        except (ConnectionError, RuntimeError):
            pass                            # it went away


# ---------------------------------------------------------------- helpers


async def _aside(run, *args):
    """Run something slow on another thread, while the server goes on."""
    return await asyncio.get_running_loop().run_in_executor(None, run, *args)


def _encode(image) -> bytes:
    out = io.BytesIO()
    Image.fromarray(image).save(out, "PNG", compress_level=1)
    return out.getvalue()


def _json(data, status: int = 200) -> web.Response:
    return web.json_response(data, status=status, headers=HEADERS)


async def _body(request: web.Request) -> dict:
    raw = await request.read()
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        raise ValueError("the body is not JSON") from None
    if not isinstance(data, dict):
        raise ValueError("the body is a JSON object")
    return data


def _text(args: dict, name: str) -> str:
    value = args.get(name)
    if not isinstance(value, str) or not value:
        raise ValueError(f"`{name}` is missing")
    return value


def _number(args: dict, name: str) -> float:
    value = args.get(name)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        raise ValueError(f"`{name}` must be a number")
    return float(value)


def _boolean(args: dict, name: str) -> bool:
    value = args.get(name)
    if not isinstance(value, bool):
        raise ValueError(f"`{name}` must be true or false")
    return value


def _here(request: web.Request) -> bool:
    """Whether it comes from this computer, and by one of its own names: a web site whose name
    leads here does not count."""
    return (urlsplit(f"//{request.host}").hostname or "") in LOCAL_NAMES and _is_local(request.remote)


def _is_local(address: str | None) -> bool:
    try:
        ip = ipaddress.ip_address((address or "").split("%")[0])
    except ValueError:
        return False
    return (getattr(ip, "ipv4_mapped", None) or ip).is_loopback
