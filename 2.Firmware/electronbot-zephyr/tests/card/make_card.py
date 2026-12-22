"""A microSD card for the firmware's tests, with clips made as a user makes them.

    make_card.py FOLDER

writes FOLDER/card.img, a card with a FAT16 file system; the files in it, by themselves; and
FOLDER/pictures.bin, what the display has to show: for each clip in CLIPS, its pictures,
240x240 pixels of 3 bytes each. FOLDER/clips.h lists them, for the test in C.

The file system is written here, byte by byte, so the firmware reads a card that its own
library did not make.
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "3.Software" / "electronbot-sdk" / "python"))

import ebclip  # noqa: E402

SECTOR = 512
SECTORS = 16384                         # 8 MB: enough clusters to be FAT16
PER_CLUSTER = 2
RESERVED, FATS, FAT_SECTORS, ROOT_ENTRIES = 1, 2, 32, 512
FIRST_DATA = RESERVED + FATS * FAT_SECTORS + ROOT_ENTRIES * 32 // SECTOR


# ------------------------------------------------------------------- the clips


def _square(x: int, y: int, color, size: int = 50, paper=(0, 0, 0)) -> np.ndarray:
    rgb = np.full((240, 240, 3), paper, np.uint8)
    rgb[y:y + size, x:x + size] = color
    return rgb


def _photo(seed: int) -> np.ndarray:
    """Like a photo, for the coder: no two pixels alike."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:240, 0:240]
    light = 127 + 90 * np.sin(x / 37 + seed) * np.cos(y / 29)
    return np.clip(np.stack([light, 255 - light, light / 2 + y / 3], -1) + rng.normal(0, 9, (240, 240, 3)), 0,
                   255).astype(np.uint8)


def clips() -> dict[str, tuple[list[np.ndarray], list[int], int]]:
    """name: (pictures, milliseconds, times)."""
    moving = [_square(20 + 30 * i, 60 + 9 * i, (255, 40 * i, 0)) for i in range(6)]
    return {
        # A photo, then only a part of it changes, then nothing does, then all of it.
        "wave": ([_photo(1), np.where(_square(90, 90, (1, 1, 1)) > 0, _photo(2), _photo(1)), _photo(3)],
                 [300, 200, 400], 1),
        "near": (moving, [100] * 6, 3),
        "near-2": (list(reversed(moving)), [100] * 6, 3),
        "Party time": ([_square(0, 0, (0, 0, 255), 240)], [700], 1),
    }


CLIPS = ("wave", "near", "near-2", "Party time")


def files() -> dict[str, bytes]:
    out = {f"{name}.ebc": ebclip.encode(*clip) for name, clip in clips().items()}
    out["PICKED_UP.EBC"] = out["wave.ebc"]
    out["shaken.ebc"] = b"This is not a clip at all."
    out["down.ebc"] = out["wave.ebc"][:70000]           # it ends in the middle
    out["left.ebc"] = b""
    # What else a computer leaves there.
    out["._near.ebc"] = b"\0" * 4096
    out["wave.txt"] = b"notes"
    return out


# ------------------------------------------------------------- the file system


