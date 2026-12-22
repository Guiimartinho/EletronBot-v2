"""The speech models: which they are, and downloading them (547 MB for one language).

    python ebvoice/models.py --language pt            into models/, beside this package
    python ebvoice/models.py --language pt --dest DIR into DIR (then set EBVOICE_MODELS=DIR)

The program does it by itself the first time. Each file is pinned to a commit of its Hugging
Face repository and checked against its SHA-256.

* Listening: Whisper "small", converted for CTranslate2 by Systran (MIT).
* Speaking: Piper voices, from recordings in the public domain (CC0, LibriVox).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parents[1] / "models"
HUB = "https://huggingface.co"
WHISPER = "Systran/faster-whisper-small/resolve/536b0662742c02347bc0e980a01041f333bce120"
PIPER = "rhasspy/piper-voices/resolve/97f2183611472245675bc257b5849a85ad0e853e"
EARS = "faster-whisper-small"
# The first voice of each language is the usual one.
VOICES = {"pt": ("faber", "cadu", "jeff"), "en": ("kristin",)}
FULL = {"faber": "pt_BR-faber-medium", "cadu": "pt_BR-cadu-medium", "jeff": "pt_BR-jeff-medium", "kristin": "en_US-kristin-medium"}
# Where each file goes: (where it comes from, SHA-256).
FILES = {
    f"{EARS}/config.json": (f"{WHISPER}/config.json", "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"),
    f"{EARS}/model.bin": (f"{WHISPER}/model.bin", "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
    f"{EARS}/tokenizer.json": (f"{WHISPER}/tokenizer.json", "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
    f"{EARS}/vocabulary.txt": (f"{WHISPER}/vocabulary.txt", "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
    "pt_BR-faber-medium.onnx": (f"{PIPER}/pt/pt_BR/faber/medium/pt_BR-faber-medium.onnx", "75e913eb463db0b6ac7ddf68d3e4c9ac19ace36dc3b710a81039b448352b8ffc"),
    "pt_BR-faber-medium.onnx.json": (f"{PIPER}/pt/pt_BR/faber/medium/pt_BR-faber-medium.onnx.json", "6b6801319e5a70aa4d75c63343515f55d1cd671ecd1ac511586bc16216812261"),
    "pt_BR-cadu-medium.onnx": (f"{PIPER}/pt/pt_BR/cadu/medium/pt_BR-cadu-medium.onnx", "d5a662e3f606d5a49dd29ba9ce90c304ae45dd9543f8b0c773bcb0de282499de"),
    "pt_BR-cadu-medium.onnx.json": (f"{PIPER}/pt/pt_BR/cadu/medium/pt_BR-cadu-medium.onnx.json", "28c27ae86debf5e304176c5be533bbb3a483e456f42272eeb7dbfede48dae741"),
    "pt_BR-jeff-medium.onnx": (f"{PIPER}/pt/pt_BR/jeff/medium/pt_BR-jeff-medium.onnx", "82ddcdb01a0342f078bd89ce2815eda27185818d15e15f06fb9a72ac3bce94e1"),
    "pt_BR-jeff-medium.onnx.json": (f"{PIPER}/pt/pt_BR/jeff/medium/pt_BR-jeff-medium.onnx.json", "8dc6e33760a02bc217ae83f8a8ede973c08b0e46c240f48f7f9fb9f0dbe45e0b"),
    "en_US-kristin-medium.onnx": (f"{PIPER}/en/en_US/kristin/medium/en_US-kristin-medium.onnx", "5849957f929cbf720c258f8458692d6103fff2f0e3d3b19c8259474bb06a18d4"),
    "en_US-kristin-medium.onnx.json": (f"{PIPER}/en/en_US/kristin/medium/en_US-kristin-medium.onnx.json", "5681426d4aead22195de70531eeeeddb46493cfaffc5764b2ea3db73428b651c"),
}


def folder() -> Path:
    return Path(os.environ.get("EBVOICE_MODELS") or HERE)


def needed(voice: str, ears: bool = True) -> list[str]:
    """The files to speak with a voice and, with `ears`, to listen."""
    return [name for name in FILES if name.startswith(FULL[voice]) or ears and name.startswith(EARS)]


def missing(names: list[str], dest: Path | None = None) -> list[str]:
    return [name for name in names if not ((dest or folder()) / name).is_file()]


def fetch(names: list[str], dest: Path | None = None, base: str = HUB, timeout: float = 60) -> Path:
    """The folder with these files, downloading the ones that are missing. One that does not
    match its checksum is not kept."""
    dest = Path(dest or folder())
    for name in missing(names, dest):
        source, expected = FILES[name]
        path = dest / name
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, part = tempfile.mkstemp(dir=path.parent, suffix=".part")
        try:
            digest = hashlib.sha256()
            with os.fdopen(fd, "wb") as out, urllib.request.urlopen(f"{base}/{source}", timeout=timeout) as r:
                while block := r.read(1 << 20):
                    digest.update(block)
                    out.write(block)
            if digest.hexdigest() != expected:
                raise ValueError(f"{name}: its SHA-256 is {digest.hexdigest()}, not {expected}")
            shutil.move(part, path)
        finally:
            if os.path.exists(part):
                os.remove(part)
    return dest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Download the speech models.")
    parser.add_argument("--language", choices=tuple(VOICES), default="pt")
    parser.add_argument("--voice", choices=tuple(FULL), default=None)
    parser.add_argument("--dest", type=Path, default=None, help="another folder")
    args = parser.parse_args(argv)
    try:
        print(fetch(needed(args.voice or VOICES[args.language][0]), args.dest))
    except (OSError, ValueError) as e:
        print(f"error: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
