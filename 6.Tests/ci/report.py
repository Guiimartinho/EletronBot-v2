"""CI report for the ElectronBot repository.

    report.py lcd FRAME.ppm OUT.png   the emulated LCD's memory as a round image
    report.py index REPORTS_DIR       REPORTS_DIR/index.html from the stage results

The index reads what run-all.sh leaves in REPORTS_DIR: status/STAGE,
python/junit.xml and coverage.json, zephyr/twister.json and summary.txt,
builds/*.memory.txt and renode/robot_output.xml.
"""
import datetime
import html
import json
import pathlib
import re
import sys
import xml.etree.ElementTree as ET

STAGES = ["workspace", "python", "zephyr", "builds", "renode", "report"]


def lcd_png(ppm, png):
    from PIL import Image, ImageDraw

    img = Image.open(ppm).convert("RGB")
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).ellipse((0, 0, img.width - 1, img.height - 1), fill=255)
    out = Image.new("RGB", img.size, (0, 0, 0))
    out.paste(img, mask=mask)
    out.save(png)


def esc(text):
    return html.escape(str(text))


def badge(result):
    colour = {"pass": "#1a7f37", "fail": "#cf222e"}.get(result, "#6e7781")
    return f'<span class="badge" style="background:{colour}">{esc(result)}</span>'


def stage_rows(root):
    rows = []
    for stage in STAGES:
        f = root / "status" / stage
        if not f.exists():
            continue
        result, seconds, when = (f.read_text().split() + ["", "", ""])[:3]
        log = f"logs/{stage}.log"
        rows.append(f"<tr><td>{esc(stage)}</td><td>{badge(result)}</td>"
                    f"<td>{esc(seconds)} s</td><td>{esc(when)}</td>"
                    f'<td><a href="{log}">log</a></td></tr>')
    return "".join(rows)


def junit_summary(path):
    if not path.exists():
        return None
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root)
    total = {k: sum(int(s.get(k, 0)) for s in suites) for k in ("tests", "failures", "errors", "skipped")}
    failed = []
    for case in root.iter("testcase"):
        if case.find("failure") is not None or case.find("error") is not None:
            failed.append(f'{case.get("classname")}::{case.get("name")}')
    return total, failed


def python_section(root):
    out = root / "python"
    summary = junit_summary(out / "junit.xml")
    if summary is None:
        return ""
    total, failed = summary
    passed = total["tests"] - total["failures"] - total["errors"] - total["skipped"]
    parts = [f"<p>{passed} passed, {total['failures'] + total['errors']} failed, "
             f"{total['skipped']} skipped.</p>"]
    if failed:
        parts.append("<ul>" + "".join(f"<li>{esc(n)}</li>" for n in failed) + "</ul>")
    cov = out / "coverage.json"
    if cov.exists():
        data = json.loads(cov.read_text())
        pct = data["totals"]["percent_covered"]
        rows = []
        for name, info in sorted(data["files"].items()):
            if "/tests/" in name or name.startswith("tests/"):
                continue
            s = info["summary"]
            rows.append(f"<tr><td>{esc(name)}</td><td>{s['covered_lines']}/{s['num_statements']}</td>"
                        f"<td>{s['percent_covered']:.0f}%</td></tr>")
        parts.append(f'<p>Line coverage: <b>{pct:.1f}%</b> '
                     f'(<a href="python/coverage/index.html">details</a>).</p>')
        parts.append("<table><tr><th>file</th><th>lines</th><th>covered</th></tr>"
                     + "".join(rows) + "</table>")
    return "<h2>Python</h2>" + "".join(parts)


