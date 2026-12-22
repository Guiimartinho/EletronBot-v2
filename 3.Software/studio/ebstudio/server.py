"""The Studio's page, and its API: HTTP and a WebSocket, for the page and for any other
program (reference: ../README.md).

Who may use it: a program or a browser on this computer. Another device needs the key that
the Studio prints when it is started with --lan. A web site open in the same browser gets
nothing, since its requests carry its own Origin or Host.
"""

from __future__ import annotations

import asyncio
import hmac
import io
import ipaddress
import json
import logging
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import WSMsgType, web
from PIL import Image

from . import __version__, joints
from .apps import Apps
from .engine import Engine
from .faces import LOOKS, Face
from .moves import Library, Move, MoveError

log = logging.getLogger("ebstudio")

WEB = Path(__file__).with_name("web")
LOCAL_NAMES = {"localhost", "127.0.0.1", "::1"}
MAX_UPLOAD = 24 * 1024 * 1024
COOKIE = "ebstudio_key"
# Everything the page uses comes from the Studio itself.
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; "
                               "connect-src 'self' ws: wss: blob:; frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-cache",
}


class Studio:
    def __init__(self, engine: Engine, library: Library, key: str | None = None, apps: Apps | None = None):
        self.engine, self.library, self.key, self.apps = engine, library, key, apps or Apps()
        self.clients: set[web.WebSocketResponse] = set()
        self.fresh: asyncio.Condition | None = None
        self.png: tuple[int, bytes] = (-1, b"")
        self.portraits: dict[str, bytes] = {}
        self.moves_changed = 0
        self.preview: tuple[int, bytes] = (0, b"")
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
            "app": self._app,
        }

    # --------------------------------------------------------- commands

    def command(self, name: str, args: dict):
        """Run a command of the API; the result, or an exception that says what is wrong."""
        run = self.commands.get(name)
        if run is None:
            raise ValueError(f"no command {name!r} (there are: {', '.join(self.commands)})")
        return run(args)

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

    def _app(self, a: dict) -> None:
        chosen = {k: v for k, v in a.items() if k not in ("name", "on")}
        self.apps.switch(_text(a, "name"), bool(a.get("on")), chosen)

    def state(self) -> dict:
        return {**self.engine.state(), "apps": self.apps.state()}

    def _find(self, name: str) -> Move:
        try:
            return self.library.get(name)
        except KeyError:
            raise ValueError(f"no move {name!r}") from None

    def info(self) -> dict:
        return {"version": __version__,
                "joints": {name: {"min": joints.LIMITS[name][0], "max": joints.LIMITS[name][1]}
                           for name in joints.NAMES},
                "expressions": list(LOOKS), "moves": self.moves(), "apps": self.apps.info()}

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
            web.get("/api/ws", self._socket),
            web.post("/api/picture", self._picture),
            web.post("/api/preview", self._preview),
            web.get("/api/moves", self._moves),
            web.get("/api/moves/{name}", self._move_get),
            web.put("/api/moves/{name}", self._move_put),
            web.delete("/api/moves/{name}", self._move_delete),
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
        for ws in set(self.clients):
            await ws.close(code=1001, message=b"the Studio is closing")
        await asyncio.get_running_loop().run_in_executor(None, self.apps.close)

    # ------------------------------------------------------ who may use it

    def _allowed(self, request: web.Request) -> bool:
        origin = request.headers.get("Origin")
        if origin is not None and urlsplit(origin).netloc.lower() != request.host.lower():
            return False                    # another web site, or a page from nowhere ("null")
        if (urlsplit(f"//{request.host}").hostname or "") in LOCAL_NAMES and _is_local(request.remote):
            return True
        if self.key is None:
            return False
        given = (request.query.get("key") or request.cookies.get(COOKIE)
                 or request.headers.get("Authorization", "").removeprefix("Bearer "))
        return hmac.compare_digest(given.encode(), self.key.encode())

    @web.middleware
    async def _guard(self, request: web.Request, handler):
        if not self._allowed(request):
            return _json({"error": "not allowed: open the address that the Studio printed, with its key"}, 403)
        try:
            response = await handler(request)
        except web.HTTPException as e:
            if e.status < 400:
                raise
            return _json({"error": e.text or e.reason}, e.status)
        except (ValueError, MoveError) as e:
            return _json({"error": str(e)}, 400)
        if not response.prepared:
            response.headers.update(HEADERS)
            if self.key and request.query.get("key") == self.key:
                response.set_cookie(COOKIE, self.key, httponly=True, samesite="Strict", max_age=30 * 86400)
        return response

    # --------------------------------------------------------------- HTTP

    async def _index(self, request) -> web.StreamResponse:
        return web.FileResponse(WEB / "index.html")

    async def _info(self, request) -> web.Response:
        return _json(self.info())

    async def _state(self, request) -> web.Response:
        return _json(self.state())

    async def _post(self, request) -> web.Response:
        args = await _body(request)
        command = request.match_info["command"]
        if command == "app":                # it may wait for a program to end
            result = await asyncio.get_running_loop().run_in_executor(None, self.command, command, args)
        else:
            result = self.command(command, args)
        return _json({"ok": True, "result": result})

    async def _picture(self, request) -> web.Response:
        data = await request.read()
        seconds = float(request.query["seconds"]) if "seconds" in request.query else None
        # Decoding a long animation takes a moment: not on the server's thread.
        await asyncio.get_running_loop().run_in_executor(None, self.engine.show_picture, data, seconds)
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
        """A still picture of an expression, for the page's buttons."""
        name = request.match_info["name"]
        if name not in LOOKS:
            raise web.HTTPNotFound(text=f"no expression {name!r}")
        if name not in self.portraits:
            self.portraits[name] = _encode(Face.portrait(name))
        return web.Response(body=self.portraits[name], content_type="image/png")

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

    def _png(self) -> bytes:
        """The display's image, encoded once per frame however many are watching."""
        frame, image = self.engine.display()
        if self.png[0] != frame:
            self.png = frame, _encode(image)
        return self.png[1]

    # ---------------------------------------------------------- WebSocket

    async def _socket(self, request) -> web.StreamResponse:
        """Out: {"type": "info"}, then {"type": "state"} and the display as a PNG at every
        frame, a camera's preview as a JPEG, and {"type": "moves"} when they change. In: {"do": COMMAND, ...}, with an
        optional "id" that comes back in {"type": "done"}."""
        ws = web.WebSocketResponse(heartbeat=20, max_msg_size=4 * 1024 * 1024)
        await ws.prepare(request)
        await ws.send_json({"type": "info", **self.info()})
        self.clients.add(ws)
        sender = asyncio.ensure_future(self._send_frames(ws, _is_local(request.remote)))
        try:
            async for message in ws:
                if message.type is WSMsgType.TEXT:
                    await self._answer(ws, message.data)
        finally:
            sender.cancel()
            self.clients.discard(ws)
        return ws

    async def _answer(self, ws, text: str) -> None:
        reply = {"type": "done"}
        try:
            args = json.loads(text)
            if not isinstance(args, dict):
                raise ValueError("a message is a JSON object")
            reply["id"] = args.pop("id", None)
            command = str(args.pop("do", ""))
            if command == "app":
                loop = asyncio.get_running_loop()
                reply["result"] = await loop.run_in_executor(None, self.command, command, args)
            else:
                reply["result"] = self.command(command, args)
        except (ValueError, MoveError) as e:
            reply["error"] = str(e)
        if reply.get("id") is not None or "error" in reply:
            await ws.send_json(reply)

    async def _send_frames(self, ws, here: bool) -> None:
        """The newest frame each time. One that reads slowly misses some, and delays nobody.
        A camera's picture stays on this computer (`here`)."""
        shown, moves, preview = b"", self.moves_changed, self.preview[0]
        try:
            while not ws.closed:
                async with self.fresh:
                    await self.fresh.wait()
                await ws.send_json({"type": "state", **self.state()})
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
        except (ConnectionError, RuntimeError):
            pass                            # it went away


# ---------------------------------------------------------------- helpers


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


def _is_local(address: str | None) -> bool:
    try:
        ip = ipaddress.ip_address((address or "").split("%")[0])
    except ValueError:
        return False
    return (getattr(ip, "ipv4_mapped", None) or ip).is_loopback
