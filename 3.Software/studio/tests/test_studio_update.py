"""A new firmware for the robot, through the Studio: what the engine does meanwhile, what the
page is told, and what may go wrong."""
import asyncio
import struct
import threading
import time

import pytest
from aiohttp.test_utils import TestClient, TestServer

from ebstudio import client as api
from ebstudio import sdk
from ebstudio.door import Door
from ebstudio.engine import Engine
from ebstudio.link import LinkError, PythonLink, Refused
from ebstudio.moves import Library
from ebstudio.server import Studio


def firmware_of(version, program=bytes(range(256)) * 300):
    """A file with a firmware, as far as the SDK looks: a head, a program, two lists."""
    head = struct.pack("<IIHHIIBBHI", 0x96F3B83D, 0, 0x400, 4, len(program), 0, *version, 0)
    return (head.ljust(0x400, b"\0") + program + struct.pack("<HH", 0x6908, 4) +
            struct.pack("<HHHH32s", 0x6907, 40, 0x10, 32, bytes(version)))


class Updatable(PythonLink):
    """A robot whose new firmware is as slow as the test wants."""

    def __init__(self, emulated=False, fails=None):
        super().__init__()
        self.emulated, self.firmware, self.fails = emulated, "3.2.0", fails
        self.half_way, self.go_on, self.closed = threading.Event(), threading.Event(), False

    def firmware_in(self, data):
        return data.decode()

    def update(self, data):
        self.sending = 0.5
        self.half_way.set()
        assert self.go_on.wait(10)
        self.sending = None
        if self.fails:
            raise self.fails
        self.firmware = data.decode()

    def close(self):
        self.closed, self.fails = True, Refused("not connected")
        self.go_on.set()


class Update:
    """engine.update() on a thread, up to half way."""

    def __init__(self, engine, data=b"3.3.0"):
        self.result = None
        self.engine, self.robot = engine, engine.link
        self.thread = threading.Thread(target=self._run, args=(data,))
        self.thread.start()
        assert self.robot.half_way.wait(10)

    def _run(self, data):
        try:
            self.result = self.engine.update(data)
        except Refused as e:
            self.result = e

    def end(self):
        self.robot.go_on.set()
        self.thread.join(10)
        assert not self.thread.is_alive()
        return self.result


# -------------------------------------------------------------- the engine


def test_the_robot_rests_meanwhile(new_bench):
    """It gets no frames, which would wait until it has restarted, and the page goes on."""
    robot = Updatable()
    bench = new_bench(link=robot)
    engine = bench.engine
    engine.set_motors(True)
    engine.play(Library().get("dance"))
    assert bench.run(0.5)["robot"]["firmware"] == "3.2.0" and engine.updating == ""
    update = Update(engine)
    sent = robot.frames
    state = bench.run(1.0)
    assert robot.frames == sent and state["robot"]["connected"] and state["fps"] > 25
    assert not state["motors"] and state["move"] is None and state["face"] == "asleep"
    assert engine.updating == "3.3.0" and engine.sending() == 0.5
    engine.set_motors(True)                         # not now
    with pytest.raises(Refused, match="being updated"):
        engine.update(b"3.4.0")
    assert not bench.run(0.1)["motors"] and robot.frames == sent

    assert update.end() == "3.3.0" and engine.updating == "" and engine.sending() is None
    state = bench.run(0.5)
    assert robot.frames > sent and state["robot"]["firmware"] == "3.3.0"
    assert not state["motors"] and state["face"] == "neutral"       # limp, as when it was plugged in
    engine.set_motors(True)
    assert bench.run(0.1)["motors"]


def test_the_emulated_robot_goes_on(new_bench):
    """Its motors are on again, and what it noticed, counted from zero, is no news."""
    robot = Updatable(emulated=True)
    bench = new_bench(link=robot)
    robot.notice("wave")
    bench.run(8.0)
    update = Update(bench.engine)
    robot.senses = {**robot.senses, "event": None, "count": 0}
    update.end()
    state = bench.run(0.2)
    assert state["motors"] and state["move"] is None and state["face"] == "neutral"
    robot.notice("wave")
    assert bench.run(0.2)["move"] is not None       # and this is


def test_when_it_does_not_work(new_bench):
    robot = Updatable(fails=Refused("it kept the old one", "went_back"))
    bench = new_bench(link=robot)
    result = Update(bench.engine).end()
    assert isinstance(result, Refused) and result.note == "went_back"
    assert bench.engine.updating == "" and bench.run(0.1)["robot"]["firmware"] == "3.2.0"


