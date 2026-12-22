#!/usr/bin/env python3
"""Render the robot's animation: its assembly, then what its six joints do.

    python render.py                      # electronbot.gif and electronbot.mp4, next to this file
    python render.py --still 12 --out head.png
    python render.py --start 17 --end 20 --size 540 --samples 16 --out preview.mp4

motion.py says where each part is and what the caption says at each moment; this
script draws it with Blender's renderer, Cycles, used as a Python module: no Blender
installation is needed. It uses the GPU when Blender supports it.

Needs Python 3.11 (Blender 4.5's) and, on Windows or Linux:

    pip install -r requirements.txt

What it draws comes from:

* legacy/4.CAD-Model/ElectronBot_STLs.zip, the author's CAD assembly exported body by
  body (as for the print kit, ../README.md: the file is not kept in Git);
* 1.Hardware/kicad/3d/*.glb, the boards, made by 1.Hardware/kicad/tools/export_3d.py;
  without them, the CAD assembly's own boards in plain colours;
* the glass from the author's Electron Studio model, and the eyes that the webcam app
  shows (3.Software/webcam-follow/face.py).
"""

from __future__ import annotations

import argparse
import math
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path[:0] = [str(HERE), str(REPO / "3.Software/webcam-follow")]

import motion  # noqa: E402

ZIP = REPO / "legacy/4.CAD-Model/ElectronBot_STLs.zip"
BOARDS = REPO / "1.Hardware/kicad/3d"
GLASS = REPO / "legacy/3.Software/Unity/ElectronBot-Studio/Assets/Models/Parts/Head3.obj"

SCALE = 0.01                    # Blender units per millimetre
BACKGROUND = (236, 239, 243)
GIF_TOLERANCE = 4               # see hold_still()

# Part -> the start of its bodies' names in the export (after "装配 v1_"), and its material.
BODIES = {
    "base-bottom": ("加工件_1_底座下盖_1", "light"),
    "base-top": ("加工件_1_底座上盖_1", "light"),
    "waist-bearing": ("轴承-25x32x4", "steel"),
    "waist-servo": ("9g Servo v1", "servo"),
    "neck": ("加工件_1_颈部_1", "cream"),
    "body-front": ("加工件_1_身体前壳_1", "dark"),
    "body-rear-left": ("加工件_1_身体后壳-左_1", "dark"),
    "body-rear-right": ("加工件_1_身体后壳-右_1", "dark"),
    "head-front": ("加工件_1_头部前壳_1", "charcoal"),
    "head-rear": ("加工件_1_头部后壳_1", "charcoal"),
    "board-holder": ("加工件_1_控制板固定件_1", "cream"),
    "neck-servo": ("4.3g Servo v3", "servo"),
    "pitch-servo": ("4.3g Servo v2 (1)", "servo"),
    "roll-servo": ("4.3g Servo v2_1", "servo"),
    "lever": ("加工件_1_手臂推杆-左_1", "cream"),
    "shoulder-bearing": ("轴承 6x10x3", "steel"),
    "shoulder-shaft": ("加工件_1_肩部转轴_1", "cream"),
    "gear-12t": ("加工件_1_齿轮 (12 teeth)_1", "cream"),
    "gear-16t": ("加工件_1_齿轮 (16 teeth)_1", "cream"),
    "screw": ("螺丝 M2", "steel"),
    "stop": ("加工件_1_推杆挡球_1", "rubber"),
    "pin": ("加工件_1_手臂推杆轴_1", "cream"),
    "arm-inner": ("加工件_1_手臂内壳_1", "light"),
    "arm-outer": ("加工件_1_手臂外壳_1", "light"),
    "camera": ("摄像头", "rubber"),
    # Only when 1.Hardware/kicad/3d has no GLB for them:
    "base-board": ("BaseConnector v1", "board"),
    "sensor-board": ("SensorBoard v1_2_PCBA", "board"),
    "head-board": ("ElectronBot-PCB v3", "board"),
}

