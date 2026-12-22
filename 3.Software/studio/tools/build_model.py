#!/usr/bin/env python3
"""Build the robot's 3D model for the browser: ebstudio/web/model/electronbot.glb.

    pip install -r requirements.txt     # in this folder
    python build_model.py

It takes what the animation takes (4.CAD-Model/animation/render.py):

* legacy/4.CAD-Model/ElectronBot_STLs.zip, the author's CAD assembly exported body by
  body (4.CAD-Model/README.md: the file is not kept in Git);
* the glass from the author's Electron Studio model;
* the boards' images, 1.Hardware/kicad/renders/*.webp, as textures;
* the joints, from 4.CAD-Model/animation/motion.py.

Most parts are reduced to a few hundred or thousand triangles and keep the shading of the
full ones: each corner takes its normal from the nearest place on the original. The front
of the head and of the body stay whole: around their openings, that is not enough. The
file is small enough for Git, and the page needs nothing else.

The nodes are the rigid groups of motion.links(). Each stands in the CAD assembly's
frame (mm; the robot faces -Y, its left is +X, up is +Z), so a joint is a turn about an
axis through a point of that frame. Those axes and points are in the root node's
`extras`, and web/js/kinematics.js turns them into poses.
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import sys
from pathlib import Path

import numpy as np

STUDIO = Path(__file__).resolve().parents[1]
REPO = STUDIO.parents[1]
ANIMATION = REPO / "4.CAD-Model/animation"
RENDERS = REPO / "1.Hardware/kicad/renders"
OUT = STUDIO / "ebstudio/web/model/electronbot.glb"
sys.path.insert(0, str(ANIMATION))

import motion  # noqa: E402
import render  # noqa: E402

UNIT = 1 / 256          # the positions are 16-bit integers in this unit (mm): +-128 mm
CREASE = 40.0           # edges sharper than this stay sharp (degrees)

ALL = 1_000_000
# Part -> (triangles to keep, node). Parts on both sides are in the model once: the
# right side's nodes show the left one's meshes in a mirrored frame.
KEEP = {
    "base-bottom": (1500, "base"),
    "base-top": (2200, "base"),
    "waist-bearing": (600, "base"),
    "waist-servo": (900, "body"),
    "neck": (1200, "body"),
    "body-front": (ALL, "body"),
    "body-rear-left": (3400, "body"),
    "body-rear-right": (3400, "body"),
    "camera": (244, "body"),
    "head-front": (ALL, "head"),
    "head-rear": (5000, "head"),
    "board-holder": (400, "head"),
    "neck-servo": (900, "head"),
    "glass": (900, "head"),
    "pitch-servo": (900, "side"),
    "roll-servo": (900, "side"),
    "shoulder-bearing": (500, "side"),
    "gear-16t": (1800, "gear16"),
    "lever": (700, "lever"),
    "gear-12t": (1100, "shoulder"),
    "shoulder-shaft": (700, "shoulder"),
    "screw": (400, "rod"),
    "stop": (250, "rod"),
    "pin": (250, "arm"),
    "arm-inner": (2200, "arm"),
    "arm-outer": (2200, "arm"),
}
# What the page can make see-through, to show the inside.
SHELLS = {"body-front", "body-rear-left", "body-rear-right", "head-front", "head-rear",
          "arm-inner", "arm-outer", "base-top"}

# Board -> its renders, the edges of the image in the board's frame (mm, from its GLB:
# centred, x to the right, seen from the component side) and the textures' width.
BOARDS = {
    "head-board": ("ElectronBot", (-18.76, -19.67, 18.76, 19.67), 512),
    "sensor-board": ("SensorBoard", (-17.0, -12.35, 17.0, 12.0), 512),
    "base-board": ("BaseConnector", (-11.12, -7.35, 11.12, 8.46), 256),
    "pitch-drive": ("ServoDrive", (-3.81, -4.51, 3.81, 4.5), 160),
}
BOARD_NODES = {
    "head-board": "head", "neck-drive": "head", "base-board": "base",
    "sensor-board": "body", "waist-drive": "body", "pitch-drive": "body", "roll-drive": "body",
}
THICKNESS = 1.0         # of the boards (mm)

GLASS = ((0.75, 0.82, 0.9, 0.10), 0.05, 0.0)


# ------------------------------------------------------------------- meshes


def weld(tris: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(vertices, faces) of triangles (n, 3, 3), without degenerate ones."""
    v, inv = np.unique(tris.reshape(-1, 3).round(4), axis=0, return_inverse=True)
    f = inv.reshape(-1, 3)
    return v, f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])]


