"""Python binding of the ElectronBot SDK, on ctypes: nothing to compile.

    from electronbot import Robot

    with Robot() as bot:                          # the first robot on USB
        bot.set_image(rgb)                        # 240 x 240 x 3 bytes, RGB
        bot.set_joints([0, 0, 0, 0, 0, 10])       # degrees; motors on
        bot.sync()                                # returns at once
        print(bot.joints())                       # as of the last frame

Robot("loopback") is a robot emulated inside the SDK: no hardware. The
other addresses are those of eb_connect(): "usb", "usb:VVVV:PPPP", and
None for $ELECTRONBOT_ROBOT or else "usb".

The library (electronbot.dll, libelectronbot.so, libelectronbot.dylib) is
looked for in this order: the path given (the file or its folder),
$ELECTRONBOT_SDK (the same), the SDK's build folder next to this file, and
the system's library path.
"""
import ctypes
import ctypes.util
import os
import sys

WIDTH = HEIGHT = 240
FRAME_BYTES = WIDTH * HEIGHT * 3
JOINTS = 6
EXTRA_BYTES = 32

# What the robot notices (enum eb_event). Left and right are those of who stands before it.
EVENTS = (None, "up", "down", "left", "right", "near", "away", "clockwise", "counterclockwise", "wave",
          "picked_up", "put_down", "shaken")

# Result codes (enum eb_result in electronbot.h).
OK = 0
ERR_INVALID = -1
ERR_NO_MEMORY = -2
ERR_NOT_FOUND = -3
ERR_ACCESS = -4
ERR_BUSY = -5
ERR_DRIVER = -6
ERR_TIMEOUT = -7
ERR_IO = -8
ERR_DISCONNECTED = -9
ERR_NOT_CONNECTED = -10
ERR_NOT_SUPPORTED = -11
ERR_NO_CARD = -12
ERR_NO_CLIP = -13
ERR_CARD_FULL = -14
ERR_CARD = -15
ERR_FIRMWARE = -16

if sys.platform == "win32":
    LIBRARY_NAME = "electronbot.dll"
elif sys.platform == "darwin":
    LIBRARY_NAME = "libelectronbot.dylib"
else:
    LIBRARY_NAME = "libelectronbot.so"

SDK_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
# Where `cmake -B build` puts it: build/ (Ninja, Makefiles) or build/Release/
# and the like (Visual Studio).
BUILD_DIR = os.path.join(SDK_DIR, "build")


class _Clip(ctypes.Structure):
    """struct eb_clip."""
    _fields_ = [("name", ctypes.c_char * 64), ("size", ctypes.c_uint32), ("event", ctypes.c_int32)]


class RobotError(RuntimeError):
    """A failed SDK call: `code` is its result code, the message says why."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _candidates(path):
    if os.path.isdir(path):
        for sub in ("", "Release", "RelWithDebInfo", "Debug"):
            yield os.path.join(path, sub, LIBRARY_NAME)
    else:
        yield path


def find_library(path=None):
    """The SDK library's path, or None if it is nowhere to be found."""
    tried = []
    if path:
        tried.append(path)
    elif os.environ.get("ELECTRONBOT_SDK"):
        tried.append(os.environ["ELECTRONBOT_SDK"])
    else:
        tried.append(BUILD_DIR)
        tried.append(os.path.dirname(os.path.abspath(__file__)))
    for place in tried:
        for candidate in _candidates(place):
            if os.path.isfile(candidate):
                return os.path.abspath(candidate)
    if path or os.environ.get("ELECTRONBOT_SDK"):
        return None
    return ctypes.util.find_library("electronbot")


_loaded = {}


def load_library(path=None):
    """The SDK library, loaded once per path, with its functions declared."""
    found = find_library(path)
    if found is None:
        where = path or os.environ.get("ELECTRONBOT_SDK") or "the SDK's build folder"
        raise FileNotFoundError(
            f"ElectronBot SDK library ({LIBRARY_NAME}) not found in {where}: build it with "
            f"cmake -B build && cmake --build build --config Release in {SDK_DIR}, or set "
            f"ELECTRONBOT_SDK to it")
    if found in _loaded:
        return _loaded[found]
    if sys.platform == "win32" and os.path.isabs(found):
        with os.add_dll_directory(os.path.dirname(found)):
            lib = ctypes.CDLL(found)
    else:
        lib = ctypes.CDLL(found)
    _declare(lib)
    _loaded[found] = lib
    return lib


