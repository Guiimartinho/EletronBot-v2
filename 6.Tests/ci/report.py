"""CI report for the ElectronBot repository.

    report.py lcd FRAME.ppm OUT.png   the emulated LCD's memory as a round image, or
                                      several of them side by side
    report.py index REPORTS_DIR       REPORTS_DIR/index.html from the stage results

The index reads what run-all.sh leaves in REPORTS_DIR: status/STAGE,
sdk/junit.xml, summary.txt and windows-x64/, python/junit.xml and
coverage.json, webcam/run.json and run.webp,
zephyr/twister.json and summary.txt, builds/*.memory.txt and
renode/robot_output.xml.
"""
import datetime
import html
import json
import math
import pathlib
import re
import sys
import xml.etree.ElementTree as ET

STAGES = ["workspace", "sdk", "python", "webcam", "zephyr", "builds", "renode", "report"]

# Chart colours: the first two slots of a validated categorical palette
# (the robot is slot 1, the person slot 2) and the light-surface inks.
ROBOT, PERSON = "#257de0", "#f47230"
INK_2, GRID, AXIS, AWAY = "#666666", "#e7e7e7", "#c2c2c2", "#f2f2f2"

LCD = 240           # the display's pixels, across and down


def lcd_png(ppm, png):
    from PIL import Image, ImageDraw

    img = Image.open(ppm).convert("RGB")
    mask = Image.new("L", img.size, 0)
    for x in range(0, img.width, LCD):
        for y in range(0, img.height, LCD):
            ImageDraw.Draw(mask).ellipse((x, y, x + LCD - 1, y + LCD - 1), fill=255)
    img.putalpha(mask)
    img.save(png)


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


def lcov_summary(path):
    """[(lines|functions, percent, 'hit of total')] from `lcov --summary`."""
    if not path.exists():
        return []
    return re.findall(r"(lines|functions)\.*:\s*([\d.]+%)\s*\((.*?)\)", path.read_text())


def sdk_section(root):
    out = root / "sdk"
    summary = junit_summary(out / "junit.xml")
    if summary is None:
        return ""
    total, failed = summary
    passed = total["tests"] - total["failures"] - total["errors"] - total["skipped"]
    functions = {"PASS": 0, "FAIL": 0}
    for case in ET.parse(out / "junit.xml").getroot().iter("testcase"):
        log = case.findtext("system-out") or ""
        for word in functions:
            functions[word] += len(re.findall(rf"^{word} test_", log, re.M))
    parts = ["<h2>Host SDK</h2>",
             "<p>The C library programs use to drive the robot, on Windows, Linux "
             "and macOS: built here for Linux and tested against its emulated robot, "
             "and cross-compiled for Windows.</p>",
             f"<p>{passed} of {total['tests']} test programs passed "
             f"({functions['PASS']} test functions passed, {functions['FAIL']} failed).</p>"]
    if failed:
        parts.append("<ul>" + "".join(f"<li>{esc(n)}</li>" for n in failed) + "</ul>")
    cov = lcov_summary(out / "summary.txt")
    if cov:
        parts.append("<p>Coverage of the SDK sources: "
                     + ", ".join(f"{k} <b>{v}</b> ({esc(n)})" for k, v, n in cov)
                     + ' (<a href="sdk/coverage/index.html">details</a>).</p>')
    win = out / "windows-x64"
    sums = win / "SHA256SUMS"
    if sums.exists():
        rows = []
        for line in sums.read_text().splitlines():
            digest, name = line.split(maxsplit=1)
            size = (win / name).stat().st_size if (win / name).exists() else 0
            rows.append(f'<tr><td><a href="sdk/windows-x64/{esc(name)}">{esc(name)}</a></td>'
                        f"<td>{size / 1024:.0f} KB</td><td><code>{esc(digest)}</code></td></tr>")
        imports = win / "imports.txt"
        needs = ""
        if imports.exists():
            dlls = re.findall(r"DLL Name:\s*(\S+)", imports.read_text())
            needs = (f"<p>The DLL needs only what Windows 10 has: {esc(', '.join(dlls))} "
                     "(libusb is built in).</p>") if dlls else ""
        parts.append("<h3>Windows x64 build</h3><table><tr><th>file</th><th>size</th>"
                     "<th>SHA-256</th></tr>" + "".join(rows) + "</table>" + needs)
    return "".join(parts)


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


