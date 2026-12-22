"""Face-tracking virtual webcam for ElectronBot.

Pipeline (all on the PC):
  robot camera -> face detection + tracking -> body yaw (j6) and head pitch (j1)
              -> reactive eyes on the display -> virtual camera output

Examples:
  python main.py                   # full run against the robot
  python main.py --no-robot        # vision + virtual cam only (no hardware)
  python main.py --sim --preview --no-vcam   # emulated robot, camera and person
  python main.py --robot loopback  # the robot the SDK emulates, a real camera
  python main.py --preview         # also show a local debug window
  python main.py --detector yunet  # YuNet (run python models/fetch.py first)

Press Ctrl+C (or 'q' in the preview window) to stop; the robot returns to
center on exit.
"""
import argparse
import sys
import time
from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np

from camera import Camera
from config import Config
from controller import PitchController, Presence, YawController
from detector import Face, make_detector
from face import make_face
from outputs import Preview, Recorder, RunLog
from tracker import FaceTracker, make_visual_tracker

MAX_READ_FAILURES = 30   # frames in a row the camera may fail to give


@dataclass
class Step:
    """What happened in one frame."""
    t: float                        # time (s)
    frame: np.ndarray               # the upright camera image
    face: Optional[Face]
    source: Optional[str]           # "detect", "track" or None
    yaw: float                      # body yaw command (deg)
    pitch: float                    # head pitch command (deg)
    display: Optional[np.ndarray]   # the image sent to the robot's display
    mood: str
    joints: Optional[list] = None   # measured joints, when there is a robot


class App:
    """The loop's work for one camera frame."""

    def __init__(self, cfg, tracker, robot=None, face=None):
        self.cfg = cfg
        self.tracker = tracker
        self.robot = robot
        self.face = face
        self.yaw_ctl = YawController(cfg)
        self.pitch_ctl = PitchController(cfg)
        self.presence = Presence(cfg.reacquire_s)
        self.robot_lost = False

    def step(self, raw, t) -> Step:
        frame = cv2.rotate(raw, cv2.ROTATE_180) if self.cfg.camera_rotated_180 else raw
        h, w = frame.shape[:2]
        face = self.tracker.update(frame)
        self.presence.update(face is not None, t)
        yaw = self.yaw_ctl.update(face.cx if face else None, w)
        pitch = self.pitch_ctl.update(face.cy if face else None, h, self.presence.arrived)
        display, mood = None, ""
        if self.face is not None:
            display = self.face.render(t, face, (w, h), self.presence)
            mood = self.face.mood
        joints = None
        if self.robot is not None:
            if display is not None:
                self.robot.set_face(display)
            self.robot.set_pose(head=pitch, body=yaw, enable=True)
            if self.robot.sync():
                self.robot_lost = False
            elif not self.robot_lost:
                # Once, until it answers again: the app goes on without it.
                print(f"The robot stopped answering: {self.robot.error}")
                self.robot_lost = True
            joints = self.robot.get_joints()
        return Step(t, frame, face, self.tracker.source, yaw, pitch, display, mood, joints)

    def park(self):
        """Center the joints, leave a neutral face, and close the robot."""
        if self.robot is None:
            return
        try:
            if self.face is not None:
                self.robot.set_face(self.face.neutral())
            self.robot.set_pose(0.0, 0.0, enable=True)
            self.robot.sync()
        finally:
            self.robot.close()


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="ElectronBot face-tracking webcam")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--no-robot", action="store_true",
                      help="run the vision/virtual-cam pipeline without the robot")
    mode.add_argument("--sim", action="store_true",
                      help="emulated robot, camera and person: no hardware at all")
    ap.add_argument("--preview", action="store_true",
                    help="show a local debug window with the tracked face")
    ap.add_argument("--no-vcam", action="store_true",
                    help="do not open the virtual camera")
    ap.add_argument("--detector", choices=["auto", "yunet", "haar"], default=None)
    ap.add_argument("--tracker", choices=["auto", "csrt", "kcf", "mil", "template", "none"],
                    default=None, help="visual tracker between detections")
    ap.add_argument("--face", choices=["reactive", "static"], default=None,
                    help="what the robot's display shows")
    ap.add_argument("--cam", type=int, default=None, help="camera index override")
    ap.add_argument("--source", default=None,
                    help="a video file or image-sequence pattern instead of a camera")
    ap.add_argument("--robot", default=None, metavar="WHERE",
                    help="usb (the first robot on USB, the default), usb:VVVV:PPPP, "
                         "or loopback (a robot emulated inside the SDK)")
    ap.add_argument("--sdk", default=None, metavar="PATH",
                    help="the SDK library (electronbot.dll, libelectronbot.so) or its folder")
    ap.add_argument("--frames", type=int, default=None, help="stop after this many frames")
    ap.add_argument("--record", default=None,
                    help="save the annotated run: .gif, .webp, or a video")
    ap.add_argument("--log", default=None, help="save a per-frame JSON log")
    return ap.parse_args(argv)