def face_normals(v: np.ndarray, f: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Unit normals and areas."""
    n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]).astype(float)
    size = np.linalg.norm(n, axis=1)
    return n / np.maximum(size, 1e-12)[:, None], size / 2


def corner_normals(v: np.ndarray, f: np.ndarray, crease: float = CREASE) -> np.ndarray:
    """A normal per corner (n, 3, 3): the mean of the faces around the vertex that are
    within `crease` degrees of the corner's own face."""
    n, area = face_normals(v, f)
    corner_vertex = f.ravel()
    corner_face = np.repeat(np.arange(len(f)), 3)
    order = np.argsort(corner_vertex, kind="stable")
    counts = np.bincount(corner_vertex, minlength=len(v))
    first = np.concatenate([[0], np.cumsum(counts)[:-1]])
    # Every (corner, face around the same vertex) pair.
    many = counts[corner_vertex]
    pair_corner = np.repeat(np.arange(len(corner_vertex)), many)
    step = np.arange(many.sum()) - np.repeat(np.cumsum(many) - many, many)
    pair_face = corner_face[order[first[corner_vertex[pair_corner]] + step]]
    near = np.einsum("ij,ij->i", n[corner_face[pair_corner]], n[pair_face]) > math.cos(math.radians(crease))
    out = np.zeros((len(corner_vertex), 3))
    np.add.at(out, pair_corner[near], n[pair_face[near]] * area[pair_face[near], None])
    size = np.linalg.norm(out, axis=1)
    flat = size < 1e-12
    out[flat] = n[corner_face[flat]]
    return (out / np.maximum(np.linalg.norm(out, axis=1), 1e-12)[:, None]).reshape(-1, 3, 3)


def reduce_mesh(tris: np.ndarray, target: int) -> tuple[np.ndarray, np.ndarray]:
    """(corner positions, corner normals), each (n, 3, 3), of about `target` triangles.
    The normals are the original's, at the nearest place that faces the same way."""
    import fast_simplification
    from scipy.spatial import cKDTree

    v, f = weld(tris)
    normals = corner_normals(v, f)
    if len(f) <= target:
        return v[f], normals
    v2, f2 = fast_simplification.simplify(v.astype(np.float32), f.astype(np.int32),
                                          target_count=target, agg=4)
    v2, f2 = weld(np.asarray(v2, float)[np.asarray(f2)])
    faces, _ = face_normals(v2, f2)
    corners = v2[f2].reshape(-1, 3)
    source, source_n = v[f].reshape(-1, 3), normals.reshape(-1, 3)
    distance, index = cKDTree(source).query(corners, k=min(32, len(source)))
    alike = np.einsum("ijk,ik->ij", source_n[index], np.repeat(faces, 3, axis=0))
    best = np.argmax(np.minimum(alike, 0.8) - 1.5 * (distance - distance[:, :1]), axis=1)
    rows = np.arange(len(corners))
    out = source_n[index[rows, best]]
    # Nothing on the original faces this way (a sliver): the face's own normal.
    lost = alike[rows, best] < 0.3
    out[lost] = np.repeat(faces, 3, axis=0)[lost]
    return corners.reshape(-1, 3, 3), out.reshape(-1, 3, 3)


# ---------------------------------------------------------------- glTF file


class Glb:
    """A binary glTF 2.0 file, written piece by piece."""

    def __init__(self):
        self.data = bytearray()
        self.json = {
            "asset": {"version": "2.0", "generator": "ElectronBot build_model.py",
                      "copyright": "peng-zhihui and contributors, GPL-3.0"},
            "extensionsUsed": ["KHR_mesh_quantization", "EXT_texture_webp"],
            "extensionsRequired": ["KHR_mesh_quantization"],
            "scene": 0, "scenes": [{"nodes": [0]}],
            "nodes": [], "meshes": [], "materials": [], "accessors": [], "bufferViews": [],
            "textures": [], "images": [],
            "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}],
        }

    def add(self, kind: str, item: dict) -> int:
        self.json[kind].append(item)
        return len(self.json[kind]) - 1

    def view(self, raw: bytes, **extra) -> int:
        self.data += b"\0" * (-len(self.data) % 4)
        start = len(self.data)
        self.data += raw
        return self.add("bufferViews", {"buffer": 0, "byteOffset": start, "byteLength": len(raw), **extra})

    def mesh(self, name: str, pos: np.ndarray, nrm: np.ndarray, material: int, uv: np.ndarray | None = None) -> int:
        """Corners (n, 3, 3) as an indexed mesh; the positions in UNITs, the normals in bytes."""
        p = np.rint(pos.reshape(-1, 3) / UNIT)
        if np.abs(p).max() > 32767:
            raise ValueError(f"{name}: out of the 16-bit range")
        rows = [p, np.rint(nrm.reshape(-1, 3) * 127)]
        if uv is not None:
            rows.append(np.rint(uv.reshape(-1, 2) * 65535))
        corners, index = np.unique(np.concatenate(rows, axis=1).astype(np.int32), axis=0, return_inverse=True)
        faces = index.reshape(-1, 3)
        faces = faces[(faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])]
        n = len(corners)
        at = {}
        view = self.view(np.pad(corners[:, :3], ((0, 0), (0, 1))).astype("<i2").tobytes(), byteStride=8, target=34962)
        at["POSITION"] = self.add("accessors", {
            "bufferView": view, "componentType": 5122, "count": n, "type": "VEC3",
            "min": corners[:, :3].min(0).tolist(), "max": corners[:, :3].max(0).tolist()})
        view = self.view(np.pad(corners[:, 3:6], ((0, 0), (0, 1))).astype("i1").tobytes(), byteStride=4, target=34962)
        at["NORMAL"] = self.add("accessors", {
            "bufferView": view, "componentType": 5120, "normalized": True, "count": n, "type": "VEC3"})
        if uv is not None:
            view = self.view(corners[:, 6:8].astype("<u2").tobytes(), byteStride=4, target=34962)
            at["TEXCOORD_0"] = self.add("accessors", {
                "bufferView": view, "componentType": 5123, "normalized": True, "count": n, "type": "VEC2"})
        small = n <= 65535
        view = self.view(faces.astype("<u2" if small else "<u4").tobytes(), target=34963)
        index = self.add("accessors", {"bufferView": view, "componentType": 5123 if small else 5125,
                                       "count": int(faces.size), "type": "SCALAR"})
        return self.add("meshes", {"name": name, "primitives": [
            {"attributes": at, "indices": index, "material": material}]})

    def material(self, name: str, color, roughness: float, metallic: float, **extra) -> int:
        rgba = [round(float(c), 4) for c in (*color, 1.0)[:4]]
        return self.add("materials", {"name": name, "pbrMetallicRoughness": {
            "baseColorFactor": rgba, "roughnessFactor": roughness, "metallicFactor": metallic}, **extra})

    def texture(self, webp: bytes) -> int:
        image = self.add("images", {"bufferView": self.view(webp), "mimeType": "image/webp"})
        return self.add("textures", {"sampler": 0, "extensions": {"EXT_texture_webp": {"source": image}}})

    def bytes(self) -> bytes:
        self.data += b"\0" * (-len(self.data) % 4)
        self.json["buffers"] = [{"byteLength": len(self.data)}]
        text = json.dumps({k: v for k, v in self.json.items() if v != []}, separators=(",", ":")).encode()
        text += b" " * (-len(text) % 4)
        return (struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(self.data))
                + struct.pack("<I4s", len(text), b"JSON") + text
                + struct.pack("<I4s", len(self.data), b"BIN\0") + bytes(self.data))


