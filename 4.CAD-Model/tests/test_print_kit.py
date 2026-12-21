"""Tests for the print kit: the STL helpers, the committed files against their
manifest, and (when the CAD export is present) a rebuild that must give the same bytes.

Run from the repository root:
    python -m pytest 4.CAD-Model/tests -v
"""
import csv
import os
import struct
import sys
from pathlib import Path

import pytest

CAD = Path(__file__).resolve().parents[1]
KIT = CAD / "print-kit"
EXPORT = CAD.parent / "legacy" / "4.CAD-Model" / "ElectronBot_STLs.zip"

sys.path.insert(0, os.fspath(CAD / "tools"))

import build_print_kit as bpk  # noqa: E402

O, X, Y, Z = (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)
TETRA = [(O, Y, X), (O, X, Z), (O, Z, Y), (X, Y, Z)]  # unit tetrahedron, normals outwards


def ascii_stl(tris):
    lines = ["solid test"]
    for t in tris:
        lines += ["  facet normal 0 0 0", "    outer loop"]
        lines += [f"      vertex {p[0]:e} {p[1]:e} {p[2]:e}" for p in t]
        lines += ["    endloop", "  endfacet"]
    return ("\n".join(lines + ["endsolid test"]) + "\n").encode()


def manifest():
    with open(KIT / "manifest.csv", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


# ------------------------------------------------------------------ STL helpers


def test_ascii_and_binary_round_trip():
    assert bpk.read_stl(ascii_stl(TETRA)) == TETRA
    data = bpk.write_stl(TETRA, "unit tetrahedron")
    assert len(data) == 84 + 50 * len(TETRA)
    assert data[:16] == b"unit tetrahedron" and data[16:80] == b" " * 64
    assert bpk.read_stl(data) == TETRA


def test_binary_whose_header_starts_with_solid():
    data = bytearray(bpk.write_stl(TETRA, "x"))
    data[:5] = b"solid"
    assert bpk.read_stl(bytes(data)) == TETRA


def test_written_normals_follow_the_winding():
    data = bpk.write_stl(TETRA, "x")
    normals = [struct.unpack_from("<3f", data, 84 + 50 * i) for i in range(4)]
    assert normals[0] == (0.0, 0.0, -1.0) and normals[1] == (0.0, -1.0, 0.0)
    assert normals[3] == pytest.approx((3 ** -0.5,) * 3)


def test_rejects_truncated_files():
    with pytest.raises(ValueError):
        bpk.read_stl(bpk.write_stl(TETRA, "x")[:-10])
    with pytest.raises(ValueError):
        bpk.read_stl(ascii_stl(TETRA).replace(b"vertex 1", b"vrtx 1", 1))


def test_volume_and_closed_mesh():
    assert bpk.volume_mm3(TETRA) == pytest.approx(1 / 6)
    assert bpk.open_edges(TETRA) == 0
    assert bpk.open_edges(TETRA[:3]) > 0                                  # a hole
    assert bpk.open_edges([TETRA[0][::-1]] + TETRA[1:]) > 0               # a flipped face
    assert bpk.volume_mm3([t[::-1] for t in TETRA]) == pytest.approx(-1 / 6)  # inside out


def test_to_plate_centres_and_lifts():
    moved_in = [tuple((p[0] + 10, p[1] - 4, p[2] + 7) for p in t) for t in TETRA]
    moved, off = bpk.to_plate(moved_in)
    lo, hi = bpk.bounds(moved)
    assert off == (-10.5, 3.5, -7.0)
    assert lo[2] == 0 and (lo[0] + hi[0]) / 2 == 0 and (lo[1] + hi[1]) / 2 == 0


def test_fmt_has_no_negative_zero():
    assert bpk.fmt(-0.00001, 4) == "0.0000"
    assert bpk.fmt(-0.5, 2) == "-0.50"


# ------------------------------------------------------------- committed files


def test_manifest_lists_exactly_the_kit_files():
    assert {r["file"] for r in manifest()} == {p.name for p in KIT.glob("*.stl")}
    assert [r["file"] for r in manifest()] == [f"{stem}.stl" for _, stem, *_ in bpk.PARTS]


@pytest.mark.parametrize("row", manifest(), ids=lambda r: r["file"])
def test_kit_file_matches_manifest(row):
    tris = bpk.read_stl((KIT / row["file"]).read_bytes())
    lo, hi = bpk.bounds(tris)
    assert len(tris) == int(row["triangles"])
    assert bpk.open_edges(tris) == 0                    # closed and consistently oriented
    assert lo[2] == 0                                   # stands on the build plate
    assert abs(lo[0] + hi[0]) < 1e-5 and abs(lo[1] + hi[1]) < 1e-5
    assert [bpk.fmt(hi[k] - lo[k], 2) for k in range(3)] == [row["size_x_mm"], row["size_y_mm"], row["size_z_mm"]]
    assert bpk.fmt(bpk.volume_mm3(tris) / 1000, 3) == row["volume_cm3"]
    assert float(row["volume_cm3"]) > 0


def test_quantities():
    rows = {r["file"][:-4]: r for r in manifest()}
    for stem in ("arm-inner-shell", "arm-outer-shell", "shoulder-shaft", "arm-push-rod-shaft",
                 "gear-12t", "gear-16t"):
        assert rows[stem]["quantity"] == "2", stem        # one per arm
    for stem in ("arm-push-rod-left", "arm-push-rod-right", "body-rear-shell-left", "body-rear-shell-right"):
        assert rows[stem]["quantity"] == "1", stem
    assert [s for s, r in rows.items() if r["make"] != "print"] == ["push-rod-stop"]
    assert sum(int(r["quantity"]) for r in rows.values() if r["make"] == "print") == 23


# ------------------------------------------------------------------ rebuild


@pytest.mark.skipif(not EXPORT.exists(), reason="CAD export legacy/4.CAD-Model/ElectronBot_STLs.zip not present")
def test_rebuild_gives_the_committed_files(tmp_path):
    bpk.build(EXPORT, tmp_path)
    for path in [*KIT.glob("*.stl"), KIT / "manifest.csv"]:
        assert (tmp_path / path.name).read_bytes() == path.read_bytes(), path.name
