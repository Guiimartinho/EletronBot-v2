"""Reacting to the computer: the beat of made-up songs whose beats are known, each source with
a made-up computer, what the robot does, and the programs."""
import datetime
import json
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import ebevents.__main__ as program
from ebevents import react, sources
from ebevents.beat import RATE, Beat
from ebevents.react import DANCES, NOTICE, PANT, Reactor

ROOT = Path(program.__file__).resolve().parents[1]

# ------------------------------------------------------------------- beat


def song(tempo, seconds, drums=True, chords=True, volume=0.25, noise=0.0, seed=0):
    """(sound, the times of its beats): drums and chords, four beats to a bar."""
    rng = np.random.default_rng(seed)
    out = np.zeros(int(RATE * seconds) + 2 * RATE)

    def fade(n, t):
        return np.exp(-np.arange(n) / RATE / t)

    def put(sound, at):
        out[at:at + len(sound)] += sound[:len(out) - at]

    def tone(n, *pitches):
        t = np.arange(n) / RATE
        return sum(np.sin(2 * np.pi * p * t) for p in pitches)

    times, beat, k = [], 60 / tempo, 0
    while 0.37 + k * beat < seconds:
        times.append(0.37 + k * beat)
        i = int(times[-1] * RATE)
        if drums:
            put(tone(4000, 58) * fade(4000, 0.08) * (1.0 if k % 2 == 0 else 0.5), i)
            if k % 2:
                put((rng.normal(0, 0.5, 3000) + 0.4 * tone(3000, 190)) * fade(3000, 0.05), i)
            for half in (0, 0.5):
                put(rng.normal(0, 0.3, 1000) * fade(1000, 0.015), i + int(half * beat * RATE))
        if chords and (k % 4 == 0 or not drums):
            n = int(beat * RATE * (4 if drums else 1))
            root = [220, 174.6, 130.8, 196][k // (4 if drums else 1) % 4]
            put(0.25 * tone(n, root, 1.26 * root, 1.5 * root) * np.minimum(1, np.arange(n) / 700) * fade(n, 0.7), i)
        k += 1
    sound = out[:int(RATE * seconds)] * volume + rng.normal(0, noise, int(RATE * seconds))
    return sound.astype(np.float32), np.array(times)


def follow(sound, block=700):
    beat, got, since = Beat(), [], None
    for i in range(0, len(sound), block):
        early = beat.feed(sound[i:i + block])
        assert all(0 <= t - beat.now + block / RATE < 0.2 + block / RATE for t in early)     # a little before each one
        got += early
        if beat.playing and since is None:
            since = beat.now
    return beat, np.array(got), since


@pytest.mark.parametrize("tempo, kw", [(85, {}), (96, {}), (110, {}), (120, {}), (128, {}), (100, {"drums": False}), (120, {"drums": False}),
                                       (128, {"volume": 0.004}), (120, {"noise": 0.02})])
def test_the_beat_of_a_song(tempo, kw):
    sound, times = song(tempo, 18, **kw)
    beat, got, since = follow(sound)
    assert since < 6.5 and beat.tempo == pytest.approx(tempo, rel=0.01)
    late = got[got > 8]
    assert len(late) == pytest.approx((times > 8).sum(), abs=2)
    assert max(np.abs(times - t).min() for t in late[late < times[-1]]) < 0.04


@pytest.mark.parametrize("tempo", [160, 174])
def test_a_fast_song_is_danced_every_other_beat(tempo):
    sound, times = song(tempo, 16)
    beat, got, _ = follow(sound)
    assert beat.tempo == pytest.approx(tempo / 2, rel=0.01)
    assert max(np.abs(times - t).min() for t in got[(got > 8) & (got < times[-1])]) < 0.04


def test_what_is_not_music():
    rng = np.random.default_rng(1)
    noise = rng.normal(0, 0.05, 20 * RATE).astype(np.float32)
    # Somebody typing: clicks at uneven times.
    typing = np.zeros(20 * RATE, np.float32)
    for at in np.cumsum(rng.uniform(0.08, 0.6, 50)):
        i = int(at * RATE)
        typing[i:i + 300] += (rng.normal(0, 0.3, 300) * np.exp(-np.arange(300) / 60))[:len(typing) - i]
    for sound in (np.zeros(8 * RATE, np.float32), noise, typing):
        beat, got, since = follow(sound)
        assert since is None and len(got) == 0


def test_the_music_stops_and_changes():
    first, _ = song(120, 9)
    second, _ = song(96, 12, seed=1)
    beat, playing = Beat(), []
    whole = np.concatenate([first, np.zeros(3 * RATE, np.float32), second])
    for i in range(0, len(whole), 1024):
        beat.feed(whole[i:i + 1024])
        playing.append((beat.now, beat.playing))
    assert any(p for t, p in playing if t < 9) and not any(p for t, p in playing if 11.0 < t < 13)
    assert playing[-1][1] and beat.tempo == pytest.approx(96, rel=0.01)


# ---------------------------------------------------------------- sources


def test_presence():
    idle = [0.0]
    here = sources.Presence(minutes=1, idle=lambda: idle[0])
    assert here() == []
    idle[0] = 61
    assert here() == [("away",)] and here() == []
    idle[0] = 600
    assert here() == []
    idle[0] = 0.2
    assert here() == [("back", 10.0)] and here() == []
    assert sources.Presence.every <= 1                                      # it wakes up soon


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_presence_on_windows():
    assert 0 <= sources.idle_seconds() < 1e6


def test_presence_on_linux(monkeypatch):
    monkeypatch.setattr(sources.sys, "platform", "linux")
    monkeypatch.setattr(sources.shutil, "which", lambda name: name if name == "gdbus" else None)
    monkeypatch.setattr(sources.subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=0, stdout="(uint64 83250,)\n"))
    assert sources.idle_seconds() == 83.25
    monkeypatch.setattr(sources.shutil, "which", lambda name: None)
    with pytest.raises(sources.Unavailable, match="xprintidle"):
        sources.idle_seconds()