def nice_ticks(lo, hi, count=5):
    """Round tick values covering lo..hi."""
    raw = (hi - lo) / max(1, count - 1) or 1.0
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    v, ticks = math.floor(lo / step) * step, []
    while v < hi + step * 0.999:
        ticks.append(round(v, 6))
        v += step
    return ticks


def line_chart(name, t, series, bands=(), height=220, unit="°"):
    """An SVG line chart over time, with a crosshair tooltip (CHART_JS).

    series: [(label, colour, values)]; a value of None leaves a gap.
    bands: [(t0, t1, label)], shaded behind the lines.
    """
    w, left, right, top, bottom = 720, 44, 12, 14, 30
    pw, ph = w - left - right, height - top - bottom
    t_max = t[-1] if t and t[-1] > 0 else 1.0
    values = [v for _, _, vs in series for v in vs if v is not None] + [0.0]
    ticks = nice_ticks(min(values), max(values))
    y_min, y_max = ticks[0], ticks[-1]

    def x(tv):
        return left + tv / t_max * pw

    def y(v):
        return top + (y_max - v) / (y_max - y_min) * ph

    svg = [f'<svg viewBox="0 0 {w} {height}" tabindex="0" role="img" aria-label="{esc(name)}">']
    for t0, t1, label in bands:
        svg.append(f'<rect x="{x(t0):.1f}" y="{top}" width="{x(t1) - x(t0):.1f}" height="{ph}" '
                   f'fill="{AWAY}"/><text x="{x(t0) + 6:.1f}" y="{top + 14}" fill="{INK_2}">'
                   f'{esc(label)}</text>')
    for v in ticks:
        svg.append(f'<line x1="{left}" x2="{w - right}" y1="{y(v):.1f}" y2="{y(v):.1f}" '
                   f'stroke="{AXIS if v == 0 else GRID}" stroke-width="1"/>'
                   f'<text x="{left - 8}" y="{y(v):.1f}" fill="{INK_2}" text-anchor="end" '
                   f'dominant-baseline="middle">{v:g}{unit}</text>')
    for tv in range(0, int(t_max) + 1, 2):
        svg.append(f'<text x="{x(tv):.1f}" y="{height - 10}" fill="{INK_2}" '
                   f'text-anchor="middle">{tv} s</text>')
    for _, colour, vs in series:
        d, pen = [], "M"
        for tv, v in zip(t, vs):
            if v is None:
                pen = "M"
                continue
            d.append(f"{pen}{x(tv):.1f},{y(v):.1f}")
            pen = "L"
        svg.append(f'<path d="{" ".join(d)}" fill="none" stroke="{colour}" stroke-width="2" '
                   'stroke-linejoin="round" stroke-linecap="round"/>')
    svg.append(f'<line class="cross" y1="{top}" y2="{top + ph}" stroke="{INK_2}" stroke-width="1" '
               'display="none"/>')
    for _, colour, _ in series:
        svg.append(f'<circle class="dot" r="4" fill="{colour}" stroke="#ffffff" stroke-width="2" '
                   'display="none"/>')
    svg.append("</svg>")
    data = {"w": w, "x0": left, "pw": pw, "y0": top, "ph": ph, "ymin": y_min, "ymax": y_max,
            "tmax": t_max, "unit": unit, "t": t,
            "series": [{"name": n, "colour": c, "values": vs} for n, c, vs in series]}
    legend = ""
    if len(series) > 1:
        legend = '<div class="legend">' + "".join(
            f'<span><span class="key" style="background:{c}"></span>{esc(n)}</span>'
            for n, c, _ in series) + "</div>"
    # "</" cannot appear inside the script element; the data has none, but be sure.
    blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    return (f'<figure class="chart"><figcaption>{esc(name)}</figcaption>{legend}{"".join(svg)}'
            f'<div class="tip"></div><script type="application/json">{blob}</script></figure>')


