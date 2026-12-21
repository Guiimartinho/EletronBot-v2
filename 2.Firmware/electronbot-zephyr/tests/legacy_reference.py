"""Reference data read from the original firmware's sources.

The Zephyr port must behave like legacy/2.Firmware/ElectronBot-fw. Rather
than copy its constants by hand, the tests read them from the original code:

- the GC9A01 init sequence of Screen::Init (Bsp/screen.cpp), with the
  DEGREE_0 orientation and BIT_18 colour mode the firmware uses;
- the high-speed device and configuration descriptors of the ST USB stack
  (usbd_desc.c, usbd_cdc.c), with their #define values and #if branches
  resolved;
- the manufacturer and product strings.

Run as a script, it writes a C header for the native_sim tests:
    python legacy_reference.py --header out/legacy_reference.h
"""
import argparse
import pathlib
import re

REPO = pathlib.Path(__file__).resolve().parents[3]
LEGACY_FW = REPO / "legacy" / "2.Firmware" / "ElectronBot-fw"
SCREEN_CPP = LEGACY_FW / "Bsp" / "screen.cpp"
ST_LIB = LEGACY_FW / "Middlewares" / "ST" / "STM32_USB_Device_Library"
USBD_CDC_C = ST_LIB / "Class" / "CDC" / "Src" / "usbd_cdc.c"
USBD_DESC_C = LEGACY_FW / "USB_DEVICE" / "App" / "usbd_desc.c"
USB_HEADERS = [
    ST_LIB / "Core" / "Inc" / "usbd_def.h",
    ST_LIB / "Class" / "CDC" / "Inc" / "usbd_cdc.h",
    LEGACY_FW / "USB_DEVICE" / "Target" / "usbd_conf.h",
    USBD_DESC_C,
]

ORIENTATION = "DEGREE_0"
COLOR_MODE = "BIT_18"


def _read(path):
    return path.read_text(encoding="utf-8", errors="replace")


def _strip_comments(text):
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    return re.sub(r"//[^\n]*", " ", text)


def _defines(paths):
    defs = {}
    for path in paths:
        for line in _strip_comments(_read(path)).splitlines():
            m = re.match(r"\s*#define\s+(\w+)\s+(.+?)\s*$", line)
            if m:
                defs[m.group(1)] = m.group(2)
    return defs


def _value(token, defs, depth=0):
    token = token.strip()
    while token.startswith("(") and token.endswith(")"):
        token = token[1:-1].strip()
    if depth > 16:
        raise ValueError(f"cannot resolve {token!r}")
    m = re.fullmatch(r"(LOBYTE|HIBYTE)\((.+)\)", token)
    if m:
        v = _value(m.group(2), defs, depth + 1)
        return v & 0xFF if m.group(1) == "LOBYTE" else (v >> 8) & 0xFF
    m = re.fullmatch(r"\(?\s*uint\d+_t\s*\)\s*(.+)", token)
    if m:
        return _value(m.group(1), defs, depth + 1)
    if re.fullmatch(r"0[xX][0-9a-fA-F]+[uUlL]*|\d+[uUlL]*", token):
        return int(token.rstrip("uUlL"), 0)
    if token in defs:
        return _value(defs[token], defs, depth + 1)
    raise ValueError(f"cannot resolve {token!r}")


def _condition(expr, defs):
    expr = expr.strip()
    m = re.fullmatch(r"\(?\s*(\w+)\s*(==|!=)\s*(\w+)\s*\)?", expr)
    if m:
        a, op, b = _value(m.group(1), defs), m.group(2), _value(m.group(3), defs)
        return a == b if op == "==" else a != b
    m = re.fullmatch(r"\(?\s*defined\s*\(?\s*(\w+)\s*\)?\s*\)?", expr)
    if m:
        return m.group(1) in defs
    return bool(_value(expr, defs))


def _preprocess(text, defs):
    """Keep the lines of the active #if/#else branches."""
    out, stack = [], []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("#if"):
            if s.startswith("#ifdef"):
                cond = s.split()[1] in defs
            elif s.startswith("#ifndef"):
                cond = s.split()[1] not in defs
            else:
                cond = _condition(s[3:], defs)
            stack.append([cond, cond])
        elif s.startswith("#elif"):
            take = not stack[-1][1] and _condition(s[5:], defs)
            stack[-1][0] = take
            stack[-1][1] = stack[-1][1] or take
        elif s.startswith("#else"):
            stack[-1][0] = not stack[-1][1]
        elif s.startswith("#endif"):
            stack.pop()
        elif all(active for active, _ in stack):
            out.append(line)
    return "\n".join(out)