def zephyr_section(root):
    out = root / "zephyr"
    tw = out / "twister.json"
    if not tw.exists():
        return ""
    data = json.loads(tw.read_text())
    rows = []
    for suite in data.get("testsuites", []):
        cases = suite.get("testcases", [])
        ok = sum(1 for c in cases if c.get("status") == "passed")
        rows.append(f"<tr><td>{esc(suite.get('name'))}</td><td>{esc(suite.get('platform'))}</td>"
                    f"<td>{badge('pass' if suite.get('status') == 'passed' else suite.get('status'))}</td>"
                    f"<td>{ok}/{len(cases)}</td></tr>")
        for c in cases:
            if c.get("status") != "passed":
                rows.append(f'<tr><td colspan="4">&nbsp;&nbsp;{esc(c.get("identifier"))}: '
                            f'{esc(c.get("status"))}</td></tr>')
    parts = ["<h2>Firmware tests (Zephyr, native_sim)</h2>",
             "<p>The firmware's own code runs against an emulated GC9A01 (SPI), "
             "emulated ServoDrive boards (I2C) and a host on a virtual USB bus "
             "doing what the PC SDK does.</p>",
             "<table><tr><th>suite</th><th>platform</th><th>result</th><th>cases</th></tr>"
             + "".join(rows) + "</table>"]
    summary = out / "summary.txt"
    if summary.exists():
        lines = re.findall(r"(lines|functions)\.*:\s*([\d.]+%)\s*\((.*?)\)", summary.read_text())
        if lines:
            parts.append("<p>Coverage of the firmware sources: "
                         + ", ".join(f"{k} <b>{v}</b> ({esc(n)})" for k, v, n in lines)
                         + ' (<a href="zephyr/coverage/index.html">details</a>).</p>')
    if (out / "lcd_frame.png").exists():
        parts.append('<figure><img src="zephyr/lcd_frame.png" width="240" height="240" '
                     'alt="Image on the emulated LCD"><figcaption>The emulated LCD at the end '
                     "of the stream test.</figcaption></figure>")
    return "".join(parts)


def builds_section(root):
    out = root / "builds"
    if not out.exists():
        return ""
    parts = ["<h2>Firmware builds</h2>"]
    for mem in sorted(out.glob("*.memory.txt")):
        name = mem.name.split(".")[0]
        files = " ".join(f'<a href="builds/{f.name}">{f.suffix[1:]}</a>'
                         for f in sorted(out.glob(f"{name}.*")) if f.suffix in (".elf", ".bin", ".hex"))
        parts.append(f"<h3>{esc(name)}</h3><pre>{esc(mem.read_text().strip())}</pre>"
                     f"<p>{files} &middot; <a href=\"builds/{name}.log\">log</a></p>")
    return "".join(parts)


def renode_section(root):
    xml = root / "renode" / "robot_output.xml"
    if not xml.exists():
        return ""
    rows = []
    for test in ET.parse(xml).getroot().iter("test"):
        status = test.find("status")
        result = "pass" if status is not None and status.get("status") == "PASS" else "fail"
        rows.append(f"<tr><td>{esc(test.get('name'))}</td><td>{badge(result)}</td></tr>")
    return ("<h2>Emulated STM32F405 (Renode)</h2><p>The head firmware's ELF for the real "
            "board, booted on Renode's STM32F4 model.</p><table><tr><th>test</th><th>result</th></tr>"
            + "".join(rows) + '</table><p><a href="renode/log.html">Robot Framework log</a></p>')


STYLE = """body{font-family:system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;color:#1f2328}
table{border-collapse:collapse;margin:.5rem 0 1rem}td,th{border:1px solid #d0d7de;padding:.3rem .6rem;text-align:left}
th{background:#f6f8fa}.badge{color:#fff;border-radius:1rem;padding:.1rem .6rem;font-size:.85rem}
pre{background:#f6f8fa;padding:.6rem;overflow:auto}figure{margin:1rem 0}h2{margin-top:2rem}"""


def index(root):
    root = pathlib.Path(root)
    rev = (root / "status" / "revision").read_text().strip() if (root / "status" / "revision").exists() else "unknown"
    now = datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")
    page = (f"<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>ElectronBot CI</title>"
            f"<style>{STYLE}</style></head><body><h1>ElectronBot CI</h1>"
            f"<p>Revision <code>{esc(rev)}</code>, report of {esc(now)}.</p>"
            f"<table><tr><th>stage</th><th>result</th><th>time</th><th>finished</th><th></th></tr>"
            f"{stage_rows(root)}</table>"
            f"{python_section(root)}{zephyr_section(root)}{builds_section(root)}{renode_section(root)}"
            f"</body></html>")
    (root / "index.html").write_text(page, encoding="utf-8")


def main(argv):
    if len(argv) == 4 and argv[1] == "lcd":
        lcd_png(argv[2], argv[3])
    elif len(argv) == 3 and argv[1] == "index":
        index(argv[2])
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
