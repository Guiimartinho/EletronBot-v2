"""The page and the API: what they answer, who may use them, and the program that starts them."""
import asyncio
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import aiohttp
import numpy as np
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image

from ebstudio import __main__ as program
from ebstudio import door as doors
from ebstudio import server
from ebstudio.apps import APPS, Apps
from ebstudio.client import Client
from ebstudio.door import Door
from ebstudio.engine import Engine
from ebstudio.faces import LOOKS
from ebstudio.link import PythonLink
from ebstudio.moves import Library
from ebstudio.reflexes import REFLEXES
from ebstudio.server import WEB, Studio

NOD = {"title": "Nod", "keys": [{"t": 0, "joints": {"head": 0}}, {"t": 0.4, "joints": {"head": 10}},
                                {"t": 0.8, "joints": {"head": 0}}]}


def serve(test, tmp_path, key=None, apps=None):
    """Run the coroutine test(client, studio) against a Studio with a running engine, open to
    other devices if it has a `key`."""
    async def run():
        door = Door(0, key)
        door.url = f"http://192.0.2.7:8023/?key={key}" if key else ""
        studio = Studio(Engine("loopback", opener=lambda where, library: PythonLink()), Library(tmp_path / "moves"), door, apps)
        async with TestClient(TestServer(studio.app())) as client:
            studio.engine.start()
            try:
                await asyncio.wait_for(test(client, studio), 30)
            finally:
                studio.engine.stop()
    asyncio.run(run())


async def until(ws, wanted, seconds=8):
    """The next message for which wanted(message) is true."""
    async def look():
        while True:
            message = await ws.receive()
            data = json.loads(message.data) if isinstance(message.data, str) else message.data
            if wanted(data):
                return data
    return await asyncio.wait_for(look(), seconds)


async def soon(wanted, seconds=8):
    """Whether wanted() becomes true. The engine does what it was asked in its next frames, which
    on a busy computer take their time."""
    end = time.monotonic() + seconds
    while not wanted():
        if time.monotonic() > end:
            return False
        await asyncio.sleep(0.02)
    return True


def of(kind):
    return lambda m: isinstance(m, dict) and m["type"] == kind


def test_the_page_and_all_it_loads(tmp_path):
    async def test(client, studio):
        pages, seen = ["/"], set()
        while pages:
            path = pages.pop()
            if path in seen:
                continue
            seen.add(path)
            r = await client.get(path)
            assert r.status == 200, path
            assert "default-src 'self'" in r.headers["Content-Security-Policy"]
            if path == "/" or path.endswith((".js", ".css")) and "vendor" not in path:
                text = await r.text()
                assert not re.search(r"(src|href)=[\"']?https?://|from ['\"]https?://|@import|url\(", text), path
                pages += re.findall(r"[\"'](/web/[^\"'$]+)[\"']", text)
                folder = path.rsplit("/", 1)[0]
                for name in re.findall(r"from '\./([\w.-]+)'", text):
                    pages.append(f"{folder}/{name}")
                pages += ["/web/" + name for name in re.findall(r"from '\.\./([\w./-]+)'", text)]
        assert {"/web/js/main.js", "/web/js/scene.js", "/web/js/kinematics.js", "/web/vendor/three.min.js",
                "/web/css/studio.css", "/web/model/electronbot.glb", "/web/icon.svg"} <= seen
        served = {p.name for p in WEB.rglob("*") if p.is_file()} - {"index.html", "three.LICENSE"}
        assert served == {p.rsplit("/", 1)[1] for p in seen - {"/"}}        # and nothing is left over
    serve(test, tmp_path)