# ------------------------------------------------------------------- model


def listed(v) -> list[float]:
    return [round(float(x), 6) for x in v]


def joints() -> dict:
    """What web/js/kinematics.js needs, from motion.py. `side`: the left shoulder; the
    right one is the same in the mirrored frame."""
    s, a, y, c = motion.SHOULDER, motion.A, motion.Y, motion.C
    return {
        "limits": {name: list(limits) for name, limits in motion.LIMITS.items()},
        "raised": {"pitch": motion.RAISED_PITCH, "min_roll": motion.RAISED_MIN_ROLL},
        "body": {"axis": [0, 0, 1], "point": listed(motion.WAIST)},
        "head": {"axis": [1, 0, 0], "point": listed(motion.NECK)},
        "side": {
            "shoulder": {"axis": listed(a), "point": listed(s)},
            "arm": {"axis": listed(y), "point": listed(s + motion.HINGE[0] * a + motion.HINGE[1] * c)},
            "gear16": {"axis": listed(a), "point": listed(s + motion.GEAR_16[0] * y + motion.GEAR_16[1] * c),
                       "ratio": 12 / 16},
            "lever": {"axis": listed(c), "point": listed(s + motion.LEVER[0] * a + motion.LEVER[1] * y)},
            "rod": {"axis": listed(a), "offset": motion.HINGE[1] - motion.PIN[1], "arm": motion.LEVER[1]},
        },
    }