def c_array(path, name, defs):
    text = _read(path)
    start = re.search(name + r"\s*\[[^\]]*\][^=]*=", text).end()
    body = text[text.index("{", start) + 1:text.index("};", start)]
    body = _strip_comments(_preprocess(body, defs))
    return [_value(tok, defs) for tok in body.split(",") if tok.strip()]


def usb_defines():
    return _defines(USB_HEADERS)


def usb_hs_config_descriptor():
    return c_array(USBD_CDC_C, "USBD_CDC_CfgHSDesc", usb_defines())


def usb_hs_device_descriptor():
    return c_array(USBD_DESC_C, "USBD_HS_DeviceDesc", usb_defines())


def usb_strings():
    defs = usb_defines()
    return {
        "manufacturer": defs["USBD_MANUFACTURER_STRING"].strip('"'),
        "product": defs["USBD_PRODUCT_STRING_HS"].strip('"'),
    }


def _function_body(text, signature):
    start = text.index("{", text.index(signature))
    depth = 0
    for i in range(start, len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth == 0:
            return text[start + 1:i]
    raise ValueError(f"unbalanced braces in {signature}")


def _select_cases(body):
    """Replace each switch with the statements of the case the firmware uses."""
    def pick(m):
        cases = re.findall(r"case\s+(\w+)\s*:(.*?)break\s*;", m.group(2), flags=re.S)
        wanted = {ORIENTATION, COLOR_MODE}
        chosen = [code for label, code in cases if label in wanted]
        if len(chosen) != 1:
            raise ValueError(f"switch on {m.group(1)}: no single case in {wanted}")
        return chosen[0]
    return re.sub(r"switch\s*\((\w+)\)\s*\{(.*?)\}", pick, body, flags=re.S)


def gc9a01_init_sequence():
    """[(cmd, [data...], delay_ms)] in the order Screen::Init sends them,
    from the first command on (the reset pulse before it is not included)."""
    body = _select_cases(_strip_comments(_function_body(_read(SCREEN_CPP), "void Screen::Init")))
    seq = []
    for call, arg in re.findall(r"(WriteCommand|Write1Byte|HAL_Delay)\(\s*(\w+)\s*\)", body):
        value = int(arg, 0)
        if call == "WriteCommand":
            seq.append([value, [], 0])
        elif call == "Write1Byte":
            seq[-1][1].append(value)
        elif seq:
            seq[-1][2] += value
    return [(c, d, ms) for c, d, ms in seq]


def _c_bytes(values):
    return ", ".join(f"0x{v:02X}" for v in values)


def header():
    init = gc9a01_init_sequence()
    width = max(len(d) for _, d, _ in init)
    strings = usb_strings()
    lines = [
        "/* Generated by legacy_reference.py from the original firmware. Do not edit. */",
        "#ifndef LEGACY_REFERENCE_H_",
        "#define LEGACY_REFERENCE_H_",
        "#include <stdint.h>",
        "",
        f'#define LEGACY_USB_MANUFACTURER "{strings["manufacturer"]}"',
        f'#define LEGACY_USB_PRODUCT "{strings["product"]}"',
        "",
        f"static const uint8_t legacy_usb_hs_device[] = {{ {_c_bytes(usb_hs_device_descriptor())} }};",
        f"static const uint8_t legacy_usb_hs_config[] = {{ {_c_bytes(usb_hs_config_descriptor())} }};",
        "",
        "struct legacy_lcd_cmd {",
        "\tuint8_t cmd;",
        "\tuint8_t len;",
        f"\tuint8_t data[{width}];",
        "\tuint16_t delay_ms;",
        "};",
        "",
        "static const struct legacy_lcd_cmd legacy_lcd_init[] = {",
    ]
    for cmd, data, ms in init:
        lines.append(f"\t{{ 0x{cmd:02X}, {len(data)}, {{ {_c_bytes(data) or '0'} }}, {ms} }},")
    lines += ["};", "", "#endif", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--header", type=pathlib.Path, required=True)
    args = parser.parse_args()
    args.header.parent.mkdir(parents=True, exist_ok=True)
    text = header()
    if not args.header.exists() or args.header.read_text() != text:
        args.header.write_text(text)


if __name__ == "__main__":
    main()
