"""Shared setup for the voice assistant's tests: its package on the path, and its models if
they were downloaded (ebvoice/models.py, or $EBVOICE_MODELS)."""
import importlib.util
import sys
from pathlib import Path

import pytest

VOICE = Path(__file__).resolve().parents[1]
if str(VOICE) not in sys.path:
    sys.path.insert(0, str(VOICE))

import ebvoice.__main__  # noqa: E402,F401  (it puts the Studio's client on the path)
from ebvoice import models as speech  # noqa: E402


@pytest.fixture(scope="session")
def models():
    for module in ("faster_whisper", "piper_tts"):
        if importlib.util.find_spec(module) is None:
            pytest.skip(f"{module} is not installed")
    if speech.missing([*speech.needed("faber"), *speech.needed("cadu", ears=False)]):
        pytest.skip("the models are not here: python 3.Software/voice-assistant/ebvoice/models.py")
    return speech.folder()
