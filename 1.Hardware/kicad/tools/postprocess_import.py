#!/usr/bin/env python3
"""Turn the output of KiCad's Altium project importer into a clean, linked KiCad project.

KiCad 10 imports an Altium project (File > Import Non-KiCad Project > Altium Project)
into <Name>.kicad_pro / .kicad_sch / .kicad_pcb, but the result is not self-consistent:

* the schematic's root sheet gets a fresh UUID while every symbol instance still
  points at the old one, so KiCad loses the wire-only (unnamed) nets;
* symbols and footprints keep the Altium library nicknames (MyPcbLib, ...) with no
  library tables, and the symbols' Footprint fields carry no nickname at all;
* footprints are not linked to their symbols, the board nets keep Altium's names
  (SWCLK_1, NetC3_1) and the board uses KiCad's default design rules.

This script fixes all of that without moving a wire, track or pad (the only geometry
edits are sub-micrometre repairs, see repair_micro_geometry):

1. schematic: realign the root sheet UUID; fit custom sheet sizes to a standard
   one and number the single sheet 1; move every symbol into one project
   library named after the board (clean names, identical copies merged, Chinese
   names translated); annotate the power symbols; point the Footprint fields at
   the project footprint library;
2. board: link each footprint to its symbol, copy the symbol fields the way
   "Update PCB from Schematic" does, rename the nets to the schematic's names,
   mark Altium free pads as board-only, and export the footprints (with their
   embedded 3D models) to the project footprint library;
3. project: write sym-lib-table and fp-lib-table and set the design rules to the
   ones in the Altium PCB documents.

Run it with the Python that ships with KiCad, which provides pcbnew and wx:

    <KiCad>/bin/python.exe postprocess_import.py IMPORT_DIR OUT_DIR

IMPORT_DIR is the folder the importer saved into; OUT_DIR must not exist yet or be
empty. kicad-cli is looked up next to the Python executable (override with
--kicad-cli).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

# Library item names translated to English. Only names (identifiers of the new
# libraries) are translated; field values and notes on the sheets are left as drawn.
NAME_TRANSLATIONS = {
    "电容-0402": "Capacitor-0402",
    "电阻-0402": "Resistor-0402",
    "测试点": "TestPoint",
    "晶振-3Pin": "Crystal-3Pin",
    "晶振-3P": "Crystal-3P",
}

MIL = 0.0254
# Altium design rules (Rules6 stream), identical in all five ElectronBot PcbDocs:
#   Clearance 4 mil, Width 4 mil min/preferred, RoutingVias 16/8 mil (12/6 mil min),
#   HoleSize 8 mil min, HoleToHoleClearance 10 mil, no board-outline clearance rule.
DESIGN_RULES = {
    "min_clearance": 4 * MIL,
    "min_track_width": 4 * MIL,
    "min_via_diameter": 12 * MIL,
    "min_via_annular_width": 3 * MIL,
    "min_through_hole_diameter": 8 * MIL,
    "min_hole_to_hole": 10 * MIL,
    "min_hole_clearance": 4 * MIL,
    # Altium had no copper-to-edge rule and its pours stop at their own outlines;
    # 0 keeps a zone refill identical to the Altium pour.
    "min_copper_edge_clearance": 0.0,
}
DEFAULT_NETCLASS = {
    "clearance": 4 * MIL,
    "track_width": 4 * MIL,
    "via_diameter": 16 * MIL,
    "via_drill": 8 * MIL,
}

SYMBOL_LIB_HEADER = (
    "(kicad_symbol_lib\n\t(version 20251024)\n"
    '\t(generator "kicad_symbol_editor")\n\t(generator_version "10.0")\n'
)
# Symbol fields that Update PCB from Schematic does not copy to footprint fields.
NOT_COPIED_FIELDS = {"Reference", "Value", "Footprint", "Component Class"}


# --------------------------------------------------------------------------- s-expr


def skip_string(text: str, i: int) -> int:
    """Index just past the quoted string that starts at text[i] == '"'."""
    i += 1
    while text[i] != '"':
        i += 2 if text[i] == "\\" else 1
    return i + 1


def list_end(text: str, i: int) -> int:
    """Index just past the list that opens at text[i] == '('."""
    depth = 0
    while True:
        c = text[i]
        if c == '"':
            i = skip_string(text, i)
            continue
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1


def children(text: str, start: int, end: int) -> list[tuple[str, int, int]]:
    """(head, start, end) of every list directly inside the list text[start:end]."""
    out = []
    i = start + 1
    while i < end - 1:
        c = text[i]
        if c == '"':
            i = skip_string(text, i)
        elif c == "(":
            e = list_end(text, i)
            m = re.match(r"\(\s*([^\s()\"]+)", text[i:i + 80])
            out.append((m.group(1) if m else "", i, e))
            i = e
        else:
            i += 1
    return out


TOKEN = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()]+')


def parse(text: str) -> list:
    """Parse an s-expression into nested lists of strings (quotes removed)."""
    stack: list[list] = []
    cur: list = []
    for tok in TOKEN.findall(text):
        if tok == "(":
            stack.append(cur)
            cur = []
        elif tok == ")":
            done, cur = cur, stack.pop()
            cur.append(done)
        elif tok.startswith('"'):
            cur.append(re.sub(r"\\(.)", r"\1", tok[1:-1]))
        else:
            cur.append(tok)
    return cur[0]


def find_all(node: list, head: str) -> list[list]:
    return [c for c in node if isinstance(c, list) and c and c[0] == head]


def find_one(node: list, head: str) -> list | None:
    found = find_all(node, head)
    return found[0] if found else None


def quote(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


# ------------------------------------------------------------------------ names


def translate(name: str) -> str:
    return NAME_TRANSLATIONS.get(name, name)


def clean_symbol_name(lib_id: str) -> str:
    """'MyPcbLib:root_0_电阻-0402_MyPcbLib.IntLib' -> 'Resistor-0402'.

    The importer's 'mirrored_' copy of a mirrored part gets the plain name too, so
    it merges into the original symbol when the bodies match (the placed symbol
    keeps its own mirror flag).
    """
    name = lib_id.split(":", 1)[1]
    name = re.sub(r"^root_\d+_", "", name)
    name = re.sub(r"^mirrored_", "", name)
    name = re.sub(r"_[^_]+\.(?:IntLib|SchLib)$", "", name)
    return translate(name)


def ref_prefix(ref: str) -> str:
    return re.sub(r"\d+$", "", ref)


# -------------------------------------------------------------------- schematic


def canonical_body(block: str, item_name: str) -> str:
    """Comparable form of a lib symbol: own name masked, rectangles normalised."""
    body = block.replace(quote(item_name)[:-1], '"@')  # also catches the _<unit>_<style> sub-symbols

    def rect(m: re.Match) -> str:
        x1, y1, x2, y2 = (float(v) for v in m.groups())
        return f"(rectangle (start {min(x1, x2)} {min(y1, y2)}) (end {max(x1, x2)} {max(y1, y2)})"

    body = re.sub(r"\s+", " ", body)
    return re.sub(
        r"\(rectangle \(start (\S+) (\S+)\) \(end (\S+) (\S+)\)", rect, body)


def set_empty_property(block: str, name: str, value: str) -> str:
    return block.replace(f"(property {quote(name)} \"\"", f"(property {quote(name)} {quote(value)}", 1)


def fit_paper(text: str, board: str, log: list[str]) -> str:
    """Give custom-size Altium sheets a standard paper size that clears KiCad's title block.

    Altium sheets of these boards are custom sizes with the title block turned off; KiCad
    always draws its title block in the bottom-right corner, where it would cover the
    drawing. Only the paper changes, nothing on the sheet moves. Sets the title too.
    """
    m = re.search(r'^\t\(paper "User" ([\d.]+) ([\d.]+)\)$', text, re.M)
    if m:
        lib = re.search(r"\n\t\(lib_symbols\n.*?\n\t\)\n", text, re.S)
        drawing = text[:lib.start()] + text[lib.end():] if lib else text
        points = [(float(x), float(y)) for x, y in re.findall(r"\((?:at|xy) ([-\d.]+) ([-\d.]+)", drawing)]
        max_x, max_y = max(p[0] for p in points), max(p[1] for p in points)
        for paper, width, height in (("A4", 297.0, 210.0), ("A3", 420.0, 297.0), ("A2", 594.0, 420.0)):
            # default KiCad title block: about 110 x 35 mm inside a 10 mm frame
            fits = max_x < width - 10 and max_y < height - 10
            clear = max_x < width - 10 - 110 or max_y < height - 10 - 35
            if fits and clear:
                text = text[:m.start()] + f'\t(paper "{paper}")' + text[m.end():]
                log.append(f"paper: custom {m.group(1)} x {m.group(2)} mm sheet -> {paper}")
                break
    if "\n\t(title_block" not in text:
        p = re.search(r"^\t\(paper [^\n]*\)$", text, re.M)
        text = text[:p.end()] + f"\n\t(title_block\n\t\t(title {quote(board)})\n\t)" + text[p.end():]
    return text


def process_schematic(text: str, board: str, sheet_uuid: str, fp_by_ref: dict[str, str],
                      log: list[str]) -> tuple[str, list[tuple[str, str]]]:
    """Return the fixed schematic text and the (name, block) list of the project library."""
    # 1. root sheet UUID = the path every symbol instance uses
    root_m = re.search(r'^\t\(uuid "([^"]+)"\)', text, re.M)
    paths = set(re.findall(r'\(path "/([0-9a-f-]+)"', text))
    if paths != {sheet_uuid}:
        raise SystemExit(f"unexpected instance paths {paths} (project sheet {sheet_uuid})")
    if root_m.group(1) != sheet_uuid:
        text = text[:root_m.start(1)] + sheet_uuid + text[root_m.end(1):]
        log.append(f"root sheet uuid {root_m.group(1)} -> {sheet_uuid}")

    text = fit_paper(text, board, log)

    # the importer numbers the only sheet "2" (title block: "Id: 2/1")
    page = re.search(r'\n\t\(sheet_instances\n\t\t\(path "/"\n\t\t\t\(page "([^"]*)"\)', text)
    if page and page.group(1) != "1" and not re.search(r"^\t\(sheet\n", text, re.M):
        text = text[:page.start(1)] + "1" + text[page.end(1):]
        log.append(f'page number of the single sheet "{page.group(1)}" -> "1"')

    root_start = text.index("(")
    top = children(text, root_start, list_end(text, root_start))
    lib_span = next((s, e) for head, s, e in top if head == "lib_symbols")
    placed = [(s, e) for head, s, e in top if head == "symbol"]

    # 2. placed symbols: which lib symbols they use, their references and footprints
    uses: dict[str, list[str]] = defaultdict(list)
    for s, e in placed:
        blk = text[s:e]
        lib_id = re.search(r'\(lib_id "((?:[^"\\]|\\.)*)"\)', blk).group(1)
        ref = re.search(r'\(property "Reference" "((?:[^"\\]|\\.)*)"', blk).group(1)
        uses[lib_id].append(ref)

    # 3. lib symbols -> one project library, merging identical copies
    lib_blocks = []
    for head, s, e in children(text, *lib_span):
        blk = text[s:e]
        lib_id = re.match(r'\(symbol "((?:[^"\\]|\\.)*)"', blk).group(1)
        if "(extends " in blk:
            raise SystemExit(f"derived symbol not supported: {lib_id}")
        lib_blocks.append((lib_id, blk))

    variants: dict[str, list[tuple[str, str]]] = defaultdict(list)  # clean name -> [(key, block)]
    rename: dict[str, str] = {}  # old lib_id -> new lib_id
    for lib_id, blk in lib_blocks:
        item = lib_id.split(":", 1)[1]
        clean = clean_symbol_name(lib_id)
        key = canonical_body(blk[blk.index("\n"):], item)
        known = variants[clean]
        idx = next((i for i, (k, _) in enumerate(known) if k == key), None)
        if idx is None:
            known.append((key, lib_id))
            idx = len(known) - 1
        new_item = clean if idx == 0 else f"{clean}_{idx + 1}"
        rename[lib_id] = f"{board}:{new_item}"

    library: list[tuple[str, str]] = []
    for lib_id, blk in lib_blocks:
        new_id = rename[lib_id]
        if any(n == new_id for n, _ in library):
            continue  # merged into an earlier identical copy
        item, new_item = lib_id.split(":", 1)[1], new_id.split(":", 1)[1]
        new_blk = blk.replace(f"(symbol {quote(lib_id)}", f"(symbol {quote(new_id)}", 1)
        new_blk = new_blk.replace(f"(symbol {quote(item)[:-1]}_", f"(symbol {quote(new_item)[:-1]}_")
        refs = [r for old, new in rename.items() if new == new_id for r in uses.get(old, [])]
        prefixes = {ref_prefix(r) for r in refs if not r.startswith("#")}
        if len(prefixes) == 1:
            new_blk = set_empty_property(new_blk, "Reference", prefixes.pop())
        new_blk = set_empty_property(new_blk, "Value", new_item)
        fps = {fp_by_ref.get(r) for r in refs if not r.startswith("#")}
        if len(fps) == 1 and None not in fps:
            new_blk = set_empty_property(new_blk, "Footprint", f"{board}:{fps.pop()}")
        library.append((new_id, new_blk))
    library.sort(key=lambda nb: nb[0])
    log.append(f"symbols: {len(lib_blocks)} imported -> {len(library)} in library '{board}'")
    for name, _ in library:
        if not name.isascii():
            log.append(f"WARNING: non-ASCII symbol name kept: {name}")

    # 4. rebuild the text: lib_symbols block + every placed symbol
    pieces = []
    cursor = 0
    lib_text = "(lib_symbols\n" + "".join(f"\t\t{blk}\n" for _, blk in library) + "\t)"
    edits = [(lib_span[0], lib_span[1], lib_text)]
    power_count: dict[str, int] = defaultdict(int)
    for s, e in placed:
        blk = text[s:e]
        lib_id = re.search(r'\(lib_id "((?:[^"\\]|\\.)*)"\)', blk).group(1)
        ref = re.search(r'\(property "Reference" "((?:[^"\\]|\\.)*)"', blk).group(1)
        blk = blk.replace(f"(lib_id {quote(lib_id)})", f"(lib_id {quote(rename[lib_id])})", 1)
        if ref.startswith("#"):
            prefix = ref.rstrip("?0123456789")
            power_count[prefix] += 1
            new_ref = f"{prefix}0{power_count[prefix]}"  # KiCad numbers power symbols #PWR01, #PWR02...
            blk = blk.replace(f'(property "Reference" {quote(ref)}', f'(property "Reference" {quote(new_ref)}', 1)
            blk = blk.replace(f"(reference {quote(ref)})", f"(reference {quote(new_ref)})")
        else:
            fp_m = re.search(r'\(property "Footprint" "((?:[^"\\]|\\.)*)"', blk)
            old_fp = fp_m.group(1) if fp_m else ""
            if ref in fp_by_ref:
                new_fp = f"{board}:{fp_by_ref[ref]}"
                if translate(old_fp.split(":")[-1]) != fp_by_ref[ref]:
                    log.append(f"WARNING: {ref} footprint field '{old_fp}' != board footprint '{fp_by_ref[ref]}'")
            else:
                new_fp = f"{board}:{translate(old_fp)}" if old_fp else ""
                log.append(f"WARNING: {ref} has no footprint on the board")
            if fp_m:
                blk = blk[:fp_m.start(1)] + new_fp.replace('"', '\\"') + blk[fp_m.end(1):]
        edits.append((s, e, blk))
    for s, e, new in sorted(edits):
        pieces.append(text[cursor:s])
        pieces.append(new)
        cursor = e
    pieces.append(text[cursor:])
    if power_count:
        log.append("power symbols annotated: " + ", ".join(f"{p} x{n}" for p, n in sorted(power_count.items())))
    return "".join(pieces), library


def write_symbol_library(path: Path, library: list[tuple[str, str]]) -> None:
    body = []
    for lib_id, blk in library:
        blk = blk.replace(f"(symbol {quote(lib_id)}", f"(symbol {quote(lib_id.split(':', 1)[1])}", 1)
        body.append("\t" + blk.replace("\n\t", "\n") + "\n")  # one level shallower than in the sheet
    path.write_text(SYMBOL_LIB_HEADER + "".join(body) + ")\n", encoding="utf-8", newline="\n")


def write_lib_table(path: Path, kind: str, board: str, uri: str, descr: str) -> None:
    path.write_text(
        f"({kind}\n\t(version 7)\n"
        f'\t(lib (name {quote(board)}) (type "KiCad") (uri {quote(uri)}) (options "") (descr {quote(descr)}))\n'
        ")\n", encoding="utf-8", newline="\n")


# ---------------------------------------------------------------------- netlist


def read_netlist(path: Path) -> tuple[dict[str, dict], dict[tuple[str, str], str]]:
    root = parse(path.read_text(encoding="utf-8"))
    comps = {}
    for comp in find_all(find_one(root, "components"), "comp"):
        ref = find_one(comp, "ref")[1]
        fields = {}
        for f in find_all(find_one(comp, "fields") or [], "field"):
            name = find_one(f, "name")[1]
            fields[name] = f[2] if len(f) > 2 and isinstance(f[2], str) else ""
        props = {find_one(p, "name")[1]: (find_one(p, "value") or ["", ""])[1]
                 for p in find_all(comp, "property")}
        sheet = find_one(comp, "sheetpath")
        comps[ref] = {
            "fields": fields,
            "path": find_one(sheet, "tstamps")[1] + find_one(comp, "tstamps")[1],
            "sheetname": props.get("Sheetname", ""),
            "sheetfile": props.get("Sheetfile", ""),
        }
    pins = {}
    for net in find_all(find_one(root, "nets"), "net"):
        name = find_one(net, "name")[1]
        for node in find_all(net, "node"):
            pins[(find_one(node, "ref")[1], find_one(node, "pin")[1])] = name
    return comps, pins


# ------------------------------------------------------------------------ board


def process_board(pcbnew, board_obj, board: str, comps: dict, pins: dict, log: list[str]) -> None:
    nets_by_name = {str(name): net for name, net in board_obj.GetNetsByName().items()}
    to_schematic: dict[str, set[str]] = defaultdict(set)
    unconnected_pads = []
    pads_without_pin = []
    for fp in board_obj.GetFootprints():
        ref = fp.GetReference()
        if not ref:
            fp.SetBoardOnly(True)
            fp.SetExcludedFromBOM(True)
            fp.SetExcludedFromPosFiles(True)
            continue
        comp = comps.get(ref)
        if comp is None:
            log.append(f"WARNING: footprint {ref} has no symbol")
            continue
        item = translate(str(fp.GetFPID().GetLibItemName()))
        fp.SetFPID(pcbnew.LIB_ID(board, item))
        fp.SetPath(pcbnew.KIID_PATH(comp["path"]))
        fp.SetSheetname(comp["sheetname"])
        fp.SetSheetfile(comp["sheetfile"])
        for name, value in comp["fields"].items():
            if name in NOT_COPIED_FIELDS:
                continue
            if fp.HasField(name):
                fp.GetField(name).SetText(value)
                continue
            field = pcbnew.PCB_FIELD(fp, pcbnew.FIELD_T_USER, name)
            field.SetText(value)
            field.SetVisible(False)
            field.SetLayer(pcbnew.B_Fab if fp.IsFlipped() else pcbnew.F_Fab)
            field.SetMirrored(fp.IsFlipped())
            field.SetPosition(fp.GetPosition())
            fp.Add(field)
        for pad in fp.Pads():
            number = pad.GetNumber()
            if not number:
                continue
            want = pins.get((ref, number))
            have = pad.GetNetname()
            if want is None:
                if have:
                    pads_without_pin.append(f"{ref}.{number}={have}")
            elif have:
                to_schematic[have].add(want)
            else:
                unconnected_pads.append((pad, want))

    renames = {}
    for have, wants in to_schematic.items():
        if len(wants) != 1:
            raise SystemExit(f"board net {have} maps to several schematic nets: {sorted(wants)}")
        want = next(iter(wants))
        if want != have:
            renames[have] = want
    targets = defaultdict(list)
    for have, want in renames.items():
        targets[want].append(have)
    for want, haves in targets.items():
        if len(haves) > 1 or (want in nets_by_name and want not in renames):
            raise SystemExit(f"schematic net {want} would merge board nets {haves}")
    for have, want in renames.items():
        nets_by_name[have].SetNetname(want)
        nets_by_name[want] = nets_by_name.pop(have)
    for pad, want in unconnected_pads:
        if want not in nets_by_name:
            net = pcbnew.NETINFO_ITEM(board_obj, want)
            board_obj.Add(net)
            nets_by_name[want] = net
        pad.SetNet(nets_by_name[want])
    unmapped = sorted(n for n in nets_by_name if n and n not in to_schematic and n not in renames.values()
                      and not n.startswith("unconnected-"))
    log.append(f"nets: {len(renames)} renamed, {len(unconnected_pads)} unconnected pads given their "
               f"schematic net, {len(unmapped)} board-only nets kept {unmapped[:6]}")
    if pads_without_pin:
        log.append(f"pads with a net but no pin in the symbol (kept): {', '.join(pads_without_pin)}")
    free = sum(1 for fp in board_obj.GetFootprints() if not fp.GetReference())
    log.append(f"footprints: {len(board_obj.GetFootprints()) - free} linked, {free} free pads marked board-only")

    # Altium pours with the Clearance rule; the importer leaves KiCad's 0.5 mm zone default,
    # which flags the (unchanged) Altium fills and teardrops against every nearby track.
    zones = [z for z in board_obj.Zones() if not z.GetIsRuleArea()]
    for zone in zones:
        zone.SetLocalClearance(pcbnew.FromMM(DESIGN_RULES["min_clearance"]))
    log.append(f"zones: clearance of {len(zones)} copper zones and teardrops set to the Altium clearance")


def repair_micro_geometry(pcbnew, board_obj, log: list[str]) -> None:
    """The only geometry edits, all below one micrometre, each one logged.

    * Edge.Cuts lines shorter than 1 um (Altium closes outline gaps with them) stop
      KiCad from building the board outline;
    * arc tracks whose ends miss each other by a few nanometres (Altium stores arcs as
      centre/radius/angles) are not seen as connected by KiCad, so the end of the
      second arc is snapped onto the first.
    """
    dropped = []
    for shape in list(board_obj.GetDrawings()):
        if (shape.GetLayer() == pcbnew.Edge_Cuts and shape.GetClass() == "PCB_SHAPE"
                and shape.GetShapeStr() == "Line"
                and (shape.GetEnd() - shape.GetStart()).EuclideanNorm() < pcbnew.FromMM(0.001)):
            dropped.append(f"({pcbnew.ToMM(shape.GetStart().x):.4f}, {pcbnew.ToMM(shape.GetStart().y):.4f})")
            board_obj.Delete(shape)
    if dropped:
        log.append(f"outline: {len(dropped)} Edge.Cuts lines shorter than 1 um removed at {', '.join(dropped)}")

    tolerance = pcbnew.FromMM(0.00001)  # 10 nm
    ends = []  # (arc, is_start, point)
    for track in board_obj.GetTracks():
        if track.GetClass() == "PCB_ARC":
            ends.append((track, True, track.GetStart()))
            ends.append((track, False, track.GetEnd()))
    snapped = []
    for i, (arc_a, _, pa) in enumerate(ends):
        for arc_b, b_start, pb in ends[i + 1:]:
            if (arc_b.m_Uuid.AsString() == arc_a.m_Uuid.AsString() or arc_b.GetNetCode() != arc_a.GetNetCode()
                    or arc_b.GetLayer() != arc_a.GetLayer() or pa == pb):
                continue
            if (pb - pa).EuclideanNorm() <= tolerance:
                (arc_b.SetStart if b_start else arc_b.SetEnd)(pcbnew.VECTOR2I(pa.x, pa.y))
                snapped.append(f"{arc_b.GetNetname()} @ ({pcbnew.ToMM(pa.x):.4f}, {pcbnew.ToMM(pa.y):.4f})")
    if snapped:
        log.append(f"arcs: {len(snapped)} arc ends snapped (<= 10 nm) onto the adjacent arc: {', '.join(snapped)}")


def export_footprints(pcbnew, board_obj, lib_dir: Path, log: list[str]) -> None:
    lib_dir.mkdir(parents=True, exist_ok=True)
    # pcbnew.FootprintSave() guesses the plugin from the folder, which fails while it is empty
    plugin = pcbnew.PCB_IO_MGR.FindPlugin(pcbnew.PCB_IO_MGR.KICAD_SEXP)
    saved = set()
    for fp in board_obj.GetFootprints():
        item = str(fp.GetFPID().GetLibItemName())
        if not item or item in saved:
            continue
        copy = pcbnew.FOOTPRINT(fp)
        if copy.IsFlipped():
            copy.Flip(copy.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
        copy.SetOrientation(pcbnew.ANGLE_0)
        copy.SetPosition(pcbnew.VECTOR2I(0, 0))
        for field in list(copy.GetFields()):
            if not field.IsMandatory():
                copy.Remove(field)
        copy.SetReference("REF**")
        copy.SetValue(item)
        copy.SetPath(pcbnew.KIID_PATH())
        copy.SetSheetname("")
        copy.SetSheetfile("")
        copy.SetLocked(False)
        plugin.FootprintSave(str(lib_dir), copy)
        saved.add(item)
    log.append(f"footprint library: {len(saved)} footprints in {lib_dir.name}")


# ---------------------------------------------------------------------- project


def update_project(path: Path, log: list[str]) -> None:
    pro = json.loads(path.read_text(encoding="utf-8"))
    pro["board"]["design_settings"]["rules"].update({k: round(v, 6) for k, v in DESIGN_RULES.items()})
    classes = [c for c in pro["net_settings"]["classes"] if c["name"] != "All Nets"]
    for c in classes:
        if c["name"] == "Default":
            c.update({k: round(v, 6) for k, v in DEFAULT_NETCLASS.items()})
    pro["net_settings"]["classes"] = classes
    path.write_text(json.dumps(pro, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
                    encoding="utf-8", newline="\n")
    log.append("project: Altium design rules applied, 'All Nets' class dropped")


def run(cmd: list[str]) -> None:
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        raise SystemExit(f"{' '.join(cmd)} failed ({res.returncode}):\n{res.stdout}\n{res.stderr}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("import_dir", type=Path, help="folder the KiCad Altium importer saved into")
    ap.add_argument("out_dir", type=Path, help="new or empty folder for the cleaned project")
    ap.add_argument("--name", help="project name (default: the .kicad_pro in IMPORT_DIR)")
    ap.add_argument("--kicad-cli", type=Path, default=Path(sys.executable).with_name("kicad-cli.exe"))
    args = ap.parse_args()

    import wx  # noqa: E402  (KiCad's Python) - silence wx message boxes such as font substitutions
    wx.Log.EnableLogging(False)
    import pcbnew  # noqa: E402

    name = args.name or next(args.import_dir.glob("*.kicad_pro")).stem
    out = args.out_dir
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"output folder is not empty: {out}")
    out.mkdir(parents=True, exist_ok=True)
    for ext in (".kicad_pro", ".kicad_sch", ".kicad_pcb"):
        shutil.copyfile(args.import_dir / f"{name}{ext}", out / f"{name}{ext}")
    pro, sch, pcb = (out / f"{name}{ext}" for ext in (".kicad_pro", ".kicad_sch", ".kicad_pcb"))
    log: list[str] = []

    board_obj = pcbnew.LoadBoard(str(pcb))
    fp_by_ref = {fp.GetReference(): translate(str(fp.GetFPID().GetLibItemName()))
                 for fp in board_obj.GetFootprints() if fp.GetReference()}

    sheets = json.loads(pro.read_text(encoding="utf-8"))["sheets"]
    text, library = process_schematic(sch.read_text(encoding="utf-8"), name, sheets[0][0], fp_by_ref, log)
    sch.write_text(text, encoding="utf-8", newline="\n")
    write_symbol_library(out / f"{name}.kicad_sym", library)
    write_lib_table(out / "sym-lib-table", "sym_lib_table", name, f"${{KIPRJMOD}}/{name}.kicad_sym",
                    "Symbols of the Altium project, converted")
    write_lib_table(out / "fp-lib-table", "fp_lib_table", name, f"${{KIPRJMOD}}/{name}.pretty",
                    "Footprints of the Altium project, converted")
    run([str(args.kicad_cli), "sym", "upgrade", "--force", str(out / f"{name}.kicad_sym")])
    run([str(args.kicad_cli), "sch", "upgrade", "--force", str(sch)])

    with tempfile.TemporaryDirectory() as tmp:
        net_file = Path(tmp) / "netlist.net"
        run([str(args.kicad_cli), "sch", "export", "netlist", "-o", str(net_file), str(sch)])
        comps, pins = read_netlist(net_file)

    process_board(pcbnew, board_obj, name, comps, pins, log)
    repair_micro_geometry(pcbnew, board_obj, log)
    export_footprints(pcbnew, board_obj, out / f"{name}.pretty", log)
    if not pcbnew.SaveBoard(str(pcb), board_obj, True):
        raise SystemExit("saving the board failed")
    update_project(pro, log)

    for junk in [*out.glob("*.kicad_prl"), *out.glob("*-backups"), *out.glob(".history"),
                 *out.glob("~*.lck"), *out.glob("fp-info-cache")]:
        shutil.rmtree(junk) if junk.is_dir() else junk.unlink()
    print(f"{name}:")
    for line in log:
        print(f"  {line}")


if __name__ == "__main__":
    main()
