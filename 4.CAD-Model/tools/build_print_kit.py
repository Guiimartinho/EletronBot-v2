#!/usr/bin/env python3
"""Build the 3D-print kit (4.CAD-Model/print-kit) from the STL export of the CAD model.

The author's Fusion 360 model (the source of legacy/4.CAD-Model/ElectronBot.step) was
exported body by body to ElectronBot_STLs.zip: 968 ASCII STL files, 165 MB, mostly
PCB components, so the zip itself is not kept in git. The parts the author had
made ("加工件", fabricated parts) are picked out of it, renamed in English, moved
onto the build plate and written as binary STL, together with manifest.csv
(quantities, sizes, volumes and the move applied to each part).

Only the robot's left arm is in the CAD assembly. Its parts are mirror-symmetric
(front to back) within 0.2 mm, so the same files serve the right arm: the
quantities below count both arms.

Usage:
    python build_print_kit.py [ZIP] [--out DIR]

ZIP defaults to legacy/4.CAD-Model/ElectronBot_STLs.zip and DIR to 4.CAD-Model/print-kit
(both relative to the repository root). Standard library only.
"""

from __future__ import annotations

import argparse
import csv
import io
import re
import struct
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

# (name in the export, file name, quantity per robot, how it is made, where it goes)
# Left and right are the robot's own; the robot faces -Y, so its left is +X.
PARTS = [
    ("头部前壳", "head-front-shell", 1, "print", "head, face side"),
    ("头部后壳", "head-rear-shell", 1, "print", "head, back"),
    ("颈部", "neck", 1, "print", "neck"),
    ("控制板固定件", "control-board-holder", 1, "print", "front of the neck, holds the control board"),
    ("身体前壳", "body-front-shell", 1, "print", "body, front"),
    ("身体后壳-左", "body-rear-shell-left", 1, "print", "body, back left"),
    ("身体后壳-右", "body-rear-shell-right", 1, "print", "body, back right"),
    ("底座上盖", "base-top-cover", 1, "print", "base, top"),
    ("底座下盖", "base-bottom-cover", 1, "print", "base, bottom"),
    ("手臂推杆-左", "arm-push-rod-left", 1, "print", "inside the body, left arm roll"),
    ("手臂推杆-右", "arm-push-rod-right", 1, "print", "inside the body, right arm roll"),
    ("手臂内壳", "arm-inner-shell", 2, "print", "arm, body side"),
    ("手臂外壳", "arm-outer-shell", 2, "print", "arm, outside"),
    ("肩部转轴", "shoulder-shaft", 2, "print", "shoulder"),
    ("手臂推杆轴", "arm-push-rod-shaft", 2, "print", "arm, end of the push rod"),
    ("齿轮 (16 teeth)", "gear-16t", 2, "print", "shoulder pitch, on the servo horn"),
    ("齿轮 (12 teeth)", "gear-12t", 2, "print", "shoulder pitch, on the shoulder shaft"),
    ("推杆挡球", "push-rod-stop", 2, "rubber cord", "on the push-rod screw; cut from rubber cord, not printed"),
]

MANIFEST_FIELDS = ["file", "part", "source_name", "quantity", "make", "location",
                   "size_x_mm", "size_y_mm", "size_z_mm", "volume_cm3", "triangles",
                   "offset_x_mm", "offset_y_mm", "offset_z_mm"]

Triangle = tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]


# ------------------------------------------------------------------------- STL io


