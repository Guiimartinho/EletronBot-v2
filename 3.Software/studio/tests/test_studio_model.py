"""The robot's 3D model in the page, and the page's arithmetic, against the CAD model's joints
(4.CAD-Model/animation/motion.py) and against the Studio's own."""
import json
import random
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from ebstudio import joints
from ebstudio.moves import Move, slug
from ebstudio.server import WEB

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "4.CAD-Model/animation"))
import motion  # noqa: E402

GLB = WEB / "model/electronbot.glb"


@pytest.fixture(scope="module")
def model():
    data = GLB.read_bytes()
    magic, version, size, length, kind = struct.unpack_from("<4sIII4s", data)
    assert (magic, version, size, kind) == (b"glTF", 2, len(data), b"JSON")
    return json.loads(data[20:20 + length]), data[28 + length:]


def matrix(node):
    if "matrix" in node:
        return np.array(node["matrix"], float).reshape(4, 4).T
    m = np.eye(4)
    m[:3, :3] = np.diag(node.get("scale", [1, 1, 1]))
    if "rotation" in node:
        x, y, z, w = node["rotation"]
        r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                      [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                      [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
        m[:3, :3] = r @ m[:3, :3]
    m[:3, 3] = node.get("translation", [0, 0, 0])
    return m


def test_the_file(model):
    gltf, _ = model
    assert GLB.stat().st_size < 2_000_000
    assert gltf["extensionsRequired"] == ["KHR_mesh_quantization"]
    names = [n["name"] for n in gltf["nodes"]]
    assert len(names) == len(set(names))
    for accessor in gltf["accessors"]:
        view = gltf["bufferViews"][accessor["bufferView"]]
        width = {5120: 1, 5122: 2, 5123: 2, 5125: 4}[accessor["componentType"]]
        items = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}[accessor["type"]]
        stride = view.get("byteStride", width * items)
        assert view["byteOffset"] % 4 == 0 and stride % width == 0
        assert (accessor["count"] - 1) * stride + width * items <= view["byteLength"]
    assert "copyright" in gltf["asset"]


def test_the_joints_are_the_animations(model):
    extras = model[0]["nodes"][0]["extras"]
    assert {k: tuple(v) for k, v in extras["limits"].items()} == motion.LIMITS == joints.LIMITS
    assert extras["body"]["point"] == pytest.approx(motion.WAIST)
    assert extras["head"]["point"] == pytest.approx(motion.NECK)
    assert extras["side"]["shoulder"]["point"] == pytest.approx(motion.SHOULDER)
    assert extras["side"]["shoulder"]["axis"] == pytest.approx(motion.A, abs=1e-6)


def test_the_robot_is_whole(model):
    """Every vertex, where the nodes put it: the size of the CAD assembly, facing the viewer."""
    gltf, data = model
    low, high = np.full(3, 1e9), np.full(3, -1e9)
    triangles = 0

    def walk(i, m):
        nonlocal low, high, triangles
        node = gltf["nodes"][i]
        m = m @ matrix(node)
        if "mesh" in node:
            part = gltf["meshes"][node["mesh"]]["primitives"][0]
            a = gltf["accessors"][part["attributes"]["POSITION"]]
            view = gltf["bufferViews"][a["bufferView"]]
            p = np.frombuffer(data, "<i2", a["count"] * 4, view["byteOffset"]).reshape(-1, 4)[:, :3]
            assert p.min(0).tolist() == a["min"] and p.max(0).tolist() == a["max"]
            index = gltf["accessors"][part["indices"]]
            kind = {5123: "<u2", 5125: "<u4"}[index["componentType"]]
            at = gltf["bufferViews"][index["bufferView"]]["byteOffset"]
            assert np.frombuffer(data, kind, index["count"], at).max() == a["count"] - 1
            triangles += index["count"] // 3
            world = p @ m[:3, :3].T + m[:3, 3]
            low, high = np.minimum(low, world.min(0)), np.maximum(high, world.max(0))
        for child in node.get("children", []):
            walk(child, m)

    walk(0, np.eye(4))
    # In metres, with Y up: 70 mm across the arms, 113 mm tall; the display towards +Z.
    assert (high - low)[:2] * 1000 == pytest.approx([69.8, 112.7], abs=0.6)
    assert low[1] * 1000 == pytest.approx(-47.0, abs=0.1)
    assert 80_000 < triangles < 150_000
    screen = next(n for n in gltf["nodes"] if n["name"] == "screen")
    a = gltf["accessors"][gltf["meshes"][screen["mesh"]]["primitives"][0]["attributes"]["POSITION"]]
    assert -a["max"][1] / 256 == pytest.approx(20.3, abs=0.01)          # -Y in the CAD frame


# ------------------------------------------------------------- in Node.js

node = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")


def run_js(code: str, given) -> object:
    """Run an ES module that sees the JSON `given` as `input`; what it returns."""
    script = (f"const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
              f"(async () => {{ {code} }})().then((r) => console.log(JSON.stringify(r)),"
              f" (e) => {{ console.error(e); process.exit(1); }});")
    done = subprocess.run(["node", "-e", script], input=json.dumps(given), capture_output=True, text=True,
                          encoding="utf-8", cwd=WEB / "js", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def module(name: str) -> str:
    return f"await import({json.dumps((WEB / 'js' / name).as_uri())})"


@node
def test_the_page_moves_the_parts_as_the_animation_does(model):
    """kinematics.js, through the model's nodes, against motion.links()."""
    gltf, _ = model
    rng = random.Random(11)
    poses = [motion.Pose()] + [motion.Pose(*(rng.uniform(*motion.LIMITS[j]) for j in motion.Pose._fields)) for _ in range(40)]
    results = run_js(f"const {{ links }} = {module('kinematics.js')}; return input.poses.map((p) => links(input.joints, p));",
                     {"joints": gltf["nodes"][0]["extras"], "poses": [p._asdict() for p in poses]})
    parents = {gltf["nodes"][c]["name"]: n for n in gltf["nodes"] for c in n.get("children", [])}
    nodes = {n["name"]: n for n in gltf["nodes"]}

    def local(name, places):
        if name not in places:
            return matrix(nodes[name])
        place = places[name]
        return matrix({"rotation": place["q"], "translation": place["p"]})

    for pose, places in zip(poses, results):
        for name, wanted in motion.links(pose).items():
            m, at = np.eye(4), name
            while at != "electronbot":
                m = local(at, places) @ m
                at = parents[at]["name"]
            if name.startswith("right_"):       # its meshes are the left one's, mirrored by a node
                m = m @ motion.MIRROR
            assert m == pytest.approx(wanted, abs=2e-5), (name, pose)


@node
def test_the_pages_curves_are_the_engines():
    rng = random.Random(5)
    moves = []
    for _ in range(20):
        t, keys = 0.0, []
        for _ in range(rng.randint(1, 9)):
            chosen = [j for j in joints.NAMES if rng.random() < 0.7]
            keys.append({"t": round(t, 3), "joints": {j: rng.uniform(*joints.LIMITS[j]) for j in chosen}})
            t += rng.uniform(0.05, 1)
        moves.append(keys)
    times = [i * 0.137 for i in range(60)]
    got = run_js(f"const {{ poseAt }} = {module('moves.js')};"
                 "return input.moves.map((keys) => input.times.map((t) => poseAt(keys, t, {})));",
                 {"moves": moves, "times": times})
    for keys, poses in zip(moves, got):
        move = Move.from_dict({"title": "x", "keys": keys})
        for t, pose in zip(times, poses):
            assert pose == pytest.approx(move.pose(t), abs=1e-6)


@node
def test_the_editor():
    titles = ["Olá, Mundo!", "  --  ", "你好", "a" * 200, "a" * 63 + " b", "Ça va? Été 2026", ""]
    result = run_js(f"""
        const {{ Draft, slug }} = {module('moves.js')};
        const d = new Draft();
        const first = d.put(3, {{ head: 1.234 }}, 'happy');                 // the first one goes to 0
        const second = d.put(d.next(), {{ head: 10 }});
        d.put(d.next(), {{ head: 0 }}, 'sad');
        d.put(0.51, {{ body: 5 }});                                         // the same key: near enough
        const times = () => d.keys.map((k) => k.t);
        const out = {{ slugs: input.map(slug), a: times(), second: second.joints, faces: d.faces() }};
        d.retime(second, 5); out.b = times();                               // not beyond its neighbours
        d.retime(second, -5); out.c = times();
        d.retime(first, 1); out.d = times();                                // the first one stays
        d.title = 'Été'; d.loop = true; out.json = structuredClone(d.json());
        d.remove(first); out.e = times(); out.dirty = d.dirty;
        d.load(null); out.empty = [d.keys, d.duration, d.next(), d.dirty];
        return out;""", titles)
    assert result["slugs"] == [slug(t) for t in titles]
    assert result["a"] == [0, 0.5, 1.0]
    assert result["second"] == {"head": 10, "body": 5}
    assert result["faces"] == [[0, "happy"], [1, "sad"]]
    assert result["b"] == [0, 0.97, 1.0] and result["c"] == result["d"] == [0, 0.03, 1.0]
    assert result["json"]["name"] == "ete" and result["json"]["loop"] is True
    assert Move.from_dict(result["json"]).duration == 1.0
    assert result["e"] == [0, 0.97] and result["dirty"] is True
    assert result["empty"] == [[], 0, 0, False]
