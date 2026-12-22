#!/usr/bin/env python3
"""Bundle three.js into ebstudio/web/vendor/three.min.js: only what the page uses
(three-entry.js), in one file, so that the Studio works without the internet.

    python build_three.py

Needs Node.js with npm, only for this. The versions are pinned, and the package is checked
against its SHA-256.
"""

import argparse
import hashlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

THREE = "0.188.0"
SHA256 = "6a831e501974e52888e996ef7f02dd6e4d964e469717f3171249a14049d8b8d9"
ESBUILD = "0.28.2"
HERE = Path(__file__).resolve().parent
VENDOR = HERE.parent / "ebstudio/web/vendor"


def run(*command: str, cwd: Path) -> str:
    tool = shutil.which(command[0])
    if tool is None:
        sys.exit(f"{command[0]} is missing: install Node.js")
    return subprocess.run([tool, *command[1:]], cwd=cwd, check=True, capture_output=True, text=True).stdout


def main() -> int:
    parser = argparse.ArgumentParser(description="Bundle three.js for the Studio's page.")
    parser.add_argument("--package", type=Path, help=f"three-{THREE}.tgz, if it is already here")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        package = args.package
        if package is None:
            package = work / run("npm", "pack", f"three@{THREE}", "--silent", cwd=work).strip().splitlines()[-1]
        found = hashlib.sha256(package.read_bytes()).hexdigest()
        if found != SHA256:
            sys.exit(f"{package.name}: its SHA-256 is {found}, not {SHA256}")
        modules = work / "node_modules/three"
        with tarfile.open(package) as tar:
            tar.extractall(work, filter="data")
        modules.parent.mkdir()
        (work / "package").rename(modules)
        shutil.copy(HERE / "three-entry.js", work)
        run("npm", "exec", "--yes", f"--package=esbuild@{ESBUILD}", "--", "esbuild", "three-entry.js", "--bundle",
            "--minify", "--format=esm", "--target=es2022", "--legal-comments=none", "--outfile=three.min.js", cwd=work)
        VENDOR.mkdir(parents=True, exist_ok=True)
        head = f"/* three.js {THREE}, MIT license (three.LICENSE). Bundled by tools/build_three.py. */\n"
        body = (work / "three.min.js").read_text(encoding="utf-8")
        (VENDOR / "three.min.js").write_text(head + body, encoding="utf-8", newline="\n")
        (VENDOR / "three.LICENSE").write_text((modules / "LICENSE").read_text(encoding="utf-8"),
                                              encoding="utf-8", newline="\n")
    print(f"{VENDOR / 'three.min.js'}: {(VENDOR / 'three.min.js').stat().st_size / 1e3:.0f} kB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