def connect_robot(cfg):
    from robot import Robot
    bot = Robot(cfg.robot, cfg.sdk_library)
    if not bot.connect():
        # The SDK's reason says what to do: the cable, the driver, the rights.
        print(f"Robot did not connect: {bot.error}")
        bot.close()
        return None
    print("Robot connected!")
    return bot


def main(argv=None):
    args = parse_args(argv)
    cfg = Config()
    if args.detector:
        cfg.detector = args.detector
    if args.tracker:
        cfg.tracker = args.tracker
    if args.face:
        cfg.face_mode = args.face
    if args.robot:
        cfg.robot = args.robot
    if args.sdk:
        cfg.sdk_library = args.sdk

    try:
        tracker = FaceTracker(make_detector(cfg.detector, cfg.models_dir),
                              make_visual_tracker(cfg.tracker),
                              cfg.detect_every, cfg.max_unconfirmed)
        face = make_face(cfg)
    except (RuntimeError, OSError, ValueError) as e:
        print(f"error: {e}")
        return 1
    visual = type(tracker.visual).__name__ if tracker.visual else "none"
    print(f"detector: {type(tracker.detector).__name__}, tracker: {visual}")

    robot = source = app = None
    outputs = []
    try:
        if args.sim:
            from sim import SimCamera, SimRobot
            robot = SimRobot(fps=cfg.target_fps)
            robot.connect()
            source = SimCamera(robot, fps=cfg.target_fps, rotated_180=cfg.camera_rotated_180)
            print("[sim] emulated robot, camera and person")
        else:
            if args.no_robot:
                print("[no-robot] running vision + virtual-cam only")
            else:
                robot = connect_robot(cfg)
                if robot is None:
                    return 1
            cam = args.cam if args.cam is not None else cfg.cam_index
            source = Camera(args.source if args.source is not None else cam)
        app = App(cfg, tracker, robot, face)

        raw = source.read()
        if raw is None:
            print("Could not read from camera.")
            return 1
        h, w = raw.shape[:2]
        if not args.no_vcam:
            from vcam import VCam
            vcam = VCam(w, h, cfg.target_fps, cfg.vertical_recenter)
            outputs.append(vcam)
            print(f"Virtual camera started ({w}x{h} @ {cfg.target_fps}fps): "
                  f"select '{vcam.device}' in your meeting app.")
        if args.preview:
            outputs.append(Preview())
        if args.record:
            outputs.append(Recorder(args.record, cfg.target_fps))
        if args.log:
            outputs.append(RunLog(args.log, cfg.target_fps, getattr(source, "truth", None)))

        start = time.monotonic()
        frames = failures = 0
        while args.frames is None or frames < args.frames:
            if raw is None:
                failures += 1
                if failures >= MAX_READ_FAILURES:
                    print("The camera stopped giving frames.")
                    break
            else:
                failures = 0
                step = app.step(raw, source.time)
                frames += 1
                if not all([out.push(step) for out in outputs]):
                    break
                if args.sim and args.preview:
                    # Watching the emulation: run it at the camera's pace.
                    time.sleep(max(0.0, step.t - (time.monotonic() - start)))
            raw = source.read()
        print(f"{frames} frames")
    except KeyboardInterrupt:
        print("\nStopping...")
    except (RuntimeError, OSError) as e:
        print(f"error: {e}")
        return 1
    finally:
        if app is not None:
            app.park()
        elif robot is not None:
            robot.close()
        if source is not None:
            source.release()
        for out in outputs:
            out.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
