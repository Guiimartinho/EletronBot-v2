#!/usr/bin/env python3
"""Export the boards in 3D, with their components and routing.

For each board in 1.Hardware/kicad/ this writes, with kicad-cli:

* renders/<Board>-top.webp, -bottom.webp: straight views of the two faces;
  renders/<Board>-3d-top.webp, -3d-bottom.webp: tilted views;
* 3d/<Board>.glb: the board with tracks, pads, zones, solder mask, silkscreen
  and the component models, for a viewer (Windows 3D Viewer, a browser);
* 3d/<Board>.step: the same, for a CAD program.

The images are committed; 3d/ is ignored by Git (the STEP files add up to
about 60 MB). The component models are inside the .kicad_pcb files, so no 3D
library is needed. The export works on copies: it leaves nothing in the
project folders.

    python export_3d.py                     # everything
    python export_3d.py --only renders ServoDrive BaseConnector

It runs on Windows, Linux and macOS. It needs KiCad 10 (kicad-cli, found in
PATH, in KICAD_CLI or in the usual install folders) and, for the images,
Pillow (pip install pillow).
"""

from __future__ import annotations

import argparse
import glob
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

KICAD = Path(__file__).resolve().parent.parent

# View name -> kicad-cli pcb render options. A value cannot start with "-"
# (kicad-cli takes it for an option): 325 degrees is -35.
VIEWS = {
    "top": ["--side", "top"],
    "bottom": ["--side", "bottom"],
    "3d-top": ["--side", "top", "--rotate", "325,0,25", "--perspective"],
    "3d-bottom": ["--side", "bottom", "--rotate", "325,0,25", "--perspective"],
}
RENDER_SIZE = (2400, 1800)
RENDER_ZOOM = "0.6"      # room around the board: the image is cropped to it
MARGIN = 0.03            # of the longer side of the cropped image
IMAGE_SIDE = 1200        # longer side of the saved image, pixels
WEBP_QUALITY = 88

COPPER = ["--include-tracks", "--include-pads", "--include-zones",
          "--include-silkscreen", "--include-soldermask"]


def find_kicad_cli(given: str | None) -> str:
    if given:
        return given
    if os.environ.get("KICAD_CLI"):
        return os.environ["KICAD_CLI"]
    found = shutil.which("kicad-cli")
    if found:
        return found
    patterns = {
        "win32": [r"C:\Program Files\KiCad\*\bin\kicad-cli.exe"],
        "darwin": ["/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"],
    }.get(sys.platform, [])
    for pattern in patterns:
        hits = sorted(glob.glob(pattern))
        if hits:
            return hits[-1]
    sys.exit("kicad-cli not found: install KiCad 10, or give its path with --kicad-cli "
             "or in the KICAD_CLI environment variable")


def run(cmd: list[str], out: Path) -> None:
    """Run kicad-cli and check that it wrote `out`: it exits 0 even when it
    only printed its help because of a bad option."""
    out.unlink(missing_ok=True)
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not out.exists():
        tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-15:])
        sys.exit(f"kicad-cli failed ({r.returncode}): {' '.join(cmd)}\n{tail}")


def crop(png: Path, webp: Path) -> None:
    try:
        from PIL import Image
    except ImportError:
        sys.exit("the images need Pillow: pip install pillow")

    im = Image.open(png).convert("RGBA")
    box = im.getchannel("A").getbbox()
    if box is None:
        sys.exit(f"{png.name}: empty image")
    if box[0] == 0 or box[1] == 0 or box[2] == im.width or box[3] == im.height:
        sys.exit(f"{png.name}: the board does not fit the image; lower RENDER_ZOOM")
    pad = round(MARGIN * max(box[2] - box[0], box[3] - box[1]))
    im = im.crop((max(box[0] - pad, 0), max(box[1] - pad, 0),
                  min(box[2] + pad, im.width), min(box[3] + pad, im.height)))
    scale = IMAGE_SIDE / max(im.size)
    if scale < 1:
        im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
    im.save(webp, quality=WEBP_QUALITY, method=6)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0],
                                 formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    ap.add_argument("boards", nargs="*", metavar="BOARD",
                    help="board names, e.g. ElectronBot (default: all five)")
    ap.add_argument("--only", choices=["renders", "3d"], help="only the images, or only GLB and STEP")
    ap.add_argument("--kicad-cli", metavar="PATH", help="default: KICAD_CLI, PATH, the usual folders")
    args = ap.parse_args()

    boards = {p.stem: p for p in sorted(KICAD.glob("*/*.kicad_pcb"))}
    unknown = [b for b in args.boards if b not in boards]
    if unknown:
        ap.error(f"unknown board {', '.join(unknown)}; the boards are {', '.join(boards)}")
    cli = find_kicad_cli(args.kicad_cli)
    version = subprocess.run([cli, "version"], capture_output=True, text=True).stdout.strip()
    print(f"kicad-cli {version}")

    renders, models = KICAD / "renders", KICAD / "3d"
    for name, src in boards.items():
        if args.boards and name not in args.boards:
            continue
        with tempfile.TemporaryDirectory(prefix="eb-3d-") as tmp:
            work = Path(tmp) / src.parent.name
            shutil.copytree(src.parent, work)
            pcb = work / src.name

            if args.only != "3d":
                renders.mkdir(exist_ok=True)
                for view, options in VIEWS.items():
                    png = Path(tmp) / f"{name}-{view}.png"
                    run([cli, "pcb", "render", *options, "--zoom", RENDER_ZOOM,
                         "--width", str(RENDER_SIZE[0]), "--height", str(RENDER_SIZE[1]),
                         "--quality", "high", "--background", "transparent",
                         "-o", str(png), str(pcb)], png)
                    webp = renders / f"{name}-{view}.webp"
                    crop(png, webp)
                    print(f"  renders/{webp.name}  {webp.stat().st_size / 1024:.0f} KB")

            if args.only != "renders":
                models.mkdir(exist_ok=True)
                for fmt in ("glb", "step"):
                    made = Path(tmp) / f"{name}.{fmt}"
                    run([cli, "pcb", "export", fmt, "--force", "--subst-models",
                         *COPPER, "-o", str(made), str(pcb)], made)
                    shutil.move(made, models / made.name)
                    print(f"  3d/{made.name}  {(models / made.name).stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