# The charts' hover layer: a crosshair that snaps to the nearest sample and
# a tooltip with every series' value there; arrow keys move it when the
# chart has focus (shift: half a second at a time).
CHART_JS = """<script>
document.querySelectorAll("figure.chart").forEach(function (fig) {
  var svg = fig.querySelector("svg"), tip = fig.querySelector(".tip");
  var d = JSON.parse(fig.querySelector("script[type='application/json']").textContent);
  var cross = svg.querySelector(".cross"), dots = svg.querySelectorAll(".dot"), at = -1;
  function show(i) {
    at = Math.max(0, Math.min(d.t.length - 1, i));
    var x = d.x0 + d.t[at] / d.tmax * d.pw;
    cross.setAttribute("x1", x); cross.setAttribute("x2", x); cross.removeAttribute("display");
    tip.replaceChildren();
    var head = document.createElement("div");
    head.className = "tip-t"; head.textContent = d.t[at].toFixed(2) + " s"; tip.append(head);
    d.series.forEach(function (s, n) {
      var v = s.values[at], row = document.createElement("div"), key = document.createElement("span");
      var value = document.createElement("b"), label = document.createElement("span");
      key.className = "key"; key.style.background = s.colour;
      value.textContent = v === null ? "-" : v.toFixed(1) + d.unit;
      label.textContent = " " + s.name;
      row.append(key, value, label); tip.append(row);
      if (v === null) { dots[n].setAttribute("display", "none"); return; }
      dots[n].setAttribute("cx", x);
      dots[n].setAttribute("cy", d.y0 + (d.ymax - v) / (d.ymax - d.ymin) * d.ph);
      dots[n].removeAttribute("display");
    });
    var box = svg.getBoundingClientRect(), k = box.width / d.w;
    tip.style.display = "block";
    var left = x * k + 12;
    if (left + tip.offsetWidth > box.width) left = x * k - tip.offsetWidth - 12;
    tip.style.left = left + "px"; tip.style.top = (svg.offsetTop + d.y0 * k) + "px";
  }
  function hide() {
    tip.style.display = "none"; cross.setAttribute("display", "none");
    dots.forEach(function (dot) { dot.setAttribute("display", "none"); });
  }
  svg.addEventListener("pointermove", function (e) {
    var box = svg.getBoundingClientRect(), x = (e.clientX - box.left) * d.w / box.width;
    var t = (x - d.x0) / d.pw * d.tmax, best = 0;
    for (var i = 1; i < d.t.length; i++) if (Math.abs(d.t[i] - t) < Math.abs(d.t[best] - t)) best = i;
    show(best);
  });
  svg.addEventListener("pointerleave", hide);
  svg.addEventListener("focus", function () { show(at < 0 ? 0 : at); });
  svg.addEventListener("blur", hide);
  svg.addEventListener("keydown", function (e) {
    var step = e.shiftKey ? 15 : 1;
    if (e.key === "ArrowRight") { show(at + step); e.preventDefault(); }
    if (e.key === "ArrowLeft") { show(at - step); e.preventDefault(); }
  });
});
</script>"""


def away_bands(frames):
    """The spans of time the emulated person was away, for the charts."""
    bands, start, last = [], None, None
    for f in frames:
        away = not f["truth"]["visible"]
        if away and start is None:
            start = f["t"]
        elif not away and start is not None:
            bands.append((start, last, "person away"))
            start = None
        last = f["t"]
    if start is not None:
        bands.append((start, last, "person away"))
    return bands