def test_the_pages_words():
    """Every word the page asks for is there."""
    words = re.sub(r": '(?:[^'\\\\]|\\\\.)*'", ": ''", (WEB / "js/i18n.js").read_text(encoding="utf-8"))
    english = words[words.index("  en: {"):words.index("  pt: {")]
    portuguese = words[words.index("  pt: {"):words.index("let words")]
    keys = [set(re.findall(r"(?:^|[\s{])'?([\w-]+)'?: ['{]", part)) - {"en", "pt"} for part in (english, portuguese)]
    assert keys[0] == keys[1]
    html = (WEB / "index.html").read_text(encoding="utf-8")
    script = (WEB / "js/main.js").read_text(encoding="utf-8")
    assert {f"{wrong}{suffix}" for wrong in ("blocked", "missing") for suffix in ("", "_help")} <= keys[0]
    asked = set(re.findall(r'data-i18n(?:-label|-placeholder)?="(\w+)"', html)) | set(re.findall(r"\bt\('(\w+)'", script))
    assert len(asked) > 40 and asked <= keys[0]
    assert set(LOOKS) <= keys[0]
    assert {m.name for m, own in Library().all()} | set(REFLEXES) <= keys[0]
    assert {"no_card", "card_full", "old_firmware", "no_robot", "not_firmware", "no_bootloader", "went_back",
            "not_back"} <= keys[0]                                                  # Refused's notes
    ids = set(re.findall(r'id="([\w-]+)"', html))
    assert set(re.findall(r"\$\('([\w-]+)'\)", script)) <= ids
    for app in APPS.values():
        assert {f"app_{app.name}", f"{app.name}_help"} <= keys[0]
        assert {name for field in app.fields for name in (f"field_{field}", f"{field}_example")} <= keys[0]
    # What the modes say of themselves is a word of the page, too.
    for program in Path(WEB).parents[2].glob("*/eb*/*.py"):
        assert set(re.findall(r"\bsay\(\"(\w+)\"", program.read_text(encoding="utf-8"))) <= keys[0], program


def test_commands_over_http(tmp_path):
    async def test(client, studio):
        info = await (await client.get("/api/info")).json()
        assert info["joints"]["body"] == {"min": -90, "max": 90} and info["expressions"] == list(LOOKS)
        assert any(m["name"] == "wave" and not m["own"] for m in info["moves"])
        for path, body in (("joints", {"body": 25}), ("face", {"expression": "happy", "look": [0.5, 0], "color": "#00ff00"}),
                           ("speak", {"level": 0.4}), ("card", {"text": "14:30", "icon": "clock", "seconds": 0.1})):
            r = await client.post(f"/api/{path}", json=body)
            assert (r.status, await r.json()) == (200, {"ok": True, "result": None}), path
        assert await soon(lambda: studio.engine.state()["joints"]["body"] == 25)
        state = await (await client.get("/api/state")).json()
        assert state["joints"]["body"] == 25 and state["expression"] == "happy" and state["color"] == "#00ff00"
        assert (await client.post("/api/center")).status == 200
        assert (await client.post("/api/play", json={"name": "yes"})).status == 200
        assert (await (await client.get("/api/state")).json())["move"]["name"] == "yes"
        assert (await client.post("/api/stop")).status == 200
        r = await client.get("/api/face.png")
        assert r.content_type == "image/png" and Image.open(io.BytesIO(await r.read())).size == (240, 240)
        r = await client.get("/api/expressions/love.png")
        assert Image.open(io.BytesIO(await r.read())).size == (240, 240)
    serve(test, tmp_path)


def test_reacting_is_a_choice_that_is_kept(tmp_path):
    settings = tmp_path / "modes.conf"

    async def test(client, studio):
        assert (await (await client.get("/api/state")).json())["reacts"]
        assert (await client.post("/api/notice", json={"event": "wave"})).status == 200
        assert await soon(lambda: studio.engine.state()["face"] == "happy")
        state = await (await client.get("/api/state")).json()
        assert state["senses"]["event"] == "wave" and state["senses"]["count"] == 1 and state["face"] == "happy"
        for body in ({}, {"on": "yes"}):
            assert (await client.post("/api/react", json=body)).status == 400
        assert (await client.post("/api/react", json={"on": False})).status == 200
        assert not (await (await client.get("/api/state")).json())["reacts"]
        for on in (False, True):
            again = Studio(Engine("loopback"), studio.library, apps=Apps(tmp_path, settings))
            assert again.engine.reacts is on
            again._react({"on": True})
    serve(test, tmp_path, apps=Apps(tmp_path, settings))


