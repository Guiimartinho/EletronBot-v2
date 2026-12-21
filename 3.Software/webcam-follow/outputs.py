"""The other outputs of a run: a preview window, a recording and a log.

Each has push(step) -> False to stop the run, and close().
"""
import json
import statistics

import cv2
import numpy as np

INSET = 120     # size of the robot's display in the corner of annotated frames


def annotate(step):
    """The camera image with the face box (green: detected, orange: tracked),
    the joint commands, and the robot's display in the corner."""
    img = step.frame.copy()
    if step.face is not None:
        x, y, w, h = step.face.box
        colour = (0, 200, 0) if step.source == "detect" else (0, 160, 255)
        cv2.rectangle(img, (x, y), (x + w, y + h), colour, 2)
    text = f"yaw {step.yaw:6.1f}  pitch {step.pitch:5.1f}  {step.mood}"
    for colour, thickness in (((0, 0, 0), 4), ((255, 255, 255), 1)):
        cv2.putText(img, text, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, colour, thickness,
                    cv2.LINE_AA)
    if step.display is not None:
        H, W = img.shape[:2]
        d = INSET
        if H > d + 16 and W > d + 16:
            small = cv2.resize(step.display, (d, d), interpolation=cv2.INTER_AREA)
            mask = np.zeros((d, d), np.uint8)
            cv2.circle(mask, (d // 2, d // 2), d // 2 - 1, 255, -1, cv2.LINE_AA)
            roi = img[H - d - 8:H - 8, W - d - 8:W - 8]
            roi[mask > 0] = small[mask > 0]
            cv2.circle(img, (W - d // 2 - 8, H - d // 2 - 8), d // 2, (90, 90, 90), 2, cv2.LINE_AA)
    return img


class Preview:
    """A window with the annotated camera image; q closes it."""

    TITLE = "ElectronBot webcam-follow (q to quit)"

    def push(self, step):
        cv2.imshow(self.TITLE, annotate(step))
        return (cv2.waitKey(1) & 0xFF) != ord("q")

    def close(self):
        cv2.destroyAllWindows()


class Recorder:
    """The annotated run as an animation (.gif or .webp) or, for any other
    extension, a video through OpenCV. Keeps every `every`-th frame."""

    def __init__(self, path, fps=30, every=3, width=320):
        self.path = path
        self.fps = fps
        self.every = max(1, every)
        self.width = width
        self.animated = path.lower().endswith((".gif", ".webp"))
        self.frames = []
        self.writer = None
        self._n = 0

    def push(self, step):
        self._n += 1
        if (self._n - 1) % self.every:
            return True
        img = annotate(step)
        h, w = img.shape[:2]
        img = cv2.resize(img, (self.width, round(h * self.width / w)), interpolation=cv2.INTER_AREA)
        if self.animated:
            self.frames.append(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        else:
            if self.writer is None:
                self.writer = cv2.VideoWriter(self.path, cv2.VideoWriter_fourcc(*"mp4v"),
                                              self.fps / self.every, (img.shape[1], img.shape[0]))
            self.writer.write(img)
        return True

    def close(self):
        if self.writer is not None:
            self.writer.release()
        if self.animated and self.frames:
            from PIL import Image

            images = [Image.fromarray(f) for f in self.frames]
            images[0].save(self.path, save_all=True, append_images=images[1:], loop=0,
                           duration=round(1000 * self.every / self.fps))


def summarize(frames):
    """Counts over a run's log; with the emulator's truth, how well the
    face was found and kept in the centre of the view."""
    s = {"frames": len(frames), "seconds": frames[-1]["t"] if frames else 0.0,
         "with_face": sum(1 for f in frames if f["face"])}
    known = [f for f in frames if "truth" in f]
    if known:
        width = known[0]["size"][0]
        in_view = [f for f in known if f["truth"]["in_view"]]
        found = [f for f in in_view if f["face"]]
        errors = [abs(f["face"][0] - f["truth"]["x"]) for f in found]
        s.update({
            "in_view": len(in_view),
            "found": len(found),
            "false": sum(1 for f in known if f["face"] and not f["truth"]["in_view"]),
            "median_error_px": round(statistics.median(errors), 1) if errors else None,
            "centred": sum(1 for f in in_view if abs(f["truth"]["x"] - width / 2) <= 0.1 * width / 2),
        })
    return s


class RunLog:
    """A JSON log of the run: a summary and one entry per frame. truth: a
    function giving the person's real position (the emulator has one)."""

    def __init__(self, path, fps=30, truth=None):
        self.path = path
        self.fps = fps
        self.truth = truth
        self.frames = []

    def push(self, step):
        h, w = step.frame.shape[:2]
        entry = {"t": round(step.t, 4), "size": [w, h],
                 "face": [round(v, 1) for v in step.face[:4]] if step.face else None,
                 "source": step.source, "yaw": round(step.yaw, 2), "pitch": round(step.pitch, 2),
                 "mood": step.mood}
        if step.joints is not None:
            entry["joints"] = [round(j, 2) for j in step.joints]
        if self.truth is not None:
            entry["truth"] = self.truth()
        self.frames.append(entry)
        return True

    def close(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"fps": self.fps, "summary": summarize(self.frames), "frames": self.frames}, f)