def _declare(lib):
    p, i, f = ctypes.c_void_p, ctypes.c_int, ctypes.c_float
    functions = {
        "eb_version": ([], ctypes.c_char_p),
        "eb_strerror": ([i], ctypes.c_char_p),
        "eb_new": ([], p),
        "eb_free": ([p], None),
        "eb_connect": ([p, ctypes.c_char_p], i),
        "eb_disconnect": ([p], i),
        "eb_is_connected": ([p], i),
        "eb_last_error": ([p], ctypes.c_char_p),
        "eb_set_image": ([p, ctypes.c_char_p], i),
        "eb_set_joints": ([p, ctypes.POINTER(f), i], i),
        "eb_set_hold": ([p, f], i),
        "eb_get_health": ([p] + 3 * [ctypes.POINTER(i)], i),
        "eb_get_senses": ([p] + 3 * [ctypes.POINTER(i)] + [ctypes.POINTER(f), ctypes.POINTER(i)], i),
        "eb_event_name": ([i], ctypes.c_char_p),
        "eb_get_firmware": ([p] + 3 * [ctypes.POINTER(i)], i),
        "eb_get_card": ([p] + 2 * [ctypes.POINTER(ctypes.c_uint32)], i),
        "eb_list_clips": ([p, ctypes.POINTER(_Clip), i], i),
        "eb_send_clip": ([p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t], i),
        "eb_send_progress": ([p], f),
        "eb_remove_clip": ([p, ctypes.c_char_p], i),
        "eb_update": ([p, ctypes.c_char_p, ctypes.c_size_t], i),
        "eb_firmware_file": ([ctypes.c_char_p, ctypes.c_size_t] + 3 * [ctypes.POINTER(i)], i),
        "eb_set_extra": ([p, ctypes.c_char_p, ctypes.c_size_t], i),
        "eb_sync": ([p], i),
        "eb_wait": ([p], i),
        "eb_get_joints": ([p, ctypes.POINTER(f)], i),
        "eb_get_extra": ([p, ctypes.c_char_p], i),
        "eb_frames": ([p], ctypes.c_uint32),
        "eb_loopback_received": ([p, ctypes.c_char_p, ctypes.c_char_p], i),
        "eb_loopback_notice": ([p, i], i),
    }
    for name, (args, result) in functions.items():
        try:
            fn = getattr(lib, name)
        except AttributeError:
            raise RuntimeError(f"the ElectronBot SDK library has no {name}: it is older than "
                               f"electronbot.py; build it again in {SDK_DIR}") from None
        fn.argtypes = args
        fn.restype = result


def version(library=None):
    """The SDK library's version, as "MAJOR.MINOR.PATCH"."""
    return load_library(library).eb_version().decode()


def firmware_version(data, library=None):
    """The version of the firmware in a file for Robot.update() (its bytes), as
    "MAJOR.MINOR.PATCH". ValueError if it is not one."""
    raw = bytes(data)
    numbers = [ctypes.c_int() for _ in range(3)]
    if load_library(library).eb_firmware_file(raw, len(raw), *numbers) != OK:
        raise ValueError("that is not a firmware for the robot: its build makes one, zephyr.signed.bin")
    return ".".join(str(n.value) for n in numbers)


def _bytes(data, size, what):
    raw = data.tobytes() if hasattr(data, "tobytes") else bytes(data)
    if len(raw) != size:
        raise ValueError(f"{what} must be {size} bytes, not {len(raw)}")
    return raw


def _name(name):
    """A clip's name as the robot takes it: no other characters, and nothing after a zero."""
    raw = str(name).encode("ascii", errors="replace")
    return raw.replace(b"\0", b"?")