def board_texture(path: Path, width: int) -> bytes:
    """A board's render, cropped to its opaque part, as the bytes of a WebP."""
    import cv2

    image = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)
    ys, xs = np.where(image[..., 3] > 128)
    image = image[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    height = round(width * image.shape[0] / image.shape[1])
    ok, out = cv2.imencode(".webp", cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA),
                           [cv2.IMWRITE_WEBP_QUALITY, 82])
    if not ok:
        raise RuntimeError(f"cannot encode {path.name}")
    return out.tobytes()


def quad(corners, uv, normal) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    i = [0, 1, 2, 0, 2, 3]
    return (np.array(corners, float)[i].reshape(2, 3, 3), np.tile(np.array(normal, float), (2, 3, 1)),
            np.array(uv, float)[i].reshape(2, 3, 2))


def board_faces(box) -> dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """The two sides of a board, in its frame, with the texture's coordinates."""
    x0, y0, x1, y1 = box
    t = THICKNESS / 2
    return {
        "top": quad([(x0, y0, t), (x1, y0, t), (x1, y1, t), (x0, y1, t)], [(0, 1), (1, 1), (1, 0), (0, 0)], (0, 0, 1)),
        # Seen from below, the board's x runs to the left.
        "bottom": quad([(x1, y0, -t), (x0, y0, -t), (x0, y1, -t), (x1, y1, -t)],
                       [(0, 1), (1, 1), (1, 0), (0, 0)], (0, 0, -1)),
    }


