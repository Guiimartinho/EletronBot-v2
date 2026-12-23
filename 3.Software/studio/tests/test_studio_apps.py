"""The programs that the Studio starts, and the client they use."""
import asyncio
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from aiohttp import web

from ebstudio import apps, client
from ebstudio.apps import App, Apps, Runner
from ebstudio.engine import Engine
from ebstudio.link import PythonLink
from ebstudio.moves import Library
from ebstudio.server import Studio

STUDIO = Path(client.__file__).resolve().parents[1]
GOOD = f"""
import sys, time
sys.path.insert(0, {str(STUDIO)!r})
from ebstudio.client import leash, say
print("arguments", *sys.argv[1:])
ended = leash()
say("following")
ended.wait(20)
open("ended", "w").write("by itself")
"""


def until(true, seconds=8.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if true():
            return True
        time.sleep(0.02)
    return False


def make(tmp_path, code, needs=(), options=None) -> Runner:
    folder = tmp_path / "toy"
    folder.mkdir(exist_ok=True)
    (folder / "toy.py").write_text(code, encoding="utf-8")
    return Runner(App("toy", "toy", "toy.py", needs, options or {}), tmp_path)


def test_a_program_from_start_to_end(tmp_path):
    toy = make(tmp_path, GOOD, options={"camera": ("0", "demo")})
    assert not toy.running and toy.missing() == ""
    toy.start("http://127.0.0.1:1/", {"camera": "demo"})
    assert toy.running and toy.note in ("starting", "following")
    assert until(lambda: toy.note == "following")
    assert toy.lines[0] == "arguments --studio http://127.0.0.1:1/ --child --camera demo"
    process = toy.process
    toy.start("http://127.0.0.1:1/", {})                # already there: the same one
    assert toy.process is process
    toy.stop()
    assert not toy.running and toy.note == "" and process.returncode == 0
    assert (tmp_path / "toy" / "ended").read_text() == "by itself"
    toy.stop()                                          # nothing to stop


def test_what_may_be_wrong_with_a_program(tmp_path):
    toy = make(tmp_path, GOOD, options={"camera": ("0",)})
    with pytest.raises(ValueError, match="no such camera"):
        toy.start("", {"camera": "0; rm -rf"})
    with pytest.raises(ValueError, match="no such speed"):
        toy.start("", {"speed": "9"})
    with pytest.raises(ValueError, match="no such camera"):
        toy.start("", {"camera": "0,0"})                # only one
    toy.app = App("toy", "toy", "toy.py", (), {"what": ("a", "b", "c")}, ("what",))
    with pytest.raises(ValueError, match="no such what"):
        toy.start("", {"what": "a,d"})
    assert not toy.running
    toy = make(tmp_path, GOOD, needs=("json", "a_module_that_is_not_there"))
    assert toy.missing() == "pip install -r 3.Software/toy/requirements.txt"
    with pytest.raises(ValueError, match="pip install"):
        toy.start("", {})
    # One that breaks says why, and stays off.
    toy = make(tmp_path, "raise SystemExit('the camera is on fire')")
    toy.start("", {})
    assert until(lambda: not toy.running and toy.note == "the camera is on fire")
    toy = make(tmp_path, "print('@no_camera', flush=True); raise SystemExit(1)")
    toy.start("", {})
    assert until(lambda: not toy.running and toy.note == "no_camera")


def test_a_program_that_does_not_end_is_ended(tmp_path):
    toy = make(tmp_path, "import time\nprint('@following', flush=True)\ntime.sleep(60)")
    toy.start("", {})
    assert until(lambda: toy.note == "following")
    process = toy.process
    start = time.monotonic()
    toy.stop(seconds=0.5)
    assert process.poll() is not None and time.monotonic() - start < 5


def test_the_apps_there_are(tmp_path, monkeypatch):
    monkeypatch.setitem(apps.APPS, "toy", App("toy", "toy", "toy.py", (), {}))
    make(tmp_path, GOOD)
    some = Apps(tmp_path)
    assert [a["name"] for a in some.info()] == ["toy"]   # the others' folders are not here
    assert some.state() == {}
    some.switch("toy", True, {})
    assert until(lambda: some.state() == {"toy": {"on": True, "note": "following"}})
    with pytest.raises(ValueError, match="no app 'x'"):
        some.switch("x", True, {})
    some.close()
    assert some.state() == {}


def test_each_app_is_where_it_says():
    for app in apps.APPS.values():
        folder = apps.SOFTWARE / app.folder
        assert (folder / app.script).is_file() and (folder / "requirements.txt").is_file()


# ------------------------------------------------------------------ client


@pytest.fixture
def server(tmp_path):
    """A Studio on a thread: (address, Studio, a function that stops the server and one that starts it again)."""
    engine = Engine("loopback", opener=lambda where, library: PythonLink())
    studio = Studio(engine, Library(tmp_path / "moves"), apps=Apps(tmp_path))
    engine.start()
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    now = {}

    def run():
        async def serve():
            runner = web.AppRunner(studio.app())
            await runner.setup()
            await web.TCPSite(runner, "127.0.0.1", port).start()
            now["loop"], now["end"] = asyncio.get_running_loop(), asyncio.Event()
            now["ready"].set()
            await now["end"].wait()
            await runner.cleanup()
        asyncio.run(serve())

    def start():
        now["ready"] = threading.Event()
        now["thread"] = threading.Thread(target=run)
        now["thread"].start()
        assert now["ready"].wait(10)

    def stop():
        now["loop"].call_soon_threadsafe(now["end"].set)
        now["thread"].join(15)

    start()
    yield f"http://127.0.0.1:{port}", studio, stop, start
    if now["thread"].is_alive():
        stop()
    engine.stop()


def test_the_client(server):
    url, studio, stop, start = server
    c = client.Client(url)
    assert c.wait(5)
    assert c.call("joints", body=20) is None
    assert until(lambda: c.state()["joints"]["body"] == 20)
    assert "wave" in [m["name"] for m in c.info()["moves"]]
    with pytest.raises(client.StudioError, match="no joint 'nose'"):
        c.call("joints", nose=1)
    with pytest.raises(client.StudioError, match="not an image"):
        c.picture(b"x", seconds=2)
    c.preview(b"\xff\xd8 a picture")
    assert studio.preview == (1, b"\xff\xd8 a picture")
    with pytest.raises(client.StudioError, match="JPEG"):
        c.preview(b"something else")
    # The Studio is closed and opened again: the same client goes on.
    stop()
    with pytest.raises(OSError):
        c.call("center")
    assert not c.wait(0.3)
    start()
    assert c.wait(5) and c.call("center") is None
    c.close()
    assert c.state()["motors"]


def test_where_the_studio_is(server, monkeypatch, capsys):
    url, studio, *_ = server
    c = client.Client("http://192.0.2.7:8023/?key=a%20key")                 # as its page shows it
    assert (c.host, c.port, c.headers) == ("192.0.2.7", 8023, {"Authorization": "Bearer a key"})
    assert client.Client("http://192.0.2.7/?key=old", "new").headers == {"Authorization": "Bearer new"}
    monkeypatch.delenv("EBSTUDIO_URL", raising=False)
    assert (client.Client().host, client.Client().port, client.Client().headers) == ("127.0.0.1", 8023, {})
    assert not client.Client("http://127.0.0.1:9").ready(0.1) and "start it first" in capsys.readouterr().out
    # On another computer it asks for the key.
    monkeypatch.setattr("ebstudio.server._is_local", lambda address: False)
    studio.door.url, studio.door.key = "http://192.0.2.7/", "k3y"
    monkeypatch.setenv("EBSTUDIO_URL", url)
    assert not client.Client().ready() and "it needs the Studio's key (--key)" in capsys.readouterr().out
    monkeypatch.setenv("EBSTUDIO_URL", url + "/?key=k3y")
    assert client.Client().ready() and capsys.readouterr().out == ""


def test_a_camera_picture_goes_only_to_pages_on_this_computer(server, monkeypatch):
    import aiohttp

    from ebstudio import server as module
    url, studio, *_ = server
    here = {"now": True}
    monkeypatch.setattr(module, "_is_local", lambda address: here["now"])
    studio.door.url, studio.door.key = "http://192.0.2.7/", "k"

    async def pictures(local):
        got = []
        async with aiohttp.ClientSession() as http:
            here["now"] = local
            async with http.ws_connect(url + "/api/ws?key=k") as ws:
                await ws.receive_json()
                client.Client(url, key="k").preview(b"\xff\xd8 someone")
                try:
                    while len(got) < 60:
                        message = await ws.receive(timeout=2)
                        if message.type is aiohttp.WSMsgType.BINARY:
                            got.append(message.data[:2])
                        elif message.type is not aiohttp.WSMsgType.TEXT:
                            break
                        if b"\xff\xd8" in got:
                            break
                except asyncio.TimeoutError:
                    pass
        return got

    assert b"\xff\xd8" in asyncio.run(pictures(True))
    seen = asyncio.run(pictures(False))
    assert seen and b"\xff\xd8" not in seen


def test_a_camera_picture_does_not_leave_this_computer(monkeypatch):
    """Not even when the Studio is on another one."""
    asked = []
    monkeypatch.setattr(client.Client, "request", lambda self, *a: asked.append(self.host))
    for url in ("http://192.0.2.7:8023", "server:8023", "http://127.0.0.1:8023", client.URL, "localhost:8023"):
        client.Client(url, key="k").preview(b"\xff\xd8 me")
    assert asked == ["127.0.0.1", "127.0.0.1", "localhost"]


def test_the_page_starts_and_stops_them(server, tmp_path, monkeypatch):
    url, studio, *_ = server
    c = client.Client(url)
    monkeypatch.setitem(apps.APPS, "toy", App("toy", "toy", "toy.py", (), {}))
    make(tmp_path, GOOD)
    studio.apps = Apps(tmp_path)
    studio.apps.url = url
    assert c.info()["apps"] == [{"name": "toy", "missing": "", "options": {}, "several": [], "fields": {}}]
    c.call("app", name="toy", on=True)
    assert until(lambda: c.state()["apps"].get("toy") == {"on": True, "note": "following"})
    c.call("app", name="toy", on=False)
    assert c.state()["apps"] == {}
    with pytest.raises(client.StudioError, match="no app"):
        c.call("app", name="nothing", on=True)


def test_a_program_that_ends_by_itself():
    """With its input still open: Python must not crash because of the thread that watches it."""
    code = f"import sys; sys.path.insert(0, {str(STUDIO)!r}); from ebstudio.client import leash, say; leash(); say('no_camera'); sys.exit(3)"
    for _ in range(5):
        with subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as p:
            assert (p.wait(20), p.stdout.read().split()) == (3, [b"@no_camera"])


def test_what_the_user_writes(tmp_path):
    code = """
import os, sys
print("arguments", *sys.argv[1:])
print("written", os.environ.get("EB_BROKER"), os.environ.get("EB_PASSWORD"), os.environ.get("EB_USER"))
"""
    toy = make(tmp_path, code)
    toy.app = toy.app._replace(fields={"broker": "text", "user": "text", "password": "password"})
    kept = tmp_path / "data" / "modes.conf"

    def these() -> Apps:
        it = Apps(tmp_path, kept)
        it.runners = {"toy": toy}
        return it

    some = these()
    assert some.info()[0]["fields"]["broker"] == {"type": "text", "set": False, "value": ""}
    some.switch("toy", True, {"broker": "10.0.0.2", "user": "", "password": "s3cret"})
    assert until(lambda: len(toy.lines) == 2)
    # Never in the command line; and what is empty is as if it were not there.
    assert toy.lines[0] == "arguments --studio  --child" and toy.lines[1] == "written 10.0.0.2 s3cret None"
    some.switch("toy", False, {})
    # They are kept, and the password is never shown.
    again = these()
    assert "s3cret" not in json.dumps(again.info())
    assert again.info()[0]["fields"] == {"broker": {"type": "text", "set": True, "value": "10.0.0.2"}, "user": {"type": "text", "set": False, "value": ""},
                                         "password": {"type": "password", "set": True, "value": ""}}
    if os.name == "posix":
        assert kept.stat().st_mode & 0o777 == 0o600
    again.switch("toy", True, {"user": "ana"})
    assert until(lambda: len(toy.lines) == 2) and toy.lines[1] == "written 10.0.0.2 s3cret ana"
    for wrong in ({"user": 5}, {"user": "a\nb"}, {"user": "x" * 2000}):
        with pytest.raises(ValueError, match="`user` must be a line of text"):
            again.switch("toy", True, wrong)
    toy.stop()
    kept.write_text("{", encoding="utf-8")                              # spoilt: it begins again
    assert these().settings.values == {}


def test_say_and_leash(monkeypatch, capsys):
    client.say("following")
    assert capsys.readouterr().out == "@following\n"

    class Input:
        def __init__(self):
            self.go = threading.Event()
            self.buffer = self.raw = self

        def read(self, n):
            self.go.wait(5)
            return b""

    fake = Input()
    monkeypatch.setattr(sys, "stdin", fake)
    ended = client.leash()
    assert not ended.wait(0.1)
    fake.go.set()
    assert ended.wait(5)