def test_what_is_wrong(tmp_path):
    async def test(client, studio):
        for method, path, body, status, words in (
                ("POST", "joints", {"nose": 1}, 400, "no joint 'nose'"),
                ("POST", "face", {"expression": "bored"}, 400, "no expression 'bored'"),
                ("POST", "face", {"look": "up"}, 400, "`look` is a list"),
                ("POST", "play", {"name": "nothing"}, 400, "no move 'nothing'"),
                ("POST", "play", {}, 400, "`name` is missing"),
                ("POST", "play", {"move": {"keys": []}}, 400, "needs `keys`"),
                ("POST", "seek", {"t": "x"}, 400, "`t` must be a number"),
                ("POST", "card", {}, 400, "a card has a `text`"),
                ("POST", "card", {"icon": "unicorn"}, 400, "no icon 'unicorn'"),
                ("POST", "robot", {"where": "moon"}, 400, "no such robot"),
                ("POST", "notice", {"event": "sneeze"}, 400, "it does not notice 'sneeze'"),
                ("POST", "explode", {}, 400, "no command 'explode'"),
                ("GET", "moves/nothing", None, 400, "no move 'nothing'"),
                ("GET", "expressions/bored.png", None, 404, "no expression"),
                ("DELETE", "moves/wave", None, 404, "no such move of yours"),
                ("PUT", "moves/Bad%20Name", NOD, 400, "bad name"),
                ("PUT", "moves/..%2Fup", NOD, 400, "bad name"),
                ("GET", "nothing", None, 405, "")):
            r = await client.request(method, f"/api/{path}", json=body)
            answer = await r.json()
            assert r.status == status and words in answer["error"], (path, answer)
        r = await client.post("/api/joints", data=b"{")
        assert r.status == 400 and "not JSON" in (await r.json())["error"]
        r = await client.post("/api/joints", data=b"[1]")
        assert r.status == 400
        r = await client.post("/api/picture", data=b"not a picture")
        assert r.status == 400 and "not an image" in (await r.json())["error"]
        assert (await client.get("/web/../server.py")).status == 404
    serve(test, tmp_path)


def test_moves_and_pictures(tmp_path):
    async def test(client, studio):
        async with client.ws_connect("/api/ws") as ws:
            await until(ws, of("info"))
            assert (await client.put("/api/moves/nod", json=NOD)).status == 200
            changed = await until(ws, of("moves"))              # every page hears of it
            assert any(m["name"] == "nod" and m["own"] for m in changed["moves"])
        assert (tmp_path / "moves" / "nod.json").is_file()
        assert (await (await client.get("/api/moves/nod")).json())["duration"] == 0.8
        assert (await client.delete("/api/moves/nod")).status == 200
        assert not any(m["own"] for m in await (await client.get("/api/moves")).json())
        out = io.BytesIO()
        Image.new("RGB", (64, 64), (0, 0, 250)).save(out, "WEBP", lossless=True)
        assert (await client.post("/api/picture?seconds=5", data=out.getvalue())).status == 200
        assert await soon(lambda: (studio.engine.display()[1] == (0, 0, 250)).all()) and studio.engine.state()["picture"]
        await client.post("/api/clear")
        await asyncio.sleep(0.1)
        assert not studio.engine.state()["picture"]
    serve(test, tmp_path)


def saved(color, kind="PNG"):
    out = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(out, kind)
    return out.getvalue()


