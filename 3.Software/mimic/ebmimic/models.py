"""Download the networks that find a person's pose and expression (OpenCV Zoo, 22 MB).

    python ebmimic/models.py              into models/, beside this package
    python ebmimic/models.py --dest DIR   into DIR (then set EBMIMIC_MODELS=DIR)

The program does it by itself the first time.

Each file is pinned to a commit of github.com/opencv/opencv_zoo and checked against its
SHA-256, so what runs is what was tested. All three are under the Apache License 2.0
(the pose ones by Google's MediaPipe team); each model's folder there has its licence.
"""

import argparse
import hashlib
import os
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parents[1] / "models"
ZOO = "https://github.com/opencv/opencv_zoo/raw/26cc381e4d2594bb9f47a26eb8fd96c94a13660d/models"
MODELS = {
    "person_detection_mediapipe/person_detection_mediapipe_2023mar.onnx":
        "47fd5599d6fa17608f03e0eb0ae230baa6e597d7e8a2c8199fe00abea55a701f",
    "pose_estimation_mediapipe/pose_estimation_mediapipe_2023mar.onnx":
        "9d89c599319a18fb7d2e28451a883476164543182bafca5f09eb2cf767ed2f3f",
    "facial_expression_recognition/facial_expression_recognition_mobilefacenet_2022july.onnx":
        "4f61307602fc089ce20488a31d4e4614e3c9753a7d6c41578c854858b183e1a9",
}


def folder() -> Path:
    return Path(os.environ.get("EBMIMIC_MODELS") or HERE)


def _sha256(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() if sys.version_info >= (3, 11) else \
            hashlib.sha256(f.read()).hexdigest()


def missing(dest: Path | None = None) -> list[str]:
    """The models that are not in the folder yet."""
    dest = dest or folder()
    return [name for name in MODELS if not (dest / name.rsplit("/", 1)[1]).is_file()]


def fetch(dest: Path | None = None, base: str = ZOO, timeout: float = 60) -> Path:
    """The folder with the models, downloading the ones that are missing. One that does not
    match its checksum is not kept."""
    dest = Path(dest or folder())
    dest.mkdir(parents=True, exist_ok=True)
    for name in missing(dest):
        path = dest / name.rsplit("/", 1)[1]
        fd, part = tempfile.mkstemp(dir=dest, suffix=".part")
        try:
            with os.fdopen(fd, "wb") as out, urllib.request.urlopen(f"{base}/{name}", timeout=timeout) as r:
                shutil.copyfileobj(r, out)
            got = _sha256(Path(part))
            if got != MODELS[name]:
                raise ValueError(f"{path.name}: its SHA-256 is {got}, not {MODELS[name]}")
            os.replace(part, path)
        finally:
            if os.path.exists(part):
                os.remove(part)
    return dest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Download the pose and expression models.")
    parser.add_argument("--dest", type=Path, default=None, help="another folder")
    args = parser.parse_args(argv)
    try:
        print(fetch(args.dest))
    except (OSError, ValueError) as e:
        print(f"error: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
