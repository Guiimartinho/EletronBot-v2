"""Shared setup for the imitation's tests: its package on the path, and its models if they
were downloaded (ebmimic/models.py, or $EBMIMIC_MODELS)."""
import sys
from pathlib import Path

import pytest

MIMIC = Path(__file__).resolve().parents[1]
if str(MIMIC) not in sys.path:
    sys.path.insert(0, str(MIMIC))

import ebmimic.__main__ as program  # noqa: E402  (it puts the Studio's client on the path)


@pytest.fixture(scope="session")
def models():
    if program.models.missing():
        pytest.skip("the models are not here: python 3.Software/mimic/ebmimic/models.py")
    return program.models.folder()