def test_clips(tmp_path):
    async def test(client, studio):
        async def there():
            return await (await client.get("/api/clips")).json()

        async def names():
            return [clip["name"] for clip in (await there())["clips"]]

        assert await soon(lambda: studio.engine.link)
        empty = await there()
        assert empty["clips"] == [] and empty["note"] == "" and empty["card"]["free"] == empty["card"]["size"]
        async with client.ws_connect("/api/ws") as ws:
            await until(ws, of("info"))
            r = await client.post("/api/clips?event=wave&title=party.gif", data=saved((250, 0, 0)))
            assert await r.json() == {"name": "wave.ebc"}
            await until(ws, of("clips"))                                # every page hears of it
            assert await soon(lambda: (studio.engine.display()[1][..., 0] > 240).all()) and studio.engine.state()["picture"]
            await client.post("/api/face", json={"expression": "happy"})
            assert await soon(lambda: studio.engine.state()["face"] == "happy")
            r = await client.post("/api/clips?title=Feliz")             # what the display shows
            assert await r.json() == {"name": "Feliz.ebc"} and not studio.engine.state()["picture"]
            await client.post("/api/picture", data=saved((0, 250, 0)))
            assert await (await client.post("/api/clips?event=wave")).json() == {"name": "wave-2.ebc"}
            assert await names() == ["wave.ebc", "Feliz.ebc", "wave-2.ebc"]
            assert studio.state(True)["clip"] is None
            r = await client.delete("/api/clips/wave.ebc")
            assert r.status == 200 and await names() == ["Feliz.ebc", "wave-2.ebc"]
        for path, body, words, note in (
                ("clips?event=sneeze", b"", "it does not notice 'sneeze'", None),
                ("clips", b"nothing to see", "", None),
                ("clips", b"EBC1", "a clip cut short", None)):
            r = await client.post(f"/api/{path}", data=body)
            answer = await r.json()
            assert r.status == 400 and answer["error"] and words in answer["error"] and answer.get("note") == note
        r = await client.delete("/api/clips/wave.ebc")
        assert r.status == 400 and "no such clip" in (await r.json())["error"]
        studio.engine.link.card = lambda: {"size": 8, "free": 0}
        r = await client.post("/api/clips", data=saved((0, 0, 0)))
        assert r.status == 400 and (await r.json())["note"] == "card_full"
        assert await names() == ["Feliz.ebc", "wave-2.ebc"]
    serve(test, tmp_path)


def test_a_clip_on_its_way(tmp_path, monkeypatch):
    """How much of it has gone, for all to see; and the next one waits for its turn."""
    async def test(client, studio):
        assert await soon(lambda: studio.engine.link)
        robot, going, order = studio.engine.link, threading.Event(), []

        def send(name, data):
            order.append(name)
            robot.sending = 0.25
            assert going.wait(10)
            robot.sending = None
            robot.files[name] = data
        robot.send_clip = send
        both = [asyncio.ensure_future(client.post(f"/api/clips?event={event}", data=saved((9, 9, 9)))) for event in ("up", "up")]
        async with client.ws_connect("/api/ws") as ws:
            state = await until(ws, lambda m: of("state")(m) and m["clip"])
            assert state["clip"] == 0.25 and order == ["up.ebc"]
            going.set()
            await until(ws, lambda m: of("state")(m) and m["clip"] is None and len(robot.files) == 2)
        assert {(await (await r).json())["name"] for r in both} == set(order) == {"up.ebc", "up-2.ebc"}
        monkeypatch.setattr(server, "MAX_CLIP", 1000)
        r = await client.post("/api/clips", data=bytes(5000))
        assert r.status == 413 and (await r.json())["error"] == "the file is too large"
    serve(test, tmp_path)