def webcam_section(root):
    out = root / "webcam"
    log = out / "run.json"
    if not log.exists():
        return ""
    data = json.loads(log.read_text())
    s, frames = data["summary"], data["frames"]
    parts = ["<h2>Webcam follow (emulated robot)</h2>",
             "<p>The host app (<code>3.Software/webcam-follow</code>, <code>main.py --sim</code>) in a "
             "closed loop with its emulator: a drawn person stands, walks across, leaves and comes "
             "back, and the camera's view turns with the robot's body. The app finds the face, turns "
             "the body (j6), tilts the head (j1) and draws the eyes on the display.</p>"]

    def share(a, b):
        return f"{a} of {b} frames ({100 * a / b:.0f}%)" if b else f"{a} of {b} frames"

    rows = [("frames", f"{s['frames']} ({s['seconds']:.1f} s at {data['fps']} fps)")]
    if "in_view" in s:
        rows += [("face found while the person is in view", share(s["found"], s["in_view"])),
                 ("face reported with nobody in view", f"{s['false']} frames"),
                 ("median horizontal error of the face", f"{s['median_error_px']} px"),
                 ("person within 10% of the image centre", share(s["centred"], s["in_view"]))]
    parts.append("<table>" + "".join(f"<tr><td>{esc(k)}</td><td>{esc(v)}</td></tr>"
                                     for k, v in rows) + "</table>")

    known = [f for f in frames if "truth" in f and "joints" in f]
    if known:
        t = [f["t"] for f in known]
        bands = away_bands(known)
        person = [f["truth"]["az"] if f["truth"]["visible"] else None for f in known]
        parts.append(line_chart(
            "Where the person is, and where the robot's body points (+ = the robot's right)", t,
            [("robot body (j6)", ROBOT, [f["joints"][5] for f in known]),
             ("person", PERSON, person)], bands))
        parts.append(line_chart(
            "Head pitch (+ = up): towards the face, with a nod when someone arrives", t,
            [("robot head (j1)", ROBOT, [f["joints"][0] for f in known])], bands, height=150))
        every = max(1, round(data["fps"] / 2))
        rows = []
        for f in known[::every]:
            az = f"{f['truth']['az']:.1f}" if f["truth"]["visible"] else "away"
            rows.append(f"<tr><td>{f['t']:.1f}</td><td>{az}</td><td>{f['joints'][5]:.1f}</td>"
                        f"<td>{f['joints'][0]:.1f}</td><td>{'yes' if f['face'] else 'no'}</td>"
                        f"<td>{esc(f['mood'])}</td></tr>")
        parts.append("<details><summary>The charts as a table (every 0.5 s)</summary><table><tr>"
                     "<th>t (s)</th><th>person (deg)</th><th>robot body (deg)</th>"
                     "<th>robot head (deg)</th><th>face found</th><th>eyes</th></tr>"
                     + "".join(rows) + '</table><p>Every frame is in <a href="webcam/run.json">'
                     "run.json</a>.</p></details>")
    if (out / "run.webp").exists():
        parts.append('<figure><img src="webcam/run.webp" width="320" height="240" alt="The '
                     "emulated run: the camera view with the face box and the robot's display\">"
                     "<figcaption>The run as the app saw it: the box is green when detected, orange "
                     "when tracked; the robot's display is in the corner.</figcaption></figure>")
    parts.append(CHART_JS)
    return "".join(parts)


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
             "that reads the descriptors as Windows does and runs the host SDK's "
             "protocol code.</p>",
             "<table><tr><th>suite</th><th>platform</th><th>result</th><th>cases</th></tr>"
             + "".join(rows) + "</table>"]
    lines = lcov_summary(out / "summary.txt")
    if lines:
        parts.append("<p>Coverage of the firmware sources: "
                     + ", ".join(f"{k} <b>{v}</b> ({esc(n)})" for k, v, n in lines)
                     + ' (<a href="zephyr/coverage/index.html">details</a>).</p>')
    if (out / "lcd_frame.png").exists():
        parts.append('<figure><img src="zephyr/lcd_frame.png" width="240" height="240" '
                     'alt="Image on the emulated LCD"><figcaption>The emulated LCD at the end '
                     "of the stream test.</figcaption></figure>")
    if (out / "robot_faces.png").exists():
        parts.append('<figure><img src="zephyr/robot_faces.png" width="720" height="360" '
                     'alt="Eighteen expressions"><figcaption>The expressions, as the firmware '
                     "draws them by itself.</figcaption></figure>")
    return "".join(parts)


