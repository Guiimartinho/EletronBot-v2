"""models/fetch.py: the download, the checksum, and keeping a good copy.

The downloads here are of local files (file:// URLs): no network.
"""
import hashlib
import os
import urllib.request

import pytest

import detector
import fetch


@pytest.fixture
def model(tmp_path, monkeypatch):
    src = tmp_path / "src.onnx"
    src.write_bytes(b"not really a network" * 100)
    entry = {"file": "m.onnx", "url": src.as_uri(),
             "sha256": hashlib.sha256(src.read_bytes()).hexdigest(), "license": ""}
    monkeypatch.setitem(fetch.MODELS, "test", entry)
    return entry


def test_downloads_and_checks_the_file(model, tmp_path):
    dest = tmp_path / "out"
    path = fetch.fetch("test", str(dest))
    assert path == str(dest / "m.onnx") and fetch.sha256(path) == model["sha256"]
    assert os.listdir(dest) == ["m.onnx"]


def test_a_good_copy_is_not_downloaded_again(model, tmp_path, monkeypatch):
    dest = tmp_path / "out"
    fetch.fetch("test", str(dest))

    def no_network(*args, **kwargs):
        raise AssertionError("downloaded again")

    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    assert fetch.fetch("test", str(dest)) == str(dest / "m.onnx")


def test_a_wrong_checksum_leaves_nothing_behind(model, tmp_path):
    model["sha256"] = "0" * 64
    dest = tmp_path / "out"
    with pytest.raises(ValueError, match="SHA-256"):
        fetch.fetch("test", str(dest))
    assert os.listdir(dest) == []


def test_command_line(model, tmp_path, capsys, monkeypatch):
    monkeypatch.setitem(fetch.MODELS, "yunet", model)
    dest = tmp_path / "out"
    assert fetch.main(["--dest", str(dest)]) == 0
    assert capsys.readouterr().out.strip() == str(dest / "m.onnx")
    model["sha256"] = "0" * 64
    assert fetch.main(["--dest", str(dest), "--force"]) == 1
    assert "SHA-256" in capsys.readouterr().out


def test_the_pinned_model_is_the_one_the_detector_looks_for():
    m = fetch.MODELS["yunet"]
    assert m["file"] == detector.YUNET_MODEL
    assert m["url"].endswith("/" + m["file"]) and len(m["sha256"]) == 64
    assert fetch.HERE == os.path.join(detector.APP_DIR, "models")