def test_the_websocket(tmp_path):
    async def test(client, studio):
        async with client.ws_connect("/api/ws") as ws, client.ws_connect("/api/ws") as other:
            assert (await ws.receive_json())["type"] == "info"
            await ws.send_json({"do": "joints", "body": -40})
            state = await until(other, lambda m: of("state")(m) and m["joints"]["body"] == -40)
            assert state["target"]["body"] == -40
            image = await until(ws, lambda m: isinstance(m, bytes))
            assert Image.open(io.BytesIO(image)).size == (240, 240)
            await ws.send_json({"do": "record", "on": True, "id": 1})
            assert await until(ws, of("done")) == {"type": "done", "id": 1, "result": None}
            await ws.send_json({"do": "center"})
            await until(ws, lambda m: of("state")(m) and m["joints"]["body"] == 0)
            await ws.send_json({"do": "record", "on": False, "title": "Back", "id": 2})
            done = await until(ws, of("done"))
            assert done["id"] == 2 and done["result"]["name"] == "back" and len(done["result"]["keys"]) >= 2
            for text, words in (('{"do": "fly"}', "no command"), ("[]", "a JSON object"), ("{", "Expecting")):
                await ws.send_str(text)
                assert words in (await until(ws, of("done")))["error"]
        assert await soon(lambda: not studio.clients)
    serve(test, tmp_path)


def test_other_web_sites_cannot_use_it(tmp_path):
    async def test(client, studio):
        port = client.port
        here = {"Host": f"127.0.0.1:{port}"}
        for headers, status in (
                ({}, 200),
                ({"Origin": f"http://127.0.0.1:{port}", **here}, 200),
                ({"Origin": f"http://localhost:{port}", "Host": f"localhost:{port}"}, 200),
                ({"Origin": "https://evil.example"}, 403),
                ({"Origin": "null"}, 403),
                ({"Origin": f"http://localhost:{port + 1}", **here}, 403),
                ({"Host": "evil.example"}, 403),                        # a name that leads here
                ({"Host": f"evil.example:{port}", "Origin": f"http://evil.example:{port}"}, 403)):
            r = await client.post("/api/center", headers=headers)
            assert r.status == status, headers
        r = await client.get("/api/ws", headers={"Origin": "https://evil.example", "Connection": "Upgrade", "Upgrade": "websocket",
                                                 "Sec-WebSocket-Version": "13", "Sec-WebSocket-Key": "AAAAAAAAAAAAAAAAAAAAAA=="})
        assert r.status == 403
    serve(test, tmp_path)


def test_another_device_needs_the_key(tmp_path):
    async def test(client, studio):
        lan = {"Host": "192.0.2.7:8023"}
        assert (await client.get("/api/state")).status == 200           # this computer does not
        assert (await client.get("/", headers=lan)).status == 403
        assert (await client.get("/?key=wrong", headers=lan)).status == 403
        r = await client.get("/api/state", headers={**lan, "Authorization": "Bearer s3cret"})
        assert r.status == 200
        r = await client.get("/?key=s3cret", headers=lan)
        cookie = r.headers["Set-Cookie"]
        assert r.status == 200 and "HttpOnly" in cookie and "SameSite=Strict" in cookie
        value = cookie.split(";")[0]
        assert (await client.get("/api/state", headers={**lan, "Cookie": value})).status == 200
        r = await client.post("/api/center", headers={**lan, "Cookie": value, "Origin": "http://evil.example"})
        assert r.status == 403
        # And with it, it still does not start programs here, nor let others in, nor see the key.
        with_key = {**lan, "Authorization": "Bearer s3cret"}
        for command, args in (("app", {"name": "mimic", "on": True}), ("door", {"on": False}), ("door", {"on": True})):
            r = await client.post(f"/api/{command}", headers=with_key, json=args)
            assert r.status == 400 and "own computer" in (await r.json())["error"]
        r = await client.post("/api/firmware", headers=with_key, data=b"mine")      # nor puts a program in the robot
        assert r.status == 400 and "own computer" in (await r.json())["error"]
        assert (await client.get("/api/door.svg", headers=with_key)).status == 404
        away = await (await client.get("/api/state", headers=with_key)).json()
        assert away["here"] is False and away["door"] == "" and away["apps"] == {}
        assert (await (await client.get("/api/info", headers=with_key)).json())["apps"] == []
        here = await (await client.get("/api/state")).json()
        assert here["here"] is True and here["door"].endswith("?key=s3cret")
        studio.door.url = ""                                            # closed
        assert (await client.get("/api/state", headers=with_key)).status == 403
    serve(test, tmp_path, key="s3cret")