def test_the_hours():
    now = [datetime.datetime(2026, 12, 22, 13, 59, 58)]
    clock = sources.Clock(lambda: now[0])
    assert clock() == []
    now[0] += datetime.timedelta(seconds=3)
    assert clock() == [("hour", "14:00")] and clock() == []
    now[0] += datetime.timedelta(hours=3, minutes=20)                       # the computer was asleep: not at 17:20
    assert clock() == []


def test_meetings(tmp_path):
    pytest.importorskip("recurring_ical_events")
    path = tmp_path / "work.ics"
    path.write_bytes("""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//x//x//EN
BEGIN:VEVENT
UID:daily
SUMMARY:Reunião diária
DTSTART:20261201T123000Z
DTEND:20261201T124500Z
RRULE:FREQ=DAILY
END:VEVENT
BEGIN:VEVENT
UID:birthday
SUMMARY:Birthday
DTSTART;VALUE=DATE:20261222
END:VEVENT
END:VCALENDAR
""".replace("\n", "\r\n").encode())
    now = [datetime.datetime(2026, 12, 22, 12, 20, tzinfo=datetime.timezone.utc)]
    calendar = sources.Calendar(str(path), now=lambda: now[0])
    seen = []
    for _ in range(12 * 60 // 20):
        seen += [(event, now[0].strftime("%H:%M")) for event in calendar()]
        now[0] += datetime.timedelta(seconds=20)
    assert [e for e, _ in seen] == [("meeting", "Reunião diária", 5), ("meeting", "Reunião diária", 0)]
    assert [t for _, t in seen] == ["12:24", "12:29"] or [t for _, t in seen] == ["12:25", "12:30"]
    with pytest.raises(OSError):
        sources.Calendar(str(tmp_path / "nothing.ics"))


def test_the_computer_at_its_limit():
    percent = {"cpu": 99.0, "gpu": 10.0}
    load = sources.Load(cpu=lambda: percent["cpu"], gpu=lambda: percent["gpu"])
    events = [load() for _ in range(20)]
    assert events[5] == [("busy", "CPU", 99)] and sum(map(len, events)) == 1        # after half a minute, once
    percent["cpu"] = 20
    load()
    percent["cpu"] = 95
    assert sum(len(load()) for _ in range(6)) == 1


def test_the_battery():
    now = SimpleNamespace(percent=50, power_plugged=False)
    battery = sources.Battery(lambda: now)
    out = []
    for percent in (30, 20, 18, 10, 9, 4, 3):
        now.percent = percent
        out += battery()
    assert out == [("battery", 20), ("battery", 10), ("battery", 4)]
    now.power_plugged = True
    assert battery() == []
    now.power_plugged, now.percent = False, 15
    assert battery() == [("battery", 15)]
    with pytest.raises(sources.Unavailable):
        sources.Battery(lambda: None)


def test_the_name_in_a_notification():
    lines = """method call time=1 sender=:1.5 -> destination=:1.2 path=/org/freedesktop/Notifications; interface=org.freedesktop.Notifications; member=Notify
   string "Telegram"
   uint32 0
   string "icon"
   string "Somebody"
   string "a secret"
method call time=2 sender=:1.5 -> destination=:1.2 path=/org/freedesktop/Notifications; interface=org.freedesktop.Notifications; member=Notify
   string ""
""".splitlines()
    state = {}
    assert [n for n in (sources.app_in(line, state) for line in lines) if n] == ["Telegram", "?"]


def test_music_as_events():
    sound, times = song(120, 11)

    def blocks():
        for i in range(0, len(sound), 512):
            yield sound[i:i + 512]
        yield from (np.zeros(512, np.float32) for _ in range(4 * RATE // 512))
        raise RuntimeError("the headphones are gone")

    music = sources.Music(blocks())
    until = time.monotonic() + 20
    events = []
    while not music.error and time.monotonic() < until:
        events += music()
        time.sleep(0.01)
    events += music()
    assert events[0] == ("music", 120) and events[-1] == ("music", 0) and "headphones" in music.error
    assert sum(e[0] == "beat" for e in events) >= 9
    music.close()


# -------------------------------------------------------------- reactions


class Page:
    def __init__(self):
        self.asked = []

    def call(self, command, **args):
        self.asked.append((command, args))

    def of(self, command):
        return [args for name, args in self.asked if name == command]


def robot(language="pt"):
    page, notes, now = Page(), [], [0.0]
    return Reactor(page, language, clock=lambda: now[0], seed=1, tell=notes.append), page, notes, now


def test_it_sleeps_while_nobody_is_there():
    r, page, notes, _ = robot()
    r(("away",))
    assert page.of("play") == [{"name": "sleep"}] and notes == ["sleeping"]
    page.asked.clear()
    for event in (("notification", "Teams"), ("hour", "14:00"), ("music", 120), ("beat", 120), ("busy", "CPU", 99)):
        r(event)
    assert page.asked == []
    r(("meeting", "Projeto", 5))                                            # that one is worth it
    assert page.of("card")[0]["text"] == "Projeto"
    r(("back", 45))
    assert page.of("play")[-1] == {"name": "stretch"} and notes[-1] == "watching"


def test_what_it_shows():
    r, page, _, now = robot()
    r(("notification", "Teams"))
    r(("notification", "Teams"))                                            # again at once: enough
    r(("notification", "Slack"))
    now[0] += 30
    r(("notification", "Teams"))
    assert [c["text"] for c in page.of("card")] == ["Teams", "Slack", "Teams"]
    page.asked.clear()
    r(("meeting", "Projeto", 5))
    r(("meeting", "Projeto", 0))
    assert [c["title"] for c in page.of("card")] == ["em 5 minutos", "agora"]
    page.asked.clear()
    for event in (("busy", "GPU", 98), ("busy", "GPU", 99), ("battery", 9), ("hour", "14:00"), ("notification", "?")):
        r(event)
    assert [c["text"] for c in page.of("card")] == ["GPU 98%", "9%", "14:00", ""]
    english, page, *_ = robot("en")
    english(("meeting", "Project", 5))
    assert page.of("card")[0]["title"] == "in 5 minutes"


def test_it_dances():
    r, page, notes, _ = robot()
    r(("beat", 120))
    assert page.asked == []                                                 # there is no music yet
    r(("music", 120))
    for _ in range(40):
        r(("beat", 120))
    steps = page.of("joints")
    assert len(steps) == 40 and all(s["soft"] for s in steps) and notes == ["dancing"]
    assert len({json.dumps(s) for s in steps}) >= 5                         # more than one dance
    r(("notification", "Teams"))                                            # it shows it, and goes on dancing
    assert page.of("card") and page.of("play") == []
    r(("music", 0))
    assert page.of("joints")[-1]["body"] == 0 and notes[-1] == "watching"
    r(("beat", 120))
    assert len(page.of("joints")) == 41


def test_the_moves_are_ones_the_robot_can_make():
    from ebstudio import joints
    from ebstudio.cards import card
    from ebstudio.moves import Move
    for data in (NOTICE, PANT):
        move = Move.from_dict(data)
        assert move.pose(0) == move.pose(move.duration)
        for i in range(1, 200):
            a, b = (move.pose(move.duration * k / 200) for k in (i - 1, i))
            assert all(abs(b[j] - a[j]) * 200 / move.duration <= joints.SPEED[j] for j in b)
    for dance in DANCES:
        for body, head, left, right, roll in dance:
            pose = {"body": body, "head": head, "left_pitch": left, "right_pitch": right, "left_roll": roll, "right_roll": roll}
            assert joints.safe(pose) == pose
        # From one step to the next within half a second: a beat at 120.
        for a, b in zip(dance, dance[1:] + dance[:1]):
            assert abs(a[0] - b[0]) / joints.SPEED["body"] < 0.35 and abs(a[2] - b[2]) / joints.SPEED["left_pitch"] < 0.35
    r, page, *_ = robot()
    for event in (("notification", "Teams"), ("busy", "CPU", 99), ("battery", 5), ("hour", "14:00"), ("meeting", "x", 0)):
        r(event)
    r.finished("pytest", 0, 100)
    r.finished("make", 2, 5)
    for words in page.of("card"):
        assert card(**{k: v for k, v in words.items() if k != "seconds"}).any()
    assert [c.get("title") for c in page.of("card")][-2:] == ["pytest, 2 min", "make (2)"]


# --------------------------------------------------------------- programs


def test_the_options(capsys):
    args = program.parse([])
    assert args.sources == list(program.NAMES) and args.away == 5
    assert program.parse(["--sources", "music,clock"]).sources == ["music", "clock"]
    with pytest.raises(SystemExit):
        program.parse(["--sources", "music,smell"])
    assert "no such source: smell" in capsys.readouterr().err


def test_a_source_that_is_missing_or_breaks(monkeypatch, capsys):
    def none():
        raise sources.Unavailable("no battery here")

    monkeypatch.setattr(sources, "Battery", none)
    args = program.parse(["--sources", "battery,clock"])
    watched = program.make(args.sources, args)
    assert list(watched) == ["clock"] and "no battery here" in capsys.readouterr().out
    monkeypatch.setenv("EB_CALENDAR", "nowhere/work.ics")               # as the Studio's page gives it
    args = program.parse(["--sources", "clock"])
    assert args.calendar == "nowhere/work.ics" and list(program.make(args.sources, args)) == ["clock"]
    assert "calendar: " in capsys.readouterr().out

    class Broken:
        every, asked = 0.0, 0

        def __call__(self):
            self.asked += 1
            raise RuntimeError("oops")

    class Good:
        every = 0.0

        def __call__(self):
            return [("hour", "1:00")]

    seen, ended, broken = [], threading.Event(), Broken()

    def react_to(event):
        seen.append(event)
        if len(seen) == 5:
            ended.set()

    program.watch([broken, Good()], react_to, ended)
    assert len(seen) == 5 and broken.asked == 1                             # it is left alone for a while


@pytest.fixture
def studio():
    """A made-up Studio on the network: (address, what it was asked)."""
    asked = []

    class Server(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _answer(self, data):
            body = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self._answer({})

        def do_POST(self):
            asked.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self._answer({"ok": True, "result": None})

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", asked
    server.shutdown()


def test_the_program(studio):
    url, asked = studio
    child = subprocess.Popen([sys.executable, str(ROOT / "events.py"), "--studio", url, "--child", "--sources", "clock,load"],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    assert child.stdout.readline().strip() == "@watching"
    child.stdin.close()                                                     # the Studio is gone
    assert child.wait(15) == 0
    lost = subprocess.run([sys.executable, str(ROOT / "events.py"), "--studio", "http://127.0.0.1:9"], capture_output=True, text=True, timeout=60)
    assert lost.returncode == 2 and "start it first" in lost.stdout


@pytest.mark.parametrize("code, move", [(0, "celebrate"), (3, "sulk")])
def test_running_a_command(studio, monkeypatch, code, move, capfd):
    url, asked = studio
    monkeypatch.syspath_prepend(str(ROOT))
    monkeypatch.delitem(sys.modules, "run", raising=False)
    import run
    monkeypatch.setattr(run, "Client", lambda timeout: program.Client(url, timeout=timeout))
    assert run.main(["--en", sys.executable, "-c", f"print('hello'); raise SystemExit({code})"]) == code
    assert "hello" in capfd.readouterr().out
    assert asked[0] == ("/api/face", {"expression": "thinking"}) and asked[-1] == ("/api/play", {"name": move})
    assert asked[-2][1]["text"] == ("Done!" if code == 0 else "Failed")
    monkeypatch.setattr(run, "Client", lambda timeout: program.Client("http://127.0.0.1:9", timeout=timeout))
    assert run.main([sys.executable, "-c", f"raise SystemExit({code})"]) == code        # without the Studio, too
    assert run.main([]) == run.main(["--what"]) == 2


def test_react_words():
    assert set(react.WORDS["pt"]) == set(react.WORDS["en"])