# The boards from KiCad: file, and where the board goes in the CAD assembly (mm), from
# its own frame: centred, x to its right and z up, seen from the component side. They
# sit where the assembly has its boards: the head board and the SensorBoard stand with
# the component side backwards, the BaseConnector lies flat.
def placed(centre, right, normal) -> np.ndarray:
    """A board centred at `centre`, its right side towards `right` and its component
    side towards `normal`."""
    x, z = np.asarray(right, float), np.asarray(normal, float)
    m = np.eye(4)
    m[:3, :3] = np.stack([x, np.cross(z, x), z], 1)
    m[:3, 3] = centre
    return m


# From Blender's import of a GLB, where (x, y, z) in metres is (x, -z, y) of the file,
# to the board's own frame. All five boards are centred at (148.5, 105) in KiCad and
# 1 mm thick, from 0 up.
IMPORTED = np.array([[1000, 0, 0, -148.5], [0, 1000, 0, 105.0], [0, 0, 1000, -0.5], [0, 0, 0, 1]], float)


def in_servo(a: float = 0, y: float = 0, c: float = 0) -> np.ndarray:
    return motion.SHOULDER + a * motion.A + y * motion.Y + c * motion.C


BOARD_GLB = {
    "head-board": ("ElectronBot.glb", placed((0, -18.6, 42.0), (-1, 0, 0), (0, 1, 0))),
    "sensor-board": ("SensorBoard.glb", placed((0, -17.2, -8.0), (-1, 0, 0), (0, 1, 0))),
    "base-board": ("BaseConnector.glb", placed((0, 23.5, -42.05), (1, 0, 0), (0, 0, 1))),
    # A ServoDrive in the back of each servo, 3 mm inside.
    "pitch-drive": ("ServoDrive.glb", placed(in_servo(-19.1, -9.85, -15), motion.Y, -motion.A)),
    "roll-drive": ("ServoDrive.glb", placed(in_servo(-9.96, 6, -19), motion.A, -motion.C)),
    "neck-drive": ("ServoDrive.glb", placed((14.6, -5, 40), (0, 1, 0), (1, 0, 0))),
    "waist-drive": ("ServoDrive.glb", placed((0, 9, -9.2), (1, 0, 0), (0, 0, 1))),
}

SCREEN = (-20.3, 41.04, 16.2)    # the lit disc: just in front of the LCD (y), its centre (z), radius

# base colour (linear), roughness, metallic
MATERIALS = {
    "charcoal": ((0.018, 0.019, 0.022), 0.50, 0.0),
    "dark": ((0.062, 0.066, 0.074), 0.55, 0.0),
    "light": ((0.62, 0.63, 0.65), 0.50, 0.0),
    "cream": ((0.80, 0.56, 0.25), 0.45, 0.0),
    "steel": ((0.58, 0.59, 0.62), 0.25, 1.0),
    "servo": ((0.018, 0.085, 0.42), 0.28, 0.0),
    "rubber": ((0.012, 0.012, 0.013), 0.55, 0.0),
    "board": ((0.02, 0.12, 0.05), 0.45, 0.0),
}


# --------------------------------------------------------------------- input