class Fat16:
    def __init__(self):
        self.data = bytearray(SECTOR * SECTORS)
        self.fat = [0xFFF8, 0xFFFF]
        self.clusters = (SECTORS - FIRST_DATA) // PER_CLUSTER
        assert 4085 <= self.clusters < 65525
        self.data[:62] = struct.pack(
            "<3s8sHBHBHHBHHHIIBBBI11s8s", b"\xEB\x3C\x90", b"MSDOS5.0", SECTOR, PER_CLUSTER, RESERVED, FATS,
            ROOT_ENTRIES, SECTORS, 0xF8, FAT_SECTORS, 63, 255, 0, 0, 0x80, 0, 0x29, 0x12345678, b"ROBOT      ",
            b"FAT16   ")
        self.data[510:512] = b"\x55\xAA"

    def store(self, content: bytes) -> int:
        """Its first cluster; 0 for nothing."""
        size = SECTOR * PER_CLUSTER
        first = 0
        for at in range(0, len(content), size):
            cluster = len(self.fat)
            assert cluster < self.clusters + 2, "the card is full"
            self.fat.append(0xFFFF)
            # A gap now and then, so that no file is in one piece.
            if at:
                self.fat[last] = cluster
            else:
                first = cluster
            last = cluster
            begin = (FIRST_DATA + (cluster - 2) * PER_CLUSTER) * SECTOR
            piece = content[at:at + size]
            self.data[begin:begin + len(piece)] = piece
            if cluster % 5 == 0:
                self.fat.append(0)
        return first

    @staticmethod
    def entries(name: str, number: int, first: int, size: int, folder: bool = False) -> bytes:
        """The entries of a file: its long name, in pieces, and a short one."""
        stem, _, suffix = name.rpartition(".") if "." in name[1:] else (name, "", "")
        plain = name == name.upper() and len(stem) <= 8 and len(suffix) <= 3 and name.isascii()
        short = (f"{stem:<8.8}{suffix:<3.3}" if plain else f"FILE~{number:<3}{suffix.upper():<3.3}").encode()
        entry = struct.pack("<11sBBBHHHHHHHI", short, 0x10 if folder else 0x20, 0, 0, 0, 0, 0, 0, 0, 0x5B96, first,
                            0 if folder else size)
        if plain:
            return entry
        check = 0
        for byte in short:
            check = ((check >> 1) + ((check & 1) << 7) + byte) & 0xFF
        units = name.encode("utf-16-le") + b"\0\0"
        units += b"\xFF" * (-len(units) % 26)
        pieces = [units[i:i + 26] for i in range(0, len(units), 26)]
        long = [struct.pack("<B10sBBB12sH4s", i + 1 | (0x40 if i + 1 == len(pieces) else 0), p[:10], 0x0F, 0, check,
                            p[10:22], 0, p[22:]) for i, p in enumerate(pieces)]
        return b"".join(reversed(long)) + entry

    def image(self, folder: str, content: dict[str, bytes]) -> bytes:
        inside = [self.entries(name, i + 1, self.store(data), len(data))
                  for i, (name, data) in enumerate(content.items())]
        listing = b"".join([struct.pack("<11sB20s", n, 0x10, b"") for n in (b".          ", b"..         ")] + inside)
        root = self.entries(folder, 1, self.store(listing + b"\0" * 32), 0, folder=True)
        begin = (RESERVED + FATS * FAT_SECTORS) * SECTOR
        self.data[begin:begin + len(root)] = root
        table = struct.pack(f"<{len(self.fat)}H", *self.fat)
        for i in range(FATS):
            begin = (RESERVED + i * FAT_SECTORS) * SECTOR
            self.data[begin:begin + len(table)] = table
        return bytes(self.data)


def main(folder: str) -> None:
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    content = files()
    (out / "card.img").write_bytes(Fat16().image("faces", content))
    for name, data in content.items():
        (out / name).write_bytes(data)
    lines = []
    with open(out / "pictures.bin", "wb") as f:
        for name in CLIPS:
            clip = ebclip.decode(content[f"{name}.ebc"])
            for rgb in clip.pictures:
                f.write(rgb.tobytes())
            stays = ", ".join(str(ms) for ms in clip.milliseconds)
            lines.append(f'\t{{ "{name}.ebc", {len(clip.pictures)}, {clip.times}, {{ {stays} }} }},')
    (out / "clips.h").write_text(
        "/* From make_card.py: the clips, in the order of pictures.bin. */\n"
        "static const struct {\n\tconst char *file;\n\tint pictures, times;\n\tuint16_t ms[8];\n"
        "} clips[] = {\n" + "\n".join(lines) + "\n};\n", encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
