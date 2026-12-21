"""The port against the original firmware's sources (see legacy_reference.py)."""
import pathlib
import re

import legacy_reference as legacy

SRC = pathlib.Path(__file__).resolve().parents[1] / "src"


def display_init_table():
    """Entries of gc9a01_init_seq in src/display.c as (cmd, [data], delay_ms)."""
    text = (SRC / "display.c").read_text(encoding="utf-8")
    table = text[text.index("gc9a01_init_seq[] = {"):]
    table = re.sub(r"/\*.*?\*/", "", table[:table.index("\n};")], flags=re.S)
    entries = []
    for m in re.finditer(r"\{\s*(0x[0-9A-Fa-f]+)\s*,\s*(\d+)\s*(?:,\s*\{([^}]*)\})?\s*(?:,\s*(\d+))?\s*\}", table):
        cmd, n, data, delay = m.groups()
        values = [int(v, 0) for v in (data or "").split(",") if v.strip()]
        assert len(values) >= int(n), f"0x{cmd}: {n} bytes declared"
        entries.append((int(cmd, 0), values[:int(n)], int(delay or 0)))
    return entries


def test_lcd_init_sequence_matches_original():
    assert display_init_table() == legacy.gc9a01_init_sequence()


def test_lcd_init_uses_18_bit_colour_and_original_orientation():
    seq = {cmd: data for cmd, data, _ in legacy.gc9a01_init_sequence()}
    assert seq[0x3A] == [0x06]
    assert seq[0x36] == [0x18]


def test_usb_descriptors_are_cdc_acm_high_speed():
    dev = legacy.usb_hs_device_descriptor()
    cfg = legacy.usb_hs_config_descriptor()
    assert len(dev) == 18 and dev[4:7] == [0x02, 0x00, 0x00]
    assert (dev[9] << 8 | dev[8], dev[11] << 8 | dev[10]) == (0x1001, 0x8023)
    assert len(cfg) == cfg[2] == 67
    # interrupt 0x82 (8 bytes), bulk OUT 0x01 and bulk IN 0x81 (512 bytes)
    eps = [cfg[i:i + 7] for i in range(len(cfg)) if cfg[i:i + 2] == [7, 5]]
    assert [(e[2], e[3], e[4] | e[5] << 8) for e in eps] == [(0x82, 3, 8), (0x01, 2, 512), (0x81, 2, 512)]
    assert legacy.usb_strings() == {"manufacturer": "Pengzhihui", "product": "ElectronBot@PZH"}