def disc(segments: int = 64) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The lit part of the display, facing -Y, with the 240x240 image over it."""
    y, zc, r = render.SCREEN
    a = np.linspace(0, 2 * math.pi, segments, endpoint=False)
    ring = np.stack([r * np.cos(a), np.full(segments, y), zc + r * np.sin(a)], 1)
    uv = np.stack([0.5 + 0.5 * np.cos(a), 0.5 - 0.5 * np.sin(a)], 1)
    nxt = np.roll(np.arange(segments), -1)
    pos = np.stack([np.tile([0.0, y, zc], (segments, 1)), ring, ring[nxt]], 1)
    return pos, np.tile([0.0, -1.0, 0.0], (segments, 3, 1)), np.stack([np.full((segments, 2), 0.5), uv, uv[nxt]], 1)


def build() -> tuple[Glb, dict[str, tuple[int, int]]]:
    glb = Glb()
    counts = {}
    up = [-math.sqrt(0.5), 0.0, 0.0, math.sqrt(0.5)]     # from Z up to glTF's Y up
    root = glb.add("nodes", {"name": "electronbot", "rotation": up, "scale": [0.001] * 3,
                             "extras": joints(), "children": []})

    def node(name: str, parent: int, **extra) -> int:
        i = glb.add("nodes", {"name": name, **extra})
        glb.json["nodes"][parent].setdefault("children", []).append(i)
        return i

    nodes = {"base": node("base", root), "body": node("body", root)}
    nodes["head"] = node("head", nodes["body"])
    for side in ("left", "right"):
        mirrored = {"scale": [-1, 1, 1]} if side == "right" else {}
        nodes[f"{side}_side"] = s = node(f"{side}_side", nodes["body"], **mirrored)
        nodes[f"{side}_shoulder"] = shoulder = node(f"{side}_shoulder", s)
        nodes[f"{side}_arm"] = node(f"{side}_arm", shoulder)
        nodes[f"{side}_rod"] = node(f"{side}_rod", shoulder)
        nodes[f"{side}_gear16"] = node(f"{side}_gear16", s)
        nodes[f"{side}_lever"] = node(f"{side}_lever", s)

    # The parts.
    materials = {name: glb.material(name, color, rough, metal)
                 for name, (color, rough, metal) in render.MATERIALS.items() if name != "board"}
    materials["shell"] = {}
    glass = glb.material("glass", *GLASS, alphaMode="BLEND")
    parts = render.read_parts(render.ZIP, set(KEEP) - {"glass"})
    parts["glass"] = render.read_glass()
    for name, (target, place) in KEEP.items():
        pos, nrm = reduce_mesh(parts[name], target)
        counts[name] = (len(parts[name]), len(pos))
        material = glass if name == "glass" else materials[render.BODIES[name][1]]
        if name in SHELLS:              # its own copies of the materials: the page fades them
            kind = render.BODIES[name][1]
            if kind not in materials["shell"]:
                materials["shell"][kind] = glb.material(f"shell-{kind}", *render.MATERIALS[kind])
            material = materials["shell"][kind]
        mesh = glb.mesh(name, pos, nrm, material)
        for parent in ([place] if place in nodes else [f"{s}_{place}" for s in ("left", "right")]):
            node(f"{parent}:{name}" if parent != place else name, nodes[parent], mesh=mesh, scale=[UNIT] * 3)

    # The boards: two textured sides each.
    pictures = {}
    for file, box, width in BOARDS.values():
        for side, (pos, nrm, uv) in board_faces(box).items():
            texture = glb.texture(board_texture(RENDERS / f"{file}-{side}.webp", width))
            material = glb.add("materials", {
                "name": f"{file}-{side}", "alphaMode": "MASK", "alphaCutoff": 0.5,
                "pbrMetallicRoughness": {"baseColorTexture": {"index": texture}, "roughnessFactor": 0.6,
                                         "metallicFactor": 0.0}})
            pictures.setdefault(file, []).append(glb.mesh(f"{file}-{side}", pos, nrm, material, uv))

    def add_board(name: str, file: str, matrix: np.ndarray, parent: str):
        board = node(name, nodes[parent], matrix=listed(matrix.T.ravel()))
        for mesh in pictures[file]:
            node(f"{name}:{glb.json['meshes'][mesh]['name']}", board, mesh=mesh, scale=[UNIT] * 3)

    for name, (path, matrix) in render.BOARD_GLB.items():
        file, parent = Path(path).stem, BOARD_NODES[name]
        add_board(name, file, matrix, parent)
        if name in ("pitch-drive", "roll-drive"):      # turned, not mirrored: the same board
            add_board(f"right-{name}", file, motion.MIRROR @ matrix @ motion.MIRROR, parent)

    # The display; the page draws the robot's image on it.
    pos, nrm, uv = disc()
    screen = glb.material("screen", (0.0, 0.0, 0.0), 0.3, 0.0)
    node("screen", nodes["head"], mesh=glb.mesh("screen", pos, nrm, screen, uv), scale=[UNIT] * 3)
    return glb, counts


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the robot's 3D model for the browser.")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    glb, counts = build()
    data = glb.bytes()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(data)
    for name, (before, after) in counts.items():
        print(f"{name:18s} {before:7d} -> {after:5d} triangles")
    print(f"{args.out}: {len(data) / 1e6:.2f} MB, {sum(a for _, a in counts.values())} triangles in the parts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