def builds_section(root):
    out = root / "builds"
    if not out.exists():
        return ""
    parts = ["<h2>Firmware builds</h2>"]
    uses = {".bin": "updates a robot by its USB cable: from the Studio, or with <code>electronbot-cli update</code>",
            ".hex": "for a robot that has no bootloader yet: put it in once, with a programmer, after erasing the chip",
            ".elf": "for a debugger"}
    for mem in sorted(out.glob("*.memory.txt")):
        name = mem.name.split(".")[0]
        parts.append(f"<h3>{esc(name)}</h3><pre>{esc(mem.read_text().strip())}</pre>")
        updates = [(use, f) for suffix, use in uses.items() for f in out.glob(f"electronbot-{name}-*{suffix}")]
        if updates:
            parts.append("<ul>" + "".join(f'<li><a href="builds/{esc(f.name)}">{esc(f.name)}</a> '
                                          f"({f.stat().st_size / 1024:.0f} KB): {use}</li>" for use, f in updates) + "</ul>")
        files = [f'<a href="builds/{f.name}">{f.suffix[1:]}</a>'
                 for f in sorted(out.glob(f"{name}.*")) if f.suffix in (".elf", ".bin", ".hex")]
        parts.append("<p>" + " &middot; ".join([*files, f'<a href="builds/{name}.log">log</a>']) + "</p>")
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
    return ("<h2>Emulated STM32F405 (Renode)</h2><p>The head's bootloader and firmware for the real "
            "board, on Renode's STM32F4 model.</p><table><tr><th>test</th><th>result</th></tr>"
            + "".join(rows) + '</table><p><a href="renode/log.html">Robot Framework log</a></p>')


STYLE = """body{font-family:system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;color:#1f2328}
table{border-collapse:collapse;margin:.5rem 0 1rem}td,th{border:1px solid #d0d7de;padding:.3rem .6rem;text-align:left}
th{background:#f6f8fa}.badge{color:#fff;border-radius:1rem;padding:.1rem .6rem;font-size:.85rem}
pre{background:#f6f8fa;padding:.6rem;overflow:auto}figure{margin:1rem 0}h2{margin-top:2rem}
.chart{position:relative}.chart figcaption{font-weight:600;margin-bottom:.2rem}
.chart svg{display:block;width:100%;height:auto;font:11px system-ui,sans-serif;font-variant-numeric:tabular-nums}
.chart svg:focus-visible{outline:2px solid #257de0;outline-offset:2px}
.legend{display:flex;gap:1.2rem;font-size:.85rem;color:#666}
.key{display:inline-block;width:16px;height:2px;vertical-align:middle;margin-right:.4rem}
.tip{position:absolute;display:none;pointer-events:none;background:#fff;border:1px solid rgba(11,11,11,.1);
border-radius:6px;padding:.3rem .5rem;font-size:.8rem;white-space:nowrap;box-shadow:0 2px 8px rgba(0,0,0,.08)}
.tip-t{color:#666}.tip b{color:#191919;font-variant-numeric:tabular-nums}.tip span{color:#666}
details{margin:.5rem 0 1rem}summary{cursor:pointer;color:#666}"""


def index(root):
    root = pathlib.Path(root)
    rev = (root / "status" / "revision").read_text().strip() if (root / "status" / "revision").exists() else "unknown"
    now = datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")
    page = (f"<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>ElectronBot CI</title>"
            f"<style>{STYLE}</style></head><body><h1>ElectronBot CI</h1>"
            f"<p>Revision <code>{esc(rev)}</code>, report of {esc(now)}.</p>"
            f"<table><tr><th>stage</th><th>result</th><th>time</th><th>finished</th><th></th></tr>"
            f"{stage_rows(root)}</table>"
            f"{sdk_section(root)}{python_section(root)}{webcam_section(root)}{zephyr_section(root)}"
            f"{builds_section(root)}{renode_section(root)}"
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