def test_on_a_server(tmp_path):
    """Open from the start, with nobody at the computer: each page shows the next device the way
    that it came by itself. It opens no other doors."""
    pytest.importorskip("segno")

    async def test(client, studio):
        studio.door.always = True
        for host in ("192.0.2.7:8023", "robot.home:8023"):
            guest = {"Host": host, "Authorization": "Bearer s3cret"}
            state = await (await client.get("/api/state", headers=guest)).json()
            assert not state["here"] and state["door"] == f"http://{host}/?key=s3cret" and state["apps"] == {}
            async with client.ws_connect("/api/ws", headers=guest) as ws:
                assert (await until(ws, of("state")))["door"] == state["door"]
            r = await client.get("/api/door.svg", headers=guest)
            assert r.status == 200 and await r.read() == Door.svg(state["door"])
            r = await client.post("/api/door", headers=guest, json={"on": False})
            assert r.status == 400 and studio.door.url
        assert (await client.get("/api/door.svg", headers={"Host": "192.0.2.7:8023"})).status == 403
    serve(test, tmp_path, key="s3cret")


def test_who_keeps_it_awake(tmp_path):
    """Pages and programs do. Strangers do not, and neither does the container's health check."""
    async def test(client, studio):
        engine = studio.engine
        engine.attended = 0.0
        assert (await client.get("/")).status == 200
        assert (await client.get("/api/state", headers={"Host": "192.0.2.7:8023"})).status == 403
        assert engine.attended == engine.watching == 0
        assert (await client.get("/api/state")).status == 200 and engine.attended
        async with client.ws_connect("/api/ws") as one, client.ws_connect("/api/ws") as two:
            await until(one, of("state"))
            await until(two, of("state"))
            assert engine.watching == 2
            engine.attended = 0.0
        assert await soon(lambda: not engine.watching and engine.attended)     # it rests a while after they leave
    serve(test, tmp_path)
    compose = (Path(program.__file__).resolve().parents[1] / "compose.yaml").read_text(encoding="utf-8")
    assert re.search(r"test: .*'http://127\.0\.0\.1:8023([^']*)'", compose).group(1) == "/"


def test_the_door(tmp_path):
    """It opens and closes with real connections, at another of this computer's own addresses."""
    async def run():
        first = doors.listen("127.0.0.1", 0)
        port = first.getsockname()[1]
        door = Door(port, "k3y", address=lambda: "127.0.0.2")
        studio = Studio(Engine("loopback", opener=lambda where, library: PythonLink()), Library(tmp_path), door)
        door.runner = web.AppRunner(studio.app())
        await door.runner.setup()
        await web.SockSite(door.runner, first).start()
        studio.engine.start()
        here = f"http://127.0.0.1:{port}"
        try:
            async with aiohttp.ClientSession() as http, aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as phone:
                async def do(on):
                    async with http.post(f"{here}/api/door", json={"on": on}) as r:
                        return r.status

                async with http.get(f"{here}/api/door.svg") as r:
                    assert r.status == 404                              # it begins closed
                assert not reachable("127.0.0.2", port)
                assert await do("yes") == 400 and not door.url
                assert await do(True) == 200 and await do(True) == 200
                assert door.url == f"http://127.0.0.2:{port}/?key=k3y"
                async with http.get(f"{here}/api/door.svg") as r:
                    assert r.content_type == "image/svg+xml" and (await r.read()).startswith(b"<svg")
                async with phone.get(door.url) as r:
                    assert r.status == 200
                away = door.url.split("?")[0]
                async with phone.ws_connect(away + "api/ws") as ws, http.ws_connect(here + "/api/ws") as mine:      # by its cookie
                    await ws.send_json({"do": "joints", "body": 15})
                    state = await until(ws, lambda m: of("state")(m) and m["joints"]["body"] == 15)
                    assert not state["here"] and not state["door"]
                    assert (await until(mine, of("state")))["door"] == door.url
                    assert await do(False) == 200
                    while (message := await asyncio.wait_for(ws.receive(), 5)).type is not aiohttp.WSMsgType.CLOSE:
                        assert message.type in (aiohttp.WSMsgType.TEXT, aiohttp.WSMsgType.BINARY)
                    assert message.data == 1008
                    assert (await until(mine, lambda m: of("state")(m) and not m["door"]))["here"]      # the page here stays
                assert not reachable("127.0.0.2", port)
                assert await do(True) == 200 and door.key != "k3y"
                async with phone.get(away) as r:
                    assert r.status == 403                              # the old key does not open it again
                assert await do(False) == 200
        finally:
            studio.engine.stop()
            await door.runner.cleanup()

    asyncio.run(asyncio.wait_for(run(), 40))