def read_stl(data: bytes) -> np.ndarray:
    """Triangles (n, 3, 3) of a binary or ASCII STL."""
    if len(data) >= 84 and len(data) == 84 + 50 * struct.unpack_from("<I", data, 80)[0]:
        rec = np.frombuffer(data, np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), offset=84)
        return rec["v"].astype(np.float32)
    nums = re.findall(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", data)
    return np.array(nums, np.float64).astype(np.float32).reshape(-1, 3, 3)


def read_parts(path: Path, wanted: set[str]) -> dict[str, np.ndarray]:
    """The triangles of the wanted parts, in the assembly's frame."""
    if not path.exists():
        sys.exit(f"{path} is missing: it is the CAD export the print kit is built from (../README.md)")
    tris: dict[str, list[np.ndarray]] = {}
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            name = info.filename.rsplit("/", 1)[-1].removeprefix("peças_装配 v1_")
            for part in wanted:
                if name.startswith(BODIES[part][0]):
                    tris.setdefault(part, []).append(read_stl(z.read(info)))
    missing = sorted(wanted - set(tris))
    if missing:
        sys.exit(f"{path.name}: no bodies for {', '.join(missing)}")
    return {part: np.concatenate(t) for part, t in tris.items()}


def read_glass() -> np.ndarray:  # pragma: no cover (the model is not in the CI)
    """The face glass, from the author's Unity model (Y up, Z backwards there)."""
    v, tris = [], []
    for line in GLASS.read_text(encoding="utf-8", errors="replace").splitlines():
        w = line.split()
        if w[:1] == ["v"]:
            x, y, z = map(float, w[1:4])
            v.append((x, -z, y))
        elif w[:1] == ["f"]:
            i = [int(a.split("/")[0]) - 1 for a in w[1:]]
            tris += [(i[0], i[k], i[k + 1]) for k in range(1, len(i) - 1)]
    return np.array(v, np.float32)[np.array(tris)]


# --------------------------------------------------------------------- scene


class Scene:  # pragma: no cover (needs Blender)
    def __init__(self, size: int, samples: int):
        import bpy
        self.bpy = bpy
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.scene = bpy.context.scene
        self.items = []                 # (object, part, side, shell)
        self.materials = {name: self.material(name, *spec) for name, spec in MATERIALS.items()}
        self.setup_render(size, samples)
        self.setup_light()
        self.add_parts()

    # materials -------------------------------------------------------

    def fade(self, mat):
        """Let the object's alpha (obj.color[3]) fade the material out."""
        tree = mat.node_tree
        out = next(n for n in tree.nodes if n.type == "OUTPUT_MATERIAL")
        shader = out.inputs["Surface"].links[0].from_socket
        info, clear, mix = (tree.nodes.new(t) for t in
                            ("ShaderNodeObjectInfo", "ShaderNodeBsdfTransparent", "ShaderNodeMixShader"))
        tree.links.new(info.outputs["Alpha"], mix.inputs[0])
        tree.links.new(clear.outputs[0], mix.inputs[1])
        tree.links.new(shader, mix.inputs[2])
        tree.links.new(mix.outputs[0], out.inputs["Surface"])

    def material(self, name, color, roughness, metallic):
        mat = self.bpy.data.materials.new(name)
        mat.use_nodes = True
        b = mat.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (*color, 1)
        b.inputs["Roughness"].default_value = roughness
        b.inputs["Metallic"].default_value = metallic
        self.fade(mat)
        return mat

    def glass_material(self):
        mat = self.bpy.data.materials.new("glass")
        mat.use_nodes = True
        tree = mat.node_tree
        out = next(n for n in tree.nodes if n.type == "OUTPUT_MATERIAL")
        clear, gloss, mix, fres = (tree.nodes.new(t) for t in (
            "ShaderNodeBsdfTransparent", "ShaderNodeBsdfGlossy", "ShaderNodeMixShader", "ShaderNodeFresnel"))
        gloss.inputs["Roughness"].default_value = 0.04
        fres.inputs["IOR"].default_value = 1.35
        tree.links.new(fres.outputs[0], mix.inputs[0])
        tree.links.new(clear.outputs[0], mix.inputs[1])
        tree.links.new(gloss.outputs[0], mix.inputs[2])
        tree.links.new(mix.outputs[0], out.inputs["Surface"])
        self.fade(mat)
        return mat

    # objects ---------------------------------------------------------

    def mesh_object(self, name, tris, material):
        bpy = self.bpy
        v, inv = np.unique(tris.reshape(-1, 3).round(4), axis=0, return_inverse=True)
        f = inv.reshape(-1, 3)
        f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])]
        me = bpy.data.meshes.new(name)
        me.vertices.add(len(v))
        me.vertices.foreach_set("co", v.astype(np.float32).ravel())
        me.loops.add(3 * len(f))
        me.loops.foreach_set("vertex_index", f.astype(np.int32).ravel())
        me.polygons.add(len(f))
        me.polygons.foreach_set("loop_start", np.arange(0, 3 * len(f), 3, dtype=np.int32))
        me.update(calc_edges=True)
        me.validate()
        me.shade_smooth()
        me.set_sharp_from_angle(angle=math.radians(30))
        me.materials.append(material)
        ob = bpy.data.objects.new(name, me)
        self.scene.collection.objects.link(ob)
        return ob

    def board_object(self, name, path, matrix):
        """A board from its GLB, as one object in the CAD assembly's frame."""
        bpy = self.bpy
        from mathutils import Matrix
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(path))
        new = [o for o in bpy.data.objects if o not in before]
        names = [o.name for o in new]
        meshes = [o for o in new if o.type == "MESH"]
        for o in new:
            o.select_set(o in meshes)
        bpy.context.view_layer.update()
        for o in meshes:                # each its own data, already placed
            o.data = o.data.copy()
            o.data.transform(Matrix(matrix @ IMPORTED) @ o.matrix_world)
        for o in meshes:
            o.parent = None
            o.matrix_world = Matrix()
        bpy.context.view_layer.objects.active = meshes[0]
        bpy.ops.object.join()
        board = bpy.context.view_layer.objects.active
        for n in names:                 # joined ones are gone already; the empties go now
            o = bpy.data.objects.get(n)
            if o is not None and o != board:
                bpy.data.objects.remove(o)
        board.name = name
        for slot in board.material_slots:
            if slot.material and "eb_fade" not in slot.material:
                self.fade(slot.material)
                slot.material["eb_fade"] = True
        return board

    def add_parts(self):
        glb = {p: (BOARDS / f, m) for p, (f, m) in BOARD_GLB.items() if (BOARDS / f).exists()}
        absent = {BOARD_GLB[p][0] for p in set(BOARD_GLB) - set(glb)}
        if absent:
            print(f"no {', '.join(sorted(absent))} in {BOARDS} (1.Hardware/kicad/tools/export_3d.py makes "
                  "them): the boards of the CAD assembly instead, and no ServoDrive")
        bodies = read_parts(ZIP, set(BODIES) - set(glb))
        for part in motion.PARTS:
            shell = part.name.startswith("body-")
            if part.name == "glass":
                self.items.append((self.mesh_object("glass", read_glass(), self.glass_material()),
                                   part, "", False))
                continue
            if part.name in glb:
                path, matrix = glb[part.name]
                self.items.append((self.board_object(part.name, path, matrix), part, "left" if part.both else "", False))
                if part.both:       # turned, not mirrored: it is the same board
                    turned = motion.MIRROR @ matrix @ motion.MIRROR
                    self.items.append((self.board_object(f"right-{part.name}", path, turned), part, "right", False))
                continue
            if part.name not in BODIES:
                continue
            tris, mat = bodies[part.name], self.materials[BODIES[part.name][1]]
            if not part.both:
                self.items.append((self.mesh_object(part.name, tris, mat), part, "", shell))
                continue
            mirrored = (tris * np.array([-1, 1, 1], np.float32))[:, ::-1]
            self.items.append((self.mesh_object(f"left-{part.name}", tris, mat), part, "left", shell))
            self.items.append((self.mesh_object(f"right-{part.name}", mirrored, mat), part, "right", shell))
        self.add_screen()

    def add_screen(self):
        """The lit part of the display: a disc in front of the LCD with the eyes on it."""
        bpy = self.bpy
        y, zc, r = SCREEN
        n = 96
        a = np.linspace(0, 2 * math.pi, n, endpoint=False)
        ring = np.stack([r * np.cos(a), np.full(n, y), zc + r * np.sin(a)], 1)
        me = bpy.data.meshes.new("screen")
        me.from_pydata([(0, y, zc), *ring.tolist()], [], [(0, i + 1, (i + 1) % n + 1) for i in range(n)])
        uv = me.uv_layers.new(name="uv")
        co = np.array([v.co for v in me.vertices])
        for loop in me.loops:
            x, _, z = co[loop.vertex_index]
            uv.data[loop.index].uv = (0.5 + x / (2 * r), 0.5 + (z - zc) / (2 * r))
        mat = bpy.data.materials.new("screen")
        mat.use_nodes = True
        tree = mat.node_tree
        tree.nodes.clear()
        out, emit, tex = (tree.nodes.new(t) for t in
                          ("ShaderNodeOutputMaterial", "ShaderNodeEmission", "ShaderNodeTexImage"))
        self.screen_image = tex
        emit.inputs["Strength"].default_value = 1.0
        tree.links.new(tex.outputs["Color"], emit.inputs["Color"])
        tree.links.new(emit.outputs[0], out.inputs["Surface"])
        me.materials.append(mat)
        self.screen = bpy.data.objects.new("screen", me)
        self.scene.collection.objects.link(self.screen)

    # render ----------------------------------------------------------

    def setup_render(self, size, samples):
        sc, bpy = self.scene, self.bpy
        sc.render.engine = "CYCLES"
        prefs = bpy.context.preferences.addons["cycles"].preferences
        kind = "CPU"
        for k in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
            try:
                prefs.compute_device_type = k
            except TypeError:
                continue
            prefs.get_devices()
            if any(d.type == k for d in prefs.devices):
                kind = k
                for d in prefs.devices:
                    d.use = d.type == k
                break
        print("rendering on", kind)
        sc.cycles.device = "CPU" if kind == "CPU" else "GPU"
        sc.cycles.samples = samples
        sc.cycles.use_adaptive_sampling = True
        sc.cycles.adaptive_threshold = 0.02
        sc.cycles.use_denoising = True
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
        sc.cycles.denoising_prefilter = "ACCURATE"
        sc.cycles.denoising_use_gpu = kind != "CPU"
        sc.cycles.max_bounces = 6
        sc.cycles.transparent_max_bounces = 16
        sc.render.use_persistent_data = True
        sc.render.resolution_x = sc.render.resolution_y = size
        sc.render.resolution_percentage = 100
        sc.render.image_settings.file_format = "PNG"
        sc.render.image_settings.color_mode = "RGB"
        sc.render.image_settings.compression = 10
        sc.view_settings.view_transform = "Standard"
        self.cam = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
        self.cam.data.lens = 85
        self.cam.data.sensor_width = 36
        sc.collection.objects.link(self.cam)
        sc.camera = self.cam

    def setup_light(self):
        bpy, sc = self.bpy, self.scene
        from mathutils import Vector

        def area(name, place, target, size, power, color):
            lamp = bpy.data.lights.new(name, "AREA")
            lamp.shape, lamp.size, lamp.energy, lamp.color = "DISK", size, power, color
            ob = bpy.data.objects.new(name, lamp)
            ob.location = place
            ob.rotation_euler = (Vector(target) - Vector(place)).to_track_quat("-Z", "Y").to_euler()
            sc.collection.objects.link(ob)

        area("key", (-1.7, -2.6, 4.4), (0, 0, 0.1), 2.0, 140, (1.0, 0.97, 0.93))
        area("fill", (3.0, -2.6, 2.6), (0, 0, 0.1), 3.0, 60, (0.93, 0.96, 1.0))
        area("rim", (1.2, 2.6, 4.2), (0, 0, 0.2), 1.8, 90, (1.0, 1.0, 1.0))
        # The world lights the robot, and behind it the camera sees an image: the
        # background with the robot's shadow on it (backdrop()).
        world = bpy.data.worlds.new("world")
        world.use_nodes = True
        tree = world.node_tree
        light = tree.nodes["Background"]
        light.inputs[0].default_value = (0.9, 0.93, 1.0, 1)
        light.inputs[1].default_value = 0.45
        seen, mix, path, tex, where = (tree.nodes.new(t) for t in (
            "ShaderNodeBackground", "ShaderNodeMixShader", "ShaderNodeLightPath",
            "ShaderNodeTexImage", "ShaderNodeTexCoord"))
        tree.links.new(where.outputs["Window"], tex.inputs["Vector"])
        tree.links.new(tex.outputs["Color"], seen.inputs[0])
        tree.links.new(path.outputs["Is Camera Ray"], mix.inputs[0])
        tree.links.new(light.outputs[0], mix.inputs[1])
        tree.links.new(seen.outputs[0], mix.inputs[2])
        tree.links.new(mix.outputs[0], tree.nodes["World Output"].inputs["Surface"])
        sc.world = world
        self.backdrop_image = tex

        def floor(name):
            me = bpy.data.meshes.new(name)
            s, z = 12.0, -47.0 * SCALE
            me.from_pydata([(-s, -s, z), (s, -s, z), (s, s, z), (-s, s, z)], [], [(0, 1, 2, 3)])
            ob = bpy.data.objects.new(name, me)
            sc.collection.objects.link(ob)
            return ob

        self.shadow_floor = floor("shadow-floor")
        self.shadow_floor.is_shadow_catcher = True
        bounce = floor("floor")         # unseen: it lights the robot from below
        bounce.visible_camera = False
        bounce.data.materials.append(self.materials["light"])
        self.bounce_floor = bounce

    def new_image(self, node, rgb: np.ndarray):
        """Show an image (h, w, 3), 0 to 1, in a texture node. A new one each time: Cycles
        keeps the first pixels of an image it has seen."""
        h, w = rgb.shape[:2]
        rgba = np.ones((h, w, 4), np.float32)
        rgba[:, :, :3] = rgb[::-1]
        image, old = self.bpy.data.images.new(node.name, w, h), node.image
        image.pixels.foreach_set(rgba.ravel())
        image.pack()
        node.image = image
        if old is not None:
            self.bpy.data.images.remove(old)

    def backdrop(self, path: Path):
        """The background with the shadow, for the frame that is set. Rendered on its own:
        a shadow catcher behind the ghosted shells leaves noise in them, in the alpha,
        which Cycles' denoisers do not clean."""
        from PIL import Image, ImageFilter
        sc = self.scene
        robot = [ob for ob, *_ in self.items] + [self.screen]
        for ob in robot:
            ob.visible_camera = False
        self.shadow_floor.hide_render, self.bounce_floor.hide_render = False, True
        keep = sc.cycles.samples, sc.cycles.use_denoising
        sc.cycles.samples, sc.cycles.use_denoising = 128, False
        sc.render.film_transparent = True
        sc.render.image_settings.color_mode = "RGBA"
        sc.render.resolution_percentage = 50
        sc.render.filepath = str(path)
        self.bpy.ops.render.render(write_still=True)
        shadow = Image.open(path).getchannel("A").filter(ImageFilter.GaussianBlur(4 * sc.render.resolution_x / 1080))
        shadow = np.asarray(shadow, np.float32)[:, :, None] / 255
        self.new_image(self.backdrop_image, np.array(BACKGROUND, np.float32) / 255 * (1 - shadow))
        sc.cycles.samples, sc.cycles.use_denoising = keep
        sc.render.film_transparent = False
        sc.render.image_settings.color_mode = "RGB"
        sc.render.resolution_percentage = 100
        self.shadow_floor.hide_render, self.bounce_floor.hide_render = True, False
        for ob in robot:
            ob.visible_camera = True

    def set_time(self, t: float):
        from mathutils import Matrix, Vector
        pose = motion.pose(t)
        m = motion.links(pose)
        to_blender = np.diag([SCALE, SCALE, SCALE, 1.0])
        for ob, part, side, shell in self.items:
            link = f"{side}_{part.link}" if side and part.link != "body" else part.link
            way, alpha = motion.arrival(part, t)
            if side == "right":
                way = motion.MIRROR @ way @ motion.MIRROR
            if shell:
                alpha *= motion.shell_opacity(t)
            ob.matrix_world = Matrix(to_blender @ m[link] @ way)
            ob.color = (1, 1, 1, alpha)
            ob.hide_render = alpha <= 0
        self.screen.matrix_world = Matrix(to_blender @ m["head"])
        args = motion.face(t)
        self.screen.hide_render = args is None
        if args is not None:
            import face
            self.new_image(self.screen_image, face.draw_eyes(**args)[:, :, ::-1].astype(np.float32) / 255)

        az, el, look = motion.camera(t)
        az, el, dist = math.radians(az), math.radians(el), 4.4
        target = Vector((0, 0.02, look * SCALE))
        self.cam.location = target + dist * Vector((math.sin(az) * math.cos(el),
                                                    -math.cos(az) * math.cos(el), math.sin(el)))
        self.cam.rotation_euler = (target - self.cam.location).to_track_quat("-Z", "Y").to_euler()

    def render(self, t: float, path: Path):
        self.set_time(t)
        self.backdrop(path)
        self.scene.render.filepath = str(path)
        self.bpy.ops.render.render(write_still=True)


