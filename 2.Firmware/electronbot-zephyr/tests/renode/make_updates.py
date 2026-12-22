"""Firmware files for update.robot.

    make_updates.py IMGTOOL PROGRAM FOLDER

PROGRAM is the zephyr.bin of the build that the test starts with. FOLDER/same.bin is the file that
the build itself makes for an update; FOLDER/new.bin is the same program with another version, so
another build; FOLDER/stuck.bin does nothing at all, for ever.
"""

from __future__ import annotations

import shutil
import struct
import sys
from pathlib import Path

FIRMWARE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(FIRMWARE / "tests" / "update"))

from make_firmware import HEADER, sign, this_board  # noqa: E402

RUNS_AT = 0x08020000 + HEADER
STACK = 0x20020000


def stuck() -> bytes:
    """A vector table where everything leads to an instruction that jumps to itself."""
    table = 128 * 4
    return struct.pack("<128I", STACK, *[RUNS_AT + table + 1] * 127) + b"\xfe\xe7" * 2


def main() -> None:
    imgtool, program, folder = (Path(a) for a in sys.argv[1:4])
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(program.with_suffix(".signed.bin"), folder / "same.bin")
    board = this_board(FIRMWARE)
    sign(imgtool, program, "99.0.0", board, folder / "new.bin", has_room=True)
    raw = folder / "stuck.raw"
    raw.write_bytes(stuck())
    sign(imgtool, raw, "99.0.1", board, folder / "stuck.bin")


if __name__ == "__main__":
    main()