class Robot:
    """One ElectronBot. Connects on creation unless connect=False."""

    def __init__(self, where=None, library=None, connect=True):
        self._lib = load_library(library)
        self._bot = self._lib.eb_new()
        if not self._bot:
            raise MemoryError("eb_new failed")
        if connect:
            self.connect(where)

    # --- connection -------------------------------------------------------

    def connect(self, where=None):
        """Open the robot; RobotError says why not (and what to do)."""
        arg = where.encode() if where else None
        self._check(self._lib.eb_connect(self._handle(), arg))

    def disconnect(self):
        """Wait for the frame in flight and close the robot."""
        if self._bot:
            self._lib.eb_disconnect(self._bot)

    def close(self):
        """Disconnect and free the handle; the Robot is unusable after."""
        if self._bot:
            self._lib.eb_free(self._bot)
            self._bot = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def __del__(self):
        try:
            self.close()
        except Exception:   # interpreter shutdown
            pass

    @property
    def connected(self):
        return bool(self._bot) and bool(self._lib.eb_is_connected(self._bot))

    @property
    def last_error(self):
        return self._lib.eb_last_error(self._handle()).decode(errors="replace")

    @property
    def frames(self):
        """Frames sent since connect()."""
        return int(self._lib.eb_frames(self._handle()))

    # --- the next frame ---------------------------------------------------

    def set_image(self, rgb):
        """The display image: 240 x 240 x 3 bytes, RGB, row by row (bytes or
        a uint8 array). It stays until it is set again."""
        self._check(self._lib.eb_set_image(self._handle(), _bytes(rgb, FRAME_BYTES, "the image")))

    def set_joints(self, angles, enable=True):
        """The six joint set-points in degrees; `enable` switches the motors."""
        angles = [float(a) for a in angles]
        if len(angles) != JOINTS:
            raise ValueError(f"{JOINTS} joint angles, not {len(angles)}")
        self._check(self._lib.eb_set_joints(self._handle(), (ctypes.c_float * JOINTS)(*angles),
                                            1 if enable else 0))

    def set_hold(self, seconds):
        """How long the robot holds its pose if this program ends or hangs: up to 25.5
        seconds, 0 for ever. Then it goes to rest, until the next frame. (Not with the
        original firmware, which always holds it.)"""
        self._check(self._lib.eb_set_hold(self._handle(), float(seconds)))

    def set_extra(self, data):
        """Raw bytes for the start of the 32-byte block sent with each frame."""
        raw = bytes(data)
        self._check(self._lib.eb_set_extra(self._handle(), raw, len(raw)))

    def sync(self):
        """Send the next frame. Waits for the one before, then returns at
        once; raises if the frame before failed."""
        self._check(self._lib.eb_sync(self._handle()))

    def wait(self):
        """Wait for the frame in flight; raises if it failed."""
        self._check(self._lib.eb_wait(self._handle()))

    # --- what the robot said ------------------------------------------------

    def joints(self):
        """The six measured joint angles (degrees), as of the last frame."""
        out = (ctypes.c_float * JOINTS)()
        self._check(self._lib.eb_get_joints(self._handle(), out))
        return list(out)

    def health(self):
        """What is wrong with the joints, as of the last frame: {"blocked": [...], "missing":
        [...], "parked": bool}, with joint numbers from 1 to 6. Blocked: something is in the
        way. Missing: its servo does not answer. None if the robot does not say: before the
        first frame, and with the original firmware."""
        blocked, missing, parked = (ctypes.c_int() for _ in range(3))
        result = self._lib.eb_get_health(self._handle(), blocked, missing, parked)
        if result == ERR_NOT_SUPPORTED:
            return None
        self._check(result)
        numbers = [[j + 1 for j in range(JOINTS) if bits.value >> j & 1] for bits in (blocked, missing)]
        return {"blocked": numbers[0], "missing": numbers[1], "parked": bool(parked.value)}

    def senses(self):
        """What the robot noticed, as of the last frame:

            {"event": "wave", "count": 3, "held": False, "accel": [0.0, 0.0, 1.0],
             "gestures": True, "motion": True}

        `event` is the last thing (EVENTS; None at first), and `count` goes up by one with
        each, from 15 back to 0. `held`: somebody has it in their hands. `accel`: in g,
        forwards, to the robot's left, and up. The last two: whether each sensor answers.
        None if the robot does not say, as health()."""
        event, count, held, sensors = (ctypes.c_int() for _ in range(4))
        accel = (ctypes.c_float * 3)()
        result = self._lib.eb_get_senses(self._handle(), event, count, held, accel, sensors)
        if result == ERR_NOT_SUPPORTED:
            return None
        self._check(result)
        return {"event": EVENTS[event.value] if event.value < len(EVENTS) else None, "count": count.value,
                "held": bool(held.value), "accel": list(accel), "gestures": bool(sensors.value & 1),
                "motion": bool(sensors.value & 2)}

    def extra(self):
        """The robot's last 32-byte status block, raw."""
        out = ctypes.create_string_buffer(EXTRA_BYTES)
        self._check(self._lib.eb_get_extra(self._handle(), out))
        return out.raw

    # --- its firmware, and the clips on its card ----------------------------
    #
    # The clips are what the robot shows by itself while no program sends it frames;
    # ebclip.py makes them. These calls wait for the robot's answer; another thread may
    # send frames meanwhile. RobotError with ERR_NOT_SUPPORTED: its firmware is the original
    # one, or one before 3.1.

    def firmware(self):
        """The version of the robot's firmware, as "MAJOR.MINOR.PATCH"."""
        numbers = [ctypes.c_int() for _ in range(3)]
        self._check(self._lib.eb_get_firmware(self._handle(), *numbers))
        return ".".join(str(n.value) for n in numbers)

    def card(self):
        """The microSD card in the robot's head, in KB: {"size": 7580672, "free": 7580000}.
        RobotError with ERR_NO_CARD if there is none, or not one with a FAT32 file system."""
        size, free = ctypes.c_uint32(), ctypes.c_uint32()
        self._check(self._lib.eb_get_card(self._handle(), size, free))
        return {"size": size.value, "free": free.value}

    def clips(self):
        """The clips on the card: [{"name": "wave.ebc", "size": 81734, "event": "wave"}, ...],
        with the size in bytes. `event` is what the clip answers to (EVENTS); None: the robot
        shows it now and then."""
        count = self._lib.eb_list_clips(self._handle(), None, 0)
        found = (_Clip * max(count, 0))()
        if count > 0:
            count = min(count, self._lib.eb_list_clips(self._handle(), found, count))
        if count < 0:
            self._check(count)
        return [{"name": c.name.decode(errors="replace"), "size": c.size,
                 "event": EVENTS[c.event] if 0 <= c.event < len(EVENTS) else None} for c in found[:count]]

    def send_clip(self, name, data):
        """Put a clip (the bytes of an .ebc file) on the card, in the place of one with the
        same name. The name says when the robot shows it: "wave.ebc" and "wave-2.ebc" answer
        a wave, and so on for the other EVENTS; any other name is for now and then. It has
        letters, digits, spaces and _-.() only, ends in ".ebc", and has up to 55 characters."""
        raw = bytes(data)
        self._check(self._lib.eb_send_clip(self._handle(), _name(name), raw, len(raw)))

    @property
    def sending(self):
        """For another thread, while send_clip() or update() is at it: how much of the file has
        gone, from 0 to 1. None when none is being sent."""
        done = self._lib.eb_send_progress(self._handle())
        return None if done < 0 else done

    def remove_clip(self, name):
        """Remove a clip from the card. RobotError with ERR_NO_CLIP if it has no such clip."""
        self._check(self._lib.eb_remove_clip(self._handle(), _name(name)))

    def update(self, data):
        """Put a new firmware in the robot: the bytes of the file that its build makes for this,
        zephyr.signed.bin. It returns when the robot runs the new one, in half a minute or so.
        Another thread's frames go on until the robot restarts, and then they wait.

        The robot needs this project's firmware, 3.2 or later, put there with its bootloader;
        otherwise, RobotError with ERR_NOT_SUPPORTED. It always keeps a firmware that works: it
        does not use a file that is damaged or for another board (ERR_INVALID), and it goes back
        to the old one by itself if the new one does not work (ERR_FIRMWARE), in about 3 minutes.
        ERR_TIMEOUT: it did not come back in time."""
        raw = bytes(data)
        self._check(self._lib.eb_update(self._handle(), raw, len(raw)))

    # --- the emulated robot -------------------------------------------------

    def loopback_received(self):
        """Robot("loopback") only: the last frame and extra block it got."""
        frame = ctypes.create_string_buffer(FRAME_BYTES)
        extra = ctypes.create_string_buffer(EXTRA_BYTES)
        self._check(self._lib.eb_loopback_received(self._handle(), frame, extra))
        return frame.raw, extra.raw

    def loopback_notice(self, event):
        """Robot("loopback") only: have it notice something (EVENTS), as if there were a
        hand, or somebody lifted it."""
        if event is None or event not in EVENTS:
            raise ValueError(f"no such event: {event!r} (there are: {', '.join(EVENTS[1:])})")
        self._check(self._lib.eb_loopback_notice(self._handle(), EVENTS.index(event)))

    # ---------------------------------------------------------------------

    def _handle(self):
        if not self._bot:
            raise RobotError(ERR_INVALID, "the robot was closed")
        return self._bot

    def _check(self, result):
        if result != OK:
            words = self._lib.eb_strerror(result).decode()
            detail = self._lib.eb_last_error(self._bot).decode(errors="replace") if self._bot else ""
            raise RobotError(result, f"{words}: {detail}" if detail else words)