# -------------------------------------------------------------------- output


def compose(path: Path, t: float):  # pragma: no cover (needs a render)
    """The rendered frame with its caption."""
    from PIL import Image, ImageDraw, ImageFont
    im = Image.open(path).convert("RGBA")
    text = motion.caption(t)
    if text:
        title, below, alpha = text
        layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        s = im.width / 1080
        big, small = ImageFont.load_default(52 * s), ImageFont.load_default(32 * s)
        x = im.width / 2
        d.text((x, im.height - 118 * s), title, font=big, anchor="ms",
               fill=(28, 32, 38, 255), stroke_width=round(s), stroke_fill=(28, 32, 38, 255))
        if below:
            d.text((x, im.height - 66 * s), below, font=small, anchor="ms", fill=(74, 82, 92, 255))
        if alpha < 1:
            layer.putalpha(layer.getchannel("A").point(lambda v: int(v * alpha)))
        im.alpha_composite(layer)
    return im.convert("RGB")


def ffmpeg(*args: str):  # pragma: no cover
    import imageio_ffmpeg
    return [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", *args]


def hold_still(frames, tolerance: int):
    """The frames with every pixel kept until it changes by more than `tolerance` (0 to 255) in
    some channel. A GIF stores what changes from frame to frame, so this drops the slow
    drift of the shading, which nobody sees, and halves the file. What is as close as that to
    the background becomes the background, at once: no shadow leaves a trace on it."""
    last, plain = None, np.array(BACKGROUND, np.int16)
    for frame in frames:
        frame = frame.astype(np.int16)
        bare = np.abs(frame - plain).max(axis=2) <= tolerance
        frame[bare] = plain
        if last is None:
            last = frame.copy()
        else:
            changed = (np.abs(frame - last).max(axis=2) > tolerance) | bare
            last[changed] = frame[changed]
        yield last.astype(np.uint8)


def encode(master: Path, out: Path, gif_size: int, gif_fps: int):  # pragma: no cover
    if out.suffix == ".gif":
        size = f"{gif_size}x{gif_size}"
        decode = subprocess.Popen(ffmpeg("-i", str(master), "-vf", f"fps={gif_fps},scale={size}:flags=lanczos",
                                         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"), stdout=subprocess.PIPE)
        write = subprocess.Popen(ffmpeg("-f", "rawvideo", "-pix_fmt", "rgb24", "-s", size, "-r", str(gif_fps),
                                        "-i", "-", "-vf", "split[a][b];[a]palettegen=stats_mode=full[p];"
                                        "[b][p]paletteuse=dither=none", str(out)), stdin=subprocess.PIPE)
        n = gif_size * gif_size * 3
        frames = (np.frombuffer(data, np.uint8).reshape(gif_size, gif_size, 3)
                  for data in iter(lambda: decode.stdout.read(n), b""))
        for frame in hold_still(frames, GIF_TOLERANCE):
            write.stdin.write(frame.tobytes())
        write.stdin.close()
        if write.wait() or decode.wait():
            sys.exit("ffmpeg failed")
    else:
        subprocess.run(ffmpeg("-i", str(master), "-c:v", "libx264", "-preset", "slow", "-crf", "19",
                              "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)), check=True)
    print(f"{out}  {out.stat().st_size / 1e6:.1f} MB")


def main() -> None:  # pragma: no cover
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0],
                                 formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    ap.add_argument("--still", type=float, metavar="T", help="one frame, T seconds from the start")
    ap.add_argument("--start", type=float, default=0.0, metavar="T")
    ap.add_argument("--end", type=float, default=motion.duration(), metavar="T")
    ap.add_argument("--out", nargs="+", type=Path,
                    default=[HERE / "electronbot.gif", HERE / "electronbot.mp4"],
                    help=".gif, .mp4, or with --still an image")
    ap.add_argument("--size", type=int, default=720, help="side of the square frame, pixels")
    ap.add_argument("--samples", type=int, default=32, help="Cycles samples per pixel")
    ap.add_argument("--fps", type=int, default=15)
    ap.add_argument("--gif-size", type=int, default=540)
    ap.add_argument("--gif-fps", type=int, default=15)
    ap.add_argument("--master", type=Path, metavar="FILE",
                    help="keep the lossless video here (.mkv), and encode it again if it is there already")
    args = ap.parse_args()
    if args.master and args.master.exists():
        for out in args.out:
            encode(args.master, out, args.gif_size, args.gif_fps)
        return

    scene = Scene(args.size, args.samples)
    if args.still is not None:
        if len(args.out) != 1 or args.out[0].suffix.lower() not in (".png", ".webp", ".jpg"):
            ap.error("--still needs one --out image (.png, .webp or .jpg)")
        with tempfile.TemporaryDirectory(prefix="eb-anim-") as tmp:
            shot = Path(tmp) / "still.png"
            scene.render(args.still, shot)
            compose(shot, args.still).save(args.out[0])
        print(args.out[0])
        return

    first, last = round(args.start * args.fps), round(args.end * args.fps)
    work = Path(tempfile.mkdtemp(prefix="eb-anim-"))
    master = work / "master.mkv"
    enc = subprocess.Popen(ffmpeg("-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{args.size}x{args.size}",
                                  "-r", str(args.fps), "-i", "-", "-c:v", "ffv1", str(master)),
                           stdin=subprocess.PIPE)
    began = time.monotonic()
    try:
        for i in range(first, last):
            t = i / args.fps
            shot = work / "frame.png"
            scene.render(t, shot)
            enc.stdin.write(compose(shot, t).tobytes())
            done = i + 1 - first
            if done % args.fps == 0 or done == last - first:
                left = (time.monotonic() - began) / done * (last - first - done)
                print(f"{done}/{last - first} frames, {left / 60:.1f} min left", flush=True)
        enc.stdin.close()
        if enc.wait():
            sys.exit("ffmpeg failed")
        if args.master:
            master = Path(shutil.move(master, args.master))
        for out in args.out:
            encode(master, out, args.gif_size, args.gif_fps)
    finally:
        if enc.poll() is None:
            enc.kill()
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
