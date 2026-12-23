"""The program: a camera, or the demonstration, on one side, and the Studio on the other."""

from __future__ import annotations

import argparse
import sys
import threading
import time
from pathlib import Path

import cv2

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE.parent / "studio"))

from ebstudio.client import URL, Client, StudioError, leash, say  # noqa: E402

from . import figure, models  # noqa: E402
from .imitate import Imitator  # noqa: E402
from .mood import MODEL, Mood  # noqa: E402
from .pose import NOSE, Tracker, draw  # noqa: E402

GONE = 1.5              # seconds without anybody before the robot goes back to the middle
PREVIEW = 0.12          # seconds between pictures for the page
PREVIEW_WIDTH = 320


class Camera:
    """A camera or a video, always at its newest picture: a slow computer skips some, and
    does not fall behind."""

    def __init__(self, what: int | str):
        live = isinstance(what, int)
        backend = cv2.CAP_DSHOW if live and sys.platform == "win32" else cv2.CAP_ANY
        self.capture = cv2.VideoCapture(what, backend)
        self.ok = self.capture.isOpened()
        self.lock, self.image, self.count, self.taken = threading.Condition(), None, 0, 0
        if self.ok and live:
            self.capture.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            self.capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        self.pace = 0.0 if live else 1 / (self.capture.get(cv2.CAP_PROP_FPS) or 30)
        self.open = self.ok
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _read(self) -> None:
        while self.open:
            ok, image = self.capture.read()
            with self.lock:
                self.open = self.open and ok
                self.image, self.count = image, self.count + 1
                self.lock.notify_all()
            if self.pace:
                time.sleep(self.pace)

    def read(self):
        """The next picture, or None when there are no more."""
        with self.lock:
            self.lock.wait_for(lambda: self.count > self.taken or not self.open, timeout=5)
            if not self.open or self.count == self.taken:
                return None
            self.taken = self.count
            return self.image

    def close(self) -> None:
        self.open = False
        self.thread.join(2)
        self.capture.release()


class Demonstration:
    """The drawn person of figure.py, in place of a camera."""

    ok = True

    def __init__(self):
        self.start = time.monotonic()

    def read(self):
        return figure.frame(time.monotonic() - self.start)

    def close(self) -> None:
        pass


class Follower:
    """What the robot does with each picture. `studio` is a Client."""

    def __init__(self, studio, folder: Path, mirror: bool = True, faces: bool = True, tell=say):
        self.studio, self.mirror, self.tell = studio, mirror, tell
        self.tracker = Tracker(folder)
        self.imitator = Imitator(mirror)
        self.mood = Mood(folder / MODEL) if faces else None
        self.shown = "neutral"
        self.seen_at: float | None = None
        self.home = True
        self.note = None
        self.next_preview = 0.0

    def _note(self, words: str) -> None:
        if words != self.note:
            self.note = words
            self.tell(words)

    def __call__(self, image, t: float) -> None:
        person = self.tracker(image)
        if person is None:
            if not self.home and t - (self.seen_at or 0) > GONE:
                self.rest()
            if self.home:
                self._note("nobody")
        else:
            self.seen_at, self.home = t, False
            self._note("following")
            # Softly: a move that something else plays, such as the voice assistant, comes first.
            self.studio.call("joints", soft=True, **{j: round(a, 1) for j, a in self.imitator(person, t).items()})
            # The eyes look at the person: what is on the camera's right is on the robot's left,
            # which is the right side of its display.
            h, w = image.shape[:2]
            x, y = person.image[NOSE]
            face = {"look": [round(2.4 * (float(x) / w - 0.5), 2), round(1.6 * (float(y) / h - 0.45), 2)]}
            if self.imitator.waved:
                face.update(expression="excited", seconds=2.5)
            elif self.mood is not None:
                mood = self.mood(image, person, t)
                if mood != self.shown:
                    self.shown = face["expression"] = mood
            self.studio.call("face", **face)
        self._preview(image, person, t)

    def _preview(self, image, person, t: float) -> None:
        if t < self.next_preview:
            return
        self.next_preview = t + PREVIEW
        k = PREVIEW_WIDTH / image.shape[1]
        small = cv2.resize(image, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        if person is not None:
            draw(small, person._replace(image=person.image * k))
        if self.mirror:
            small = cv2.flip(small, 1)
        ok, jpeg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if ok:
            self.studio.preview(jpeg.tobytes())

    def rest(self) -> None:
        """The robot in the middle, with its own face."""
        self.home, self.shown = True, "neutral"
        self.studio.call("center")
        self.studio.call("face", expression="neutral")


def parse(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="mimic.py", description="The robot does as you do, from a camera.")
    parser.add_argument("--camera", default="0", metavar="N|FILE|demo",
                        help="the camera's number, a video file, or `demo`: a drawn person, no camera")
    parser.add_argument("--copy", action="store_true", help="your right arm moves its right arm (default: as a mirror)")
    parser.add_argument("--no-face", action="store_true", help="leave the robot's expression alone")
    parser.add_argument("--fps", type=float, default=20.0, help="at most this many pictures a second (20)")
    parser.add_argument("--studio", default=None, metavar="URL",
                        help=f"the Studio's address (EBSTUDIO_URL, or else {URL}); as its page shows it, if it is on another computer")
    parser.add_argument("--key", default=None, help="the key of a Studio on another computer, if it is not in its address")
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)    # started by the Studio
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse(argv)
    ended = leash() if args.child else threading.Event()
    studio = Client(args.studio, args.key)
    if not studio.ready():
        return 2
    if models.missing():
        say("models")
        try:
            models.fetch()
        except (OSError, ValueError) as e:
            say("no_models")
            print(e)
            return 1
    what = args.camera
    camera = Demonstration() if what == "demo" else Camera(int(what) if what.isdigit() else what)
    if not camera.ok:
        say("no_camera")
        return 1
    # The robot does not need all the processor's cores, and other programs do.
    cv2.setNumThreads(min(4, cv2.getNumberOfCPUs()))
    follower = Follower(studio, models.folder(), not args.copy, not args.no_face)
    try:
        while not ended.is_set():
            start = time.monotonic()
            image = camera.read()
            if image is None:
                say("no_camera")
                break
            follower(image, start)
            ended.wait(max(0.0, 1 / args.fps - (time.monotonic() - start)))
    except KeyboardInterrupt:
        pass
    except (OSError, StudioError) as e:
        print(f"the Studio is gone: {e}")
        return 1
    finally:
        camera.close()
        try:
            follower.rest()
        except (OSError, StudioError):
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
