"""Download the YuNet face-detection model (OpenCV Zoo) for --detector yunet.

    python models/fetch.py              into this folder
    python models/fetch.py --dest DIR   into DIR (then set WEBCAM_FOLLOW_MODELS=DIR)

The file is pinned to a commit of github.com/opencv/opencv_zoo and checked
against its SHA-256, so what runs is what was tested. This version of the
model has a dynamic input size: it runs on OpenCV 4.8 and later, including
OpenCV 5's ONNX engine.

YuNet: MIT licence, Copyright (c) 2020 Shiqi Yu; the licence is at
MODELS["yunet"]["license"].
"""
import argparse
import hashlib
import os
import shutil
import sys
import tempfile
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ZOO = ("https://github.com/opencv/opencv_zoo/raw/26cc381e4d2594bb9f47a26eb8fd96c94a13660d"
       "/models/face_detection_yunet")
MODELS = {
    "yunet": {
        "file": "face_detection_yunet_2026may.onnx",
        "url": f"{ZOO}/face_detection_yunet_2026may.onnx",
        "sha256": "ebafce4e3c118d6554634be5c27ab333b4c047a9a8c3faf1d7cf93101c22f0f0",
        "license": f"{ZOO}/LICENSE",
    },
}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 16), b""):
            h.update(block)
    return h.hexdigest()


def fetch(name="yunet", dest=HERE, force=False, timeout=60):
    """The model's path in dest, downloaded unless a good copy is already
    there. A download that does not match the checksum is deleted."""
    model = MODELS[name]
    path = os.path.join(dest, model["file"])
    if not force and os.path.isfile(path) and sha256(path) == model["sha256"]:
        return path
    os.makedirs(dest, exist_ok=True)
    fd, part = tempfile.mkstemp(dir=dest, prefix=model["file"], suffix=".part")
    try:
        with os.fdopen(fd, "wb") as out, urllib.request.urlopen(model["url"], timeout=timeout) as r:
            shutil.copyfileobj(r, out)
        got = sha256(part)
        if got != model["sha256"]:
            raise ValueError(f"{model['file']}: SHA-256 {got}, expected {model['sha256']}")
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser(description="Download the face-detection model")
    ap.add_argument("--dest", default=HERE, help="folder to put the model in")
    ap.add_argument("--force", action="store_true", help="download even if present")
    args = ap.parse_args(argv)
    try:
        path = fetch("yunet", args.dest, args.force)
    except (OSError, ValueError) as e:
        print(f"error: {e}")
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
