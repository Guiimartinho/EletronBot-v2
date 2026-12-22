"""The Python binding against the real SDK library and its emulated robot.

The library is $ELECTRONBOT_SDK when that is set (the CI builds the SDK
once, with USB); otherwise these tests build a small one, without USB, with
CMake in a temporary folder, and are skipped if there is no CMake or no C
compiler.
"""
import ctypes
import importlib.util
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
from pathlib import Path

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.dirname(HERE) not in sys.path:
    sys.path.insert(0, os.path.dirname(HERE))

import electronbot as eb  # noqa: E402


def _run(cmd):
    done = subprocess.run(cmd, capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr


@pytest.fixture(scope="session")
def library(tmp_path_factory):
    if os.environ.get("ELECTRONBOT_SDK"):
        found = eb.find_library()
        assert found, f"no {eb.LIBRARY_NAME} in ELECTRONBOT_SDK={os.environ['ELECTRONBOT_SDK']}"
        return found
    cmake = shutil.which("cmake")
    if cmake is None:
        pytest.skip("no CMake to build the SDK")
    build = tmp_path_factory.mktemp("sdk-build")
    rc, out = _run([cmake, "-S", eb.SDK_DIR, "-B", str(build), "-DEB_WITH_LIBUSB=OFF",
                    "-DEB_BUILD_TESTS=OFF", "-DEB_BUILD_CLI=OFF"])
    if rc != 0:
        pytest.skip(f"CMake found no C compiler:\n{out[-2000:]}")
    rc, out = _run([cmake, "--build", str(build), "--config", "Release"])
    assert rc == 0, out[-4000:]
    found = eb.find_library(str(build))
    assert found, f"the build made no {eb.LIBRARY_NAME}"
    return found


@pytest.fixture
def bot(library):
    with eb.Robot("loopback", library=library) as robot:
        yield robot


def pattern(seed):
    """A frame whose bytes are all different from their neighbours'."""
    period = bytes((i * 7 + seed) & 0xFF for i in range(768))
    return period * (eb.FRAME_BYTES // len(period))


def test_the_library_is_found_and_reports_its_version(library, monkeypatch):
    header = open(os.path.join(eb.SDK_DIR, "src", "eb_internal.h"), encoding="utf-8").read()
    assert f'#define EB_VERSION "{eb.version(library)}"' in header
    assert eb.find_library(library) == library
    monkeypatch.setenv("ELECTRONBOT_SDK", os.path.dirname(library))
    assert eb.find_library() == library


def test_a_missing_library_says_how_to_build_it(tmp_path, monkeypatch):
    with pytest.raises(FileNotFoundError, match="cmake -B build"):
        eb.load_library(str(tmp_path))
    monkeypatch.setenv("ELECTRONBOT_SDK", str(tmp_path))
    assert eb.find_library() is None


def test_a_frame_reaches_the_robot(bot):
    image = pattern(1)
    bot.set_image(image)
    bot.set_joints([1, 2, 3, 4, 5, 6], enable=True)
    bot.sync()
    bot.wait()
    received, extra = bot.loopback_received()
    assert received == image
    assert extra[0] == 1
    assert bot.frames == 1
    assert bot.connected


def test_numpy_images_go_row_by_row(bot):
    np = pytest.importorskip("numpy")
    image = np.frombuffer(pattern(2), np.uint8).reshape(240, 240, 3)
    mirrored = image[:, ::-1]           # not contiguous
    bot.set_image(mirrored)
    bot.sync()
    bot.wait()
    received, _ = bot.loopback_received()
    assert received == mirrored.tobytes()


def test_joints_follow_the_set_points(bot):
    bot.set_joints([10, -10, 20, -20, 30, -30], enable=True)
    bot.sync()
    bot.sync()          # the move shows in the next frame's status
    bot.wait()
    assert bot.joints() == pytest.approx([10, -10, 20, -20, 30, -30])
    assert len(bot.extra()) == eb.EXTRA_BYTES


def test_raw_extra_bytes(bot):
    bot.set_extra(b"\x05\x06")
    bot.sync()
    bot.wait()
    _, extra = bot.loopback_received()
    assert extra[:2] == b"\x05\x06"


def test_the_hold_time_and_the_joints_health(bot):
    assert bot.health() is None                     # nothing said yet
    bot.set_hold(1.5)
    bot.sync()
    bot.wait()
    assert bot.health() == {"blocked": [], "missing": [], "parked": False}
    _, extra = bot.loopback_received()
    assert extra[25:27] == bytes([0xEB, 15])
    with pytest.raises(eb.RobotError) as e:
        bot.set_hold(60)
    assert e.value.code == eb.ERR_INVALID


def test_the_health_bits_are_joint_numbers(bot, monkeypatch):
    class Library:
        def eb_get_health(self, handle, blocked, missing, parked):
            blocked.value, missing.value, parked.value = 0b100001, 0b000110, 1
            return eb.OK

        def __getattr__(self, name):
            return getattr(real, name)

    real = bot._lib
    monkeypatch.setattr(bot, "_lib", Library())
    assert bot.health() == {"blocked": [1, 6], "missing": [2, 3], "parked": True}


def test_what_the_robot_notices(bot):
    assert bot.senses() is None                     # nothing said yet
    bot.sync()
    bot.wait()
    assert bot.senses() == {"event": None, "count": 0, "held": False, "accel": [0, 0, 1], "gestures": True, "motion": True}
    for number, (event, held) in enumerate((("wave", False), ("picked_up", True), ("shaken", True), ("put_down", False)), 1):
        bot.loopback_notice(event)
        bot.sync()
        bot.wait()
        said = bot.senses()
        assert (said["event"], said["count"], said["held"]) == (event, number, held)
    for wrong in (None, "sneeze"):
        with pytest.raises(ValueError):
            bot.loopback_notice(wrong)


def test_the_events_have_the_same_names_in_c(library):
    lib = eb.load_library(library)
    assert [lib.eb_event_name(i).decode() or None for i in range(len(eb.EVENTS) + 1)] == [*eb.EVENTS, None]


def test_the_robots_firmware_and_card(bot):
    assert re.fullmatch(r"\d+\.\d+\.\d+", bot.firmware())
    assert bot.card() == {"size": 256 * 1024, "free": 256 * 1024}
    assert bot.clips() == []


def clip_of(*seeds):
    """A clip with a picture per seed, of a second each."""
    np = pytest.importorskip("numpy")
    import ebclip

    pictures = [np.frombuffer(pattern(seed), np.uint8).reshape(eb.HEIGHT, eb.WIDTH, 3) for seed in seeds]
    return ebclip.encode(pictures, len(pictures) * [1000])


def test_clips_go_to_the_card(bot):
    clip = clip_of(1, 2)
    bot.send_clip("wave-2.ebc", clip)
    bot.send_clip("My party (1).ebc", clip)
    assert bot.clips() == [{"name": "wave-2.ebc", "size": len(clip), "event": "wave"},
                           {"name": "My party (1).ebc", "size": len(clip), "event": None}]
    assert bot.card()["free"] < bot.card()["size"]

    # The same name: a new one in its place.
    still = clip_of(1)
    bot.send_clip("wave-2.ebc", bytearray(still))
    assert {c["name"]: c["size"] for c in bot.clips()} == {"wave-2.ebc": len(still), "My party (1).ebc": len(clip)}

    bot.remove_clip("wave-2.ebc")
    bot.remove_clip("My party (1).ebc")
    assert bot.clips() == [] and bot.card()["free"] == bot.card()["size"]


def test_clips_while_frames_go_out(bot):
    clip = clip_of(3)
    done = threading.Event()

    def frames():
        while not done.is_set():
            bot.sync()

    sender = threading.Thread(target=frames)
    sender.start()
    try:
        for n in range(5):
            bot.send_clip(f"near-{n}.ebc", clip)
        assert [c["event"] for c in bot.clips()] == 5 * ["near"]
    finally:
        done.set()
        sender.join()
    bot.wait()


@pytest.mark.parametrize("name", ["", "wave", "wave.gif", "../wave.ebc", "a/b.ebc", ".ebc", "olá.ebc", "a\0.ebc",
                                  "w" * 52 + ".ebc"])
def test_names_the_card_does_not_take(bot, name):
    with pytest.raises(eb.RobotError) as e:
        bot.send_clip(name, clip_of(4))
    assert e.value.code == eb.ERR_INVALID and str(e.value)
    assert bot.clips() == []


def test_what_is_wrong_with_a_clip(bot):
    with pytest.raises(eb.RobotError) as e:
        bot.send_clip("wave.ebc", b"GIF89a, and not a clip")
    assert e.value.code == eb.ERR_INVALID and "clip" in str(e.value)
    with pytest.raises(eb.RobotError) as e:
        bot.remove_clip("wave.ebc")
    assert e.value.code == eb.ERR_NO_CLIP and "wave.ebc" in str(e.value)
    assert bot.clips() == [] and bot.sending is None


def firmware_of(version, build=b"\x12\x34\x56\x78"):
    """A file with a firmware, as far as the SDK looks: a head, a program, two lists."""
    program = pattern(sum(version))[:90000]
    head = struct.pack("<IIHHIIBBHI", 0x96F3B83D, 0, 0x400, 24, len(program), 0, *version, 0)
    return (head.ljust(0x400, b"\0") + program + struct.pack("<HHHH16x", 0x6908, 24, 0x75, 16) +
            struct.pack("<HHHH32s", 0x6907, 40, 0x10, 32, build))


def test_a_new_firmware(bot):
    new = firmware_of((3, 14, 15))
    assert eb.firmware_version(new) == "3.14.15"
    bot.send_clip("wave.ebc", clip_of(1))
    assert bot.firmware() != "3.14.15" and bot.sending is None
    done = threading.Event()
    seen = []

    def frames():
        while not done.is_set():
            bot.sync()
            seen.append(bot.sending)

    sender = threading.Thread(target=frames)
    sender.start()
    try:
        bot.update(bytearray(new))
    finally:
        done.set()
        sender.join()
    bot.wait()
    assert bot.firmware() == "3.14.15" and bot.connected and bot.sending is None
    assert bot.clips()[0]["name"] == "wave.ebc"
    assert any(s is not None for s in seen)         # it can be followed
    bot.update(new)                                 # it has it: nothing happens


IMGTOOL = os.environ.get("EB_IMGTOOL", "")


@pytest.mark.skipif(not os.path.isfile(IMGTOOL), reason="no $EB_IMGTOOL, the bootloader's tool that signs firmwares")
def test_a_file_that_the_bootloaders_tool_made(bot, tmp_path):
    """Signed as the firmware's build signs its own."""
    firmware = os.path.join(eb.SDK_DIR, "..", "..", "2.Firmware", "electronbot-zephyr")
    spec = importlib.util.spec_from_file_location("make_firmware", os.path.join(firmware, "tests", "update", "make_firmware.py"))
    maker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(maker)
    program, signed = tmp_path / "program", tmp_path / "new.bin"
    program.write_bytes(pattern(5)[:70001])
    maker.sign(IMGTOOL, program, "3.14.15", maker.this_board(Path(firmware)), signed)
    assert eb.firmware_version(signed.read_bytes()) == "3.14.15"
    bot.update(signed.read_bytes())
    assert bot.firmware() == "3.14.15"


def test_what_is_no_firmware(bot):
    for wrong in (b"", b"GIF89a", firmware_of((3, 3, 0))[:-1]):
        with pytest.raises(ValueError, match="zephyr.signed.bin"):
            eb.firmware_version(wrong)
        with pytest.raises(eb.RobotError, match="zephyr.signed.bin") as e:
            bot.update(wrong)
        assert e.value.code == eb.ERR_INVALID
    bot.disconnect()
    with pytest.raises(eb.RobotError) as e:
        bot.update(firmware_of((3, 3, 0)))
    assert e.value.code == eb.ERR_NOT_CONNECTED


def test_the_result_codes_are_those_of_the_header():
    with open(os.path.join(eb.SDK_DIR, "include", "electronbot.h"), encoding="utf-8") as f:
        text = f.read()
    codes = dict(re.findall(r"^\tEB_((?:OK|ERR_\w+)) = (-?\d+),", text, re.M))
    assert len(codes) == 17
    assert codes == {name: str(getattr(eb, name)) for name in codes}
    assert int(re.search(r"#define EB_CLIP_NAME +(\d+)", text).group(1)) == eb._Clip.name.size


def test_an_older_library_says_so():
    class Old:
        def __getattr__(self, name):
            if name == "eb_set_hold":
                raise AttributeError(name)
            return type("Function", (), {})()

    with pytest.raises(RuntimeError, match="older than electronbot.py"):
        eb._declare(Old())


def test_wrong_sizes_are_refused(bot):
    with pytest.raises(ValueError):
        bot.set_image(b"\0" * 10)
    with pytest.raises(ValueError):
        bot.set_joints([1, 2])
    with pytest.raises(eb.RobotError) as e:
        bot.set_extra(b"\0" * 33)
    assert e.value.code == eb.ERR_INVALID


def test_an_unknown_robot_is_an_error_that_says_so(library):
    with pytest.raises(eb.RobotError) as e:
        eb.Robot("nowhere", library=library)
    assert e.value.code == eb.ERR_INVALID
    assert "unknown robot" in str(e.value)


def test_no_robot_on_usb(library):
    with pytest.raises(eb.RobotError) as e:
        eb.Robot("usb:dead:beef", library=library)
    assert e.value.code in (eb.ERR_NOT_FOUND, eb.ERR_NOT_SUPPORTED)
    assert str(e.value)


def test_the_environment_picks_the_robot(library, monkeypatch):
    monkeypatch.setenv("ELECTRONBOT_ROBOT", "loopback")
    with eb.Robot(library=library) as robot:
        robot.sync()
        robot.wait()
        assert robot.loopback_received()[0] == bytes(eb.FRAME_BYTES)


def test_a_robot_not_connected_or_closed(library):
    robot = eb.Robot(library=library, connect=False)
    assert not robot.connected
    with pytest.raises(eb.RobotError) as e:
        robot.sync()
    assert e.value.code == eb.ERR_NOT_CONNECTED
    robot.close()
    robot.close()
    robot.disconnect()
    assert not robot.connected
    with pytest.raises(eb.RobotError, match="closed"):
        robot.sync()


def test_the_original_functions_are_there(library):
    lib = ctypes.CDLL(library)
    for name in ("AHK_New", "AHK_Delete", "AHK_Connect", "AHK_Disconnect", "AHK_Sync",
                 "AHK_SetImageSrc_MatData", "AHK_SetExtraData", "AHK_GetExtraData",
                 "AHK_GetJointAngles", "AHK_SetJointAngles"):
        assert hasattr(lib, name), name
