"""Face detectors: choosing one, the errors, and finding drawn faces."""
import cv2
import numpy as np
import pytest

import detector
from detector import Face, HaarDetector, YuNetDetector, find_model, largest, make_detector

HAAR = hasattr(cv2, "CascadeClassifier")


def test_face_box_round_trip():
    f = Face.from_box(10, 20, 30, 40, score=0.5)
    assert (f.cx, f.cy, f.w, f.h, f.score) == (25.0, 40.0, 30.0, 40.0, 0.5)
    assert f.box == (10, 20, 30, 40)


def test_face_from_numpy_values_is_plain_floats():
    f = Face.from_box(*np.float32([1.5, 2.5, 3.0, 4.0]), score=np.float32(0.9))
    assert all(type(v) is float for v in f)


def test_largest_picks_the_biggest_face():
    small, big = Face.from_box(0, 0, 10, 10), Face.from_box(50, 50, 20, 30)
    assert largest([small, big]) is big
    assert largest([]) is None


@pytest.fixture
def no_models(tmp_path, monkeypatch):
    """No YuNet model in any of the places the detector looks."""
    monkeypatch.delenv(detector.MODELS_ENV, raising=False)
    monkeypatch.setattr(detector, "APP_DIR", str(tmp_path / "app"))
    return tmp_path


def test_model_search_order(no_models, monkeypatch):
    first, second = no_models / "a", no_models / "b"
    for d in (first, second):
        d.mkdir()
        (d / detector.YUNET_MODEL).write_bytes(b"x")
    monkeypatch.setenv(detector.MODELS_ENV, str(second))
    assert find_model(models_dir=str(first)) == str(first / detector.YUNET_MODEL)
    assert find_model() == str(second / detector.YUNET_MODEL)
    monkeypatch.delenv(detector.MODELS_ENV)
    assert find_model() is None


def test_yunet_without_its_model_says_how_to_get_it(no_models):
    with pytest.raises(FileNotFoundError, match="models/fetch.py"):
        make_detector("yunet")


def test_auto_without_the_model_falls_back_to_haar(no_models):
    if not HAAR:
        pytest.skip("this OpenCV has no Haar cascade")
    assert isinstance(make_detector("auto"), HaarDetector)


def test_auto_without_any_detector_says_what_to_install(no_models, monkeypatch):
    monkeypatch.delattr(cv2, "CascadeClassifier", raising=False)
    with pytest.raises(RuntimeError, match="opencv-contrib-python"):
        make_detector("auto")


def test_haar_missing_from_opencv_points_to_contrib(monkeypatch):
    monkeypatch.delattr(cv2, "CascadeClassifier", raising=False)
    with pytest.raises(RuntimeError, match="contrib"):
        HaarDetector()


def test_haar_with_a_broken_cascade_file(monkeypatch, tmp_path):
    if not HAAR:
        pytest.skip("this OpenCV has no Haar cascade")
    monkeypatch.setattr(detector, "_haar_path", lambda: str(tmp_path / "missing.xml"))
    with pytest.raises(RuntimeError, match="Haar cascade"):
        HaarDetector()


def test_yunet_needs_opencv_4_8(monkeypatch, tmp_path):
    monkeypatch.delattr(cv2, "FaceDetectorYN", raising=False)
    with pytest.raises(RuntimeError, match="4.8"):
        YuNetDetector(str(tmp_path / "model.onnx"))


def test_yunet_model_file_must_exist(tmp_path):
    if not hasattr(cv2, "FaceDetectorYN"):
        pytest.skip("this OpenCV has no YuNet")
    with pytest.raises(FileNotFoundError):
        YuNetDetector(str(tmp_path / "missing.onnx"))


def test_unknown_kind():
    with pytest.raises(ValueError, match="yunet"):
        make_detector("dnn")


@pytest.fixture(params=["haar", "yunet"])
def face_detector(request, yunet_model):
    if request.param == "haar":
        if not HAAR:
            pytest.skip("this OpenCV has no Haar cascade")
        return make_detector("haar")
    if yunet_model is None:
        pytest.skip("YuNet model not fetched (models/fetch.py)")
    return make_detector("yunet")


@pytest.mark.parametrize("cx,cy,s", [(320, 240, 40), (120, 200, 25), (520, 260, 60)])
def test_finds_a_drawn_face(face_detector, scene, cx, cy, s):
    face = face_detector.detect(scene(cx, cy, s))
    assert face is not None
    assert abs(face.cx - cx) < 0.25 * s and abs(face.cy - cy) < 0.5 * s


def test_no_face_on_an_empty_wall(face_detector, scene):
    assert face_detector.detect(scene(face=False)) is None


def test_yunet_on_a_frame_smaller_than_its_input(yunet_model, scene):
    if yunet_model is None:
        pytest.skip("YuNet model not fetched (models/fetch.py)")
    small = cv2.resize(scene(320, 240, 40), (320, 240), interpolation=cv2.INTER_AREA)
    face = YuNetDetector(yunet_model, input_width=480).detect(small)
    assert face is not None and abs(face.cx - 160) < 10
