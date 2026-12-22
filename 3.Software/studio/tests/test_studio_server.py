"""The page and the API: what they answer, who may use them, and the program that starts them."""
import asyncio
import io
import json
import re
import socket
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image

from ebstudio import __main__ as program
from ebstudio.apps import APPS
from ebstudio.engine import Engine
from ebstudio.faces import LOOKS
from ebstudio.link import PythonLink
from ebstudio.moves import Library
from ebstudio.server import WEB, Studio

NOD = {"title": "Nod", "keys": [{"t": 0, "joints": {"head": 0}}, {"t": 0.4, "joints": {"head": 10}},
                                {"t": 0.8, "joints": {"head": 0}}]}


def serve(test, tmp_path, key=None):
    """Run the coroutine test(client, studio) against a Studio with a running engine."""
    async def run():
        studio = Studio(Engine("loopback", opener=lambda where, library: PythonLink()), Library(tmp_path / "moves"), key)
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
    assert {m.name for m, own in Library().all()} <= keys[0]
    ids = set(re.findall(r'id="([\w-]+)"', html))
    assert set(re.findall(r"\$\('([\w-]+)'\)", script)) <= ids
    for app in APPS.values():
        assert {f"app_{app.name}", f"{app.name}_help"} <= keys[0]


def test_commands_over_http(tmp_path):
    async def test(client, studio):
        info = await (await client.get("/api/info")).json()
        assert info["joints"]["body"] == {"min": -90, "max": 90} and info["expressions"] == list(LOOKS)
        assert any(m["name"] == "wave" and not m["own"] for m in info["moves"])
        for path, body in (("joints", {"body": 25}), ("face", {"expression": "happy", "look": [0.5, 0], "color": "#00ff00"}),
                           ("speak", {"level": 0.4}), ("card", {"text": "14:30", "icon": "clock", "seconds": 0.1})):
            r = await client.post(f"/api/{path}", json=body)
            assert (r.status, await r.json()) == (200, {"ok": True, "result": None}), path
        await asyncio.sleep(0.8)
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
        await asyncio.sleep(0.2)
        assert studio.engine.state()["picture"] and (studio.engine.display()[1] == (0, 0, 250)).all()
        await client.post("/api/clear")
        await asyncio.sleep(0.1)
        assert not studio.engine.state()["picture"]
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
            await asyncio.sleep(0.6)
            await ws.send_json({"do": "record", "on": False, "title": "Back", "id": 2})
            done = await until(ws, of("done"))
            assert done["id"] == 2 and done["result"]["name"] == "back" and len(done["result"]["keys"]) >= 2
            for text, words in (('{"do": "fly"}', "no command"), ("[]", "a JSON object"), ("{", "Expecting")):
                await ws.send_str(text)
                assert words in (await until(ws, of("done")))["error"]
        await asyncio.sleep(0.1)
        assert not studio.clients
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
    serve(test, tmp_path, key="s3cret")


# ----------------------------------------------------------------- program


def test_the_options(capsys):
    args = program.parse([])
    assert (args.robot, args.port, args.lan, args.key, args.no_browser) == (None, 8023, False, None, False)
    assert program.parse(["--key", "x"]).key is None                    # only with --lan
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
        with pytest.raises(SystemExit, match="no free port"):
            program.listen("127.0.0.1", port, tries=1)
    finally:
        first.close()
        second.close()
    assert re.fullmatch(r"[\d.]+", program.lan_address())


@pytest.mark.parametrize("lan", [False, True])
def test_from_start_to_end(lan, tmp_path, capsys, monkeypatch):
    opened = []
    monkeypatch.setattr(program.webbrowser, "open", opened.append)
    args = program.parse(["--robot", "loopback", "--moves", str(tmp_path), *(["--lan", "--key", "k3y"] if lan else [])])
    args.port = 0

    async def use(url, studio):
        import aiohttp
        async with aiohttp.ClientSession() as http:
            for _ in range(50):
                async with http.get(url + "api/state") as r:
                    state = await r.json()
                if state["robot"]["connected"]:
                    break
                await asyncio.sleep(0.05)
            assert state["robot"]["emulated"]
            async with http.get(url) as r:
                assert "ElectronBot Studio" in await r.text()

    asyncio.run(asyncio.wait_for(program.serve(args, use), 30))
    printed = capsys.readouterr().out
    assert opened and opened[0] in printed
    assert ("?key=k3y" in printed) == lan
    host, port = re.search(r"http://([\d.]+):(\d+)/", printed).groups()
    with socket.socket() as s:                                          # it let the port go
        assert s.connect_ex((host, int(port))) != 0


def test_the_launcher_is_the_program():
    text = (Path(program.__file__).resolve().parents[1] / "studio.py").read_text(encoding="utf-8")
    assert "from ebstudio.__main__ import main" in text