def test_another_robot_meanwhile(new_bench):
    """Changing to another one leaves the first to itself."""
    first, second = Updatable(), PythonLink()
    bench = new_bench(link=first)
    update = Update(bench.engine)
    bench.link = second
    bench.engine.connect("loopback")
    state = bench.run(0.2)
    assert str(update.end()) == "not connected" and first.closed
    assert state["motors"] and bench.run(0.2)["motors"] and second.frames > 0
    with pytest.raises(Refused, match="without the SDK"):           # it has none
        bench.engine.update(b"")
    bench.engine.link = None
    with pytest.raises(Refused) as e:
        bench.engine.update(b"")
    assert e.value.note == "no_robot"


def test_the_studio_closes_meanwhile():
    robot = Updatable()
    engine = Engine("usb", opener=lambda where, library: robot)
    engine.start()
    while not engine.state()["robot"]["connected"]:
        time.sleep(0.01)
    update = Update(engine)
    sent = robot.frames
    engine.stop()                                   # it does not wait for the robot
    assert robot.closed and robot.frames <= sent + 1
    assert str(update.end()) == "not connected"


# ------------------------------------------------- the robot of the SDK


def test_through_the_sdk(robot, new_bench):
    engine = new_bench(link=robot).engine
    before = engine.state()["robot"]["firmware"]
    assert before.count(".") == 2 and engine.update(firmware_of((3, 14, 15))) == "3.14.15" != before
    assert engine.state()["robot"]["firmware"] == "3.14.15"
    engine.tick(200.0)
    assert engine.state()["robot"]["connected"] and engine.state()["motors"]
    with pytest.raises(Refused) as e:
        engine.update(b"GIF89a")
    assert e.value.note == "not_firmware" and engine.updating == ""


def test_why_not(robot, monkeypatch):
    electronbot = sdk.module("electronbot")

    def fails_with(code):
        def fail(*args):
            raise electronbot.RobotError(code, "no")
        return fail
    for code, note in ((electronbot.ERR_INVALID, "not_firmware"), (electronbot.ERR_NOT_SUPPORTED, "no_bootloader"),
                       (electronbot.ERR_FIRMWARE, "went_back"), (electronbot.ERR_TIMEOUT, "not_back"),
                       (electronbot.ERR_DISCONNECTED, "")):
        monkeypatch.setattr(robot.bot, "update", fails_with(code))
        with pytest.raises(LinkError) as e:
            robot.update(b"")
        assert e.value.note == note
    # The original firmware does not say its version.
    monkeypatch.setattr(robot.bot, "firmware", fails_with(electronbot.ERR_NOT_SUPPORTED))
    assert robot._version() == ""


# -------------------------------------------------------------- the server


def serve(test, tmp_path, robot):
    async def run():
        studio = Studio(Engine("loopback", opener=lambda where, library: robot), Library(tmp_path / "moves"), Door(0))
        async with TestClient(TestServer(studio.app())) as client:
            studio.engine.start()
            try:
                while not studio.engine.state()["robot"]["connected"]:
                    await asyncio.sleep(0.01)
                await asyncio.wait_for(test(client, studio), 30)
            finally:
                await asyncio.get_running_loop().run_in_executor(None, studio.engine.stop)
    asyncio.run(run())


def test_the_page_follows_it(tmp_path):
    robot = Updatable()

    async def test(client, studio):
        async def state():
            return await (await client.get("/api/state")).json()

        assert (await state())["update"] is None
        update = asyncio.ensure_future(client.post("/api/firmware", data=b"3.3.0"))
        while (await state())["update"] != {"version": "3.3.0", "sent": 0.5}:
            await asyncio.sleep(0.01)
        # A clip waits for its turn.
        clip = asyncio.ensure_future(client.post("/api/clips?event=wave"))
        await asyncio.sleep(0.2)
        now = await state()
        assert now["clip"] is None and now["update"] and not robot.files and not clip.done()
        robot.go_on.set()
        assert await (await update).json() == {"version": "3.3.0"}
        assert await (await clip).json() == {"name": "wave.ebc"}
        assert (await state())["update"] is None

        robot.fails = Refused("the robot kept the firmware it had", "went_back")
        r = await client.post("/api/firmware", data=b"3.4.0")
        assert (r.status, await r.json()) == (400, {"error": "the robot kept the firmware it had", "note": "went_back"})
        studio.closing.set()
        r = await client.post("/api/firmware", data=b"3.4.0")
        assert r.status == 400 and "closing" in (await r.json())["error"]
    serve(test, tmp_path, robot)


def test_from_a_program(tmp_path, robot):
    """ebstudio.client, a real server and the SDK's emulated robot."""
    async def test(client, studio):
        def program():
            c = api.Client(str(client.make_url("/")), timeout=60)
            try:
                with pytest.raises(api.StudioError, match="not a firmware"):
                    c.update(b"nothing")
                return c.update(firmware_of((3, 3, 1))), c.state()["robot"]["firmware"]
            finally:
                c.close()
        assert await asyncio.get_running_loop().run_in_executor(None, program) == ("3.3.1", "3.3.1")
    serve(test, tmp_path, robot)