def reachable(host, port):
    with socket.socket() as s:
        return s.connect_ex((host, port)) == 0


def test_no_network():
    door = Door(8023, address=lambda: doors.NOWHERE)
    with pytest.raises(ValueError, match="not on a network"):
        asyncio.run(door.open())
    assert door.url == "" and re.fullmatch(r"[\d.]+", doors.lan_address())


def test_the_code_says_the_address():
    cv2 = pytest.importorskip("cv2")
    segno = pytest.importorskip("segno")
    door = Door(8023)
    door.url = door.at("192.168.0.123:8023")
    svg = door.svg(door.url).decode()
    # The path of the drawing, back to an image: each line of it is a run of dark modules.
    size = int(re.search(r'viewBox="0 0 (\d+) ', svg).group(1))
    image, x, y = np.full((size, size), 255, np.uint8), 0.0, 0.0
    drawing = re.search(r'<path[^>]*class="qrline"[^>]*d="([^"]+)"', svg) or re.search(r'stroke="#000"[^>]*d="([^"]+)"', svg)
    for command, numbers in re.findall(r"([Mmh])([-\d. ]+)", drawing.group(1)):
        values = [float(v) for v in numbers.replace("-", " -").split()]
        if command == "M":
            x, y = values
        elif command == "m":
            x, y = x + values[0], y + values[1]
        else:
            image[int(y), int(x):int(x + values[0])] = 0
            x += values[0]
    assert (image[2:-2, 2:-2] == np.where(np.array([list(row) for row in segno.make(door.url, error="m").matrix]), 0, 255)).all()
    text, *_ = cv2.QRCodeDetector().detectAndDecode(cv2.resize(image, None, fx=8, fy=8, interpolation=cv2.INTER_NEAREST))
    assert text == door.url
    assert Door(8023, "a key & more").at("server:80") == "http://server:80/?key=a%20key%20%26%20more"


# ----------------------------------------------------------------- program


def test_the_options(capsys, monkeypatch):
    args = program.parse([])
    assert (args.robot, args.port, args.lan, args.key, args.address, args.no_browser) == (None, 8023, False, None, "", False)
    monkeypatch.setenv("EBSTUDIO_KEY", "k3y")
    monkeypatch.setenv("EBSTUDIO_ADDRESS", "server:80")
    assert (program.parse([]).key, program.parse([]).address) == ("k3y", "server:80")
    assert program.parse(["--lan", "--key", "x", "--robot", "usb:1001:8023"]).key == "x"
    with pytest.raises(SystemExit):
        program.parse(["--robot", "moon"])
    assert "no such robot" in capsys.readouterr().err


def test_the_next_free_port():
    first = program.listen("127.0.0.1", 0)
    port = first.getsockname()[1]
    second = program.listen("127.0.0.1", port)
    try:
        assert port < second.getsockname()[1] < port + 10
        with pytest.raises(OSError, match="no free port"):
            program.listen("127.0.0.1", port, tries=1)
    finally:
        first.close()
        second.close()


