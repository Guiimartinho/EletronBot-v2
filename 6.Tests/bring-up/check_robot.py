"""Bring-up check for ElectronBot, on Windows, Linux and macOS.

Nothing moves: the motors stay off. It lists the cameras (the robot's is one
of them), loads the host SDK, connects to the robot, sends it a black frame
and reads back the six joint angles. Each step says ok or FAIL, and what to
do about a FAIL.

    python check_robot.py [--robot WHERE] [--sdk PATH] [--max-cam N]

--robot loopback runs the check against the robot the SDK emulates, and
--max-cam 0 leaves the cameras out.
"""
import argparse
import os
import platform
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SDK_PYTHON = os.path.abspath(os.path.join(HERE, "..", "..", "3.Software", "electronbot-sdk", "python"))
if SDK_PYTHON not in sys.path:
    sys.path.append(SDK_PYTHON)

import electronbot  # noqa: E402

JOINTS = ("j1 head", "j2 left arm roll", "j3 left arm pitch",
          "j4 right arm roll", "j5 right arm pitch", "j6 body")


def ok(text):
    print(f"  [ok]   {text}")
    return True


def fail(text, hint=""):
    print(f"  [FAIL] {text}")
    for line in hint.splitlines():
        print(f"         {line}")
    return False


def check_cameras(max_cam):
    """True or False, or None when the check is left out."""
    print("\n=== Cameras ===")
    if max_cam <= 0:
        print("  [skip] --max-cam 0")
        return None
    try:
        import cv2
    except ImportError:
        print("  [skip] OpenCV is not installed (pip install opencv-python)")
        return None
    # DirectShow opens UVC cameras quickly on Windows; elsewhere the default
    # (V4L2 on Linux, AVFoundation on macOS).
    backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
    found = []
    for index in range(max_cam):
        cap = cv2.VideoCapture(index, backend)
        if cap.isOpened():
            got, frame = cap.read()
            size = f"{frame.shape[1]}x{frame.shape[0]}" if got and frame is not None else "no frame"
            ok(f"camera {index}: {size}")
            found.append(index)
        cap.release()
    if not found:
        return fail("no camera found",
                    "The robot's camera is a USB (UVC) camera: check the cable.\n"
                    "Linux: your user must be in the video group.")
    print(f"  -> the robot's camera is one of {found} (the webcam app's --cam)")
    return True


def check_sdk(path):
    """The SDK library's path, or None."""
    print("\n=== Host SDK ===")
    try:
        version = electronbot.version(path)
    except OSError as e:
        fail(str(e), "A library that is there but does not load was built for another\n"
                     "architecture: a 64-bit library needs a 64-bit Python.")
        return None
    found = electronbot.find_library(path)
    ok(f"{found} (SDK {version})")
    return found


def check_robot(where, library):
    print("\n=== Robot ===")
    try:
        bot = electronbot.Robot(where, library=library)
    except electronbot.RobotError as e:
        return fail(f"no connection: {e}")
    with bot:
        ok(f"connected ({where or os.environ.get('ELECTRONBOT_ROBOT') or 'usb'})")
        try:
            bot.set_image(bytes(electronbot.FRAME_BYTES))
            bot.set_joints([0.0] * electronbot.JOINTS, enable=False)
            for _ in range(2):      # the joints show in the frame after
                bot.sync()
                bot.wait()
        except electronbot.RobotError as e:
            return fail(f"the frame did not go through: {e}",
                        "Check the cable, and that the robot runs its firmware (not the bootloader).")
        ok("a black frame sent, motors off")
        health = bot.health()       # None with the original firmware
        missing = health["missing"] if health else []
        for number, (name, angle) in enumerate(zip(JOINTS, bot.joints()), 1):
            print(f"         {name:20s} " + ("no answer from its servo" if number in missing else f"{angle:7.1f} deg"))
        senses = bot.senses() or {}
        for name, key in (("gesture", "gestures"), ("motion", "motion")):
            if senses.get(key):
                ok(f"its {name} sensor answers")
            elif senses:            # the robot does without it
                print(f"  [warn] its {name} sensor does not answer: check the cable to the board in its chest")
        if missing:
            return fail(f"{len(missing)} of {electronbot.JOINTS} servos do not answer",
                        "Check their cables and power, and that each has its own ID\n"
                        "(calibrate-servos.md). The display and the USB link work.")
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description="ElectronBot bring-up check (nothing moves)")
    ap.add_argument("--robot", default=None, metavar="WHERE",
                    help="usb (default), usb:VVVV:PPPP, or loopback (emulated by the SDK)")
    ap.add_argument("--sdk", default=None, metavar="PATH",
                    help="the SDK library (electronbot.dll, libelectronbot.so) or its folder")
    ap.add_argument("--max-cam", type=int, default=5,
                    help="camera indices to try (0 leaves the cameras out)")
    args = ap.parse_args(argv)

    bits = 64 if sys.maxsize > 2**32 else 32
    print(f"ElectronBot bring-up check: {platform.system()} {platform.release()}, "
          f"Python {platform.python_version()} ({bits}-bit)")
    cameras = check_cameras(args.max_cam)
    library = check_sdk(args.sdk)
    robot = check_robot(args.robot, library) if library else False

    passed = cameras is not False and robot
    print("\nRESULT:", "PASS" if passed else "FAIL: see the items above")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
