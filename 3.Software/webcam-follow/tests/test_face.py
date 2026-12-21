"""The robot's face: drawing, gaze, blinks, moods, and the static image."""
import os

import cv2
import numpy as np
import pytest

from config import Config
from controller import Presence
from detector import Face
from face import APP_DIR, EYE_Y, GAZE_DX, GAZE_DY, SIZE, FaceRenderer, StaticFace, draw_eyes
from face import main as face_main
from face import make_face

FPS = 30


def white(img):
    return img[..., 0] > 128


def centroid(img):
    ys, xs = np.nonzero(white(img))
    return xs.mean(), ys.mean()


def test_neutral_face_has_two_round_eyes():
    img = draw_eyes()
    assert img.shape == (SIZE, SIZE, 3) and img.dtype == np.uint8
    count, _ = cv2.connectedComponents(white(img).astype(np.uint8))
    assert count - 1 == 2
    x, y = centroid(img)
    assert abs(x - SIZE / 2) < 1 and abs(y - EYE_Y) < 1


def test_gaze_moves_the_eyes():
    x0, y0 = centroid(draw_eyes())
    x, y = centroid(draw_eyes((1.0, -1.0)))
    assert x - x0 == pytest.approx(GAZE_DX, abs=1) and y - y0 == pytest.approx(-GAZE_DY, abs=1)
    assert centroid(draw_eyes((5.0, 0.0))) == centroid(draw_eyes((1.0, 0.0)))   # clamped


def test_closed_eyes_are_thin_lines():
    assert white(draw_eyes(openness=0.05)).sum() < 0.1 * white(draw_eyes()).sum()


def test_moods_change_the_eyes():
    neutral, happy, sleepy = (white(draw_eyes(mood=m)) for m in ("neutral", "happy", "sleepy"))
    assert happy.sum() < 0.5 * neutral.sum()                  # arcs, not discs
    assert 0.35 < sleepy.sum() / neutral.sum() < 0.6          # the lower halves
    assert centroid(draw_eyes(mood="sleepy"))[1] > EYE_Y
    with pytest.raises(ValueError):
        draw_eyes(mood="angry")


def test_eyes_look_towards_the_person():
    r = FaceRenderer(Config(), seed=1)
    face = Face(600, 100, 80, 100)        # right and high in the camera image
    for i in range(30):
        r.render(i / FPS, face, (640, 480))
    # The display faces the person: the camera's right is the display's left.
    assert r.gaze[0] < -0.8 and r.gaze[1] < -0.5


def test_eyes_look_around_when_nobody_is_there():
    r = FaceRenderer(Config(), seed=1)
    xs = []
    for i in range(5 * FPS):
        r.render(i / FPS)
        xs.append(r.gaze[0])
    assert max(xs) > 0.5 and min(xs) < -0.5


def test_blinks_now_and_then():
    cfg = Config()
    r = FaceRenderer(cfg, seed=3)
    openness = []
    for i in range(int(2 * cfg.blink_max_s * FPS)):
        r.render(i / FPS)
        openness.append(r.openness)
    assert r.blinks >= 2 and min(openness) < 0.3
    closed = sum(1 for o in openness if o < 0.5)
    assert closed <= r.blinks * 4          # each blink is short


def test_the_same_seed_gives_the_same_face():
    a, b = FaceRenderer(Config(), seed=7), FaceRenderer(Config(), seed=7)
    assert all((a.render(i / FPS) == b.render(i / FPS)).all() for i in range(200))


def test_smiles_when_someone_arrives_then_settles():
    cfg = Config()
    r, p = FaceRenderer(cfg, seed=0), Presence(cfg.reacquire_s)
    moods = []
    for i in range(2 * FPS):
        t = i / FPS
        p.update(True, t)
        r.render(t, Face(320, 240, 80, 100), (640, 480), p)
        moods.append(r.mood)
    assert moods[0] == "happy" and moods[-1] == "neutral"
    assert moods.index("neutral") == pytest.approx(cfg.happy_s * FPS, abs=1)


def test_gets_sleepy_after_a_while_alone():
    cfg = Config()
    r, p = FaceRenderer(cfg, seed=0), Presence()
    p.update(False, 0.0)
    r.render(cfg.sleepy_after_s - 0.1, presence=p)
    assert r.mood == "neutral"
    r.render(cfg.sleepy_after_s + 0.1, presence=p)
    assert r.mood == "sleepy"
    for i in range(30):
        r.render(cfg.sleepy_after_s + i / FPS, presence=p)
    assert r.gaze[1] > 0.3                  # looking down


def test_static_face_is_the_image_resized(tmp_path):
    path = tmp_path / "face.png"
    cv2.imwrite(str(path), np.full((100, 80, 3), 200, np.uint8))
    s = StaticFace(str(path))
    assert s.render().shape == (SIZE, SIZE, 3) and (s.render() == 200).all()
    assert s.neutral() is s.render() and s.mood == "static"


def test_static_face_needs_a_readable_image(tmp_path):
    with pytest.raises(FileNotFoundError):
        StaticFace(str(tmp_path / "missing.jpg"))


def test_make_face_modes():
    cfg = Config()
    assert isinstance(make_face(cfg), FaceRenderer)
    cfg.face_mode = "static"
    assert make_face(cfg).render().shape == (SIZE, SIZE, 3)   # assets/eyes.jpg, from the app folder
    cfg.face_mode = "anime"
    with pytest.raises(ValueError):
        make_face(cfg)


def test_bundled_eyes_image_is_the_neutral_face():
    img = cv2.imread(os.path.join(APP_DIR, "assets", "eyes.jpg"))
    assert img.shape == (SIZE, SIZE, 3)
    assert np.abs(img.astype(int) - draw_eyes().astype(int)).mean() < 2    # JPEG


def test_module_writes_the_neutral_face(tmp_path):
    out = tmp_path / "eyes.png"
    assert face_main(["face.py", str(out)]) == 0
    assert (cv2.imread(str(out)) == draw_eyes()).all()
    assert face_main(["face.py"]) == 2