def read_stl(data: bytes) -> list[Triangle]:
    """Triangles of an ASCII or binary STL (binary headers may also start with 'solid',
    so the size decides first)."""
    if len(data) >= 84 and len(data) == 84 + 50 * struct.unpack_from("<I", data, 80)[0]:
        return [(f[3:6], f[6:9], f[9:12])
                for f in struct.iter_unpack("<12f2x", data[84:])]
    if not data.lstrip()[:5].lower() == b"solid":
        raise ValueError("not an STL file")
    v = [(float(x), float(y), float(z))
         for x, y, z in re.findall(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", data)]
    if not v or len(v) % 3:
        raise ValueError(f"ASCII STL with {len(v)} vertices")
    return [(v[i], v[i + 1], v[i + 2]) for i in range(0, len(v), 3)]


def normal(t: Triangle) -> tuple[float, float, float]:
    (ax, ay, az), (bx, by, bz), (cx, cy, cz) = t
    ux, uy, uz, vx, vy, vz = bx - ax, by - ay, bz - az, cx - ax, cy - ay, cz - az
    n = (uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx)
    length = (n[0] ** 2 + n[1] ** 2 + n[2] ** 2) ** 0.5
    return (0.0, 0.0, 0.0) if length == 0 else (n[0] / length, n[1] / length, n[2] / length)


def write_stl(tris: list[Triangle], title: str) -> bytes:
    """Binary STL; the header carries the title."""
    out = io.BytesIO()
    out.write(title.encode("ascii")[:80].ljust(80, b" "))
    out.write(struct.pack("<I", len(tris)))
    for t in tris:
        out.write(struct.pack("<12fH", *normal(t), *t[0], *t[1], *t[2], 0))
    return out.getvalue()


# --------------------------------------------------------------------- geometry


def bounds(tris: list[Triangle]) -> tuple[list[float], list[float]]:
    lo, hi = [float("inf")] * 3, [float("-inf")] * 3
    for t in tris:
        for p in t:
            for k in range(3):
                lo[k] = min(lo[k], p[k])
                hi[k] = max(hi[k], p[k])
    return lo, hi


def volume_mm3(tris: list[Triangle]) -> float:
    """Signed volume (divergence theorem); positive when the normals point outwards."""
    total = 0.0
    for a, b, c in tris:
        total += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
                  + a[2] * (b[0] * c[1] - b[1] * c[0]))
    return total / 6.0


def open_edges(tris: list[Triangle]) -> int:
    """Directed edges without exactly one opposite edge: 0 for a closed, consistently
    oriented mesh."""
    count: dict[tuple, int] = {}
    for a, b, c in tris:
        for e in ((a, b), (b, c), (c, a)):
            count[e] = count.get(e, 0) + 1
    return sum(1 for (p, q), n in count.items() if n != 1 or count.get((q, p), 0) != 1)


def fmt(x: float, places: int) -> str:
    """Fixed-point text without a '-0.000' for values that round to zero."""
    s = f"{x:.{places}f}"
    return s[1:] if s.startswith("-") and float(s) == 0 else s


def to_plate(tris: list[Triangle]) -> tuple[list[Triangle], tuple[float, float, float]]:
    """Move the part so it is centred on X/Y and stands on Z = 0 (orientation kept)."""
    lo, hi = bounds(tris)
    off = (-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2])
    moved = [tuple((p[0] + off[0], p[1] + off[1], p[2] + off[2]) for p in t) for t in tris]
    return moved, off


# ------------------------------------------------------------------------ build


def entry_name(info: zipfile.ZipInfo) -> str:
    """Zip entry name; entries without the UTF-8 flag were stored as cp437."""
    if info.flag_bits & 0x800:
        return info.filename
    try:
        return info.filename.encode("cp437").decode("utf-8")
    except UnicodeError:
        return info.filename


def find_parts(zf: zipfile.ZipFile) -> dict[str, zipfile.ZipInfo]:
    """Map each PARTS source name to its zip entry ('..._加工件_1_<name>_1_<body>.stl')."""
    found: dict[str, list[zipfile.ZipInfo]] = {src: [] for src, *_ in PARTS}
    for info in zf.infolist():
        m = re.search(r"_加工件_1_(.+?)_1_[^/]*\.stl$", entry_name(info), re.I)
        if m and m.group(1) in found:
            found[m.group(1)].append(info)
    extra = {m.group(1) for info in zf.infolist()
             if (m := re.search(r"_加工件_1_(.+?)_1_[^/]*\.stl$", entry_name(info), re.I))} - set(found)
    problems = [f"{src}: {len(v)} files" for src, v in found.items() if len(v) != 1]
    if extra:
        problems.append(f"fabricated parts not in PARTS: {sorted(extra)}")
    if problems:
        raise SystemExit("unexpected export content: " + "; ".join(problems))
    return {src: v[0] for src, v in found.items()}


def build(zip_path: Path, out_dir: Path) -> list[dict]:
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    with zipfile.ZipFile(zip_path) as zf:
        entries = find_parts(zf)
        for src, stem, qty, make, where in PARTS:
            tris, off = to_plate(read_stl(zf.read(entries[src])))
            data = write_stl(tris, f"ElectronBot v2 print kit: {stem} (mm)")
            (out_dir / f"{stem}.stl").write_bytes(data)
            final = read_stl(data)  # stats from what was written (float32)
            if open_edges(final):
                raise SystemExit(f"{stem}: mesh is not closed")
            lo, hi = bounds(final)
            rows.append({
                "file": f"{stem}.stl", "part": stem.replace("-", " "), "source_name": src,
                "quantity": qty, "make": make, "location": where,
                "size_x_mm": fmt(hi[0] - lo[0], 2), "size_y_mm": fmt(hi[1] - lo[1], 2),
                "size_z_mm": fmt(hi[2] - lo[2], 2), "volume_cm3": fmt(volume_mm3(final) / 1000, 3),
                "triangles": len(final),
                "offset_x_mm": fmt(off[0], 4), "offset_y_mm": fmt(off[1], 4), "offset_z_mm": fmt(off[2], 4),
            })
    with open(out_dir / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=MANIFEST_FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("zip", nargs="?", type=Path, default=REPO / "legacy" / "4.CAD-Model" / "ElectronBot_STLs.zip")
    ap.add_argument("--out", type=Path, default=REPO / "4.CAD-Model" / "print-kit")
    args = ap.parse_args(argv)
    rows = build(args.zip, args.out)
    printed = [r for r in rows if r["make"] == "print"]
    print(f"{len(rows)} parts written to {args.out}: {sum(r['quantity'] for r in printed)} pieces to print, "
          f"{sum(float(r['volume_cm3']) * r['quantity'] for r in printed):.1f} cm3 of material")
    return 0


if __name__ == "__main__":
    sys.exit(main())