@pytest.mark.parametrize("lan, address", [(False, ""), (True, ""), (True, "server:9000")])
def test_from_start_to_end(lan, address, tmp_path, capsys, monkeypatch):
    opened = []
    monkeypatch.setattr(program.webbrowser, "open", opened.append)
    args = program.parse(["--robot", "loopback", "--moves", str(tmp_path), "--address", address,
                          *(["--lan", "--key", "k3y"] if lan else [])])
    args.port = 0
    # Its default address: never the real one, which would open this computer to the network.
    monkeypatch.setattr(doors.Door.__init__, "__defaults__", (None, lambda: "127.0.0.2", "", False))

    async def use(url, studio):
        async with aiohttp.ClientSession() as http:
            for _ in range(50):
                async with http.get(url + "api/state") as r:
                    state = await r.json()
                if state["robot"]["connected"]:
                    break
                await asyncio.sleep(0.05)
            assert state["robot"]["emulated"] and studio.door.always == lan
            async with http.get(url) as r:
                assert "ElectronBot Studio" in await r.text()
            if lan:                                                     # there, wherever the others find it
                assert reachable("127.0.0.2", studio.door.site._sock.getsockname()[1])

    asyncio.run(asyncio.wait_for(program.serve(args, use), 30))
    printed = capsys.readouterr().out
    assert opened and opened[0] in printed
    assert (f"http://{address or '127.0.0.2:'}" in printed and "/?key=k3y" in printed) == lan
    host, port = re.search(r"http://([\d.]+):(\d+)/", printed).groups()
    with socket.socket() as s:                                          # it let the port go
        assert s.connect_ex((host, int(port))) != 0


def test_the_container_has_all_that_it_needs(tmp_path):
    """The Studio starts, and makes a clip, with nothing but the files that its Dockerfile puts in the container."""
    software = Path(program.__file__).resolve().parents[2]
    recipe = (software / "studio/Dockerfile").read_text(encoding="utf-8")
    for source, target in re.findall(r"^COPY (?!--from)(\S+) /(app/\S*)$", recipe, re.MULTILINE):
        if (software / source).is_dir():
            shutil.copytree(software / source, tmp_path / target, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            (tmp_path / target).mkdir(parents=True, exist_ok=True)
            shutil.copy(software / source, tmp_path / target)
    _, *command = json.loads(re.search(r"^CMD (.+)$", recipe, re.MULTILINE).group(1))
    assert command[command.index("--moves") + 1] == "/moves" and "--lan" in command
    command = [str(tmp_path / "moves") if a == "/moves" else a for a in command if a != "--lan"]
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "ELECTRONBOT_SDK")}
    with subprocess.Popen([sys.executable, *command, "--robot", "loopback", "--port", "8060"], cwd=tmp_path / "app/studio",
                          env={**env, "PYTHONUNBUFFERED": "1"}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as p:
        try:
            first = p.stdout.readline()
            studio = Client(re.search(r"http://\S+", first).group(), timeout=30)
            assert studio.wait() and b"ElectronBot Studio" in studio.request("GET", "/")
            picture = io.BytesIO()
            Image.new("RGB", (240, 240), (255, 0, 0)).save(picture, "PNG")
            assert until_true(lambda: studio.state()["robot"]["connected"])
            assert studio.keep(picture.getvalue(), title="red") in [c["name"] for c in studio.clips()["clips"]]
        finally:
            p.terminate()


def until_true(wanted, seconds=8.0):
    end = time.monotonic() + seconds
    while not wanted():
        if time.monotonic() > end:
            return False
        time.sleep(0.05)
    return True


def test_the_launcher_is_the_program():
    text = (Path(program.__file__).resolve().parents[1] / "studio.py").read_text(encoding="utf-8")
    assert "from ebstudio.__main__ import main" in text
