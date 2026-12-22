"""Firmware files for the tests, made as the build makes the real ones, and some that it cannot make.

    make_firmware.py IMGTOOL FIRMWARE FOLDER

IMGTOOL is MCUboot's imgtool.py; FIRMWARE is this firmware's folder, whose Kconfig says which
board its files are for. The programs in them are noise: nothing runs them.
"""

from __future__ import annotations

import hashlib
import re
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np

HEADER = 0x400
SLOT = 512 * 1024
ANOTHER_BOARD = "00000000-1111-2222-3333-444444444444"

# name: (version, bytes of the program, the board it is for)
FILES = {
    "first": ("3.2.0", 150_000, "this"),
    "second": ("3.3.0", 171_237, "this"),
    "small": ("3.4.0", 900, "this"),
    "largest": ("9.9.9", 256 * 1024 - HEADER - 64, "this"),
    "too_large": ("9.9.10", 256 * 1024 - HEADER - 60, "this"),
    "for_another": ("3.3.0", 5_000, ANOTHER_BOARD),
    "for_none": ("3.3.0", 5_000, None),
}


def this_board(firmware: Path) -> str:
    return re.search(r'UUID_CID_NAME\s+default "([0-9a-f-]+)"', (firmware / "Kconfig").read_text()).group(1)


def sign(imgtool: Path, program: Path, version: str, board: str | None, out: Path, has_room: bool = False) -> None:
    """`has_room`: the program begins with the header's bytes, as the build leaves them."""
    subprocess.run([sys.executable, imgtool, "sign", "--version", version, "--header-size", hex(HEADER),
                    *([] if has_room else ["--pad-header"]), "--slot-size", hex(SLOT), "--align", "4",
                    *(["--cid", board] if board else []), program, out], check=True, stdout=subprocess.DEVNULL)


def liars(signed: bytes) -> dict[str, bytes]:
    """The same file with wrong sizes in its head, and the right sum of that: what comes after
    the program is where they say, or would be if nobody looked at them."""
    head, protected, program = struct.unpack_from("<HHI", signed, 8)
    after = head + program
    sizes = {
        "no_head": (0, protected, after),
        "long_head": (0xFFFF, protected, (after - 0xFFFF) % 2**32),
        "long_list": (head, protected + 4, program),
    }
    files = {}
    for name, says in sizes.items():
        data = bytearray(signed)
        struct.pack_into("<HHI", data, 8, *says)
        data[-32:] = hashlib.sha256(data[:after + says[1]]).digest()
        files[name] = bytes(data)
    return files


def main() -> None:
    imgtool, firmware, folder = (Path(a) for a in sys.argv[1:4])
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(3)
    for name, (version, size, board) in FILES.items():
        program = folder / f"{name}.raw"
        program.write_bytes(rng.bytes(size))
        sign(imgtool, program, version, this_board(firmware) if board == "this" else board, folder / f"{name}.bin")
    for name, data in liars((folder / "small.bin").read_bytes()).items():
        (folder / f"{name}.bin").write_bytes(data)


if __name__ == "__main__":
    main()
